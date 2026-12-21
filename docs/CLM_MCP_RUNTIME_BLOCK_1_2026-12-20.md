# CLM MCP Runtime — Block 1

**Status:** implemented as a local, loopback-only protocol runtime. No production
authentication or business-tool exposure is authorized by this block.

## Delivered

- Official Python MCP SDK `MCPServer` remains the protocol implementation.
- Streamable HTTP is served through the SDK ASGI application at `/mcp`.
- The SDK session manager is attached to the ASGI lifespan, so the runtime owns
  startup and shutdown rather than requiring an external caller to manage it.
- CLI entry point: `python -m tools.mcp_server`.
- Runtime configuration:
  - `CLM_MCP_PORT`, default `8765`;
  - `CLM_MCP_LOG_LEVEL`, default `info`.
- The listener is hard-coded to `127.0.0.1`. There is intentionally no
  environment override for the bind address.
- The server registry is empty. No CLM command, query, database, identity, or
  authorization service is composed into this runtime.
- Uvicorn access logging is disabled to avoid accidental request-header/token
  disclosure at this stage.

## Local start

Install the pinned SDK and ASGI server dependency in the development
environment, then run:

```bash
python -m pip install "mcp==2.4.0" "uvicorn>=0.30,<1"
python -m tools.mcp_server
```

The endpoint is local-only:

```text
http://127.0.0.1:8765/mcp
```

To change the local port:

```bash
CLM_MCP_PORT=8766 python -m tools.mcp_server
```

## Security boundary

This is a local protocol/runtime smoke server, not a production resource
server. It is intentionally unauthenticated because it binds only to loopback
and exposes zero business tools. Do not change the bind address or expose this
port through a reverse proxy, tunnel, container port mapping, or public
interface. Production HTTP exposure remains blocked until the independent
authentication/identity work and deployment decisions are completed.

## Verification

`tests/mcp/test_mcp_runtime.py` covers configuration validation, empty tool
registry, SDK route construction, ASGI lifespan attachment, and the fixed
loopback bind. The MCP SDK and existing HTTP/identity test suites remain
separate CI fixtures; this runtime does not upgrade their test verifier into
production authentication.
