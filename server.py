#!/usr/bin/env python3
"""Minimal studio web app server for Visual/Text JEV feature extraction + zero-RAG tournament retrieval."""

from __future__ import annotations

import argparse
import base64
from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import lru_cache
import hashlib
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import mimetypes
from pathlib import Path
import socket
import sys
import tempfile
import threading
from time import perf_counter, time as epoch_now
from typing import Any, Dict, FrozenSet, List, Optional
from urllib.parse import parse_qs, unquote, urlsplit

import os

ROOT = Path(__file__).resolve().parent
APP_DIR = ROOT
PUBLIC_DIR = APP_DIR / "public"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _load_dotenv(dotenv_path: Path) -> None:
    """Load KEY=VALUE pairs from a local .env file without overriding existing environment variables."""
    if not dotenv_path.is_file():
        return
    for raw_line in dotenv_path.read_text(encoding="utf-8").splitlines():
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


_load_dotenv(ROOT / ".env")

from dxf_preview import drafting_svg
from mcp.jev_tournament_retrieval import (
    Garment,
    compare_expected_vs_candidate,
    compute_feature_counts,
    export_pattern_expert_handoff,
    load_dual_track_v3_index,
    load_jev_feature_index,
    retrieve_similar_garments_tournament,
    score_dual_track_v3_alignment,
    score_jev_feature_alignment,
    search_by_jev_features,
)
from mcp.v4_agent_hc_extractor import (
    CONFIDENCE_GATE_PROFILES,
    DEFAULT_CONFIDENCE_PROFILE,
    build_agent_high_confidence_tags,
    load_v4_full_catalog,
)

def _resolve_data_dir() -> Path:
    raw = os.environ.get("PATTERN_SEARCH_DATA_DIR", "").strip()
    if raw:
        p = Path(raw).expanduser()
        return p if p.is_absolute() else (ROOT / p).resolve()
    return ROOT / "datasets" / "qsn-tops-benchmark-v2"


DATA_DIR = _resolve_data_dir()
CORPUS_PATH = DATA_DIR / "retrieval_corpus.jsonl"
LIVE_IMAGE_CACHE = ROOT / "artifacts" / "jev-tournament-retrieval" / "live_verify_image_result.json"
LIVE_TEXT_CACHE = ROOT / "artifacts" / "jev-tournament-retrieval" / "live_verify_text_result.json"
SMOKE_TRACK_B_CACHE = ROOT / "artifacts" / "jev-tournament-retrieval" / "smoke_track_b_trace.json"
SMOKE_NO_MATCH_CACHE = ROOT / "artifacts" / "jev-tournament-retrieval" / "smoke_no_close_match_trace.json"

MAX_BODY_BYTES = 16 * 1024 * 1024
DXF_PREVIEW_VERSION = 4
RECOMMENDED_BUCKETS = 6
_LIVE_CACHE_MAX = 128
_LIVE_CACHE_LOCK = threading.Lock()
_LIVE_SEARCH_CACHE: "OrderedDict[str, Dict[str, Any]]" = OrderedDict()


def _live_cache_get(key: str) -> Optional[Dict[str, Any]]:
    with _LIVE_CACHE_LOCK:
        val = _LIVE_SEARCH_CACHE.get(key)
        if val is not None:
            _LIVE_SEARCH_CACHE.move_to_end(key)
        return val


def _live_cache_put(key: str, val: Dict[str, Any]) -> None:
    with _LIVE_CACHE_LOCK:
        _LIVE_SEARCH_CACHE[key] = val
        _LIVE_SEARCH_CACHE.move_to_end(key)
        while len(_LIVE_SEARCH_CACHE) > _LIVE_CACHE_MAX:
            _LIVE_SEARCH_CACHE.popitem(last=False)


def _prewarm_gateway_pool() -> None:
    try:
        from mcp.style3d_luna_judge import DEFAULT_GATEWAY_BASE_URL, _get_http_session
        sess = _get_http_session()
        if sess is not None:
            sess.head(DEFAULT_GATEWAY_BASE_URL, timeout=(3.5, 5.0))
    except Exception:
        pass

RUNTIME_META: Dict[str, Any] = {
    "started_at": None,
    "expires_at": None,
    "expires_epoch": None,
    "ttl_hours": None,
    "lan_url": None,
    "banner_note": None,
}
SERVER_START_MONOTONIC: float = perf_counter()


def build_health_payload() -> Dict[str, Any]:
    from pattern_search_tools import MCP_SERVER_INFO, TOOL_DEFINITIONS
    return {
        "ok": True,
        "service": MCP_SERVER_INFO["name"],
        "version": MCP_SERVER_INFO["version"],
        "tools": [tool["name"] for tool in TOOL_DEFINITIONS],
        "mcp_endpoint": "/mcp",
        "uptime_s": round(max(0.0, perf_counter() - SERVER_START_MONOTONIC), 3),
    }


def detect_lan_ip() -> Optional[str]:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("192.0.2.1", 80))
            ip = sock.getsockname()[0]
            if ip and not ip.startswith("127."):
                return ip
    except OSError:
        pass
    return None


def build_status_payload() -> Dict[str, Any]:
    exp_epoch = RUNTIME_META.get("expires_epoch")
    now = epoch_now()
    remaining_s = max(0, int(round(exp_epoch - now))) if isinstance(exp_epoch, (int, float)) else None
    return {
        "ok": True,
        "temporary": exp_epoch is not None,
        "started_at": RUNTIME_META.get("started_at"),
        "expires_at": RUNTIME_META.get("expires_at"),
        "expires_epoch": exp_epoch,
        "ttl_hours": RUNTIME_META.get("ttl_hours"),
        "remaining_s": remaining_s,
        "lan_url": RUNTIME_META.get("lan_url"),
        "banner_note": RUNTIME_META.get("banner_note"),
    }

AXIS_SPECS = (
    ("t1_neckline", "C1", "领型", "single", "classification"),
    ("t1_sleeve_reach", "C2", "袖长", "single", "classification"),
    ("t1_shoulder_sleeve", "C3", "肩袖", "single", "classification"),
    ("t1_bodice_ease", "C4", "松量", "single", "classification"),
    ("t1_multi", "M1", "工艺", "multi", "classification"),
    ("t2_clo3d_error", "E1", "避坑", "multi", "clo3d_error"),
)

BUCKET_LABELS = {
    # C1 领型 (8)
    "t1_neck_crew": "圆领",
    "t1_neck_open_flat": "方U船领",
    "t1_neck_v": "V领",
    "t1_neck_bardot": "一字露肩",
    "t1_neck_one_shoulder": "单肩斜领",
    "t1_neck_stand": "立领高领",
    "t1_neck_cowl": "荡领堆领",
    "t1_neck_turn_down": "翻领驳领",
    # C2 袖长 (5)
    "t1_sleeve_none": "无袖",
    "t1_sleeve_short": "短袖",
    "t1_sleeve_mid": "中袖七分",
    "t1_sleeve_wrist": "常规长袖",
    "t1_sleeve_wrist_shaped": "造型长袖",
    # C3 肩袖 (4)
    "t1_sh_set_smooth": "正肩平袖",
    "t1_sh_set_free": "正肩松袖",
    "t1_sh_displaced": "落肩插肩",
    "t1_sh_open": "无袖露肩",
    # C4 松量 (4)
    "t1_fit_cling_plain": "贴体基础",
    "t1_fit_cling_designed": "贴体设计",
    "t1_fit_regular": "合体微松",
    "t1_fit_loose": "宽松廓形",
    # M1 工艺 (11)
    "t1_m_cutout": "露肩挖空",
    "t1_m_asym": "不对称",
    "t1_m_sleeve_shape": "造型袖",
    "t1_m_cropped": "腰际短款",
    "t1_m_raised_neck": "立领围颈",
    "t1_m_ruche_twist": "抽褶扭结",
    "t1_m_lace_mesh": "蕾纱荷叶",
    "t1_m_wrap": "裹身交叠",
    "t1_m_front_fastening": "前襟开合",
    "t1_m_panel_build": "拼层撞色",
    "t1_m_shaping_lines": "省道分割",
    # E1 避坑 (11)
    "t2_err_body_ease": "底版松量",
    "t2_err_hem_geometry": "净摆修型",
    "t2_err_reference_recovery": "遮失量点",
    "t2_err_shoulder_armhole": "肩窿修型",
    "t2_err_sleeve_cap": "袖山配缝",
    "t2_err_sleeve_end": "袖筒校量",
    "t2_err_neck_opening": "领口净线",
    "t2_err_collar_placket": "领襟配版",
    "t2_err_edge_finish": "边口校线",
    "t2_err_local_body_volume": "衣身展褶",
    "t2_err_piece_layer_map": "裁片配对",
}

SAMPLES: List[Dict[str, Any]] = [
    {
        "id": "img_lmz2186",
        "label": "斜肩长袖",
        "spu": "LMZ2186G3QMY",
        "query_text": "",
        "cache_path": str(LIVE_IMAGE_CACHE),
    },
    {
        "id": "txt_mock_tank",
        "label": "半高领无袖",
        "spu": None,
        "thumb_spu": "YHZ1502D6ZYW",
        "query_text": "想做一件修身半高领无袖弹力针织打底背心，短款修身，领口带独立半高领条",
        "cache_path": str(LIVE_TEXT_CACHE),
    },
    {
        "id": "img_cnz1151",
        "label": "短袖圆领",
        "spu": "CNZ1151C5QYJ",
        "query_text": "",
        "cache_path": str(SMOKE_TRACK_B_CACHE),
    },
    {
        "id": "txt_biker",
        "label": "机车皮衣(负例)",
        "spu": None,
        "thumb_spu": "MYZ0829A5XYS",
        "query_text": "重工机车皮衣，翻驳领金属拉链肩章，厚重牛皮长款外套",
        "cache_path": str(SMOKE_NO_MATCH_CACHE),
    },
]

QUICK_PRESET_SPECS: List[Dict[str, Any]] = [
    {
        "id": "stand_sleeveless",
        "label": "半高领 · 无袖打底",
        "hint": "立领高领 + 无袖",
        "buckets": ["t1_neck_stand", "t1_sleeve_none"],
    },
    {
        "id": "crew_tops",
        "label": "圆领上衣",
        "hint": "经典圆领版型",
        "buckets": ["t1_neck_crew"],
    },
    {
        "id": "shaped_long_sleeve",
        "label": "造型长袖 · 设计款",
        "hint": "造型长袖结构",
        "buckets": ["t1_sleeve_wrist_shaped"],
    },
    {
        "id": "stretch_knit",
        "label": "负松量弹力针织",
        "hint": "针织面料 + 负松量弹",
        "buckets": ["exp_fit_neg_stretch", "exp_mat_knit"],
    },
    {
        "id": "clo3d_collar_pitfall",
        "label": "CLO3D 领襟配版避坑",
        "hint": "高风险试版规则",
        "buckets": ["t2_err_collar_placket"],
    },
    {
        "id": "cutout_design",
        "label": "露肩挖空设计",
        "hint": "露肩挖空工艺",
        "buckets": ["t1_m_cutout"],
    },
]


def build_quick_presets(catalog: BucketCatalog) -> List[Dict[str, Any]]:
    corpus = load_corpus_map()
    presets: List[Dict[str, Any]] = []
    for spec in QUICK_PRESET_SPECS:
        valid_buckets = [bid for bid in spec["buckets"] if bid in catalog.buckets]
        if not valid_buckets:
            continue
        matched = set(corpus.keys())
        for bid in valid_buckets:
            matched.intersection_update(catalog.members.get(bid, frozenset()))
        if not matched:
            continue
        presets.append({
            "id": spec["id"],
            "label": spec["label"],
            "hint": spec["hint"],
            "buckets": valid_buckets,
            "matched_count": len(matched),
        })
    return presets


@lru_cache(maxsize=1)
def load_corpus_map() -> Dict[str, Dict[str, Any]]:
    rows: Dict[str, Dict[str, Any]] = {}
    for line in CORPUS_PATH.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        rows[rec["spu"]] = rec
    return rows


@dataclass(frozen=True)
class BucketCatalog:
    axes: List[Dict[str, Any]]
    buckets: Dict[str, Dict[str, Any]]
    members: Dict[str, FrozenSet[str]]
    specificity: Dict[str, float]
    source_pillars: Dict[str, Dict[str, Any]]
    pillar_counts: Dict[str, int]
    pillar_active_counts: Dict[str, int]
    garment_expert_facts: Dict[str, Dict[str, Any]]

    def memberships(self, spu: Optional[str]) -> FrozenSet[str]:
        return frozenset(bucket_id for bucket_id, members in self.members.items() if spu in members)


@lru_cache(maxsize=1)
def load_v3_index() -> Dict[str, Any]:
    index = load_dual_track_v3_index()
    if not index:
        raise FileNotFoundError("Missing V3.0 dual-track index: jev_dual_track_v3_index.json")
    return index


def _v3_bucket_prob(item: Optional[Dict[str, Any]], bucket_id: str) -> float:
    if not item:
        return 0.0
    for key in ("track1_choice_probs", "track1_multi_probs", "track2_error_probs"):
        probs = item.get(key)
        if isinstance(probs, dict) and bucket_id in probs:
            return float(probs[bucket_id])
    return 0.0


def _v3_active_buckets(item: Optional[Dict[str, Any]]) -> FrozenSet[str]:
    if not item:
        return frozenset()
    active = set(item.get("track1_multi_choice_buckets") or item.get("track1_primary_choice_buckets") or ())
    active.update(item.get("track1_multi_buckets") or ())
    active.update(item.get("track2_error_buckets") or ())
    return frozenset(active)


@lru_cache(maxsize=1)
def load_bucket_catalog() -> BucketCatalog:
    corpus = set(load_corpus_map())
    v3 = load_v3_index()
    v4 = load_v4_full_catalog()
    if not v4 or not v4.get("axes"):
        raise FileNotFoundError("Missing V4.0 full tag catalog: v4_full_tag_catalog.json")
    rules_by_bucket = v3.get("track2_failure_rules_by_bucket") or {}

    axes, buckets, members, specificity = [], {}, {}, {}
    for raw_ax in v4["axes"]:
        axis_id = raw_ax["axis_id"]
        pillar = raw_ax.get("source_pillar") or "statistical_jev"
        track = "clo3d_error" if pillar == "clo3d_pitfall" else ("expert_v1" if pillar == "expert_v1" else "classification")
        axis_meta = {
            "axis_id": axis_id,
            "axis_code": raw_ax.get("axis_code") or "",
            "axis_label_zh": raw_ax.get("axis_label_zh") or axis_id,
            "axis_mode": raw_ax.get("axis_mode") or "multi",
            "track": track,
            "source_pillar": pillar,
            "source_label_zh": raw_ax.get("source_label_zh") or pillar,
        }
        group = []
        for raw_b in raw_ax.get("buckets") or []:
            bid = raw_b["bucket_id"]
            corpus_members = frozenset(spu for spu in (raw_b.get("member_spus") or ()) if spu in corpus)
            bucket = {
                **axis_meta,
                "bucket_id": bid,
                "source_badge_zh": raw_b.get("source_badge_zh") or (
                    "统计" if pillar == "statistical_jev" else ("避坑" if pillar == "clo3d_pitfall" else "专家")
                ),
                "short_label_zh": BUCKET_LABELS.get(bid, raw_b.get("short_label_zh") or bid),
                "full_label_zh": raw_b.get("full_label_zh") or raw_b.get("short_label_zh") or bid,
                "definition_zh": raw_b.get("definition_zh") or "",
                "evidence_type": raw_b.get("evidence_type") or "",
                "v1_code": raw_b.get("v1_code"),
                "v1_parent": raw_b.get("v1_parent"),
                "v1_group": raw_b.get("v1_group"),
                "corpus_count": len(corpus_members),
            }
            if raw_b.get("primary_count") is not None:
                bucket["primary_count"] = int(raw_b["primary_count"])
            if pillar == "clo3d_pitfall":
                matched_rules = rules_by_bucket.get(bid) or []
                top_rule = matched_rules[0] if matched_rules else {}
                bucket["rule_count"] = len(matched_rules)
                bucket["top_rule_title_cn"] = top_rule.get("rule_title_cn")
                bucket["top_anti_mistake_cn"] = top_rule.get("anti_mistake_cn")
            group.append(bucket)
            buckets[bid] = bucket
            members[bid] = corpus_members
            specificity[bid] = math.log((len(corpus) + 1) / (len(corpus_members) + 1))
        axes.append({
            **axis_meta,
            "total_count": len(group),
            "active_count": sum(1 for b in group if b["corpus_count"] > 0),
            "buckets": group,
        })

    return BucketCatalog(
        axes=axes,
        buckets=buckets,
        members=members,
        specificity=specificity,
        source_pillars=v4.get("source_pillars") or {},
        pillar_counts=v4.get("pillar_counts") or {},
        pillar_active_counts=v4.get("pillar_active_counts") or {},
        garment_expert_facts=v4.get("garment_expert_facts") or {},
    )


@lru_cache(maxsize=1)
def load_search_features() -> Dict[str, Dict[str, Any]]:
    return load_jev_feature_index()


def _resolve_query_v3(expected: Optional[Dict[str, Any]], query_spu: Optional[str]) -> Optional[Dict[str, Any]]:
    if expected and isinstance(expected.get("dual_track_v3"), dict):
        return expected["dual_track_v3"]
    if query_spu:
        return load_v3_index()["items"].get(query_spu)
    return None


def recommend_buckets(catalog, query_spu, ranked_spus, hit_counts, expected=None, agent_hc=None):
    weights = {
        spu: 1 / math.log2(rank + 2)
        for rank, spu in enumerate(dict.fromkeys(ranked_spus))
    }
    total_weight = sum(weights.values()) or 1.0
    query_v3 = _resolve_query_v3(expected, query_spu)
    query_active = set(_v3_active_buckets(query_v3) if query_v3 else catalog.memberships(query_spu))
    hc_probs = {
        t["tag_id"]: float(t.get("confidence") or 0.0)
        for t in ((agent_hc or {}).get("confirmed_tags") or [])
        if t.get("tag_id") in catalog.buckets
    }
    query_active.update(hc_probs.keys())

    recommendations = []
    for bucket_id, members in catalog.members.items():
        if not members:
            continue
        bmeta = catalog.buckets[bucket_id]
        pillar = bmeta.get("source_pillar") or "statistical_jev"
        support = sum(weight for spu, weight in weights.items() if spu in members) / total_weight
        if pillar == "expert_v1":
            q_prob = hc_probs.get(bucket_id, 0.0)
        else:
            q_prob = _v3_bucket_prob(query_v3, bucket_id) if query_v3 else (1.0 if bucket_id in query_active else 0.0)
        is_active = bucket_id in query_active
        signal = support + 1.25 * q_prob + (0.25 if is_active else 0.0)
        if is_active and pillar == "clo3d_pitfall":
            signal *= 1.15
        elif pillar == "expert_v1":
            # Keep Top-6 ribbon crisp and visual-first while surfacing strong expert hits
            signal *= 0.72 if is_active else 0.45
        score = signal * catalog.specificity[bucket_id]
        recommendations.append({
            "bucket_id": bucket_id,
            "score": round(score, 6),
            "hit_count": hit_counts[bucket_id],
        })
    recommendations.sort(key=lambda item: (
        -item["score"], -item["hit_count"], -catalog.buckets[item["bucket_id"]]["corpus_count"], item["bucket_id"],
    ))
    return recommendations[:RECOMMENDED_BUCKETS]


def rank_catalog_spus(eligible, expected, query_spu, reference_spus, active_buckets=()):
    v3 = load_v3_index()
    v3_items = v3["items"]
    catalog = load_bucket_catalog()
    feature_index = load_search_features() if expected else {}
    query_v3 = _resolve_query_v3(expected, query_spu)
    reference_weight = {spu: 1 / rank for rank, spu in enumerate(dict.fromkeys(reference_spus), 1)}

    def score(spu):
        cand_v3 = v3_items.get(spu)
        ref_w = reference_weight.get(spu, 0.0)
        if query_v3 and cand_v3:
            v3_sim = score_dual_track_v3_alignment(query_v3, cand_v3, v3, include_track2=True)
            v1_sim = score_jev_feature_alignment(expected, feature_index.get(spu)) if expected else 0.0
            base = (0.70 * v3_sim + 0.30 * v1_sim) if expected else v3_sim
            return round(base + 0.15 * ref_w, 5)
        if active_buckets and cand_v3:
            vals = []
            for bid in active_buckets:
                bmeta = catalog.buckets.get(bid) or {}
                if bmeta.get("source_pillar") == "expert_v1":
                    vals.append(1.0 if spu in catalog.members.get(bid, ()) else 0.0)
                else:
                    vals.append(_v3_bucket_prob(cand_v3, bid))
            mean_p = sum(vals) / len(vals)
            return round(mean_p + 0.15 * ref_w, 5)
        v1_sim = score_jev_feature_alignment(expected, feature_index.get(spu)) if expected else 0.0
        return round(v1_sim + ref_w, 5)

    ranked = [(score(spu), spu) for spu in eligible]
    return sorted(ranked, key=lambda entry: (-entry[0], entry[1]))


def _resolve_asset_root() -> Path:
    raw = os.environ.get("PATTERN_SEARCH_ASSET_ROOT", "").strip()
    if raw:
        p = Path(raw).expanduser()
        return p if p.is_absolute() else (ROOT / p).resolve()
    return ROOT


def _find_asset(rel: Optional[str]) -> Optional[Path]:
    if not rel:
        return None
    p = Path(rel)
    if p.is_absolute():
        return p if p.is_file() else None
    for base in (_resolve_asset_root(), ROOT):
        cand = base / p
        if cand.is_file():
            return cand
    return None


def get_photo_path(rec: Dict[str, Any], kind: str) -> Optional[Path]:
    gt = rec["strict_gt"]
    primary = gt.get("primary_images") or {}
    if kind in ("design", "front"):
        paths = (primary.get("model_front"), gt.get("thumbnail_path"))
    elif kind == "back":
        paths = (primary.get("model_back"),)
    elif kind == "finished":
        paths = primary.get("finished_garment") or []
    else:
        return None
    for rel in paths:
        found = _find_asset(rel)
        if found is not None:
            return found
    return None


def factory_dxf_path(rec: Dict[str, Any]) -> Optional[Path]:
    return _find_asset(rec["strict_gt"].get("dxf_path"))


@lru_cache(maxsize=256)
def render_dxf_svg(spu: str, width: int = 420, height: int = 520) -> str:
    rec = load_corpus_map().get(spu)
    path = factory_dxf_path(rec) if rec else None
    return drafting_svg(path, width, height) if path else ""


def hydrate_hit(
    hit: Dict[str, Any], rec: Dict[str, Any], expected: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    spu = rec["spu"]
    gt = rec["strict_gt"]
    rc = rec.get("rich_catalog") or {}
    facets = rc.get("facets") or {}
    dxf = factory_dxf_path(rec)
    pa = {"factory_dxf": {
        "path": gt.get("dxf_path"),
        "exists": dxf is not None,
        "dxf_format": gt.get("dxf_format"),
        "size_code": gt.get("size_code"),
        "block_count": gt.get("block_count"),
        "block_names": gt.get("block_names"),
    }}
    garment = Garment(spu, gt, {}, None, rc)
    urls = {
        "design": f"/api/photo/{spu}?kind=design" if get_photo_path(rec, "design") else None,
        "finished": f"/api/photo/{spu}?kind=finished" if get_photo_path(rec, "finished") else None,
        "dxf_svg": f"/api/dxf-svg/{spu}?v={DXF_PREVIEW_VERSION}" if dxf else None,
        "dl_factory_dxf": f"/api/download/{spu}/factory_dxf" if dxf else None,
    }
    available_views = [
        view for view, url_key in (("design", "design"), ("finished", "finished"), ("dxf", "dxf_svg"))
        if urls[url_key]
    ]

    catalog = load_bucket_catalog()
    v3_item = load_v3_index()["items"].get(spu) or {}
    clo3d_risks = []
    for bid in v3_item.get("track2_error_buckets") or ():
        bmeta = catalog.buckets.get(bid)
        if not bmeta:
            continue
        clo3d_risks.append({
            "bucket_id": bid,
            "short_label_zh": bmeta["short_label_zh"],
            "full_label_zh": bmeta["full_label_zh"],
            "probability": round(float((v3_item.get("track2_error_probs") or {}).get(bid, 0.0)), 4),
            "rule_count": bmeta.get("rule_count", 0),
            "top_rule_title_cn": bmeta.get("top_rule_title_cn"),
            "top_anti_mistake_cn": bmeta.get("top_anti_mistake_cn"),
        })
    clo3d_risks.sort(key=lambda item: (-item["probability"], -item["rule_count"], item["bucket_id"]))

    raw_expert = catalog.garment_expert_facts.get(spu) or {}
    expert_pills = []
    for bid in raw_expert.get("tags") or ():
        bm = catalog.buckets.get(bid)
        if not bm:
            continue
        expert_pills.append({
            "bucket_id": bid,
            "v1_code": bm.get("v1_code"),
            "short_label_zh": bm["short_label_zh"],
            "full_label_zh": bm["full_label_zh"],
            "axis_label_zh": bm["axis_label_zh"],
            "evidence_type": bm.get("evidence_type"),
            "source_pillar": bm["source_pillar"],
            "source_label_zh": bm["source_label_zh"],
        })
    expert_facts = {
        "quant_summary": raw_expert.get("quant_summary") or {},
        "tag_count": len(expert_pills),
        "tag_pills": expert_pills,
    }

    return {
        "rank": hit.get("rank"),
        "spu": spu,
        "score": hit.get("score"),
        "rounds_won": hit.get("rounds_won", 0),
        "title": rc.get("title") or spu,
        "tags": [x for x in (facets.get("neck"), facets.get("sleeveLength"), facets.get("fit")) if x],
        "block_count": gt.get("block_count"),
        "size_code": gt.get("size_code"),
        "dxf_format": gt.get("dxf_format"),
        "available_views": available_views,
        "urls": urls,
        "pattern_assets": pa,
        "feature_comparison": compare_expected_vs_candidate(expected, garment, pa),
        "clo3d_risks": clo3d_risks,
        "expert_facts": expert_facts,
        "strict_gt": gt,
    }


def hydrate_result(
    raw: Dict[str, Any], source_mode: str, *, matched_spus=None, reference_spus=(),
) -> Dict[str, Any]:
    corpus = load_corpus_map()
    catalog = load_bucket_catalog()
    expected = raw.get("expected_garment")
    hits_out = []
    for hit in raw.get("top_k") or []:
        rec = corpus.get(hit["spu"])
        if rec:
            hits_out.append(hydrate_hit(hit, rec, expected))

    query_spu = (raw.get("query") or (expected or {}).get("query") or {}).get("spu")
    returned_spus = [hit["spu"] for hit in hits_out]
    counted_spus = set(returned_spus) if matched_spus is None else matched_spus
    hit_counts = {
        bucket_id: len(members.intersection(counted_spus))
        for bucket_id, members in catalog.members.items()
    }
    ranked_spus = returned_spus or reference_spus
    if raw.get("mode") == "features_only" and not query_spu and not raw.get("no_close_match"):
        ranked_spus = [
            spu for _, spu in rank_catalog_spus(corpus, expected, None, ())[:RECOMMENDED_BUCKETS]
        ]
    feature_counts = raw.get("feature_counts")
    if feature_counts is None and expected and source_mode != "feature_index":
        feature_counts = compute_feature_counts(expected, load_search_features())

    agent_hc = raw.get("agent_high_confidence_tags") or (expected or {}).get("agent_high_confidence_tags")
    if agent_hc is None:
        query_v3 = _resolve_query_v3(expected, query_spu)
        if query_v3 or query_spu:
            agent_hc = build_agent_high_confidence_tags(
                dual_track_v3=query_v3,
                expert_v1_raw=None,
                v4_catalog=load_v4_full_catalog(),
                v3_index=load_v3_index(),
                query_spu=query_spu,
                gate_profile=DEFAULT_CONFIDENCE_PROFILE,
                model_name=raw.get("model", "openai/gpt-6-luna-decisions"),
            )

    return {
        "source_mode": source_mode,
        "track": raw.get("track", "track_b_hybrid"),
        "mode": raw.get("mode", "tournament"),
        "model": raw.get("model", "openai/gpt-6-luna-decisions"),
        "query": raw.get("query"),
        "expected_garment": expected,
        "agent_high_confidence_tags": agent_hc,
        "feature_counts": {
            **{key: count for key, count in (feature_counts or {}).items() if not key.startswith("bucket:")},
            **{f"bucket:{bucket_id}": count for bucket_id, count in hit_counts.items()},
        },
        "bucket_counts": hit_counts,
        "top_relevant_buckets": recommend_buckets(
            catalog, query_spu, ranked_spus, hit_counts, expected=expected, agent_hc=agent_hc,
        ),
        "focus_features": raw.get("focus_features") or {},
        "matched_count": raw.get("matched_count"),
        "no_close_match": raw.get("no_close_match"),
        "has_strong_match_max": raw.get("has_strong_match_max"),
        "total_calls": raw.get("total_calls", 0),
        "total_input_tokens": raw.get("total_input_tokens", 0),
        "total_output_tokens": raw.get("total_output_tokens", 0),
        "total_cost_usd": raw.get("total_cost_usd", 0.0),
        "elapsed_s": raw.get("elapsed_s", 0.0),
        "top_k": hits_out,
    }


def search_feature_catalog(body: Dict[str, Any]) -> Dict[str, Any]:
    start = perf_counter()
    corpus = load_corpus_map()
    catalog = load_bucket_catalog()
    expected = body.get("expected_garment")
    query = body.get("query") or (expected or {}).get("query")
    query_spu = (query or {}).get("spu")
    top_k = max(1, min(24, int(body.get("top_k", 12))))
    reference_spus = [spu for spu in body.get("reference_spus", ()) if spu in corpus]
    excluded = body.get("exclude_spus") or []
    eligible = corpus.keys() - ({excluded} if isinstance(excluded, str) else set(excluded))

    focus = body.get("focus_features") or {}
    axes = {}
    legacy_focus = {}
    for key, wanted in focus.items():
        bucket = catalog.buckets.get(key.removeprefix("bucket:")) if key.startswith("bucket:") else None
        if bucket is None:
            legacy_focus[key] = wanted
        elif wanted:
            selections = axes.setdefault(bucket["axis_id"], [])
            if bucket["axis_mode"] == "single":
                selections.clear()
            selections.append(bucket["bucket_id"])

    active_keys = {f"bucket:{bucket_id}" for selections in axes.values() for bucket_id in selections}
    for selections in axes.values():
        axis_members = set().union(*(catalog.members[bucket_id] for bucket_id in selections))
        eligible.intersection_update(axis_members)

    active_bucket_ids = tuple(bucket_id for selections in axes.values() for bucket_id in selections)
    if legacy_focus and eligible:
        # Keep the earlier feature parameters usable for clients outside the V3 dual-track UI.
        legacy = search_by_jev_features(
            expected_garment=expected, focus_features=legacy_focus, exclude_spus=corpus.keys() - eligible,
            top_k=len(eligible), corpus_path=CORPUS_PATH, include_design_specs=False,
        )
        ranked = [(hit["score"], hit["spu"]) for hit in legacy["top_k"] if hit["focus_matched"]]
        eligible = {spu for _, spu in ranked}
    else:
        ranked = rank_catalog_spus(eligible, expected, query_spu, reference_spus, active_buckets=active_bucket_ids)

    raw = {
        "query": query,
        "expected_garment": expected,
        "focus_features": {key: value for key, value in focus.items() if key in active_keys or key in legacy_focus},
        "track": "dual_track_v3_index",
        "mode": "feature_search",
        "matched_count": len(eligible),
        "no_close_match": not eligible,
        "total_calls": 0,
        "top_k": [
            {"rank": rank, "spu": spu, "score": score}
            for rank, (score, spu) in enumerate(ranked[:top_k], 1)
        ],
    }
    result = hydrate_result(raw, "feature_index", matched_spus=eligible, reference_spus=reference_spus)
    result["elapsed_s"] = round(perf_counter() - start, 6)
    return result


def load_sample_bootstrap() -> Dict[str, Any]:
    corpus = load_corpus_map()
    catalog = load_bucket_catalog()
    samples_out = []
    initial_result = None
    for idx, sample in enumerate(SAMPLES):
        thumb_spu = sample.get("spu") or sample.get("thumb_spu")
        cached = None
        cpath = Path(sample["cache_path"])
        if cpath.is_file():
            try:
                raw = json.loads(cpath.read_text(encoding="utf-8"))
                if sample["spu"]:
                    raw["query"] = {**(raw.get("query") or {}), "spu": sample["spu"]}
                cached = hydrate_result(raw, "cached")
            except (OSError, ValueError):
                cached = None
        if cached is None:
            if sample.get("spu") and sample["spu"] in corpus:
                cached = search_feature_catalog({"query": {"spu": sample["spu"]}, "top_k": 6})
            elif sample["id"] == "txt_mock_tank":
                cached = search_feature_catalog({
                    "query": {"query_text": sample.get("query_text", "")},
                    "focus_features": {
                        "bucket:t1_neck_stand": True,
                        "bucket:t1_sleeve_none": True,
                    },
                    "top_k": 6,
                })
            elif sample["id"] == "txt_biker":
                cached = hydrate_result(
                    {
                        "query": {"query_text": sample.get("query_text", "")},
                        "track": "dual_track_v3_index",
                        "mode": "feature_search",
                        "matched_count": 0,
                        "no_close_match": True,
                        "no_close_match_reason": "样例库仅含女装针织/梭织上衣，未收录厚重牛皮机车夹克品类。",
                        "total_calls": 0,
                        "elapsed_s": 0.001,
                        "top_k": [],
                    },
                    "feature_index",
                    matched_spus=set(),
                )
        if idx == 0:
            initial_result = cached
        samples_out.append({
            "id": sample["id"],
            "label": sample["label"],
            "spu": sample.get("spu"),
            "query_text": sample.get("query_text", ""),
            "thumb_url": f"/api/photo/{thumb_spu}?kind=design" if thumb_spu else None,
            "cached_result": cached,
        })
    return {
        "corpus_count": len(corpus),
        "source_pillars": catalog.source_pillars,
        "pillar_counts": catalog.pillar_counts,
        "pillar_active_counts": catalog.pillar_active_counts,
        "total_tag_count": len(catalog.buckets),
        "total_active_tag_count": sum(1 for b in catalog.buckets.values() if b["corpus_count"] > 0),
        "confidence_profiles": CONFIDENCE_GATE_PROFILES,
        "default_confidence_profile": os.environ.get("PATTERN_SEARCH_CONFIDENCE_PROFILE", DEFAULT_CONFIDENCE_PROFILE),
        "feature_axes": catalog.axes,
        "feature_buckets": list(catalog.buckets.values()),
        "quick_presets": build_quick_presets(catalog),
        "samples": samples_out,
        "initial_result": initial_result,
    }


class StudioHandler(BaseHTTPRequestHandler):
    server_version = "SewProofStudio/1.0"

    def log_message(self, fmt: str, *args: Any) -> None:
        return

    def _send_bytes(self, status: int, body: bytes, content_type: str, extra_headers: Optional[Dict[str, str]] = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        try:
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            # Browser navigation can cancel images that are still streaming.
            pass

    def _send_json(self, status: int, payload: Any) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send_bytes(status, raw, "application/json; charset=utf-8", {"Cache-Control": "no-store"})

    def _mcp_cors_headers(self) -> Dict[str, str]:
        origin = self.headers.get("Origin") or "*"
        return {
            "Access-Control-Allow-Origin": origin,
            "Access-Control-Allow-Methods": "GET, POST, DELETE, OPTIONS",
            "Access-Control-Allow-Headers": "Content-Type, Accept, Mcp-Session-Id, MCP-Protocol-Version",
            "Access-Control-Expose-Headers": "Mcp-Session-Id, MCP-Protocol-Version",
            "Vary": "Origin",
        }

    def do_OPTIONS(self) -> None:
        path = unquote(urlsplit(self.path).path)
        if path in ("/mcp", "/.well-known/mcp.json"):
            self._send_bytes(HTTPStatus.NO_CONTENT, b"", "text/plain; charset=utf-8", self._mcp_cors_headers())
            return
        self._send_bytes(HTTPStatus.NO_CONTENT, b"", "text/plain; charset=utf-8")

    def do_DELETE(self) -> None:
        path = unquote(urlsplit(self.path).path)
        if path == "/mcp":
            self._send_bytes(HTTPStatus.NO_CONTENT, b"", "text/plain; charset=utf-8", self._mcp_cors_headers())
            return
        self._send_json(HTTPStatus.NOT_FOUND, {"error": "not found"})

    def do_GET(self) -> None:
        parsed = urlsplit(self.path)
        path = unquote(parsed.path)
        query = parse_qs(parsed.query)

        if path == "/health":
            self._send_json(HTTPStatus.OK, build_health_payload())
            return

        if path == "/_stcore/health":
            self._send_bytes(HTTPStatus.OK, b"ok", "text/plain; charset=utf-8")
            return

        if path in ("/.well-known/mcp.json", "/mcp"):
            from pattern_search_tools import build_discovery_manifest
            host_hdr = self.headers.get("Host")
            base_url = f"http://{host_hdr}" if host_hdr else ""
            raw = json.dumps(build_discovery_manifest(base_url), ensure_ascii=False).encode("utf-8")
            self._send_bytes(
                HTTPStatus.OK,
                raw,
                "application/json; charset=utf-8",
                {"Cache-Control": "no-store", **self._mcp_cors_headers()},
            )
            return

        if path == "/api/status":
            self._send_json(HTTPStatus.OK, build_status_payload())
            return

        if path == "/mockup":
            mockup_file = PUBLIC_DIR / "design-mockup.html"
            if not mockup_file.is_file():
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "mockup not found"})
                return
            self._send_bytes(HTTPStatus.OK, mockup_file.read_bytes(), "text/html; charset=utf-8", {"Cache-Control": "no-cache"})
            return

        if path in ("/", "/results.html", "/garment.html"):
            html_file = PUBLIC_DIR / (path[1:] or "index.html")
            self._send_bytes(HTTPStatus.OK, html_file.read_bytes(), "text/html; charset=utf-8", {"Cache-Control": "no-cache"})
            return

        if path.startswith("/static/"):
            rel = path[len("/static/"):]
            if rel != "vendor/atelier-tokens.css" and ("/" in rel or "\\" in rel or ".." in rel):
                self._send_json(HTTPStatus.FORBIDDEN, {"error": "forbidden"})
                return
            target = PUBLIC_DIR / rel
            if not target.is_file():
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "not found"})
                return
            ctype, _ = mimetypes.guess_type(target.name)
            self._send_bytes(HTTPStatus.OK, target.read_bytes(), ctype or "application/octet-stream", {"Cache-Control": "no-cache"})
            return

        if path == "/api/bootstrap":
            self._send_json(HTTPStatus.OK, load_sample_bootstrap())
            return

        if path.startswith("/api/garment/"):
            spu = path[len("/api/garment/"):].strip("/")
            rec = load_corpus_map().get(spu)
            if not rec:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "unknown spu"})
                return
            self._send_json(HTTPStatus.OK, hydrate_hit({}, rec))
            return

        if path.startswith("/api/photo/"):
            spu = path[len("/api/photo/"):].strip("/")
            corpus = load_corpus_map()
            rec = corpus.get(spu)
            if not rec:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "unknown spu"})
                return
            kind = (query.get("kind") or ["design"])[0]
            img = get_photo_path(rec, kind)
            if not img or not img.is_file():
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "image unavailable"})
                return
            ctype, _ = mimetypes.guess_type(img.name)
            self._send_bytes(
                HTTPStatus.OK, img.read_bytes(), ctype or "image/jpeg",
                {"Cache-Control": "public, max-age=86400"},
            )
            return

        if path.startswith("/api/dxf-svg/"):
            spu = path[len("/api/dxf-svg/"):].strip("/")
            svg = render_dxf_svg(spu)
            if not svg:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "DXF preview unavailable"})
                return
            cache = "public, max-age=86400" if query.get("v") == [str(DXF_PREVIEW_VERSION)] else "no-cache"
            self._send_bytes(
                HTTPStatus.OK, svg.encode("utf-8"), "image/svg+xml; charset=utf-8",
                {"Cache-Control": cache},
            )
            return

        if path.startswith("/api/download/"):
            parts = path[len("/api/download/"):].strip("/").split("/")
            if len(parts) != 2:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid download route"})
                return
            spu, asset = parts
            rec = load_corpus_map().get(spu)
            dxf = factory_dxf_path(rec) if rec and asset == "factory_dxf" else None
            if dxf is None:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "asset unavailable"})
                return
            self._send_bytes(
                HTTPStatus.OK, dxf.read_bytes(), "application/dxf",
                {"Content-Disposition": f'attachment; filename="{spu}.dxf"'},
            )
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "not found"})

    def _read_json_body(self) -> Dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length <= 0 or length > MAX_BODY_BYTES:
            raise ValueError("Request body size out of range")
        raw = self.rfile.read(length)
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("Expected JSON object")
        return data

    def do_POST(self) -> None:
        path = unquote(urlsplit(self.path).path)
        if path == "/mcp":
            from pattern_search_tools import MCP_SUPPORTED_PROTOCOL_VERSIONS, handle_mcp_jsonrpc
            try:
                length = int(self.headers.get("Content-Length", "0") or 0)
                if length <= 0 or length > MAX_BODY_BYTES:
                    raise ValueError("Request body size out of range")
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
            except Exception as exc:
                err = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": f"Parse error: {exc}"}}
                self._send_bytes(
                    HTTPStatus.BAD_REQUEST,
                    json.dumps(err, ensure_ascii=False).encode("utf-8"),
                    "application/json; charset=utf-8",
                    {"Cache-Control": "no-store", **self._mcp_cors_headers()},
                )
                return

            session_id = self.headers.get("Mcp-Session-Id") or hashlib.sha256(
                f"pattern-search-{epoch_now()}".encode("utf-8")
            ).hexdigest()[:24]
            extra_headers = {
                "Cache-Control": "no-store",
                "Mcp-Session-Id": session_id,
                "MCP-Protocol-Version": MCP_SUPPORTED_PROTOCOL_VERSIONS[0],
                **self._mcp_cors_headers(),
            }
            if isinstance(payload, list):
                responses = [r for r in (handle_mcp_jsonrpc(item) for item in payload) if r is not None]
                if not responses:
                    self._send_bytes(HTTPStatus.ACCEPTED, b"", "application/json; charset=utf-8", extra_headers)
                    return
                body_bytes = json.dumps(responses, ensure_ascii=False).encode("utf-8")
                self._send_bytes(HTTPStatus.OK, body_bytes, "application/json; charset=utf-8", extra_headers)
                return

            resp = handle_mcp_jsonrpc(payload)
            if resp is None:
                self._send_bytes(HTTPStatus.ACCEPTED, b"", "application/json; charset=utf-8", extra_headers)
                return
            body_bytes = json.dumps(resp, ensure_ascii=False).encode("utf-8")
            self._send_bytes(HTTPStatus.OK, body_bytes, "application/json; charset=utf-8", extra_headers)
            return

        if path in ("/api/search", "/api/agent-tags"):
            tmp_path: Optional[Path] = None
            try:
                body = self._read_json_body()
                query_text = (body.get("query_text") or "").strip() or None
                query_spu = (body.get("query_spu") or "").strip() or None
                image_b64 = body.get("image_base64")
                image_name = (body.get("image_name") or "design.jpg").strip()
                track = body.get("track") or "track_b_hybrid"
                features_only = True if path == "/api/agent-tags" else bool(body.get("features_only", False))
                confidence_profile = (body.get("confidence_profile") or DEFAULT_CONFIDENCE_PROFILE).strip()
                include_agent_hc_tags = bool(body.get("include_agent_hc_tags", True))
                top_k = max(1, min(8, int(body.get("top_k", 6))))

                img_hash = ""
                if image_b64:
                    if "," in image_b64:
                        image_b64 = image_b64.split(",", 1)[1]
                    raw_img = base64.b64decode(image_b64)
                    img_hash = hashlib.sha256(raw_img).hexdigest()[:16]
                    suffix = Path(image_name).suffix.lower()
                    if suffix not in (".jpg", ".jpeg", ".png", ".webp"):
                        suffix = ".jpg"
                    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tf:
                        tf.write(raw_img)
                        tmp_path = Path(tf.name)
                    query_spu = None

                cache_key = json.dumps(
                    [path, query_text, query_spu, img_hash, track, features_only, top_k, confidence_profile, include_agent_hc_tags],
                    ensure_ascii=False,
                )
                cached_resp = _live_cache_get(cache_key)
                if cached_resp is not None:
                    self._send_json(HTTPStatus.OK, cached_resp)
                    return

                result = retrieve_similar_garments_tournament(
                    query_text=query_text,
                    query_image_path=tmp_path,
                    query_spu=query_spu,
                    exclude_query_spu=False,
                    track=track,
                    group_size=8,
                    advance_top_m=2,
                    top_k=top_k,
                    finalists_k=top_k,
                    max_concurrency=8,
                    timeout_s=12.0,
                    corpus_path=CORPUS_PATH,
                    extract_features=True,
                    features_only=features_only,
                    include_design_specs=False,
                    use_feature_shortlist=True,
                    feature_shortlist_k=24,
                    confidence_profile=confidence_profile,
                    include_agent_hc_tags=include_agent_hc_tags,
                )
                hydrated = hydrate_result(result, "live")
                _live_cache_put(cache_key, hydrated)
                self._send_json(HTTPStatus.OK, hydrated)
            except Exception as exc:
                print(f"[search error] {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
                status = HTTPStatus.BAD_GATEWAY if type(exc).__name__ == "GatewayError" else HTTPStatus.BAD_REQUEST
                self._send_json(status, {"error": str(exc)})
            finally:
                if tmp_path is not None and tmp_path.exists():
                    tmp_path.unlink(missing_ok=True)
            return

        if path == "/api/search-by-feature":
            try:
                self._send_json(HTTPStatus.OK, search_feature_catalog(self._read_json_body()))
            except Exception as exc:
                print(f"[feature search error] {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return

        if path == "/api/handoff":
            try:
                body = self._read_json_body()
                res_obj = body.get("result")
                fmt = body.get("format", "json")
                if not isinstance(res_obj, dict):
                    raise ValueError("Missing result object")
                with tempfile.TemporaryDirectory(prefix="studio-handoff-") as hdir:
                    info = export_pattern_expert_handoff(hydrate_result(res_obj, res_obj.get("source_mode", "")), hdir, factory_only=True)
                    if fmt == "md":
                        data = Path(info["markdown_path"]).read_bytes()
                        self._send_bytes(
                            HTTPStatus.OK, data, "text/markdown; charset=utf-8",
                            {"Content-Disposition": 'attachment; filename="PATTERN_EXPERT_BRIEF.md"'},
                        )
                    else:
                        data = Path(info["json_path"]).read_bytes()
                        self._send_bytes(
                            HTTPStatus.OK, data, "application/json; charset=utf-8",
                            {"Content-Disposition": 'attachment; filename="pattern_expert_handoff.json"'},
                        )
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "not found"})


def main() -> None:
    parser = argparse.ArgumentParser(description="SewProof JEV Pattern Retrieval Studio")
    parser.add_argument("--host", default=os.environ.get("PATTERN_SEARCH_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("PATTERN_SEARCH_PORT", "8501")))
    parser.add_argument("--ttl-hours", type=float, default=None, help="Auto-shutdown after N hours and show expiry banner")
    parser.add_argument("--expires-at", default=None, help="Explicit ISO-8601 expiration timestamp with timezone")
    parser.add_argument("--banner-note", default=None, help="Optional short notice for the temporary banner")
    args = parser.parse_args()
    load_bucket_catalog()
    load_search_features()
    threading.Thread(target=_prewarm_gateway_pool, daemon=True).start()

    local_tz = datetime.now().astimezone().tzinfo
    started_dt = datetime.now(local_tz)
    expires_dt = None
    if args.expires_at:
        expires_dt = datetime.fromisoformat(args.expires_at)
        if expires_dt.tzinfo is None:
            expires_dt = expires_dt.replace(tzinfo=local_tz)
    elif args.ttl_hours is not None and args.ttl_hours > 0:
        expires_dt = started_dt + timedelta(hours=args.ttl_hours)

    global SERVER_START_MONOTONIC
    SERVER_START_MONOTONIC = perf_counter()

    lan_ip = detect_lan_ip() if args.host == "0.0.0.0" else None
    server = ThreadingHTTPServer((args.host, args.port), StudioHandler)
    bound_port = server.server_port
    RUNTIME_META.update({
        "started_at": started_dt.isoformat(timespec="seconds"),
        "expires_at": expires_dt.isoformat(timespec="seconds") if expires_dt else None,
        "expires_epoch": expires_dt.timestamp() if expires_dt else None,
        "ttl_hours": args.ttl_hours,
        "lan_url": f"http://{lan_ip}:{bound_port}" if (args.host == "0.0.0.0" and lan_ip) else None,
        "banner_note": args.banner_note,
    })

    timer: Optional[threading.Timer] = None
    if expires_dt is not None:
        delay_s = max(1.0, expires_dt.timestamp() - epoch_now())

        def _expire_shutdown() -> None:
            print(f"SewProof Studio temporary preview expired at {expires_dt.isoformat(timespec='seconds')}; shutting down.", flush=True)
            server.shutdown()

        timer = threading.Timer(delay_s, _expire_shutdown)
        timer.daemon = True
        timer.start()

    exp_msg = f" (expires {RUNTIME_META['expires_at']})" if RUNTIME_META["expires_at"] else ""
    lan_msg = f" | LAN {RUNTIME_META['lan_url']}" if RUNTIME_META["lan_url"] else ""
    print(f"SewProof Studio listening on http://{args.host}:{bound_port}{lan_msg}{exp_msg}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        if timer is not None:
            timer.cancel()
        server.server_close()


if __name__ == "__main__":
    main()
