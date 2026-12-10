# Muse Mosaic MCP server

A thin [Model Context Protocol](https://modelcontextprotocol.io/) server
(stdio) exposing mosaic-api's verified records to external AI agents.
Read-only: it never writes to the ledger and never publishes.

## Tools

| Tool | Purpose |
|---|---|
| `get_verified_golden(entity_type, entity_id)` | Latest verified golden record, or `found=false` |
| `check_action_permission(entity_type, entity_id, attribute, downstream_hint?)` | The trust gate: `{allowed, value, proof}` or `{allowed: false, answer: "No trusted value", ...}` (includes the pending steward id when one exists) |
| `explain_decision(decision_id)` | Deterministic replay of one derivation |

Example gate decision for sending an OTP to a customer whose phone was
never verified into a golden:

```json
{"allowed": false, "answer": "No trusted value", "value": null,
 "reason": "attribute 'phone' is not in the verified golden",
 "pending_steward_id": "st-...", "action_hint": "send_otp"}
```

## Run

```bash
pip install -r mcp-server/requirements.txt
MOSAIC_API_BASE_URL=http://127.0.0.1:8000 \
MOSAIC_API_TOKEN=<mosaic-api token> \
  python3 mcp-server/server.py
```

mosaic-api gates its reads (PII) behind `MOSAIC_API_TOKEN` when configured,
so set the same token here. Without a token the server still works against
a token-less local deployment.

## Client config (e.g. Claude Desktop / generic MCP client)

```json
{
  "mcpServers": {
    "muse-mosaic": {
      "command": "python3",
      "args": ["/absolute/path/to/muse-mosaic/mcp-server/server.py"],
      "env": {
        "MOSAIC_API_BASE_URL": "http://127.0.0.1:8000",
        "MOSAIC_API_TOKEN": "..."
      }
    }
  }
}
```
