---
name: verify
description: Verify the standalone Pattern Search (纸样搜) server, 10-garment sample dataset, DXF drafting SVG rendering, and offline/online retrieval endpoints.
---

# Verify Pattern Search

## Shift-Left Gate (Phase 0)

每次验证必须从本仓根目录先运行此门槛。使用 Python 3.10 或更新版本。脚本串行读取仓内十款夹具。脚本通过 Stdio 发送 MCP 请求。

```sh
python3 -B scripts/verify_phase0.py
```

1. 读回测试总数和 `OK`。
2. 比对十份 DXF 的 SVG 渲染结果。
3. 核对工艺筛选在零模型调用下返回稳定排序。
4. 比对预览回执与仓内 DXF 文件指纹。
5. 核对无效参数和款号被拒绝后的 Stdio 响应。

任一失败或跳过都阻断运行验收。先按失败项定位数据、筛选规则或 MCP 契约。修复后重跑门槛。生产数据和实时图搜另行验收。

## 运行读回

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
trap 'kill "$SRV_PID" 2>/dev/null || true; wait "$SRV_PID" 2>/dev/null || true' EXIT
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
curl -sf "http://127.0.0.1:$PORT/api/dxf-svg/LMZ2186G3QMY" | grep -F "<svg" >/dev/null
curl -sf -o /dev/null "http://127.0.0.1:$PORT/api/photo/LMZ2186G3QMY?kind=design"
curl -sf -o /dev/null "http://127.0.0.1:$PORT/api/photo/LMZ2186G3QMY?kind=finished"
curl -sf -o /dev/null "http://127.0.0.1:$PORT/api/download/LMZ2186G3QMY/factory_dxf"
```

## 4. Verify Streamable HTTP MCP, Browser WebMCP, and Stdio MCP

```bash
curl -sf "http://127.0.0.1:$PORT/.well-known/mcp.json" | grep -F "pattern_search_filter_by_craft" >/dev/null
curl -sf -X POST "http://127.0.0.1:$PORT/mcp" \
  -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}' | grep -F "pattern_search_export_brief" >/dev/null
node --check public/webmcp.js
printf '%s\n%s\n' \
  '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-03-26","capabilities":{},"clientInfo":{"name":"verify","version":"1.0"}}}' \
  '{"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}}' \
  | PYTHONPATH="" python3 mcp_server.py | grep -F "pattern_search_get_dxf_preview" >/dev/null
```

## 5. Live Visual Search over Stdio

Use the bundled ten-garment dataset and configured Vercel AI Gateway credentials.
This check runs the real image retrieval path.

```bash
PYTHONPATH="" python3 -B - <<'PY'
import json
import subprocess
import sys
from pathlib import Path

image = Path("datasets/sample-10-assets/LMZ2186G3QMY/design.png")
request = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "tools/call",
    "params": {
        "name": "pattern_search_by_reference",
        "arguments": {"mode": "visual", "image_path": str(image), "top_k": 1},
    },
}
proc = subprocess.run(
    [sys.executable, "-B", "mcp_server.py"],
    input=json.dumps(request) + "\n", text=True, capture_output=True, timeout=60, check=True,
)
reply = json.loads(proc.stdout)["result"]
assert reply["isError"] is False, reply["structuredContent"]
result = reply["structuredContent"]
assert result["mode"] == "live_visual" and result["total_calls"] > 0
hit, = result["top_k"]
assert hit["rank"] == 1 and image.parent.parent.joinpath(hit["spu"]).is_dir()
print(f"VISUAL MCP OK: {hit['spu']} ({result['total_calls']} model calls)")
PY
```
