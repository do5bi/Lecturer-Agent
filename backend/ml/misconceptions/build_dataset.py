"""Build the SYNTHETIC labelled dataset of student-style chat messages.

Every row is invented from templates. No real student wrote any of it.
Each family is one way of phrasing one idea; its rows differ only in numbers and
in a small opening or closing phrase. train.py keeps whole families on one side of
the train/test split, so the test set measures new wordings, not new numbers.

Run from backend:  uv run --locked --managed-python python -m ml.misconceptions.build_dataset
"""
import csv
import ipaddress
from pathlib import Path
import random

OUT = Path(__file__).with_name("synthetic_messages.csv")
PER_FAMILY = 8
SEED = 20261222

OPENERS = ["", "", "I think ", "So ", "Pretty sure ", "My answer: ", "ok so ", "Wait, "]
CLOSERS = ["", "", ". Is that right?", "?", ", right?", ". Correct?", " I think.", ""]


def mask(p: int) -> str:
    return str(ipaddress.IPv4Network(f"0.0.0.0/{p}").netmask)


def prefix_as_octet(p: int) -> str:
    return f"255.255.255.{p}" if p > 24 else f"255.255.{p}.0" if p > 16 else f"255.{p}.0.0"


def slots(rng: random.Random) -> dict:
    p = rng.randint(25, 29)
    wide = rng.randint(17, 23)
    off = p + rng.choice([-2, -1, 1, 2])
    total = 2 ** (32 - p)
    base = rng.choice(["192.0.2", "198.51.100", "203.0.113", f"10.{rng.randint(0, 250)}.{rng.randint(0, 250)}",
                       f"192.168.{rng.randint(0, 250)}", f"172.{rng.randint(16, 31)}.{rng.randint(0, 250)}"])
    start = rng.randrange(0, 256, total)
    network = ipaddress.IPv4Network(f"{base}.{start}/{p}")
    host = network.network_address + rng.randint(2, total - 3)
    value = rng.choice([v for v in range(1, 255) if format(v, "08b") != format(v, "08b")[::-1]])
    bits = format(value, "08b")
    flip = value ^ (1 << rng.choice([k for k in range(8) if (value ^ (1 << k)) != int(bits[::-1], 2)]))
    host_octet = rng.randint(1, 254)
    mask_octet = int(mask(rng.randint(25, 29)).split(".")[3])
    lan = f"192.168.{rng.randint(0, 250)}"
    a, b, c = rng.randint(1, 223), rng.randint(0, 255), rng.randint(0, 254)
    private_wrong = rng.choice([f"172.{rng.randint(32, 60)}.{rng.randint(0, 255)}.{rng.randint(1, 254)}",
                                f"172.{rng.randint(1, 15)}.{rng.randint(0, 255)}.{rng.randint(1, 254)}",
                                f"192.169.{rng.randint(0, 255)}.{rng.randint(1, 254)}",
                                f"11.{rng.randint(0, 255)}.{rng.randint(0, 255)}.{rng.randint(1, 254)}"])
    private_right = rng.choice([f"10.{rng.randint(0, 255)}.{rng.randint(0, 255)}.{rng.randint(1, 254)}",
                                f"172.{rng.randint(16, 31)}.{rng.randint(0, 255)}.{rng.randint(1, 254)}",
                                f"192.168.{rng.randint(0, 255)}.{rng.randint(1, 254)}"])
    small, big = sorted(rng.sample([8, 12, 16, 20, 22, 24, 26, 28], 2))
    return {
        "p": p, "wide": wide, "mask": mask(p), "wide_mask": mask(wide), "bad_mask": prefix_as_octet(p),
        "bad_wide_mask": prefix_as_octet(wide), "off_mask": mask(off), "total": total, "usable": total - 2,
        "half": total // 2, "double": total * 2, "need": rng.randint(total // 2 + 1, total - 3),
        "net": str(network.network_address), "bcast": str(network.broadcast_address), "host": str(host),
        "first": str(network.network_address + 1), "last": str(network.broadcast_address - 1),
        "zero_net": f"{base}.0" if start else f"{base}.{total * 2}",
        "bin": bits, "value": value, "reversed": int(bits[::-1], 2), "rev_bits": bits[::-1],
        "flip": flip, "flip_bits": format(flip, "08b"),
        "and_host": f"{lan}.{host_octet}", "and_mask": f"255.255.255.{mask_octet}",
        "and_right": f"{lan}.{host_octet & mask_octet}", "or_wrong": f"{lan}.{host_octet | mask_octet}",
        "mask_wrong": f"{lan}.{mask_octet}",
        "private_wrong": private_wrong, "private_right": private_right,
        "addr": f"{a}.{b}.{c}.{rng.randint(1, 254)}", "addr16": f"{a}.{b}.{c}.{rng.randint(1, 254)}/16",
        "first_octet": a, "first_two": f"{a}.{b}", "first_three": f"{a}.{b}.{c}",
        "same24": f"{a}.{b}.{c}.{rng.randint(1, 254)}", "other24": f"{a}.{b}.{(c + 1) % 255}.{rng.randint(1, 254)}",
        "bad_octet": f"{a}.{b}.{c}.{rng.randint(256, 999)}", "short": f"{a}.{b}.{c}",
        "long": f"{a}.{b}.{c}.{rng.randint(1, 254)}.{rng.randint(1, 9)}",
        "small": small, "big": big, "subnets": 2 ** (rng.choice([26, 27, 28]) - 24),
    }


# label -> list of families; a family is a list of paraphrases of one idea.
FAMILIES: dict[str, list[list[str]]] = {
    "prefix_to_mask_conversion": [
        ["a /{p} mask is {bad_mask}", "the mask for /{p} is {bad_mask}"],
        ["/{p} written as a mask is {bad_mask}", "I converted /{p} into {bad_mask}"],
        ["the subnet mask of a /{p} network is {off_mask}", "for /{p} the mask should be {off_mask}"],
        ["{off_mask} is the same thing as /{p}", "{off_mask} equals a /{p} prefix"],
        ["you just put the prefix number in the last octet so /{p} becomes {bad_mask}",
         "the last octet of the mask is the prefix, like {bad_mask} for /{p}"],
        ["a /{wide} uses the mask {bad_wide_mask}", "/{wide} means {bad_wide_mask} as the netmask"],
    ],
    "counts_reserved_addresses": [
        ["a /{p} has {total} usable hosts", "/{p} gives {total} usable host addresses"],
        ["I can give all {total} addresses in a /{p} to computers", "every one of the {total} addresses in a /{p} can be a host"],
        ["the first usable host in {net}/{p} is {net}", "{net} is the first host I can assign in {net}/{p}"],
        ["the last usable address in {net}/{p} is {bcast}", "I'd give {bcast} to the last PC in {net}/{p}"],
        ["you don't need to subtract anything, a /{p} is {total} hosts", "no addresses are reserved so /{p} = {total} hosts"],
        ["for {need} hosts I only need {total} addresses so /{p} has room for exactly {total} devices",
         "/{p} fits {total} devices since nothing is reserved"],
    ],
    "prefix_as_host_count": [
        ["a /{p} has {p} hosts", "/{p} gives you {p} usable hosts"],
        ["the /{p} means {p} computers can join the subnet", "/{p} = room for {p} devices"],
        ["to get {need} hosts I'd use a /{need}", "I need {need} hosts so the prefix is /{need}"],
        ["the number after the slash is how many hosts there are, so /{p} is {p}",
         "slash {p} tells you there are {p} host addresses"],
        ["there are {p} subnets in a /{p}", "a /{p} splits into {p} subnets"],
    ],
    "wrong_block_size": [
        ["the block size for /{p} is {half}", "/{p} subnets go up in steps of {half}"],
        ["the block size for /{p} is {double}", "/{p} networks jump by {double} each time"],
        ["a /{p} has {half} addresses in total", "/{p} contains {half} addresses"],
        ["the network that contains {host}/{p} starts at {zero_net}", "{host}/{p} is in the {zero_net} subnet"],
        ["a /{p} has {double} addresses", "there are {double} addresses in each /{p}"],
    ],
    "host_address_as_network": [
        ["the network address of {host}/{p} is {host}", "{host}/{p} has network address {host}"],
        ["{host}/{p} is already the network address", "the network ID is just {host} for {host}/{p}"],
        ["ANDing {and_host} with {and_mask} gives {and_host}", "{and_host} AND {and_mask} is {and_host}"],
        ["the subnet for {host}/{p} is {host} because that's the address I was given",
         "you name the network after the host, so {host}/{p} is network {host}"],
        ["my PC is {host}/{p} so the network ID is {host}", "for {host}/{p} I wrote {host} as the network"],
        ["{host} is the network for the host {host}/{p}", "{host}/{p} sits in network {host}"],
    ],
    "broadcast_as_network": [
        ["the network address of {host}/{p} is {bcast}", "{host}/{p} belongs to network {bcast}"],
        ["the network ID is the last address so for {host}/{p} it's {bcast}",
         "for {host}/{p} the network is the highest address, {bcast}"],
        ["the subnet containing {host}/{p} begins at {bcast}", "{host}/{p} starts at {bcast}"],
        ["I wrote {bcast} as the network ID for {host}/{p}", "network for {host}/{p}: {bcast}"],
        ["the subnet address for {host}/{p} is {bcast} since it's where the block ends",
         "{bcast} names the network that {host}/{p} is in"],
    ],
    "network_as_broadcast": [
        ["the broadcast address of {net}/{p} is {net}", "{net}/{p} broadcasts on {net}"],
        ["broadcast is the first address, so for {host}/{p} it's {net}", "the broadcast for {host}/{p} is {net}"],
        ["you send broadcasts to the network address {net} in {net}/{p}", "{net} is both network and broadcast for {net}/{p}"],
        ["I wrote {net} as the broadcast for {host}/{p}", "broadcast address for {host}/{p}: {net}"],
        ["to reach every host in {net}/{p} you send to {net}", "the all-hosts address of {net}/{p} is {net}"],
    ],
    "host_address_as_broadcast": [
        ["the broadcast address of {net}/{p} is {last}", "{net}/{p} broadcasts on {last}"],
        ["the broadcast for {host}/{p} is {first}", "broadcast in {host}/{p} is {first}"],
        ["the broadcast is the last host, so {last} for {net}/{p}", "for {net}/{p} the broadcast is {last} since that's the end"],
        ["I wrote {last} as the broadcast for {host}/{p}", "broadcast address for {host}/{p}: {last}"],
        ["to reach every host in {net}/{p} you send to {first}", "the all-hosts address of {net}/{p} is {last}"],
    ],
    "reversed_bit_order": [
        ["{bin} in decimal is {reversed}", "{bin} equals {reversed}"],
        ["{value} in binary is {rev_bits}", "{value} is written {rev_bits} in binary"],
        ["the rightmost bit is worth 128, so {bin} is {reversed}", "I count the bits from the right starting at 128, {bin} = {reversed}"],
        ["reading {bin} from the right I get {reversed}", "{bin} converted gives {reversed}"],
    ],
    "binary_place_value": [
        ["{bin} in decimal is {flip}", "{bin} equals {flip}"],
        ["{value} in binary is {flip_bits}", "{value} is {flip_bits} as an octet"],
        ["the place values are 1 2 4 8 16 32 64 256 so {bin} is {flip}", "I used 256 for the left bit, {bin} = {flip}"],
        ["each bit is worth its position, like the 3rd bit is 3, so {bin} is {flip}", "bit positions add up so {bin} gives {flip}"],
    ],
    "and_as_or": [
        ["{and_host} AND {and_mask} is {or_wrong}", "ANDing {and_host} with {and_mask} gives {or_wrong}"],
        ["1 AND 0 is 1", "in an AND, if either bit is 1 the result is 1"],
        ["the network address of {and_host} with mask {and_mask} is {or_wrong}", "{and_host} masked with {and_mask} gives {or_wrong}"],
        ["AND works like OR, the result bit is on when either input is on", "for AND you keep a 1 if any of the two bits is 1"],
        ["I did {and_host} AND {and_mask} bit by bit and got {or_wrong}", "bitwise AND of {and_host} and {and_mask}: {or_wrong}"],
    ],
    "mask_as_result": [
        ["{and_host} AND {and_mask} is {mask_wrong}", "ANDing {and_host} with {and_mask} gives {mask_wrong}"],
        ["the network address is the last octet of the mask, so {mask_wrong}", "you copy the mask octet, giving {mask_wrong}"],
        ["the result of the AND is always the mask value", "after ANDing you just get the mask back"],
        ["I did {and_host} AND {and_mask} bit by bit and got {mask_wrong}", "bitwise AND of {and_host} and {and_mask}: {mask_wrong}"],
        ["the network address of {and_host} with mask {and_mask} is {mask_wrong}",
         "{and_host} masked with {and_mask} gives {mask_wrong}"],
    ],
    "private_range_confusion": [
        ["{private_wrong} is a private address", "{private_wrong} is in a private range"],
        ["every 172 address is private", "all 172.x.x.x addresses are RFC 1918"],
        ["192.169.0.0 is private just like 192.168", "192.169 addresses are private too"],
        ["11.0.0.1 is private because 10 and 11 are both private", "anything starting with 10 or 11 is private"],
        ["I can use {private_wrong} at home because it's a private address", "{private_wrong} won't be routed on the internet since it's private"],
        ["{private_wrong} is RFC 1918", "{private_wrong} belongs to the RFC 1918 blocks"],
    ],
    "classful_assumption": [
        ["in {addr16} the network part is just {first_octet} because it's class A",
         "{addr16} is class A so only the first octet is network"],
        ["a 10.x address always uses 255.0.0.0", "10.x addresses always have a /8 mask"],
        ["192.168 addresses are always /24", "anything starting with 192 must use 255.255.255.0"],
        ["255.255.248.0 must be a /24 since 192 addresses are class C", "classful rules say the prefix is /24 here"],
        ["the mask depends on the class, so {addr} gets the class default mask", "{addr} uses its default class mask"],
        ["a class B address like 172.20.1.1 always has a /16", "class B networks are always /16"],
    ],
    "prefix_split_error": [
        ["in {addr16} the network portion is {first_three}", "{addr16} has network part {first_three}"],
        ["{same24} and {other24} are on the same /24", "{other24} is on the same /24 network as {same24}"],
        ["a /16 means the last 16 bits are the network", "the prefix counts bits from the right"],
        ["in {addr16} the network part is the last two octets", "/16 makes the last two octets the network portion"],
        ["{same24} and {other24} share the same /24 network", "{same24} and {other24} are in one /24 subnet"],
        ["a /24 means the first two octets are the network", "with /24 only two octets are network bits"],
    ],
    "octet_out_of_range": [
        ["{bad_octet} is a valid host address", "{bad_octet} is a valid IPv4 address"],
        ["an octet can go up to 999", "octets can be any number up to 999"],
        ["256 is fine for an octet", "an octet can hold 256"],
        ["I'll give my server {bad_octet}", "my laptop's IP is {bad_octet}"],
        ["octet values go from 0 to 999", "the biggest octet value is 999"],
    ],
    "octet_count_error": [
        ["{short} is a valid IP address", "{short} is a complete IPv4 address"],
        ["{long} is a valid address", "{long} is a valid IPv4 host"],
        ["an IPv4 address has 3 octets", "IPv4 addresses have 5 octets"],
        ["I'll give my server {short}", "my laptop's IP is {short}"],
        ["I'll give my server {long}", "my laptop's IP is {long}"],
    ],
    "prefix_confusion": [
        ["a /{small} network is smaller than a /{big} network", "/{big} networks are bigger than /{small} ones"],
        ["a bigger prefix number means more hosts", "the higher the prefix, the more addresses you get"],
        ["/{big} has more addresses than /{small}", "more addresses fit in a /{big} than a /{small}"],
        ["a /{small} gives fewer hosts than a /{big}", "/{small} holds fewer addresses than /{big}"],
        ["the longer the prefix, the larger the network", "longer prefixes make larger subnets"],
    ],
    "none": [
        ["a /{p} mask is {mask}", "the mask for /{p} is {mask}"],
        ["a /{p} has {usable} usable hosts", "/{p} gives {usable} usable host addresses"],
        ["a /{p} has {total} addresses in total", "there are {total} addresses in a /{p}"],
        ["the network address of {host}/{p} is {net}", "{host}/{p} is in network {net}"],
        ["the broadcast address of {net}/{p} is {bcast}", "{net}/{p} broadcasts on {bcast}"],
        ["the first usable host in {net}/{p} is {first}", "{first} is the first host in {net}/{p}"],
        ["{bin} in decimal is {value}", "{bin} equals {value}"],
        ["{value} in binary is {bin}", "{value} is {bin} as an octet"],
        ["{and_host} AND {and_mask} is {and_right}", "ANDing {and_host} with {and_mask} gives {and_right}"],
        ["{private_right} is a private address", "{private_right} is in an RFC 1918 range"],
        ["in {addr16} the network portion is {first_two}", "{addr16} has network part {first_two}"],
        ["{same24} and {other24} are on different /24 networks", "{other24} is not on the same /24 as {same24}"],
        ["a /{small} network is bigger than a /{big} network", "/{big} networks are smaller than /{small} ones"],
        ["{wide_mask} is a /{wide}", "a /{wide} uses {wide_mask}"],
        # Correct counterparts of the misconception wordings above.
        ["{mask} is the same thing as /{p}", "{mask} equals a /{p} prefix"],
        ["/{p} written as a mask is {mask}", "I converted /{p} into {mask}"],
        ["/{p} gives {usable} usable hosts because 2 addresses are reserved", "a /{p} has {total} addresses but only {usable} hosts"],
        ["the last usable address in {net}/{p} is {last}", "I'd give {last} to the last PC in {net}/{p}"],
        ["the block size for /{p} is {total}", "/{p} subnets go up in steps of {total}"],
        ["the number after the slash is the count of network bits, not hosts", "/{p} is a prefix length, not a host count"],
        ["I wrote {net} as the network ID for {host}/{p}", "network for {host}/{p}: {net}"],
        ["I wrote {bcast} as the broadcast for {host}/{p}", "broadcast address for {host}/{p}: {bcast}"],
        ["the broadcast is the last address, so {bcast} for {net}/{p}", "for {net}/{p} the broadcast is {bcast} since that's the end"],
        ["to reach every host in {net}/{p} you send to {bcast}", "the all-hosts address of {net}/{p} is {bcast}"],
        ["my PC is {host}/{p} so the network ID is {net}", "{host}/{p} sits in network {net}"],
        ["I did {and_host} AND {and_mask} bit by bit and got {and_right}", "bitwise AND of {and_host} and {and_mask}: {and_right}"],
        ["1 AND 0 is 0", "in an AND, the result is 1 only if both bits are 1"],
        ["the leftmost bit is worth 128, so {bin} is {value}", "reading {bin} with place values 128 down to 1 gives {value}"],
        ["only 172.16 to 172.31 is private", "{private_wrong} is a public address"],
        ["I can use {private_right} at home because it's a private address", "{private_right} won't be routed on the internet"],
        ["with CIDR the mask doesn't depend on the old class", "classful defaults don't apply when a prefix is given"],
        ["a /16 means the first 16 bits are the network", "with /24 the first three octets are network bits"],
        ["{same24} and {same24} share the same /24 network", "{other24} and {same24} are in different /24 subnets"],
        ["an octet can only go up to 255", "octet values go from 0 to 255"],
        ["I'll give my server {addr}", "my laptop's IP is {addr}"],
        ["an IPv4 address has 4 octets", "IPv4 addresses are 32 bits in 4 octets"],
        ["the longer the prefix, the smaller the network", "a /{big} gives fewer hosts than a /{small}"],
    ],
    "none_question": [
        ["how do I find the broadcast address", "can you explain how to get the broadcast address"],
        ["what is a subnet mask", "can you explain what a subnet mask does"],
        ["why do we subtract 2 from the host count", "why are two addresses reserved in a subnet"],
        ["can you give me a practice question on binary", "give me another subnetting exercise"],
        ["what does CIDR stand for", "what is CIDR notation"],
        ["thanks, that makes sense now", "ok thank you"],
        ["I'm confused about subnetting, where should I start", "subnetting is hard, how do I begin"],
        ["how many /{big} subnets fit in a /{small}", "how do I work out how many subnets I get"],
        ["what is the difference between public and private addresses", "which ranges are private"],
        ["can you explain ANDing an address with a mask", "how does the bitwise AND work for networks"],
        ["what is the difference between a /{small} and a /{big}", "how do I compare two prefix lengths"],
        ["why is 255.255.255.27 not a valid mask", "which numbers can a mask octet have"],
        ["how many usable hosts does a /{p} give", "how do I count usable hosts in a subnet"],
    ],
}


def build() -> list[dict]:
    rng = random.Random(SEED)
    rows = []
    for group, families in FAMILIES.items():
        label = "none" if group == "none_question" else group
        for number, family in enumerate(families, 1):
            for index in range(PER_FAMILY):
                values = slots(rng)
                body = family[index % len(family)].format(**values)
                if group == "none_question":
                    text = body[0].upper() + body[1:] + "?"
                else:
                    text = (rng.choice(OPENERS) + body + rng.choice(CLOSERS)).strip()
                rows.append({"text": text, "label": label, "family": f"{group}:{number}"})
    return rows


def main() -> None:
    rows = build()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["text", "label", "family"], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {len(rows)} synthetic rows in {sum(map(len, FAMILIES.values()))} families to {OUT}")


if __name__ == "__main__":
    main()
