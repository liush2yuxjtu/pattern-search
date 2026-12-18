---
name: verify
description: Verify the standalone Pattern Search UI, bundled corpus, DXF evidence, and MCP transports over real loopback and stdio endpoints.
---

# Verify Pattern Search

Run the offline suite from the repository root.

```bash
python3 evals/run_evals.py
```

The runner looks for Python 3.10+ in the current interpreter, local `.venv`, the parent Pattern Retrieval App venv, and `PATH`. It uses the standard library for the Python processes. Use Node 18+ for syntax checks and the WebMCP adapter check.

The runner starts the server on a free loopback port and checks `/health` before exercising the pages. It uses the bundled 10 garments. It checks Atelier light and dark tokens, page resources, 12-axis taxonomy, craft results, factory photos, DXF SVG, downloads and handoff exports. It compares the real stdio and HTTP MCP responses. It executes the served WebMCP adapter and theme scripts in Node with DOM and `navigator.modelContext` shims. It sends an unknown SPU and confirms recovery.

Read back the result.

```bash
python3 -c 'import json; d = json.load(open("evals/latest_receipt.json")); print(d["status"], d["passed"], "/", d["total"]); raise SystemExit(d["status"] != "PASS" or d["passed"] != d["total"])'
```

Require `PASS` and matching counts. The receipt covers offline behavior. Record browser visual inspection and live AI retrieval only when those environments are exercised.
