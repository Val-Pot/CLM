# UUIDv7 to BINARY(16): canonical byte contract

Date: 2026-12-16  
Source decision: PT-01 in the five physical MySQL specifications

## Contract already agreed in the source specifications

- UUID version: UUIDv7.
- Physical MySQL type: BINARY(16).
- Byte order: canonical RFC UUID octet order (the 16 octets represented by the canonical UUID string).
- Time-part swapping: prohibited.
- One codec contract must be used by every service and migration.

The SQLite derivative stores UUID identifiers as BLOB with an exact 16-byte CHECK. It does not currently enforce the UUIDv7 version/variant bits in every stored identifier; that validation is performed by the application codec. It also does not itself define how an application converts textual UUIDs to/from those bytes.

## Reference conformance vector

| Name | UUID text | Expected BINARY(16) hex |
|---|---|---|
| uuidv7_canonical_rfc_order | 01890f3e-7c00-7cc3-98c4-dc0c0c07398f | 01890f3e7c007cc398c4dc0c0c07398f |

The vector is a deterministic fixture for this project contract. It is not presented as a published RFC example. The test checks:
- UUIDv7 version and RFC variant bits;
- exact 16-byte output;
- canonical byte sequence, without time-part reordering;
- round-trip UUID text -> bytes -> UUID text;
- rejection of non-16-byte stored values.

Executable reference: tests/uuid_binary_codec_vectors.py. CI runs this independently of SQLite DDL and semantic smoke tests.

## Implementation status and remaining gate

The Python helper is a reference implementation for the vector, not the production application codec. The production runtime language(s), shared library/package location, error handling and migration integration have not been specified in the source documents. Do not treat this test alone as proof that every service uses the same codec.

Before MySQL DDL is frozen:
1. Implement the same encode/decode contract in the selected runtime(s).
2. Run this vector in every implementation and migration tool.
3. Add cross-runtime vectors and MySQL round-trip verification using BINARY(16).
4. Confirm that ordering/comparison in SQL uses raw canonical bytes and does not apply UUIDv1 time-part swapping.

No UUID storage format or source decision was changed by this test.
