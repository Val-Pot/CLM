# CLM Command/Query Boundary Hardening — 2026-12-20

## Purpose

Close a concrete CI reference boundary defect found during the pre-MCP Command Layer audit: request and read-model envelopes detached only their outer mapping. Nested dictionaries and lists remained shared mutable objects.

This could let a caller mutate nested values after constructing a request, including between lock-plan resolution and handler execution, or mutate nested output through a supposedly immutable ReadModel.

## Implemented

- Added `tools/command_layer/immutable.py` with recursive immutable JSON-shaped containers.
- `FrozenDict` remains a `dict` subclass and `FrozenList` remains a `list` subclass, preserving existing domain-handler validation contracts.
- Nested mappings and lists are recursively copied and frozen; tuples are recursively frozen; sets become frozensets.
- `CommandRequest.payload` is now deeply detached and immutable.
- `QueryRequest.filters` is now deeply detached and immutable.
- `ReadModel.data` is now deeply detached and immutable.
- The change is in the shared application boundary, not in transport-specific MCP code.

## Regression coverage

- Caller mutation of the original nested payload after CommandRequest construction does not change the request.
- Nested command mappings and lists reject mutation through the request.
- Caller mutation of the original nested filters after QueryRequest construction does not change the query.
- Nested query filters reject mutation through the request.
- Caller mutation of the original nested read model after ReadModel construction does not change the model.
- Nested read-model mappings and lists reject mutation through the model.

Existing command handlers continue to receive Mapping/dict and list-compatible values; this avoids changing their payload contracts.

## Scope boundary

- SQLite CI reference only.
- No MySQL, DDL, migrations, seeds, production database adapters, production API, or production MCP allow-list changes.
- This does not claim Python object encapsulation is a hostile-code security boundary.
- Production transport still needs bounded JSON decoding/encoding, approved DTOs, authentication and authorization.

## CI evidence

- Code/test commit: `fd1a53479f70e9395eddff36a24ade977ccac3e9`.
- GitHub Actions Run #37: https://github.com/Val-Pot/CLM/actions/runs/50614524551 — SUCCESS.
- Full SQLite CI command: `python -m unittest discover -s tests -p "*_test.py" -v`.
- Result: **231 tests passed**.
- The following docs-only commit records this evidence; it does not change the tested code.

## Frozen CommandRegistry allow-list

The same audit found a second allow-list integrity issue: CommandRegistry used a conventionally private mutable dictionary. Although registration was blocked after freeze, code holding the registry could still mutate that dictionary directly.

Implemented:
- CommandRegistry now stores definitions in a name-mangled private field.
- `freeze()` replaces the mutable build-time dictionary with a read-only mapping snapshot.
- `get()` fails closed until the registry is frozen, matching QueryRegistry behavior.
- A read-only `definitions` view supports controlled introspection without exposing mutation.
- Ledger Posting test setup now uses the read-only definitions view.

Regression coverage verifies that:
- the old mutable `_definitions` attribute is not exposed;
- the definitions view rejects assignment after freeze;
- registration remains blocked after freeze;
- lookup before freeze is rejected.

The allow-list remains explicit and fixed for the lifetime of the frozen registry.

## CI evidence for registry hardening

- Implementation/test commit: `d656e82a7987675dac5d44ac1efce25b27412eed`.
- GitHub Actions Run #42: https://github.com/Val-Pot/CLM/actions/runs/50614693293 — SUCCESS.
- Full SQLite CI suite: **231 tests passed**.
- An earlier run (#40) exposed stale test-fixture access to the former internal `_definitions` dictionary. The fixture was migrated to the read-only `definitions` view; the complete suite then passed in Run #42.
