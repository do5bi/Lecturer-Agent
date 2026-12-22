"""Deterministic IPv4 subnet facts for the tutor chat.

The small local model can state a wrong mask or host count. This module computes
the values with Python's ipaddress module and plain integer arithmetic, so the
chat can give the model trusted numbers and check its reply against them.
Student text is only parsed for numbers. No student text is copied into a fact.
"""
from dataclasses import dataclass, field
import ipaddress
import re


MAX_ITEMS = 6
ORDINALS = ("first", "second", "third", "fourth")
VALID_MASK_OCTETS = "0, 128, 192, 224, 240, 248, 252, 254 and 255"
# A dotted quad, with an optional /prefix. Leading and trailing context must not
# continue the number, so "1.2.3.4.5" and version strings are ignored.
QUAD = re.compile(r"(?<![\w.])(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})(?:\s?/\s?(\d{1,3}))?(?!\.?\d)(?![\w/])")
PREFIX = re.compile(r"(?<![\w./])/\s?(\d{1,3})(?!\.?\d)(?!\w)")
def plural(count: int, word: str) -> str:
    return f"{count} {word}" if count == 1 else f"{count} {word}{'es' if word.endswith('s') else 's'}"


NEGATION = re.compile(r"\b(?:not|isn[’']t|is\s+not|invalid|incorrect|wrong|no)\b", re.I)


@dataclass(frozen=True)
class PrefixFacts:
    prefix: int

    @property
    def network(self) -> ipaddress.IPv4Network:
        return ipaddress.IPv4Network(f"0.0.0.0/{self.prefix}")

    @property
    def mask(self) -> str:
        return str(self.network.netmask)

    @property
    def wildcard(self) -> str:
        return str(self.network.hostmask)

    @property
    def host_bits(self) -> int:
        return 32 - self.prefix

    @property
    def total(self) -> int:
        return 2 ** self.host_bits

    @property
    def usable(self) -> int:
        # RFC 3021: both addresses of a /31 are usable on a point-to-point link.
        # A /32 identifies one host.
        return {31: 2, 32: 1}.get(self.prefix, self.total - 2)

    @property
    def block(self) -> tuple[int, int] | None:
        """Block size in the octet that holds the last network bit, and that octet's index."""
        if self.prefix == 0:
            return None
        octet = (self.prefix - 1) // 8
        return 256 - int(self.mask.split(".")[octet]), octet

    def sentence(self) -> str:
        if self.prefix == 0:
            return ("/0: subnet mask 0.0.0.0; 32 host bits; 4294967296 total addresses (the whole IPv4 space).")
        size, octet = self.block
        usable = {31: "2 usable addresses on a point-to-point link (RFC 3021), with no network or broadcast address",
                  32: "1 address, a single host route"}.get(self.prefix, f"{self.usable} usable host addresses")
        return (f"/{self.prefix}: subnet mask {self.mask} (wildcard {self.wildcard}); {plural(self.host_bits, 'host bit')}; "
                f"block size {size} in the {ORDINALS[octet]} octet; {plural(self.total, 'total address')}; {usable}.")

    def short(self) -> str:
        if self.prefix == 0:
            return self.sentence()
        size, octet = self.block
        usable = {31: "2 usable addresses on a point-to-point link", 32: "a single host"}.get(
            self.prefix, f"{self.usable} usable host addresses")
        return (f"A /{self.prefix} leaves {plural(self.host_bits, 'host bit')}: mask {self.mask}, block size {size} "
                f"in the {ORDINALS[octet]} octet, {plural(self.total, 'address')} in total and {usable}.")


@dataclass(frozen=True)
class MaskFacts:
    text: str
    prefix: int | None
    reason: str | None = None

    def sentence(self) -> str:
        if self.prefix is not None:
            return f"{self.text} is a valid subnet mask, equal to /{self.prefix}."
        return (f"{self.text} is not a valid subnet mask: {self.reason}. A mask is contiguous one bits followed by "
                f"zero bits, so each mask octet is one of {VALID_MASK_OCTETS}.")

    def short(self) -> str:
        if self.prefix is not None:
            return self.sentence()
        return f"{self.text} is not a valid subnet mask, because {self.reason}."


@dataclass(frozen=True)
class NetworkFacts:
    text: str
    address: str
    prefix: int

    @property
    def interface(self) -> ipaddress.IPv4Interface:
        return ipaddress.IPv4Interface(f"{self.address}/{self.prefix}")

    @property
    def values(self) -> dict[str, str]:
        network = self.interface.network
        if self.prefix == 32:
            return {"network": str(network.network_address)}
        if self.prefix == 31:
            return {"network": str(network.network_address), "first usable": str(network.network_address),
                    "last usable": str(network.broadcast_address)}
        return {"network": str(network.network_address), "broadcast": str(network.broadcast_address),
                "first usable": str(network.network_address + 1), "last usable": str(network.broadcast_address - 1)}

    def sentence(self) -> str:
        facts = PrefixFacts(self.prefix)
        values = self.values
        if self.prefix == 32:
            return f"{self.text}: a single host address; network {values['network']}; mask {facts.mask}."
        if self.prefix == 31:
            return (f"{self.text}: point-to-point /31 (RFC 3021); addresses {values['first usable']} and "
                    f"{values['last usable']} are both usable; mask {facts.mask}.")
        return (f"{self.text}: network address {values['network']}, broadcast address {values['broadcast']}, "
                f"usable hosts {values['first usable']} to {values['last usable']} ({facts.usable} usable); "
                f"mask {facts.mask}.")


@dataclass(frozen=True)
class AddressFacts:
    text: str
    reason: str | None = None

    def sentence(self) -> str:
        if self.reason:
            return f"{self.text} is not a valid IPv4 address: {self.reason}."
        address = ipaddress.IPv4Address(self.text)
        kind = "a private address" if address.is_private else "a public address"
        return f"{self.text} is a valid IPv4 address and {kind}."


@dataclass(frozen=True)
class InvalidPrefix:
    text: str

    def sentence(self) -> str:
        return f"{self.text} is not a valid IPv4 prefix length; IPv4 prefixes range from /0 to /32."


Item = PrefixFacts | MaskFacts | NetworkFacts | AddressFacts | InvalidPrefix


@dataclass(frozen=True)
class SubnetFacts:
    items: tuple[Item, ...] = ()
    # Dotted quads the student wrote. The tutor may quote them back, for example to say one is wrong.
    quoted: frozenset[str] = field(default_factory=frozenset)
    # The student paired one prefix with one mask, for example "/27 is 255.255.255.27".
    claim: tuple[int, MaskFacts] | None = None
    # False when the facts come from the previous student message (a follow-up such as "why?").
    current: bool = True

    def __bool__(self) -> bool:
        return bool(self.items)

    def lines(self) -> tuple[str, ...]:
        return tuple(item.sentence() for item in self.items)

    @property
    def prefixes(self) -> dict[int, PrefixFacts]:
        found = {}
        for item in self.items:
            if isinstance(item, PrefixFacts):
                found[item.prefix] = item
            elif isinstance(item, NetworkFacts | MaskFacts) and item.prefix is not None:
                found.setdefault(item.prefix, PrefixFacts(item.prefix))
        return found

    def key_values(self) -> set[str]:
        """Values a direct answer to the current message is expected to state."""
        values = set()
        for prefix in self.prefixes.values():
            values |= {prefix.mask, str(prefix.usable), str(prefix.total)}
        for network in self.networks:
            values |= set(network.values.values())
        return values

    def binaries(self) -> set[str]:
        """Dotted binary forms of every quad the student wrote or the server computed."""
        quads = set(self.quoted) | {prefix.mask for prefix in self.prefixes.values()}
        for network in self.networks:
            quads |= set(network.values.values())
        return {".".join(format(int(part), "08b") for part in quad.split(".")) for quad in quads
                if all(int(part) <= 255 for part in quad.split("."))}

    @property
    def networks(self) -> tuple[NetworkFacts, ...]:
        return tuple(item for item in self.items if isinstance(item, NetworkFacts))

    def fallback(self) -> str:
        """A short, correct answer that uses only computed values."""
        opening = []
        if self.claim:
            prefix, mask = self.claim
            right = PrefixFacts(prefix).mask
            if mask.prefix == prefix:
                opening.append(f"Yes. A /{prefix} mask is {right}.")
            else:
                opening.append(f"No. A /{prefix} mask is {right}, not {mask.text}.")
        # Each network sentence already states its mask, so a bare /n sentence for it is redundant.
        covered = {item.prefix for item in self.networks}
        body = [getattr(item, "short", item.sentence)() for item in self.items
                if not (isinstance(item, PrefixFacts) and item.prefix in covered)]
        return " ".join(opening + body)


def octet_reason(octets: list[int]) -> str | None:
    high = [value for value in octets if value > 255]
    return f"octet {high[0]} is above 255" if high else None


def mask_facts(text: str, octets: list[int]) -> MaskFacts:
    if reason := octet_reason(octets):
        return MaskFacts(text, None, reason)
    bits = format(int(ipaddress.IPv4Address(".".join(map(str, octets)))), "032b")
    if "01" in bits:
        return MaskFacts(text, None, "its one bits are not contiguous")
    return MaskFacts(text, bits.count("1"))


def address_facts(text: str, octets: list[int]) -> AddressFacts:
    return AddressFacts(text, octet_reason(octets))


def mask_like(octets: list[int]) -> bool:
    return octets[0] == 255


def parse(text: str) -> tuple[list[Item], set[str], tuple[int, MaskFacts] | None]:
    items: list[Item] = []
    quoted: set[str] = set()
    addresses: list[AddressFacts] = []
    masks: list[MaskFacts] = []
    prefixes: list[int] = []
    spans = []
    for match in QUAD.finditer(text):
        spans.append(match.span())
        octets = [int(value) for value in match.groups()[:4]]
        quad = ".".join(map(str, octets))
        quoted.add(quad)
        prefix = match.group(5)
        if prefix is not None:
            value = int(prefix)
            reason = octet_reason(octets)
            if value > 32:
                items.append(InvalidPrefix(f"/{value}"))
            elif reason:
                items.append(AddressFacts(quad, reason))
            else:
                items.append(NetworkFacts(f"{quad}/{value}", quad, value))
                items.append(PrefixFacts(value))
        elif mask_like(octets):
            facts = mask_facts(quad, octets)
            masks.append(facts)
            items.append(facts)
        else:
            facts = address_facts(quad, octets)
            addresses.append(facts)
            items.append(facts)
    remainder = list(text)
    for start, end in spans:
        remainder[start:end] = " " * (end - start)
    for match in PREFIX.finditer("".join(remainder)):
        value = int(match.group(1))
        if value > 32:
            items.append(InvalidPrefix(f"/{value}"))
        else:
            prefixes.append(value)
            items.append(PrefixFacts(value))
    valid_masks = [mask for mask in masks if mask.prefix is not None]
    for mask in valid_masks:
        items.append(PrefixFacts(mask.prefix))
    # "192.168.1.130 with a /25" or "192.168.1.130 255.255.255.128" describes one network.
    lengths = prefixes + [mask.prefix for mask in valid_masks]
    valid_addresses = [item for item in addresses if not item.reason]
    if len(valid_addresses) == 1 and len(set(lengths)) == 1:
        address = valid_addresses[0].text
        items.append(NetworkFacts(f"{address}/{lengths[0]}", address, lengths[0]))
    claim = (prefixes[0], masks[0]) if len(set(prefixes)) == 1 and len(masks) == 1 else None
    return items, quoted, claim


def subnet_facts(message: str, previous: str | None = None) -> SubnetFacts:
    """Compute facts for the current message, or for the previous student message on a follow-up."""
    items, quoted, claim = parse(message)
    current = bool(items)
    if not items and previous:
        items, quoted, claim = parse(previous)
    unique = tuple(dict.fromkeys(items))[:MAX_ITEMS]
    return SubnetFacts(unique, frozenset(quoted), claim, current)



# Values already mentioned ---------------------------------------------------

VALUE = re.compile(r"/\s?(\d{1,2})(?!\d)|(?<![\w./])(\d+(?:\.\d+)*)(?!\w)")
PREFIX_WORDS = re.compile(r"\bprefix(?:\s+length)?(?:\s+of)?\s+(\d{1,2})\b|\b(\d{1,2})[-\s]bit\b", re.I)


def mentioned_values(*texts: str | None) -> frozenset[str]:
    """Prefixes (as "/27"), addresses, masks and plain numbers that appear in these texts.

    Only these numeric values leave the chat, for example to pick a check question
    that does not repeat what the conversation already said. No words are kept.
    """
    found: set[str] = set()
    for text in filter(None, texts):
        for match in VALUE.finditer(text):
            found.add(f"/{int(match[1])}" if match[1] else match[2])
        for match in PREFIX_WORDS.finditer(text):
            found.add(f"/{int(match[1] or match[2])}")
    return frozenset(found)


# Reply checking -------------------------------------------------------------

COUNT = re.compile(
    r"(?<![\w.^])(\d{1,3}(?:,\d{3})+|\d+)\s+(?:(total|usable|valid|assignable|available|possible)\s+)?"
    r"(?:(IP|IPv4|host)\s+)?(addresses|hosts|IPs)\b", re.I)
COUNT_AFTER = re.compile(
    r"\b(usable hosts?|usable addresses|hosts per (?:sub)?net(?:work)?|total addresses|block size)"
    r"\s*(?:is|are|=|:|of)\s*(\d{1,3}(?:,\d{3})+|\d+)\b", re.I)
# "the first usable host in 192.0.2.64/26 is 192.0.2.65": skip the address/prefix being described.
LABELLED = re.compile(r"\b(network|broadcast|first usable|last usable)\b[^.\d]{0,30}?"
                      r"(?:\d{1,3}(?:\.\d{1,3}){3}\s?/\s?\d{1,2}\b[^.\d]{0,30}?)?"
                      r"(?<![\w.])(\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})(?!\.?\d)(?!\s?/)", re.I)
SENTENCE = re.compile(r"(?<=[.!?])\s+|\n+")
BINARY_QUAD = re.compile(r"(?<![01])[01]{8}(?:\.[01]{8}){3}(?![01])")
BINARY_OCTET = re.compile(r"(?<![01.])[01]{8}(?![01.])")
WORD_NUMBER = re.compile(r"(?<![\w.])\d+(?:\.\d+){0,3}(?![\w]|\.\d)")


FACT_MENTION = re.compile(
    r"\s*,?\s*\(?\s*(?:as (?:per|stated in|shown in|given in)|according to|based on)\s+(?:the\s+)?"
    r"(?:(?:computed|trusted|given|provided)\s+)?(?:facts?(?:\s*\(?\d+\)?)?|S\d+)\s*\)?", re.I)


def strip_fact_mentions(answer: str) -> str:
    """Remove phrases such as "as per the facts" or "(as per S1)": the student never sees the facts list."""
    cleaned = re.sub(r"\s+([.,;!?])", r"\1", FACT_MENTION.sub("", answer)).strip().lstrip(",; ")
    return cleaned or answer


def count_problem(prefix: PrefixFacts, number: int, kind: str) -> str | None:
    if kind == "usable" and number != prefix.usable:
        return f"/{prefix.prefix} has {prefix.usable} usable hosts, not {number}"
    if kind == "total" and number != prefix.total:
        return f"/{prefix.prefix} has {prefix.total} total addresses, not {number}"
    if kind == "block" and number not in {prefix.total, prefix.block and prefix.block[0]}:
        return f"/{prefix.prefix} has block size {prefix.block and prefix.block[0]}, not {number}"
    return None


def check_reply(answer: str, facts: SubnetFacts, *, require_value: bool = True) -> list[str]:
    """Return problems where the reply contradicts a computed value. An empty list means no contradiction found.

    With require_value=False the text may state no value at all, which suits checking a student's own claim.
    """
    if not facts:
        return []
    problems: list[str] = []
    known = facts.prefixes
    default = next(iter(known)) if len(known) == 1 else None
    for sentence in SENTENCE.split(answer):
        # A sentence without its own prefix talks about the student's single prefix, if there is one.
        current = default
        stated = [int(m.group(1)) for m in PREFIX.finditer(sentence) if int(m.group(1)) <= 32]
        stated += [int(m.group(5)) for m in QUAD.finditer(sentence) if m.group(5) and int(m.group(5)) <= 32]
        sentence_masks = set()
        # Walk prefix mentions, masks and counts in reading order.
        events = []
        for m in PREFIX.finditer(sentence):
            events.append((m.start(), "prefix", m))
        for m in QUAD.finditer(sentence):
            events.append((m.start(), "quad", m))
        for m in COUNT.finditer(sentence):
            events.append((m.start(), "count", m))
        for m in COUNT_AFTER.finditer(sentence):
            events.append((m.start(), "count_after", m))
        events.sort(key=lambda event: event[0])
        for _, kind, m in events:
            if kind == "quad":
                octets = [int(value) for value in m.groups()[:4]]
                sentence_masks.add(".".join(map(str, octets)))
        for _, kind, m in events:
            if kind == "prefix":
                value = int(m.group(1))
                current = value if value <= 32 else current
            elif kind == "quad":
                octets = [int(value) for value in m.groups()[:4]]
                quad = ".".join(map(str, octets))
                if m.group(5):
                    value = int(m.group(5))
                    current = value if value <= 32 else current
                    continue
                student_wrote = quad in facts.quoted
                if octet_reason(octets):
                    if not student_wrote:
                        problems.append(f"{quad} has an octet above 255")
                    continue
                if not mask_like(octets):
                    continue
                mask = mask_facts(quad, octets)
                if mask.prefix is None:
                    corrected = any(PrefixFacts(value).mask in sentence_masks for value in known)
                    if not (student_wrote and (NEGATION.search(sentence) or corrected)):
                        problems.append(f"{quad} is not a valid mask")
                    continue
                if current is not None and mask.prefix != current:
                    right = PrefixFacts(current).mask
                    matches_stated = any(PrefixFacts(value).mask == quad for value in stated)
                    quoted_and_corrected = student_wrote and (right in sentence_masks or NEGATION.search(sentence))
                    if not (matches_stated or quoted_and_corrected):
                        problems.append(f"/{current} has mask {right}, not {quad}")
                        continue
                current = mask.prefix
            elif current is not None:
                prefix = PrefixFacts(current)
                if kind == "count":
                    number = int(m.group(1).replace(",", ""))
                    qualifier, noun_kind, noun = (m.group(2) or "").lower(), (m.group(3) or "").lower(), m.group(4).lower()
                    if number <= 2 and current <= 30:
                        continue  # "2 addresses" here means the reserved network and broadcast addresses.
                    if qualifier in {"usable", "valid", "assignable", "available"} or noun == "hosts" or noun_kind == "host":
                        problem = count_problem(prefix, number, "usable")
                    else:
                        problem = count_problem(prefix, number, "total")
                else:
                    label, number = m.group(1).lower(), int(m.group(2).replace(",", ""))
                    kind_after = "block" if label == "block size" else "total" if label.startswith("total") else "usable"
                    problem = count_problem(prefix, number, kind_after)
                if problem:
                    problems.append(problem)
    if len(facts.networks) == 1:
        values = facts.networks[0].values
        for m in LABELLED.finditer(answer):
            label, quad = m.group(1).lower(), m.group(2)
            if label in values and quad != values[label] and not NEGATION.search(answer[max(0, m.start() - 20):m.start()]):
                problems.append(f"the {label} address is {values[label]}, not {quad}")
    binaries = facts.binaries()
    for m in BINARY_QUAD.finditer(answer):
        if m.group(0) not in binaries:
            problems.append(f"{m.group(0)} is not the binary form of a known value")
    octets = {octet for binary in binaries for octet in binary.split(".")}
    for m in BINARY_OCTET.finditer(answer):
        if m.group(0) not in octets:
            problems.append(f"{m.group(0)} is not the binary form of a known octet")
    if require_value and facts.current and facts.prefixes and not facts.key_values() & set(WORD_NUMBER.findall(answer)):
        problems.append("the reply states none of the computed values")
    return list(dict.fromkeys(problems))
