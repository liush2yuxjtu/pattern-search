# SETUP.md — Agent Setup & Hydration Playbook

Read this file from top to bottom before running commands. Every step is designed to be executed directly by an AI agent or engineer to bring **Pattern Search (纸样搜)** online safely.

---

## 0. What Works Immediately vs. What Needs an API Key

| Capability | Works with bundled 10 examples + NO API key? | Requires `VERCEL_AI_GATEWAY_API_KEY`? |
|---|---|---|
| Browse 12-axis / 278-tag taxonomy & multi-tag filtering (`POST /api/search-by-feature`) | Yes (0 LLM calls) | No |
| Click the 4 built-in example cards on the landing page | Yes | No |
| Inspect design photo, finished garment photo (`车胚实拍`), and upright high-contrast AAMA DXF | Yes | No |
| Download original factory `.dxf` and Markdown/JSON pattern brief (`试版参考单`) | Yes | No |
| Upload a **new** custom reference image or run **free-text** craft / adaptation queries (`POST /api/search`) | No | **Yes** |

---

## 1. Prerequisites

- Python `3.10+` (`python3 --version`)
- Optional: `curl` for HTTP smoke verification

---

## 2. Environment Setup (Idempotent)

Run from the repository root:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt
```

Create `.env` from `.env.example` if `.env` does not exist yet:

```bash
test -f .env || cp .env.example .env
```

---

## 3. Configure API Keys Safely (NEVER Leak Secrets)

`server.py` automatically loads `.env` at startup without overwriting shell environment variables.

1. Obtain a Vercel AI Gateway API key (`https://vercel.com/dashboard` -> **AI Gateway** -> **API Keys**) with access to `openai/gpt-6-luna-decisions`.
2. Write the key into `.env` (which is gitignored):

```dotenv
VERCEL_AI_GATEWAY_API_KEY=<paste-real-key-here>
VERCEL_AI_GATEWAY_BASE_URL=https://ai-gateway.vercel.sh
PATTERN_SEARCH_HOST=127.0.0.1
PATTERN_SEARCH_PORT=8501
PATTERN_SEARCH_DATA_DIR=./datasets/qsn-tops-benchmark-v2
PATTERN_SEARCH_CONFIDENCE_PROFILE=G2_balanced_strict
```

3. **Security rules for agents**:
   - NEVER echo, log, or print `VERCEL_AI_GATEWAY_API_KEY` to stdout or commit logs.
   - Check presence with a boolean probe only:
     ```bash
     .venv/bin/python -c 'import os; from server import _load_dotenv, ROOT; _load_dotenv(ROOT / ".env"); k = os.environ.get("VERCEL_AI_GATEWAY_API_KEY", ""); print("KEY_SET:", bool(k) and k != "your_vercel_ai_gateway_api_key_here")'
     ```
   - Alternative auth fallback: if `VERCEL_AI_GATEWAY_API_KEY` and `AI_GATEWAY_API_KEY` are unset, `mcp/style3d_luna_judge.py` also checks `~/.pi/agent/auth.json` under `"vercel-ai-gateway"`.
   - If the user only wants offline browsing / tag filtering on the 10 bundled examples, leave `VERCEL_AI_GATEWAY_API_KEY` as the placeholder and continue to Step 4.

---

## 4. Validate the Bundled 10-Garment Sample Dataset

This public repository ships with **exactly 10 curated example garments** (`datasets/qsn-tops-benchmark-v2/` + `datasets/sample-10-assets/`). Verify integrity before starting the server:

```bash
.venv/bin/python scripts/validate_dataset.py --expected-count 10
```

Expected output: `"ok": true`, `"spu_count": 10`, `"assets": {"design": 10, "finished": 10, "dxf": 10, "dxf_svg_ok": 10}`.

---

## 5. Start the Server & Run End-to-End Verification

Start locally (uses `PATTERN_SEARCH_HOST` / `PATTERN_SEARCH_PORT` from `.env`, default `127.0.0.1:8501`):

```bash
./run.sh
```

Or bind explicitly to a custom port (for example `8519`):

```bash
./run.sh --host 127.0.0.1 --port 8519
```

Run the smoke verification against the live server:

```bash
BASE_URL="http://127.0.0.1:8501"

# 1. Health check
curl -sf "$BASE_URL/health" && echo ""

# 2. Bootstrap metadata (10 examples, 12 axes, 4 landing samples)
curl -sf "$BASE_URL/api/bootstrap" | .venv/bin/python -c '
import json, sys
d = json.load(sys.stdin)
assert d["corpus_count"] >= 1
assert len(d["feature_axes"]) == 12
assert len(d["samples"]) == 4
print("BOOTSTRAP_OK", {"corpus_count": d["corpus_count"], "axes": len(d["feature_axes"]), "active_tags": d["total_active_tag_count"]})
'

# 3. Offline craft/tag search (0 LLM calls)
curl -sf -X POST "$BASE_URL/api/search-by-feature" \
  -H "Content-Type: application/json" \
  -d '{"focus_features":{"bucket:t1_neck_crew":true},"top_k":6}' | .venv/bin/python -c '
import json, sys
d = json.load(sys.stdin)
assert d["total_calls"] == 0 and len(d["top_k"]) >= 1
print("FEATURE_SEARCH_OK", {"matched": d["matched_count"], "top1": d["top_k"][0]["spu"]})
'

# 4. Upright high-contrast DXF SVG + factory DXF download + design/finished photos
curl -sf "$BASE_URL/api/dxf-svg/LMZ2186G3QMY" | head -c 80 && echo ""
curl -sfI "$BASE_URL/api/photo/LMZ2186G3QMY?kind=design" | head -n 1
curl -sfI "$BASE_URL/api/photo/LMZ2186G3QMY?kind=finished" | head -n 1
curl -sfI "$BASE_URL/api/download/LMZ2186G3QMY/factory_dxf" | head -n 1
```

### Optional Live AI Search Verification (only when a real `VERCEL_AI_GATEWAY_API_KEY` is configured)

```bash
curl -sf -X POST "$BASE_URL/api/search" \
  -H "Content-Type: application/json" \
  -d '{"query_text":"修身半高领无袖弹力针织打底背心，短款，独立领条","top_k":6}' | .venv/bin/python -c '
import json, sys
d = json.load(sys.stdin)
assert not d.get("error"), d
print("LIVE_SEARCH_OK", {"matched": d.get("matched_count"), "top1": (d.get("top_k") or [{}])[0].get("spu")})
'
```

---

## 6. Using Pattern Search as an MCP / WebMCP Tool

Pattern Search exposes the exact same 6 core tools (`pattern_search_list_taxonomy`, `pattern_search_filter_by_craft`, `pattern_search_by_reference`, `pattern_search_get_garment`, `pattern_search_get_dxf_preview`, `pattern_search_export_brief`) across three agent transports:

### 6A. Stdio MCP (T3 Code, Claude Desktop, Cursor, Codex)

Register the stdio server pointing at `mcp_server.py`:

```json
{
  "mcpServers": {
    "pattern-search": {
      "command": "/abs/path/to/pattern-search/.venv/bin/python",
      "args": ["/abs/path/to/pattern-search/mcp_server.py"],
      "env": {
        "PATTERN_SEARCH_DATA_DIR": "/abs/path/to/pattern-search/datasets/qsn-tops-benchmark-v2"
      }
    }
  }
}
```

Smoke-test stdio MCP from the shell:

```bash
printf '%s\n%s\n' \
  '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-03-26","capabilities":{},"clientInfo":{"name":"verify","version":"1.0"}}}' \
  '{"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}}' \
  | .venv/bin/python mcp_server.py
```

### 6B. Streamable HTTP MCP (`/mcp` + `/.well-known/mcp.json`)

Whenever `./run.sh` is running, any HTTP MCP client can connect directly to `http://127.0.0.1:8501/mcp`:

```bash
curl -sf http://127.0.0.1:8501/.well-known/mcp.json | head -c 300 && echo ""

curl -sf -X POST http://127.0.0.1:8501/mcp \
  -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"pattern_search_filter_by_craft","arguments":{"bucket_ids":["t1_neck_stand","t1_sleeve_none"],"top_k":6}}}'
```

### 6C. Browser WebMCP (`navigator.modelContext`)

Every web page (`/`, `/static/results.html`, `/static/garment.html`) loads `/static/webmcp.js`, which:
- Automatically registers all 6 server MCP tools plus 2 UI-navigation tools (`pattern_search_ui_open_garment`, `pattern_search_ui_filter_by_craft`) with `navigator.modelContext` when supported by the browser.
- Exposes `window.patternSearchWebMCP.listTools()` and `window.patternSearchWebMCP.callTool(name, args)` as a browser-side bridge backed by `POST /mcp`.

---

## 7. Hydrating a Full or Custom Garment Dataset (Optional)

When moving from the 10 public examples to a private factory library (for example 199+ garments):

1. Place your private dataset outside git tracking (for example `./datasets/private-tops/` or an absolute path outside the repository). Note that `datasets/private*/`, `datasets/custom*/`, and `datasets/full*/` are already in `.gitignore`.
2. Ensure the directory contains these **5 files**:
   - `retrieval_corpus.jsonl` — One JSON object per garment (`spu`, `strict_gt`, `rich_catalog`).
     Required fields inside `strict_gt`:
     - `dxf_path`: path to AAMA DXF (relative to `PATTERN_SEARCH_ASSET_ROOT` or absolute). Layer convention used by `tools/shared/dxf_drafting.py`: Layer `1` = cut boundary, Layer `14` = sew line, Layer `7` = grainline arrow.
     - `primary_images.model_front`: front reference image path.
     - `primary_images.model_back`: optional back reference image path.
     - `primary_images.finished_garment`: list of finished sample (`车胚实拍`) image paths.
     - `thumbnail_path`: thumbnail image path (may point to `model_front`).
   - `jev_features_199.json` — Feature summary index keyed by `items[spu]`.
   - `jev_dual_track_v3_index.json` — Dual-track V3 index (`items[spu]`, `track2_failure_rules_by_bucket`, `rule_items`).
   - `jev_multi_bucket_index.json` — Legacy multi-bucket index (`items[spu]`, `buckets`, `bucket_counts`).
   - `v4_full_tag_catalog.json` — Full 12-axis / 278-tag catalog (`axes[].buckets[].member_spus`, `garment_expert_facts[spu]`).
3. Update `.env` (or pass `--data-dir` / `--asset-root` to `mcp_server.py`):
   ```dotenv
   PATTERN_SEARCH_DATA_DIR=./datasets/private-tops
   PATTERN_SEARCH_ASSET_ROOT=/abs/path/to/private/assets-root
   ```
4. Validate every garment, photo, and DXF before restarting:
   ```bash
   .venv/bin/python scripts/validate_dataset.py
   ```
5. Restart `./run.sh` (or reconnect your MCP client) and re-run the Step 5 & Step 6 checks.

---

## 8. Troubleshooting

- **`Missing V3.0 dual-track index` or `Missing V4.0 full tag catalog`**: Check `PATTERN_SEARCH_DATA_DIR` in `.env` and run `scripts/validate_dataset.py`.
- **`Vercel AI Gateway API key not found` on `/api/search`**: Fill `VERCEL_AI_GATEWAY_API_KEY` in `.env` and restart `./run.sh`. Offline tag search (`/api/search-by-feature`) does not require this key.
- **Port `8501` already in use**: Set `PATTERN_SEARCH_PORT=8509` in `.env` or pass `--port 8509` to `./run.sh`.
