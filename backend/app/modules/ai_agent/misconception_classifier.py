"""Suspect a misconception from a student's own chat message.

A small TF-IDF + logistic-regression model, trained only on SYNTHETIC student-style
sentences (see backend/ml/misconceptions). Training uses scikit-learn. The trained
weights are exported to JSON, and this module scores a message in plain Python, so
the API needs no scikit-learn at runtime and loads no pickled code.

A suspicion is never evidence. It is only used to offer one check question; the
graded answer to that question is what Module 3 records.
"""
from dataclasses import dataclass
from functools import lru_cache
import ipaddress
import json
import math
from pathlib import Path
import re

from app.modules.ai_agent.subnet_facts import check_reply, subnet_facts

MODEL_PATH = Path(__file__).with_name("misconception_model.json")
NONE = "none"
# Codes whose claims the ipaddress checker can verify: a mask for a prefix, a host or address
# count, a network, broadcast or first/last usable address.
VERIFIABLE = frozenset({
    "prefix_to_mask_conversion", "counts_reserved_addresses", "prefix_as_host_count", "wrong_block_size",
    "host_address_as_network", "broadcast_as_network", "network_as_broadcast", "host_address_as_broadcast",
})


RFC1918 = tuple(ipaddress.IPv4Network(block) for block in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
BIT_AND = re.compile(r"\b([01])\s+and\s+([01])\s+(?:is|=|gives|equals)\s+([01])\b", re.I)
NEGATED = re.compile(r"\b(?:not|isn[’']t|aren[’']t|no)\b", re.I)


def plain_addresses(message: str) -> list[ipaddress.IPv4Address]:
    found = []
    for m in QUAD.finditer(message):
        values = octets(m.group(0))
        if all(value <= 255 for value in values) and mask_prefix(values) is None:
            found.append(ipaddress.IPv4Address(m.group(0)))
    return found


def and_result_correct(message: str) -> bool:
    """'A AND M is R' or '1 AND 0 is 0': True when every stated result is the real bitwise AND."""
    bits = BIT_AND.findall(message)
    if bits:
        return all(int(x) & int(y) == int(r) for x, y, r in bits)
    masks = [ipaddress.IPv4Address(m.group(0)) for m in QUAD.finditer(message)
             if all(v <= 255 for v in octets(m.group(0))) and mask_prefix(octets(m.group(0))) is not None]
    addresses = plain_addresses(message)
    if len(masks) != 1 or len(addresses) != 2:
        return False
    host, result = addresses
    return result == ipaddress.IPv4Address(int(host) & int(masks[0]))


def same_network_correct(message: str) -> bool:
    addresses = plain_addresses(message)
    lengths = [int(value) for value in PREFIX.findall(message) if int(value) <= 32]
    if len(addresses) != 2 or len(set(lengths)) != 1:
        return False
    same = (ipaddress.IPv4Network(f"{addresses[0]}/{lengths[0]}", strict=False)
            == ipaddress.IPv4Network(f"{addresses[1]}/{lengths[0]}", strict=False))
    words = set(TOKEN.findall(message.lower()))
    claims_same = bool(words & {"same", "share", "one"}) and not NEGATED.search(message)
    claims_different = bool(words & {"different", "separate"}) or (bool(words & {"same"}) and bool(NEGATED.search(message)))
    return (claims_same and same) or (claims_different and not same)


def private_claim_correct(message: str) -> bool:
    addresses = plain_addresses(message)
    words = set(TOKEN.findall(message.lower()))
    if not addresses or not words & {"private", "public", "rfc"}:
        return False
    private = [any(address in block for block in RFC1918) for address in addresses]
    says_public = "public" in words or bool(NEGATED.search(message))
    return all(not value for value in private) if says_public else all(private)


def numerically_correct(code: str, message: str) -> bool:
    """True when arithmetic shows the student's stated values are right, so the suspicion is dropped."""
    if code in VERIFIABLE:
        facts = subnet_facts(message)
        if facts.prefixes and not check_reply(message, facts, require_value=False):
            return True
    if code in {"and_as_or", "mask_as_result", "host_address_as_network"} and and_result_correct(message):
        return True
    if code in {"prefix_split_error"} and same_network_correct(message):
        return True
    return code == "private_range_confusion" and private_claim_correct(message)

QUAD_PREFIX = re.compile(r"(?<![\w.])(\d{1,3}(?:\.\d{1,3}){3})\s?/\s?(\d{1,2})(?![\w.]|\.\d)")
LONG_DOTTED = re.compile(r"(?<![\w.])\d{1,3}(?:\.\d{1,3}){4,}(?![\w]|\.\d)")
QUAD = re.compile(r"(?<![\w.])\d{1,3}(?:\.\d{1,3}){3}(?![\w]|\.\d)")
SHORT_DOTTED = re.compile(r"(?<![\w.])\d{1,3}\.\d{1,3}\.\d{1,3}(?![\w]|\.\d)")
PREFIX = re.compile(r"(?<![\w./])/\s?(\d{1,2})(?![\w]|\.\d)")
BINARY = re.compile(r"(?<![\w.])[01]{8}(?![\w]|\.\d)")
NUMBER = re.compile(r"(?<![\w.])\d+(?![\w]|\.\d)")
TOKEN = re.compile(r"(?u)\b\w\w+\b")
# Words that say what a number is claimed to be. A relation token is paired with the nearest one, so
# "network ... toksameaddr" (a host given as the network) differs from "network ... toknetworkof".
CLAIMS = {"network", "broadcast", "first", "last", "private", "valid", "mask", "netmask", "binary", "decimal",
          "and", "anding", "hosts", "host", "addresses", "subnets", "block", "steps", "octets", "octet", "portion",
          "part", "devices", "computers", "usable", "bigger", "larger", "smaller", "more", "fewer", "less", "reserved",
          "same", "different", "share", "one"}
STRUCTURAL = {"tokaddr", "toknumber", "tokprefix", "tokbinary"}
WINDOW = 5


def octets(quad: str) -> list[int]:
    return [int(part) for part in quad.split(".")]


def mask_prefix(values: list[int]) -> int | None:
    if values[0] != 255 or any(value > 255 for value in values):
        return None
    bits = "".join(format(value, "08b") for value in values)
    return None if "01" in bits else bits.count("1")


def or_result(host: ipaddress.IPv4Address, mask: ipaddress.IPv4Address) -> ipaddress.IPv4Address:
    # The usual slip ORs the interesting octets and keeps the octets under a 255 mask octet.
    parts = [h if m == 255 else h | m for h, m in zip(host.packed, mask.packed)]
    return ipaddress.IPv4Address(bytes(parts))


def normalize(text: str) -> str:
    """Replace numbers with tokens that describe how they relate, computed with the ipaddress module.

    "/27 has 32 hosts" becomes "tokprefix has toktotalcount hosts", so the model can learn that
    the total count stated as usable hosts is a misconception, while "30" becomes tokusablecount.
    """
    stated = [int(value) for value in PREFIX.findall(text)] + [int(m.group(2)) for m in QUAD_PREFIX.finditer(text)]
    prefixes = [value for value in stated if value <= 32]
    distinct = list(dict.fromkeys(prefixes))
    order = ""
    if len(distinct) >= 2:
        # Which prefix the student names first matters: "/12 is bigger than /20" is right, "/12 is smaller" is not.
        order = "tokfirstshorter " if distinct[0] < distinct[1] else "tokfirstlonger "
    networks = []
    for m in QUAD_PREFIX.finditer(text):
        values = octets(m.group(1))
        if all(value <= 255 for value in values) and int(m.group(2)) <= 32:
            networks.append(ipaddress.IPv4Interface(f"{m.group(1)}/{m.group(2)}"))
    addresses = [octets(m.group(0)) for m in QUAD.finditer(text)]
    plain = [ipaddress.IPv4Address(".".join(map(str, v))) for v in addresses
             if all(x <= 255 for x in v) and mask_prefix(v) is None]
    masks = [ipaddress.IPv4Address(".".join(map(str, v))) for v in addresses if mask_prefix(v) is not None]
    binaries = [m.group(0) for m in BINARY.finditer(text)]
    plain_text = {str(address) for address in plain}
    seen: list[str] = []

    def quad_token(m: re.Match) -> str:
        quad = m.group(0)
        values = octets(quad)
        words = []
        if any(value > 255 for value in values):
            return " tokbadoctet "
        if values[0] == 255:
            length = mask_prefix(values)
            if length is None:
                words.append("tokbadmask")
                if prefixes and any(str(p) in quad.split(".") for p in prefixes):
                    words.append("tokprefixinmask")
            else:
                words.append("tokmask")
                if prefixes:
                    words.append("tokmaskmatch" if length in prefixes else "tokmaskmismatch")
            return f" {' '.join(words)} "
        address = ipaddress.IPv4Address(quad)
        words.append("tokaddr")
        words.append("tokprivate" if address.is_private else "tokpublic")
        if quad in seen:
            words.append("toksameaddr")
        firsts = [q for q in seen if q in plain_text]
        if firsts and quad not in seen and quad in plain_text:
            # Is this address in the same network as the first one, for each stated prefix?
            for length in distinct:
                same = (ipaddress.IPv4Network(f"{firsts[0]}/{length}", strict=False)
                        == ipaddress.IPv4Network(f"{quad}/{length}", strict=False))
                words.append("toksamenet" if same else "tokdiffnet")
        for net in networks:
            network = net.network
            if network.prefixlen <= 30:
                if address == network.network_address:
                    words.append("toknetworkof")
                elif address == network.broadcast_address:
                    words.append("tokbroadcastof")
                elif address == network.network_address + 1:
                    words.append("tokfirsthostof")
                elif address == network.broadcast_address - 1:
                    words.append("toklasthostof")
                elif address in network:
                    words.append("tokhostof")
                else:
                    words.append("tokoutside")
        for host in plain:
            for mask in masks:
                if address == ipaddress.IPv4Address(int(host) & int(mask)) and address != host:
                    words.append("tokandresult")
                elif address == or_result(host, mask) and address != host:
                    words.append("tokorresult")
                elif int(address) & 0xFF == int(mask) & 0xFF and address != host:
                    words.append("tokmaskoctet")
        seen.append(quad)
        return f" {' '.join(words)} "

    def number_token(m: re.Match) -> str:
        value = int(m.group(0))
        words = ["toknumber"]
        if value > 255:
            words.append("tokover255")
        if value in stated:
            words.append("tokprefixnumber")
        for p in prefixes:
            if p < 32 and value == 2 ** (32 - p):
                words.append("toktotalcount")
            if p <= 30 and value == 2 ** (32 - p) - 2:
                words.append("tokusablecount")
            if p < 31 and value in {2 ** (31 - p), 2 ** (33 - p)}:
                words.append("tokwrongblock")
        for binary in binaries:
            if value == int(binary, 2):
                words.append("tokbinmatch")
            elif value == int(binary[::-1], 2):
                words.append("tokbinreversed")
            elif bin(value ^ int(binary, 2)).count("1") == 1:
                words.append("tokbinonebit")
        return f" {' '.join(words)} "

    def binary_token(m: re.Match) -> str:
        bits = m.group(0)
        words = ["tokbinary"]
        for number in NUMBER.findall(BINARY.sub(" ", text)):
            value = int(number)
            if value > 255:
                continue
            if bits == format(value, "08b"):
                words.append("tokbinmatch")
            elif bits == format(value, "08b")[::-1]:
                words.append("tokbinreversed")
            elif bin(value ^ int(bits, 2)).count("1") == 1:
                words.append("tokbinonebit")
        return f" {' '.join(words)} "

    out = QUAD_PREFIX.sub(lambda m: f" {m.group(1)} tokprefix ", text)
    return pair_claims(order + substitute(out, quad_token, binary_token, number_token))


def pair_claims(text: str) -> str:
    words = TOKEN.findall(text.lower())
    paired = []
    for index, word in enumerate(words):
        paired.append(word)
        if not word.startswith("tok") or word in STRUCTURAL:
            continue
        # Pair with every claim word before it and with claims in the next few plain words.
        following = [w for w in words[index + 1:] if not w.startswith("tok")][:WINDOW]
        claims = [w for w in words[:index] if w in CLAIMS] + [w for w in following if w in CLAIMS]
        paired.extend(f"{claim}_{word[3:]}" for claim in dict.fromkeys(claims))
    return " ".join(paired)


def substitute(out: str, quad_token, binary_token, number_token) -> str:
    out = LONG_DOTTED.sub(" toklongaddr ", out)
    out = QUAD.sub(quad_token, out)
    out = SHORT_DOTTED.sub(" tokshortaddr ", out)
    out = PREFIX.sub(lambda m: " tokprefix tokbadprefix " if int(m.group(1)) > 32 else " tokprefix ", out)
    out = BINARY.sub(binary_token, out)
    out = NUMBER.sub(number_token, out)
    return re.sub(r"\s+", " ", out).strip().lower()


def features(text: str, ngrams: tuple[int, int]) -> dict[str, int]:
    """Word n-gram counts, matching scikit-learn's default word analyzer on lowercased text."""
    tokens = TOKEN.findall(text.lower())
    counts: dict[str, int] = {}
    low, high = ngrams
    for n in range(low, high + 1):
        for index in range(len(tokens) - n + 1):
            term = " ".join(tokens[index:index + n])
            counts[term] = counts.get(term, 0) + 1
    return counts


@dataclass(frozen=True)
class Diagnosis:
    code: str
    confidence: float


class MisconceptionClassifier:
    def __init__(self, data: dict):
        self.classes: list[str] = data["classes"]
        self.vocabulary: dict[str, int] = data["vocabulary"]
        self.idf: list[float] = data["idf"]
        self.coef: list[list[float]] = data["coef"]
        self.intercept: list[float] = data["intercept"]
        self.ngrams = tuple(data["ngram_range"])
        self.sublinear = data["sublinear_tf"]
        self.threshold: float = data["threshold"]

    def probabilities(self, message: str) -> dict[str, float]:
        vector: dict[int, float] = {}
        for term, count in features(normalize(message), self.ngrams).items():
            index = self.vocabulary.get(term)
            if index is not None:
                tf = 1 + math.log(count) if self.sublinear else count
                vector[index] = tf * self.idf[index]
        norm = math.sqrt(sum(value * value for value in vector.values())) or 1.0
        scores = [intercept + sum(row[index] * value / norm for index, value in vector.items())
                  for row, intercept in zip(self.coef, self.intercept)]
        top = max(scores)
        exps = [math.exp(score - top) for score in scores]
        total = sum(exps)
        return {label: value / total for label, value in zip(self.classes, exps)}

    def diagnose(self, message: str) -> Diagnosis | None:
        """Return a suspected misconception only when the model is confident and arithmetic does not refute it."""
        message = message[:1000]
        probabilities = self.probabilities(message)
        code = max(probabilities, key=probabilities.get)
        confidence = probabilities[code]
        if code == NONE or confidence < self.threshold or numerically_correct(code, message):
            return None
        return Diagnosis(code, confidence)


@lru_cache(maxsize=1)
def classifier() -> MisconceptionClassifier:
    return MisconceptionClassifier(json.loads(MODEL_PATH.read_text(encoding="utf-8")))
