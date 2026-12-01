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
    "invalid_reply": "The model did not return a valid final answer.",
    "invalid_citations": "The model’s references could not be verified.",
    "invalid_language": "The local model did not return a final answer in the requested language."
}
MAX_RESPONSE_BYTES = 256 * 1024
THINK_MARKUP = re.compile(r"<\s*/?\s*(?:think(?:ing)?|analysis)\b", re.I)
REASONING_PREFIX = re.compile(r"^\s*(?:okay[,.]?\s+the user|let me think|the user (?:wants|asks)|we need to (?:answer|respond)|my reasoning)\b", re.I)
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
                        if error.code not in {"invalid_citations", "invalid_language"}:
                            raise
                        return await self.generate(client, request, retry_reason=error.code)
        except TimeoutError:
            raise OllamaFailure("timeout") from None
        finally:
            self._slot.release()

    async def generate(self, client: httpx.AsyncClient, request: LecturerAgentRequest, *, retry_reason: str | None = None) -> LecturerAgentReply:
        instruction = request.system_instruction
        if retry_reason == "invalid_citations":
            instruction += " A citation was invalid. Use only source IDs copied exactly from sources."
            if not request.require_course_citation:
                instruction += " Omit citations if insufficient_evidence is true."
        elif retry_reason == "invalid_language":
            instruction += " The answer must contain Arabic prose, with English terms only when helpful."
        schema = OllamaOutput.model_json_schema()
        references = schema["properties"]["citation_ids"]
        # Give a small model short, exact citation tokens. Resolve them to backend IDs before returning.
        aliases = {f"S{index}": value for index, value in enumerate(request.allowed_citation_ids, 1)}
        context = json.loads(request.context_json)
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
            schema["properties"]["insufficient_evidence"]["const"] = True
            instruction += ' No course citation applies. Use citation_ids: [] and insufficient_evidence: true.'
        if self.model.rsplit("/", 1)[-1].startswith("qwen3:"):
            instruction += " /no_think"
        data = await self.json_request(client, "POST", "/api/chat", {
            "model": self.model, "stream": False, "think": False, "keep_alive": self.keep_alive,
            "format": schema,
            "options": {"temperature": 0, "num_ctx": 6144, "num_predict": 550, "num_thread": self.threads},
            "messages": [{"role": "system", "content": instruction}, {"role": "user", "content": json.dumps(context, ensure_ascii=False)}],
        })
        # Ignore every other field, including any reasoning Ollama returns separately.
        message = data.get("message")
        if data.get("done") is not True or data.get("done_reason") not in {None, "stop"} or not isinstance(message, dict):
            raise OllamaFailure("invalid_reply")
        content = message.get("content")
        if message.get("role") != "assistant" or not isinstance(content, str) or message.get("tool_calls") or THINK_MARKUP.search(content):
            raise OllamaFailure("invalid_reply")
        try:
            final = OllamaOutput.model_validate_json(content)
        except ValidationError:
            raise OllamaFailure("invalid_reply") from None
        if REASONING_PREFIX.search(final.answer) or any(THINK_MARKUP.search(text) or SOURCE_URL.search(text) or SOURCE_LOCATOR.search(text) for text in [final.answer, *final.limitations]):
            raise OllamaFailure("invalid_reply")
        if re.search(r"[\u0621-\u064a]", request.message) and not re.search(r"[\u0621-\u064a]", final.answer):
            raise OllamaFailure("invalid_language")
        citations = set(final.citation_ids)
        insufficient = final.insufficient_evidence or not request.allowed_citation_ids
        if not citations <= set(aliases) or (not citations and (not insufficient or request.require_course_citation)):
            raise OllamaFailure("invalid_citations")
        return LecturerAgentReply(message=final.answer, provenance="provider_output",
                                  evidence_refs=tuple(aliases[key] for key in dict.fromkeys(final.citation_ids)),
                                  insufficient_evidence=insufficient, limitations=final.limitations)
