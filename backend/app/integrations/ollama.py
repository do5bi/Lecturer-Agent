from collections.abc import Iterable
from copy import copy
import json
import re
from typing import Annotated, Literal

from anyio import Semaphore, WouldBlock, fail_after
import httpx2 as httpx
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from app.core.config import Settings, loopback_ollama_url
from app.integrations.lecturer_agent import LecturerAgentReply, LecturerAgentRequest, ProviderStatus


ERRORS = {
    "offline": "Ollama is offline. Start Ollama on this computer and try again.",
    "model_missing": "The configured model is missing from the local Ollama installation.",
    "busy": "The local model is busy. Try again when the other request finishes.",
    "timeout": "The local model timed out while loading or generating. Try again.",
    "generation_failed": "Ollama could not load the model or generate an answer.",
    "incomplete_answer": "The model did not finish a usable answer.",
    "reasoning_output": "The model returned reasoning instead of a final answer.",
    "invalid_reply": "The model did not return a valid final answer.",
    "invalid_citations": "The model’s references could not be verified.",
    "invalid_language": "The local model did not return a final answer in the requested language."
}
MAX_RESPONSE_BYTES = 256 * 1024
THINK_MARKUP = re.compile(r"<\s*/?\s*(?:think(?:ing)?|analysis)\b", re.I)
REASONING_PREFIX = re.compile(r"^\s*(?:okay[,.]?\s+the user|let me think|the user (?:wants|asks)|we need to (?:answer|respond)|my reasoning)\b", re.I)
STUDENT_REASONING = re.compile(
    r"^\s*(?:(?:okay|alright|hmm|wait|so)[,.!:…]\s*)?"
    r"(?:let me (?:think|reason|analyze|consider)|I (?:need to|should|must) (?:think|decide|respond|answer)|"
    r"we (?:must|should|need to) (?:think|respond|answer)|(?:the )?user (?:asked|wants|is asking)|"
    r"(?:analysis|reasoning|thought process):)",
    re.IGNORECASE | re.MULTILINE,
)
INTRO_ONLY = re.compile(
    r"(?:\b(?:let[’']s|let us|let me|I[’']ll|I will|we[’']ll|we will)\s+"
    r"(?:start|begin|dive|explore|learn|explain|cover|look|go|walk|break|take)\b|"
    r"\bhere(?:[’']s| is| are) the (?:basics|steps|main points)\b)",
    re.IGNORECASE,
)
NUM_PREDICT = 550


def reasoning_like(text: str) -> bool:
    return bool(THINK_MARKUP.search(text) or REASONING_PREFIX.search(text) or STUDENT_REASONING.search(text))


def introduction_only(text: str) -> bool:
    # Reject a promise to answer when there is no following explanation or example.
    if re.fullmatch(r"[\s{}\[\]:,]+", text):
        return True
    if text.rstrip().endswith(":") or len(re.findall(r"(?m)^\s*```", text)) % 2:
        return True
    prose = re.sub(r"(?ms)^[ \t]*```.*?^[ \t]*```[^\n]*", "", text)
    if len(re.findall(r"(?<![\\`])`(?!`)", prose)) % 2:
        return True
    sentences = [part.strip() for part in re.split(r"(?<=[.!?])\s+|\n+", text.strip()) if part.strip()]
    if not sentences or len(sentences) > 2:
        return False
    sentence = sentences[-1]
    prefix_is_acknowledgment = len(sentences) == 1 or bool(
        re.fullmatch(r"(?:sure|of course|absolutely|certainly|okay)[!.]?", sentences[0], re.IGNORECASE)
    )
    return prefix_is_acknowledgment and bool(INTRO_ONLY.search(sentence)) and not re.search(
        r":\s*\S|[;=]|\b(?:by|because|for example)\b", sentence, re.IGNORECASE,
    )


def nonthinking_message(text: str, model: str) -> str:
    # Qwen3 documents /no_think as a per-turn soft switch. Put it after the
    # current input, so older conversation history cannot override the switch.
    if model.rsplit("/", 1)[-1].startswith("qwen3:"):
        return text + "\n/no_think"
    return text


# Words a model puts before a source label, as in "(from S5)" or "(sources: S1, S2)".
LABEL_LEAD = (r"(?:(?:as\s+)?(?:from|see|per|in|(?:cited|stated|shown|given|listed|described)\s+in)|according\s+to|based\s+on|"
              r"sources?|references?|refs?\.?|من|انظر|راجع|حسب|المصدر|المصادر)")
LABEL_PHRASE = (r"(?:as\s+(?:per|(?:cited|stated|shown|given|listed|described)\s+in)|according\s+to|based\s+on)"
                r"\s+(?:(?:the\s+)?(?:sources?|references?)\s+)?")


def hide_source_labels(text: str, labels: Iterable[str], supplied: str) -> str:
    """Remove source labels, such as "(from S5)", that a small model copies into its answer.

    Only the model sees these labels. Readers get the linked sources from citation_ids. A label that also occurs in
    the supplied text can be a real name, such as a switch called S1, so it stays.
    """
    hidden = [label for label in labels if not re.search(rf"\b{re.escape(label)}\b", supplied, re.I)]
    if not hidden:
        return text
    # Bounded repeats keep the matching fast when a small model repeats words or spaces.
    label = rf"\b(?:{'|'.join(map(re.escape, hidden))})\b"
    group = rf"{label}(?:\s*(?:,|;|&|and\b|or\b|و)\s*{label})*"
    cleaned = re.sub(rf"\s{{0,3}}[(\[]\s*(?:{LABEL_LEAD}\b[\s:]*){{0,4}}{group}\s*[)\]]", "", text, flags=re.I)
    # A closing line such as "Sources: S1, S2".
    cleaned = re.sub(rf"\s{{0,3}}\b(?:sources?|references?|citations?)\s*:\s*{group}\.?\s*$", "", cleaned, flags=re.I)
    # "According to S1, the size is 32." starts a sentence, so its next word needs a capital letter.
    cleaned = re.sub(rf"(^|[.!?]\s+|\n\s*)([-*]\s+)?{LABEL_PHRASE}{group}[,:]?\s+(\w)",
                     lambda m: m[1] + (m[2] or "") + m[3].upper(), cleaned, flags=re.I)
    cleaned = re.sub(rf",?\s{{1,3}}{LABEL_PHRASE}{group}(?:,(?=\s))?", "", cleaned, flags=re.I).strip()
    return cleaned or text


SOURCE_LOCATOR = re.compile(r"\b(?:page|slide|paragraph|صفحة|شريحة|فقرة)\s*(?:#|no\.?\s*)?\d+\b", re.I)
SOURCE_URL = re.compile(r"(?:https?://|www\.|/api/v1/|/lecturer/)", re.I)
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]


class OllamaOutput(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    answer: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)]
    citation_ids: list[ShortText] = Field(max_length=13)
    insufficient_evidence: bool
    limitations: list[ShortText] = Field(max_length=4)


class OllamaFailure(Exception):
    def __init__(self, code: str):
        self.code = code
        super().__init__(ERRORS[code])


def chat_messages(request: LecturerAgentRequest, instruction: str, context: dict, model: str) -> list[dict[str, str]]:
    messages = [{"role": "system", "content": instruction}]
    if not request.native_chat:
        return messages + [{"role": "user", "content": json.dumps(context, ensure_ascii=False)}]

    for turn in context.get("history", []):
        # Keep alternating chat roles. A history item without an answer adds no exchange.
        if turn.get("answer"):
            messages.extend(({"role": "user", "content": turn["question"]},
                             {"role": "assistant", "content": turn["answer"]}))

    background = {key: context[key] for key in ("sources", "learning_signals", "preference", "practice_targets")
                  if context.get(key)}
    latest = request.message
    if background:
        latest = ("Optional reference data (JSON): " + json.dumps(background, ensure_ascii=False)
                  + "\n\nCurrent student message:\n" + latest)
    messages.append({"role": "user", "content": nonthinking_message(latest, model)})
    return messages


class OllamaLecturerAgentProvider:
    mode: Literal["model"] = "model"

    def __init__(self, settings: Settings, *, transport: httpx.AsyncBaseTransport | None = None):
        self.url = loopback_ollama_url(settings.ollama_base_url)
        self.model = settings.ollama_model
        self.timeout = settings.ollama_timeout_seconds
        self.connect_timeout = settings.ollama_connect_timeout_seconds
        self.keep_alive = settings.ollama_keep_alive
        self.threads = settings.ollama_threads
        self._slot = Semaphore(1)
        self._transport = transport

    def for_model(self, model: str) -> "OllamaLecturerAgentProvider":
        """Select a validated model tag while retaining the shared inference gate."""
        if model == self.model:
            return self
        provider = copy(self)
        provider.model = model
        return provider

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=self.url, transport=self._transport, trust_env=False, follow_redirects=False,
            timeout=httpx.Timeout(self.timeout, connect=self.connect_timeout),
        )

    async def json_request(self, client: httpx.AsyncClient, method: str, path: str, payload: dict | None = None) -> dict:
        try:
            async with client.stream(method, path, json=payload) as response:
                if response.status_code != 200:
                    raise OllamaFailure("generation_failed")
                data = bytearray()
                async for chunk in response.aiter_bytes():
                    data.extend(chunk)
                    if len(data) > MAX_RESPONSE_BYTES:
                        raise OllamaFailure("invalid_reply")
                result = json.loads(data)
                if not isinstance(result, dict):
                    raise OllamaFailure("invalid_reply")
                return result
        except httpx.ConnectTimeout:
            raise OllamaFailure("offline") from None
        except httpx.TimeoutException:
            raise OllamaFailure("timeout") from None
        except httpx.ConnectError:
            raise OllamaFailure("offline") from None
        except (httpx.HTTPError, ValueError):
            raise OllamaFailure("invalid_reply") from None

    async def installed(self, client: httpx.AsyncClient) -> bool:
        try:
            with fail_after(min(self.connect_timeout + 1, 8)):
                data = await self.json_request(client, "GET", "/api/tags")
        except TimeoutError:
            raise OllamaFailure("offline") from None
        models = data.get("models")
        if not isinstance(models, list):
            raise OllamaFailure("invalid_reply")
        return any(
            isinstance(item, dict) and (item.get("model") or item.get("name")) == self.model
            and type(item.get("size")) is int and item["size"] > 0
            for item in models
        )

    async def status(self) -> ProviderStatus:
        try:
            async with self.client() as client:
                if not await self.installed(client):
                    raise OllamaFailure("model_missing")
            return ProviderStatus(provider="ollama", state="busy" if self._slot.value == 0 else "ready", model=self.model)
        except OllamaFailure as error:
            return ProviderStatus(provider="ollama", state=error.code, model=self.model, detail=str(error))

    async def respond(self, request: LecturerAgentRequest) -> LecturerAgentReply:
        try:
            self._slot.acquire_nowait()
        except WouldBlock:
            raise OllamaFailure("busy") from None
        try:
            async with self.client() as client:
                with fail_after(self.timeout):
                    if not await self.installed(client):
                        raise OllamaFailure("model_missing")
                    try:
                        return await self.generate(client, request)
                    except OllamaFailure as error:
                        retryable = {"invalid_citations", "invalid_language"}
                        if request.native_chat:
                            retryable.update({"incomplete_answer", "reasoning_output"})
                        if error.code not in retryable:
                            raise
                        return await self.generate(client, request, retry_reason=error.code)
        except TimeoutError:
            raise OllamaFailure("timeout") from None
        finally:
            self._slot.release()

    async def generate(self, client: httpx.AsyncClient, request: LecturerAgentRequest, *, retry_reason: str | None = None) -> LecturerAgentReply:
        context = json.loads(request.context_json)
        # The schema can end an answer early even when Ollama reports a clean stop.
        # Keep citation-bearing and practice replies structured on every attempt.
        plain_text_retry = (
            retry_reason == "incomplete_answer"
            and self.model == "qwen2.5:3b"
            and request.native_chat
            and not request.require_course_citation
            and not request.allowed_citation_ids
            and not context.get("sources")
            and not context.get("practice_targets")
        )
        instruction = request.system_instruction
        if retry_reason == "invalid_citations":
            instruction += " A citation was invalid. Use only source IDs copied exactly from sources."
            if not request.require_course_citation:
                instruction += " Omit citations if insufficient_evidence is true."
        elif retry_reason == "invalid_language":
            instruction += " The answer must contain Arabic prose, with English terms only when helpful."
        elif retry_reason in {"incomplete_answer", "reasoning_output"} and not plain_text_retry:
            instruction += (
                " Start with the answer itself. For a short code example, put the actual code inline in the first "
                "sentence, then explain it. Complete the explanation without ending on a heading or an introduction."
            )
        schema = OllamaOutput.model_json_schema()
        if request.native_chat:
            # The student path does not use limitations, so do not spend generation tokens on them.
            schema["properties"]["limitations"]["maxItems"] = 0
        references = schema["properties"]["citation_ids"]
        # Give a small model short, exact citation tokens. Resolve them to backend IDs before returning.
        aliases = {f"S{index}": value for index, value in enumerate(request.allowed_citation_ids, 1)}
        short_ids = {value: alias for alias, value in aliases.items()}
        for source in context.get("sources", []):
            original = source.pop("id", None)
            if original in short_ids:
                source["id"] = short_ids[original]
        if aliases:
            references["items"]["enum"] = list(aliases)
            instruction += " Citation IDs are short labels such as S1. Copy the exact labels from sources."
            if request.require_course_citation:
                references["minItems"] = 1
                instruction += " Include a supplied source ID in citation_ids."
        else:
            references["maxItems"] = 0
            if not request.native_chat:
                schema["properties"]["insufficient_evidence"]["const"] = True
                instruction += ' No course citation applies. Use citation_ids: [] and insufficient_evidence: true.'
            else:
                instruction += " No course citations are available. Use an empty citation list."
        if not request.native_chat and self.model.rsplit("/", 1)[-1].startswith("qwen3:"):
            instruction += " /no_think"
        data = await self.json_request(client, "POST", "/api/chat", {
            "model": self.model, "stream": False, "think": False, "keep_alive": self.keep_alive,
            **({} if plain_text_retry else {"format": schema}),
            "options": {"temperature": 0, "num_ctx": 6144, "num_predict": NUM_PREDICT, "num_thread": self.threads},
            "messages": chat_messages(request, instruction, context, self.model),
        })
        # Ignore every other field, including any reasoning Ollama returns separately.
        if request.native_chat and (data.get("done_reason") == "length"
                                    or (type(data.get("eval_count")) is int and data["eval_count"] >= NUM_PREDICT)):
            raise OllamaFailure("incomplete_answer")
        message = data.get("message")
        if data.get("done") is not True or data.get("done_reason") not in {None, "stop"} or not isinstance(message, dict):
            raise OllamaFailure("invalid_reply")
        content = message.get("content")
        if message.get("role") != "assistant" or not isinstance(content, str) or message.get("tool_calls"):
            raise OllamaFailure("invalid_reply")
        if THINK_MARKUP.search(content):
            raise OllamaFailure("reasoning_output" if request.native_chat else "invalid_reply")
        try:
            if plain_text_retry:
                final = OllamaOutput(answer=content, citation_ids=[], insufficient_evidence=True, limitations=[])
            else:
                final = OllamaOutput.model_validate_json(content)
        except ValidationError:
            if request.native_chat and reasoning_like(content):
                raise OllamaFailure("reasoning_output") from None
            raise OllamaFailure("invalid_reply") from None
        if request.native_chat:
            if reasoning_like(final.answer) or any(reasoning_like(item) for item in final.limitations):
                raise OllamaFailure("reasoning_output")
            if introduction_only(final.answer):
                raise OllamaFailure("incomplete_answer")
        if REASONING_PREFIX.search(final.answer) or any(THINK_MARKUP.search(text) or SOURCE_URL.search(text) or SOURCE_LOCATOR.search(text) for text in [final.answer, *final.limitations]):
            raise OllamaFailure("invalid_reply")
        if re.search(r"[\u0621-\u064a]", request.message) and not re.search(r"[\u0621-\u064a]", final.answer):
            raise OllamaFailure("invalid_language")
        citations = set(final.citation_ids)
        insufficient = final.insufficient_evidence or (not request.native_chat and not aliases)
        missing_citation = not citations and (request.require_course_citation or (not request.native_chat and not insufficient))
        if not citations <= set(aliases) or missing_citation:
            raise OllamaFailure("invalid_citations")
        supplied = f"{request.message} {request.context_json}"
        return LecturerAgentReply(message=hide_source_labels(final.answer, aliases, supplied), provenance="provider_output",
                                  evidence_refs=tuple(aliases[key] for key in dict.fromkeys(final.citation_ids)),
                                  insufficient_evidence=insufficient,
                                  limitations=[hide_source_labels(item, aliases, supplied) for item in final.limitations])
