"""Language-neutral UUIDv7 <-> BINARY(16) canonical-byte-order reference vectors.

This is a conformance fixture, not a production codec implementation. Production
services must implement the same byte contract in their chosen runtime language.
"""
import uuid

VECTORS = [
    {
        "name": "uuidv7_canonical_rfc_order",
        "uuid": "01890f3e-7c00-7cc3-98c4-dc0c0c07398f",
        "hex": "01890f3e7c007cc398c4dc0c0c07398f",
    },
]


def encode_uuid_binary(value: str) -> bytes:
    parsed = uuid.UUID(value)
    if parsed.version != 7:
        raise ValueError("Only UUIDv7 values are accepted by this CLM contract")
    return parsed.bytes  # RFC canonical/network byte order; no MySQL swap flag.


def decode_uuid_binary(value: bytes) -> str:
    if not isinstance(value, bytes) or len(value) != 16:
        raise ValueError("BINARY(16) UUID must be exactly 16 bytes")
    parsed = uuid.UUID(bytes=value)
    if parsed.version != 7:
        raise ValueError("Stored UUID is not UUIDv7")
    return str(parsed)


for vector in VECTORS:
    encoded = encode_uuid_binary(vector["uuid"])
    assert len(encoded) == 16, vector["name"]
    assert encoded.hex() == vector["hex"], vector["name"]
    assert decode_uuid_binary(encoded) == vector["uuid"], vector["name"]

# A UUIDv7 byte sequence must not be reordered as for UUIDv1 time-part swapping.
canonical = bytes.fromhex(VECTORS[0]["hex"])
assert canonical[:6].hex() == "01890f3e7c00"
assert canonical[6] >> 4 == 7
assert canonical[8] >> 6 == 2

for invalid in (b"", b"\\x00" * 15, b"\\x00" * 17):
    try:
        decode_uuid_binary(invalid)
    except ValueError:
        pass
    else:
        raise AssertionError("invalid BINARY(16) length accepted")

print("UUID_BINARY_CODEC_VECTORS=PASS")
print("UUID_BINARY_CODEC_ORDER=RFC_CANONICAL_NO_SWAP")
