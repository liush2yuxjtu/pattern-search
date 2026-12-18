---
name: verify
description: Verify the standalone Pattern Search (纸样搜) server, 10-garment sample dataset, DXF drafting SVG rendering, and offline/online retrieval endpoints.
---

# Verify Pattern Search

Run all checks from the `pattern-search` repository root against an isolated test port so any live local service on `8501` is undisturbed.

## 1. Validate Dataset & DXF Integrity

```bash
python3 scripts/validate_dataset.py --expected-count 10
```

Confirm `"ok": true` and `design = finished = dxf = dxf_svg_ok = 10`.

## 2. Boot Standalone Server on Isolated Port

```bash
PORT=8519
PYTHONPATH="" python3 server.py --host 127.0.0.1 --port "$PORT" >/tmp/pattern-search-verify.log 2>&1 &
SRV_PID=$!
trap 'kill "$SRV_PID" 2>/dev/null || true' EXIT
sleep 2
```

## 3. Exercise Core Endpoints

```bash
curl -sf "http://127.0.0.1:$PORT/health"
curl -sf "http://127.0.0.1:$PORT/api/bootstrap" | python3 -c '
import json, sys
d = json.load(sys.stdin)
assert d["corpus_count"] == 10
assert len(d["feature_axes"]) == 12
assert len(d["samples"]) == 4
print("BOOTSTRAP OK")
'
curl -sf -X POST "http://127.0.0.1:$PORT/api/search-by-feature" \
  -H "Content-Type: application/json" \
  -d '{"focus_features":{"bucket:t1_neck_crew":true},"top_k":6}' | python3 -c '
import json, sys
d = json.load(sys.stdin)
assert d["total_calls"] == 0 and len(d["top_k"]) >= 1
print("FEATURE SEARCH OK")
'
curl -sf "http://127.0.0.1:$PORT/api/dxf-svg/LMZ2186G3QMY" | grep -q "<svg"
curl -sfI "http://127.0.0.1:$PORT/api/photo/LMZ2186G3QMY?kind=design" | grep -q "200"
curl -sfI "http://127.0.0.1:$PORT/api/photo/LMZ2186G3QMY?kind=finished" | grep -q "200"
curl -sfI "http://127.0.0.1:$PORT/api/download/LMZ2186G3QMY/factory_dxf" | grep -q "200"
```

## 4. Verify Streamable HTTP MCP, Browser WebMCP, and Stdio MCP

```bash
curl -sf "http://127.0.0.1:$PORT/.well-known/mcp.json" | grep -q "pattern_search_filter_by_craft"
curl -sf -X POST "http://127.0.0.1:$PORT/mcp" \
  -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}' | grep -q "pattern_search_export_brief"
node --check public/webmcp.js
printf '%s\n%s\n' \
  '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-03-26","capabilities":{},"clientInfo":{"name":"verify","version":"1.0"}}}' \
  '{"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}}' \
  | PYTHONPATH="" python3 mcp_server.py | grep -q "pattern_search_get_dxf_preview"
```
