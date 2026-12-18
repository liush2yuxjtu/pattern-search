#!/usr/bin/env python3
"""Stdio MCP server for Pattern Search (纸样搜).

Compatible with T3 Code, Claude Desktop, Cursor, Codex, and any standard MCP stdio client.
Never writes logs to stdout; JSON-RPC 2.0 messages are newline-delimited on stdin/stdout.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pattern_search_tools import handle_mcp_jsonrpc, load_dotenv


def _write_message(msg: dict) -> None:
    sys.stdout.write(json.dumps(msg, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def main() -> int:
    parser = argparse.ArgumentParser(description="Pattern Search (纸样搜) MCP stdio server")
    parser.add_argument(
        "--data-dir",
        default=None,
        help="Optional override for PATTERN_SEARCH_DATA_DIR",
    )
    parser.add_argument(
        "--asset-root",
        default=None,
        help="Optional override for PATTERN_SEARCH_ASSET_ROOT",
    )
    args = parser.parse_args()

    load_dotenv(ROOT / ".env")
    if args.data_dir:
        os.environ["PATTERN_SEARCH_DATA_DIR"] = args.data_dir
    if args.asset_root:
        os.environ["PATTERN_SEARCH_ASSET_ROOT"] = args.asset_root

    # Read newline-delimited JSON-RPC 2.0 requests from stdin
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError as exc:
            _write_message({
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": f"Parse error: {exc}"},
            })
            continue

        if isinstance(payload, list):
            responses = []
            for item in payload:
                resp = handle_mcp_jsonrpc(item)
                if resp is not None:
                    responses.append(resp)
            if responses:
                sys.stdout.write(json.dumps(responses, ensure_ascii=False) + "\n")
                sys.stdout.flush()
        else:
            resp = handle_mcp_jsonrpc(payload)
            if resp is not None:
                _write_message(resp)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
