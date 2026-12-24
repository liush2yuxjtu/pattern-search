#!/usr/bin/env python3
"""Shared MCP + WebMCP tool registry and JSON-RPC 2.0 dispatcher for Pattern Search (纸样搜)."""

from __future__ import annotations

import base64
import hashlib
import json
import os
from pathlib import Path
import tempfile
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parent


def load_dotenv(dotenv_path: Optional[Path] = None) -> None:
    """Load KEY=VALUE pairs from a local .env file without overriding existing env vars."""
    target = dotenv_path or (ROOT / ".env")
    if not target.is_file():
        return
    for raw_line in target.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export "):].strip()
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        if key and key not in os.environ:
            os.environ[key] = value


def resolve_asset_root() -> Path:
    raw = os.environ.get("PATTERN_SEARCH_ASSET_ROOT", "").strip()
    if raw:
        p = Path(raw).expanduser()
        return p if p.is_absolute() else (ROOT / p).resolve()
    return ROOT


def resolve_asset_path(rel_or_abs: Optional[str]) -> Optional[Path]:
    if not rel_or_abs:
        return None
    p = Path(rel_or_abs)
    if p.is_absolute():
        return p if p.is_file() else None
    for base in (resolve_asset_root(), ROOT):
        cand = base / p
        if cand.is_file():
            return cand
    return None


MCP_SERVER_INFO: Dict[str, str] = {
    "name": "pattern-search",
    "version": "1.0.0",
}

MCP_SUPPORTED_PROTOCOL_VERSIONS = ("2025-03-26", "2024-11-05")

MCP_INSTRUCTIONS = (
    "Pattern Search (纸样搜) supports three garment pattern-engineering workflows: "
    "(1) Reference image -> relevant patterns & upright AAMA DXF; "
    "(2) Desired craft / 12-axis 278-tag taxonomy -> matching constructions & CLO3D pitfall rules; "
    "(3) Reference image + target modification brief -> structured adaptation suggestions & Markdown/JSON pattern brief. "
    "Use pattern_search_list_taxonomy first to discover exact bucket_id values, then pattern_search_filter_by_craft "
    "(offline, 0 LLM calls), pattern_search_by_reference, pattern_search_get_garment, pattern_search_get_dxf_preview, "
    "or pattern_search_export_brief."
)

TOOL_DEFINITIONS: List[Dict[str, Any]] = [
    {
        "name": "pattern_search_list_taxonomy",
        "title": "List Pattern Search 12-Axis Craft & Pitfall Taxonomy",
        "description": (
            "List the 12-axis / 278-tag garment pattern, craft, and CLO3D pitfall taxonomy "
            "(offline, 0 LLM calls). Use this first to discover exact bucket_id values for "
            "pattern_search_filter_by_craft."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "axis_id": {
                    "type": "string",
                    "description": "Optional axis_id filter (e.g. t1_neckline, t1_sleeve_reach, exp_collar_parts, t2_clo3d_error).",
                },
                "source_pillar": {
                    "type": "string",
                    "enum": ["statistical_jev", "expert_v1", "clo3d_pitfall"],
                    "description": "Optional taxonomy pillar filter.",
                },
                "query": {
                    "type": "string",
                    "description": "Optional Chinese or English keyword substring to filter tags by label/definition.",
                },
                "active_only": {
                    "type": "boolean",
                    "default": True,
                    "description": "When true (default), return only tags with corpus_count > 0 in the active dataset.",
                },
            },
            "additionalProperties": False,
        },
        "annotations": {
            "readOnlyHint": True,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    },
    {
        "name": "pattern_search_filter_by_craft",
        "title": "Filter Patterns by Craft & Pitfall Tags (Offline)",
        "description": (
            "Search garments by one or more taxonomy bucket_ids (e.g. neckline, sleeve, construction, "
            "or CLO3D pitfall rules). Runs completely offline with 0 LLM calls."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "bucket_ids": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "List of bucket_id strings (with or without 'bucket:' prefix), e.g. ['t1_neck_stand', 't1_sleeve_none'].",
                },
                "query_spu": {
                    "type": "string",
                    "description": "Optional reference SPU ID to rank filtered hits by similarity.",
                },
                "exclude_spus": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional list of SPU IDs to exclude from results.",
                },
                "top_k": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 24,
                    "default": 6,
                    "description": "Maximum number of garment matches to return (1-24).",
                },
            },
            "additionalProperties": False,
        },
        "annotations": {
            "readOnlyHint": True,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    },
    {
        "name": "pattern_search_by_reference",
        "title": "Search Patterns by Reference Image and/or Modification Brief",
        "description": (
            "Find relevant patterns from a reference garment SPU, local image_path, base64 image, "
            "and/or free-text craft or target modification brief. Returns ranked garments, structured "
            "adaptation deltas (参考改版点), high-confidence tags, and CLO3D pitfall warnings. "
            "Lookup by existing spu works offline; new custom images or free-text queries use "
            "VERCEL_AI_GATEWAY_API_KEY."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "spu": {
                    "type": "string",
                    "description": "Existing garment SPU ID in the active dataset (works offline when query_text is omitted).",
                },
                "image_path": {
                    "type": "string",
                    "description": "Local filesystem path to a reference design image (JPEG/PNG/WebP).",
                },
                "image_base64": {
                    "type": "string",
                    "description": "Base64-encoded image string or data URI (data:image/...;base64,...).",
                },
                "query_text": {
                    "type": "string",
                    "description": "Craft requirement or target modification brief (e.g. '斜肩长袖改五分灯笼袖，保留宽松轮廓').",
                },
                "mode": {
                    "type": "string",
                    "enum": ["semantic", "visual"],
                    "default": "semantic",
                    "description": "'semantic' uses image + text craft extraction; 'visual' focuses on image silhouette/structure.",
                },
                "confidence_profile": {
                    "type": "string",
                    "enum": ["G1_conservative", "G2_balanced_strict", "G3_recall_first"],
                    "description": "Optional confidence gate profile for high-confidence tag extraction.",
                },
                "top_k": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 24,
                    "default": 6,
                    "description": "Maximum number of ranked matches to return.",
                },
                "exclude_self": {
                    "type": "boolean",
                    "default": False,
                    "description": "Exclude the input spu from results when searching by spu.",
                },
            },
            "additionalProperties": False,
        },
        "annotations": {
            "readOnlyHint": True,
            "idempotentHint": True,
            "openWorldHint": True,
        },
    },
    {
        "name": "pattern_search_get_garment",
        "title": "Get Full Garment Pattern & Craft Dossier",
        "description": (
            "Return full pattern engineering metadata for one SPU: title, category, facets, body/part "
            "construction notes, fabric, piece list, expert facts, CLO3D pitfall rules, and asset paths "
            "(offline, 0 LLM calls)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "spu": {
                    "type": "string",
                    "description": "Garment SPU identifier (e.g. LMZ2186G3QMY).",
                },
            },
            "required": ["spu"],
            "additionalProperties": False,
        },
        "annotations": {
            "readOnlyHint": True,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    },
    {
        "name": "pattern_search_get_dxf_preview",
        "title": "Inspect Upright AAMA DXF Pattern Info & SVG Preview",
        "description": (
            "Read a garment's factory AAMA DXF metadata (piece names, block count, file path, SHA-256) "
            "and optionally render its upright high-contrast drafting SVG (offline, 0 LLM calls)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "spu": {
                    "type": "string",
                    "description": "Garment SPU identifier.",
                },
                "width": {
                    "type": "integer",
                    "minimum": 240,
                    "maximum": 2400,
                    "default": 900,
                    "description": "SVG viewport width in pixels.",
                },
                "height": {
                    "type": "integer",
                    "minimum": 240,
                    "maximum": 2400,
                    "default": 640,
                    "description": "SVG viewport height in pixels.",
                },
                "include_svg": {
                    "type": "boolean",
                    "default": False,
                    "description": "Set true to include the full inline SVG markup in the response.",
                },
            },
            "required": ["spu"],
            "additionalProperties": False,
        },
        "annotations": {
            "readOnlyHint": True,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    },
    {
        "name": "pattern_search_export_brief",
        "title": "Export Pattern Adaptation Brief (试版参考单)",
        "description": (
            "Generate a structured Markdown or JSON pattern adaptation brief (试版参考单) for a list of "
            "matched SPUs or a prior search result, including craft deltas, piece lists, and CLO3D pitfalls "
            "(offline, 0 LLM calls)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "spus": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Ordered list of SPU IDs to include in the brief (e.g. ['LMZ2186G3QMY', 'GLZ2077J5CSY']).",
                },
                "reference_spu": {
                    "type": "string",
                    "description": "Optional reference SPU ID for comparison.",
                },
                "query_text": {
                    "type": "string",
                    "description": "Optional target craft / modification brief to record in the header.",
                },
                "result": {
                    "type": "object",
                    "description": "Optional raw result object previously returned by pattern_search_by_reference or pattern_search_filter_by_craft.",
                },
                "format": {
                    "type": "string",
                    "enum": ["md", "json"],
                    "default": "md",
                    "description": "Output format: 'md' (Markdown 试版参考单) or 'json'.",
                },
                "output_path": {
                    "type": "string",
                    "description": "Optional local file path to save the exported brief.",
                },
            },
            "additionalProperties": False,
        },
        "annotations": {
            "readOnlyHint": True,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    },
]


def _get_server_module():
    import server as srv  # local module at ROOT/server.py
    return srv


def _compact_hit(hit: Dict[str, Any], corpus: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    spu = hit.get("spu")
    rec = corpus.get(spu) or {}
    sg = rec.get("strict_gt") or {}
    pi = sg.get("primary_images") or {}
    front = pi.get("model_front")
    if isinstance(front, list):
        front = front[0] if front else None
    fin = pi.get("finished_garment") or []
    if isinstance(fin, str):
        fin = [fin]
    return {
        "rank": hit.get("rank"),
        "spu": spu,
        "title": hit.get("title"),
        "category": hit.get("category"),
        "score": hit.get("score"),
        "summary_zh": hit.get("summary_zh"),
        "matched_buckets": hit.get("matched_buckets") or [],
        "adaptation_deltas": hit.get("adaptation_deltas") or [],
        "clo3d_risks": hit.get("clo3d_risks") or [],
        "piece_names": (hit.get("piece_names") or sg.get("block_names") or [])[:16],
        "urls": {
            "detail_page": f"/static/garment.html?spu={spu}",
            "design_photo": f"/api/photo/{spu}?kind=design",
            "finished_photo": f"/api/photo/{spu}?kind=finished",
            "dxf_svg": f"/api/dxf-svg/{spu}",
            "factory_dxf": f"/api/download/{spu}/factory_dxf",
        },
        "local_assets": {
            "design_photo": str(resolve_asset_path(front)) if resolve_asset_path(front) else front,
            "finished_photo": str(resolve_asset_path(fin[0])) if (fin and resolve_asset_path(fin[0])) else (fin[0] if fin else None),
            "factory_dxf": str(resolve_asset_path(sg.get("dxf_path"))) if resolve_asset_path(sg.get("dxf_path")) else sg.get("dxf_path"),
        },
    }


def tool_list_taxonomy(args: Dict[str, Any]) -> Dict[str, Any]:
    srv = _get_server_module()
    catalog = srv.load_bucket_catalog()
    corpus = srv.load_corpus_map()
    axis_filter = (args.get("axis_id") or "").strip()
    pillar_filter = (args.get("source_pillar") or "").strip()
    keyword = (args.get("query") or "").strip().lower()
    active_only = args.get("active_only", True)

    axes_out = []
    total_returned = 0
    for ax in catalog.axes:
        if axis_filter and ax["axis_id"] != axis_filter:
            continue
        if pillar_filter and ax["source_pillar"] != pillar_filter:
            continue
        buckets_out = []
        for b in ax["buckets"]:
            if active_only and b.get("corpus_count", 0) <= 0:
                continue
            if keyword:
                hay = " ".join([
                    b.get("bucket_id", ""),
                    b.get("short_label_zh", ""),
                    b.get("full_label_zh", ""),
                    b.get("definition_zh", ""),
                ]).lower()
                if keyword not in hay:
                    continue
            item = {
                "bucket_id": b["bucket_id"],
                "short_label_zh": b.get("short_label_zh"),
                "full_label_zh": b.get("full_label_zh"),
                "corpus_count": b.get("corpus_count", 0),
                "source_badge_zh": b.get("source_badge_zh"),
            }
            if b.get("top_anti_mistake_cn"):
                item["top_anti_mistake_cn"] = b["top_anti_mistake_cn"]
            buckets_out.append(item)
            total_returned += 1
        if buckets_out or (not keyword and not active_only):
            axes_out.append({
                "axis_id": ax["axis_id"],
                "axis_code": ax.get("axis_code"),
                "axis_label_zh": ax.get("axis_label_zh"),
                "axis_mode": ax.get("axis_mode"),
                "source_pillar": ax.get("source_pillar"),
                "active_count": ax.get("active_count", 0),
                "total_count": ax.get("total_count", 0),
                "buckets": buckets_out,
            })

    return {
        "corpus_count": len(corpus),
        "axes_returned": len(axes_out),
        "tags_returned": total_returned,
        "axes": axes_out,
    }


def tool_filter_by_craft(args: Dict[str, Any]) -> Dict[str, Any]:
    srv = _get_server_module()
    corpus = srv.load_corpus_map()
    bucket_ids = args.get("bucket_ids") or []
    if not isinstance(bucket_ids, list):
        raise ValueError("bucket_ids must be an array of strings")
    focus = {}
    for raw_bid in bucket_ids:
        bid = str(raw_bid).strip()
        if not bid:
            continue
        key = bid if bid.startswith("bucket:") else f"bucket:{bid}"
        focus[key] = True

    body: Dict[str, Any] = {
        "focus_features": focus,
        "top_k": max(1, min(24, int(args.get("top_k", 6)))),
    }
    if args.get("query_spu"):
        body["query"] = {"spu": str(args["query_spu"]).strip()}
    if args.get("exclude_spus"):
        body["exclude_spus"] = list(args["exclude_spus"])

    res = srv.search_feature_catalog(body)
    return {
        "mode": "offline_craft_filter",
        "total_calls": res.get("total_calls", 0),
        "elapsed_s": res.get("elapsed_s", 0.0),
        "corpus_count": len(corpus),
        "matched_count": res.get("matched_count", 0),
        "no_close_match": res.get("no_close_match", False),
        "applied_filters": list(focus.keys()),
        "top_k": [_compact_hit(h, corpus) for h in (res.get("top_k") or [])],
    }


def tool_search_by_reference(args: Dict[str, Any]) -> Dict[str, Any]:
    srv = _get_server_module()
    corpus = srv.load_corpus_map()
    spu = (args.get("spu") or "").strip() or None
    image_path = (args.get("image_path") or "").strip() or None
    image_base64 = (args.get("image_base64") or "").strip() or None
    query_text = (args.get("query_text") or "").strip()
    mode = (args.get("mode") or "semantic").strip()
    top_k = max(1, min(24, int(args.get("top_k", 6))))
    exclude_self = bool(args.get("exclude_self", False))
    confidence_profile = (
        args.get("confidence_profile")
        or os.environ.get("PATTERN_SEARCH_CONFIDENCE_PROFILE")
        or srv.DEFAULT_CONFIDENCE_PROFILE
    )

    if not any([spu, image_path, image_base64, query_text]):
        raise ValueError("Provide at least one of spu, image_path, image_base64, or query_text")

    # Fast offline path when querying by existing library SPU without custom text/image
    if spu and not query_text and not image_path and not image_base64:
        if spu not in corpus:
            raise ValueError(f"Unknown SPU '{spu}'. Available sample SPUs include: {sorted(corpus)[:5]}")
        body: Dict[str, Any] = {"query": {"spu": spu}, "top_k": top_k}
        if exclude_self:
            body["exclude_spus"] = [spu]
        res = srv.search_feature_catalog(body)
        return {
            "mode": "offline_spu_reference",
            "total_calls": 0,
            "elapsed_s": res.get("elapsed_s", 0.0),
            "corpus_count": len(corpus),
            "matched_count": res.get("matched_count", 0),
            "no_close_match": res.get("no_close_match", False),
            "top_k": [_compact_hit(h, corpus) for h in (res.get("top_k") or [])],
        }

    # Live AI retrieval path (requires VERCEL_AI_GATEWAY_API_KEY or ~/.pi/agent/auth.json)
    tmp_file: Optional[Path] = None
    try:
        resolved_img: Optional[str] = None
        if image_path:
            p = Path(image_path).expanduser()
            if not p.is_file():
                raise FileNotFoundError(f"Reference image not found: {image_path}")
            resolved_img = str(p.resolve())
        elif image_base64:
            raw_b64 = image_base64.split(",", 1)[1] if "," in image_base64 else image_base64
            img_bytes = base64.b64decode(raw_b64)
            suffix = ".png" if img_bytes.startswith(b"\x89PNG") else ".jpg"
            fd, tmp_name = tempfile.mkstemp(prefix="pattern-search-mcp-", suffix=suffix)
            os.close(fd)
            tmp_file = Path(tmp_name)
            tmp_file.write_bytes(img_bytes)
            resolved_img = str(tmp_file)

        raw = srv.retrieve_similar_garments_tournament(
            query_text=query_text or None,
            query_image_path=Path(resolved_img) if resolved_img else None,
            query_spu=spu if not resolved_img else None,
            exclude_query_spu=exclude_self,
            track="track_a_visual_gt" if mode == "visual" else "track_b_hybrid",
            group_size=8,
            advance_top_m=2,
            top_k=top_k,
            finalists_k=top_k,
            max_concurrency=8,
            timeout_s=15.0,
            corpus_path=srv.CORPUS_PATH,
            extract_features=True,
            features_only=False,
            include_design_specs=False,
            use_feature_shortlist=True,
            feature_shortlist_k=24,
            confidence_profile=confidence_profile,
            include_agent_hc_tags=True,
        )
        hydrated = srv.hydrate_result(raw, "live_mcp")
        return {
            "mode": f"live_{mode}",
            "total_calls": hydrated.get("total_calls", 0),
            "elapsed_s": hydrated.get("elapsed_s", 0.0),
            "corpus_count": len(corpus),
            "matched_count": hydrated.get("matched_count", len(hydrated.get("top_k") or [])),
            "no_close_match": hydrated.get("no_close_match", False),
            "no_close_match_reason": hydrated.get("no_close_match_reason"),
            "expected_garment": hydrated.get("expected_garment"),
            "agent_high_confidence_tags": hydrated.get("agent_high_confidence_tags"),
            "top_k": [_compact_hit(h, corpus) for h in (hydrated.get("top_k") or [])],
        }
    finally:
        if tmp_file and tmp_file.exists():
            tmp_file.unlink(missing_ok=True)


def tool_get_garment(args: Dict[str, Any]) -> Dict[str, Any]:
    srv = _get_server_module()
    corpus = srv.load_corpus_map()
    spu = str(args.get("spu") or "").strip()
    if spu not in corpus:
        raise ValueError(f"Unknown SPU '{spu}'")

    catalog = srv.load_bucket_catalog()
    rec = corpus[spu]
    sg = rec.get("strict_gt") or {}
    rc = rec.get("rich_catalog") or {}
    pi = sg.get("primary_images") or {}
    feat_item = srv.load_search_features().get(spu) or {}
    expert_facts = catalog.garment_expert_facts.get(spu) or {}

    front = pi.get("model_front")
    if isinstance(front, list):
        front = front[0] if front else None
    back = pi.get("model_back")
    if isinstance(back, list):
        back = back[0] if back else None
    fin = pi.get("finished_garment") or []
    if isinstance(fin, str):
        fin = [fin]

    memberships = sorted(catalog.memberships(spu))
    pitfalls = [
        {
            "bucket_id": bid,
            "label_zh": catalog.buckets[bid].get("short_label_zh"),
            "top_rule_title_cn": catalog.buckets[bid].get("top_rule_title_cn"),
            "top_anti_mistake_cn": catalog.buckets[bid].get("top_anti_mistake_cn"),
        }
        for bid in memberships
        if catalog.buckets.get(bid, {}).get("source_pillar") == "clo3d_pitfall"
    ]

    return {
        "spu": spu,
        "title": rc.get("title") or spu,
        "category": rc.get("category"),
        "facets": rc.get("facets") or {},
        "summary_zh": feat_item.get("summary_zh"),
        "body": rc.get("body") or {},
        "parts": rc.get("parts") or {},
        "craft": rc.get("craft"),
        "fabric": rc.get("fabric") or [],
        "size_code": sg.get("size_code"),
        "dxf_format": sg.get("dxf_format"),
        "piece_count": sg.get("block_count"),
        "piece_names": sg.get("block_names") or [],
        "bucket_ids": memberships,
        "expert_facts": expert_facts,
        "clo3d_pitfalls": pitfalls,
        "urls": {
            "detail_page": f"/static/garment.html?spu={spu}",
            "design_photo": f"/api/photo/{spu}?kind=design",
            "back_photo": f"/api/photo/{spu}?kind=back" if back else None,
            "finished_photo": f"/api/photo/{spu}?kind=finished" if fin else None,
            "dxf_svg": f"/api/dxf-svg/{spu}",
            "factory_dxf": f"/api/download/{spu}/factory_dxf",
        },
        "local_assets": {
            "design_photo": str(resolve_asset_path(front)) if resolve_asset_path(front) else front,
            "back_photo": str(resolve_asset_path(back)) if resolve_asset_path(back) else back,
            "finished_photo": str(resolve_asset_path(fin[0])) if (fin and resolve_asset_path(fin[0])) else (fin[0] if fin else None),
            "factory_dxf": str(resolve_asset_path(sg.get("dxf_path"))) if resolve_asset_path(sg.get("dxf_path")) else sg.get("dxf_path"),
        },
    }


def tool_get_dxf_preview(args: Dict[str, Any]) -> Dict[str, Any]:
    srv = _get_server_module()
    corpus = srv.load_corpus_map()
    spu = str(args.get("spu") or "").strip()
    if spu not in corpus:
        raise ValueError(f"Unknown SPU '{spu}'")

    sg = corpus[spu].get("strict_gt") or {}
    dxf_path = resolve_asset_path(sg.get("dxf_path"))
    if not dxf_path or not dxf_path.is_file():
        raise FileNotFoundError(f"Factory DXF not found for {spu}")

    width = max(240, min(2400, int(args.get("width", 900))))
    height = max(240, min(2400, int(args.get("height", 640))))
    include_svg = bool(args.get("include_svg", False))

    svg = srv.drafting_svg(dxf_path, width, height)
    dxf_bytes = dxf_path.read_bytes()
    out: Dict[str, Any] = {
        "spu": spu,
        "dxf_format": sg.get("dxf_format"),
        "size_code": sg.get("size_code"),
        "piece_count": sg.get("block_count"),
        "piece_names": sg.get("block_names") or [],
        "factory_dxf_path": str(dxf_path),
        "factory_dxf_bytes": len(dxf_bytes),
        "factory_dxf_sha256": hashlib.sha256(dxf_bytes).hexdigest(),
        "svg_bytes": len(svg.encode("utf-8")),
        "svg_url": f"/api/dxf-svg/{spu}?w={width}&h={height}",
        "download_url": f"/api/download/{spu}/factory_dxf",
    }
    if include_svg:
        out["svg"] = svg
    return out


def tool_export_brief(args: Dict[str, Any]) -> Dict[str, Any]:
    srv = _get_server_module()
    corpus = srv.load_corpus_map()
    fmt = (args.get("format") or "md").strip().lower()
    if fmt not in ("md", "json"):
        raise ValueError("format must be 'md' or 'json'")

    res_obj = args.get("result")
    if not isinstance(res_obj, dict):
        spus = [str(s).strip() for s in (args.get("spus") or []) if str(s).strip()]
        ref_spu = (args.get("reference_spu") or "").strip() or None
        if not spus and ref_spu:
            spus = [ref_spu]
        if not spus:
            raise ValueError("Provide either 'result' or a non-empty 'spus' list")
        unknown = [s for s in spus if s not in corpus]
        if unknown:
            raise ValueError(f"Unknown SPUs: {unknown}")
        res_obj = {
            "query": {
                "spu": ref_spu or spus[0],
                "query_text": (args.get("query_text") or "").strip(),
            },
            "mode": "mcp_export_brief",
            "matched_count": len(spus),
            "no_close_match": False,
            "total_calls": 0,
            "top_k": [{"rank": idx, "spu": s, "score": 1.0} for idx, s in enumerate(spus, 1)],
        }

    with tempfile.TemporaryDirectory(prefix="pattern-search-brief-") as hdir:
        hydrated = srv.hydrate_result(res_obj, res_obj.get("source_mode", "mcp_export"))
        info = srv.export_pattern_expert_handoff(hydrated, hdir, factory_only=True)
        content_path = Path(info["markdown_path"] if fmt == "md" else info["json_path"])
        content_text = content_path.read_text(encoding="utf-8")

    saved_path = None
    if args.get("output_path"):
        out_p = Path(str(args["output_path"])).expanduser()
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(content_text, encoding="utf-8")
        saved_path = str(out_p.resolve())

    return {
        "format": fmt,
        "bytes": len(content_text.encode("utf-8")),
        "saved_path": saved_path,
        "content": content_text,
    }


TOOL_HANDLERS = {
    "pattern_search_list_taxonomy": tool_list_taxonomy,
    "pattern_search_filter_by_craft": tool_filter_by_craft,
    "pattern_search_by_reference": tool_search_by_reference,
    "pattern_search_get_garment": tool_get_garment,
    "pattern_search_get_dxf_preview": tool_get_dxf_preview,
    "pattern_search_export_brief": tool_export_brief,
}


def invoke_tool(name: str, arguments: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    handler = TOOL_HANDLERS.get(name)
    if handler is None:
        raise KeyError(f"Unknown tool: {name}")
    return handler(arguments or {})


def handle_mcp_jsonrpc(message: Any) -> Optional[Dict[str, Any]]:
    """Process one MCP JSON-RPC 2.0 request/notification dict. Returns None for notifications."""
    if not isinstance(message, dict):
        return {
            "jsonrpc": "2.0",
            "id": None,
            "error": {"code": -32600, "message": "Invalid Request: expected JSON object"},
        }

    req_id = message.get("id")
    method = message.get("method")
    params = message.get("params") if isinstance(message.get("params"), dict) else {}

    # Notifications have no 'id'
    if req_id is None and isinstance(method, str) and method.startswith("notifications/"):
        return None

    if not isinstance(method, str):
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32600, "message": "Invalid Request: missing method"},
        }

    if method == "initialize":
        req_ver = params.get("protocolVersion")
        proto = req_ver if req_ver in MCP_SUPPORTED_PROTOCOL_VERSIONS else MCP_SUPPORTED_PROTOCOL_VERSIONS[0]
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": proto,
                "capabilities": {
                    "tools": {"listChanged": False},
                },
                "serverInfo": MCP_SERVER_INFO,
                "instructions": MCP_INSTRUCTIONS,
            },
        }

    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}

    if method == "tools/list":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {"tools": TOOL_DEFINITIONS},
        }

    if method == "tools/call":
        tool_name = params.get("name")
        tool_args = params.get("arguments")
        if not isinstance(tool_name, str) or tool_name not in TOOL_HANDLERS:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32602, "message": f"Unknown tool: {tool_name}"},
            }
        if tool_args is not None and not isinstance(tool_args, dict):
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32602, "message": "Tool arguments must be a JSON object"},
            }
        try:
            payload = invoke_tool(tool_name, tool_args or {})
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps(payload, ensure_ascii=False, indent=2),
                        }
                    ],
                    "structuredContent": payload,
                    "isError": False,
                },
            }
        except Exception as exc:
            err_payload = {"error": str(exc), "tool": tool_name}
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps(err_payload, ensure_ascii=False),
                        }
                    ],
                    "structuredContent": err_payload,
                    "isError": True,
                },
            }

    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def build_discovery_manifest(base_url: str = "") -> Dict[str, Any]:
    prefix = base_url.rstrip("/")
    return {
        "name": MCP_SERVER_INFO["name"],
        "version": MCP_SERVER_INFO["version"],
        "description": "Pattern Search (纸样搜) MCP & WebMCP endpoint",
        "protocol": "mcp",
        "protocolVersions": list(MCP_SUPPORTED_PROTOCOL_VERSIONS),
        "transports": {
            "streamable_http": f"{prefix}/mcp" if prefix else "/mcp",
            "stdio": "python3 mcp_server.py",
            "browser_webmcp": "navigator.modelContext (loaded via /static/webmcp.js)",
        },
        "tools": [
            {
                "name": t["name"],
                "title": t.get("title"),
                "description": t["description"],
                "inputSchema": t["inputSchema"],
                "annotations": t.get("annotations"),
            }
            for t in TOOL_DEFINITIONS
        ],
    }
