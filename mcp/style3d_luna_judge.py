#!/usr/bin/env python3
"""Pure Converged Luna Decisions Garment QA Judge & 9-Bucket Blame Router (stdlib-only).

Runs 100% on `openai/gpt-6-luna-decisions` (zero external VLM dependency at runtime)
using the Iter-3 converged rubric, non-overlapping 9-bucket 6-Way Blame definitions,
and multi-predicate atomic decision graph produced by the offline LLM + Luna loop:
  - Evaluates 4 parallel predicates (`is_defective` + 3 specialized 6-Way atomic
    predicates) plus 10-way root-cause choice in a single zero-output-token API call.
  - High-confidence band (`p >= gray_high` or `p <= gray_low`) auto-decides PASS/FAIL.
  - Gray-zone (`gray_low < p < gray_high`), predicate refusal, optional Sensor-vs-Vision
    disagreement, or `L1 specs_and_construction_parse` flags `hitl_required=True` for
    human patternmaker review.
"""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
from typing import Any, Callable, Dict, List, Optional, Sequence
import threading
from urllib.error import HTTPError as _UrllibHTTPError, URLError as _UrllibURLError
from urllib.request import Request, urlopen

try:
    import requests as _requests
except ImportError:
    _requests = None

_HTTP_SESSION_LOCK = threading.Lock()
_HTTP_SESSION: Any = None


def _get_http_session() -> Any:
    """Process-wide persistent HTTPS keep-alive pool reused across requests and worker threads."""
    global _HTTP_SESSION
    if _requests is None:
        return None
    if _HTTP_SESSION is None:
        with _HTTP_SESSION_LOCK:
            if _HTTP_SESSION is None:
                sess = _requests.Session()
                adapter = _requests.adapters.HTTPAdapter(pool_connections=16, pool_maxsize=16)
                sess.mount("https://", adapter)
                sess.mount("http://", adapter)
                _HTTP_SESSION = sess
    return _HTTP_SESSION


def reset_http_session() -> None:
    """No-op for shared pool: urllib3 automatically discards individual failed sockets safely."""
    return None

DEFAULT_GATEWAY_BASE_URL = os.environ.get("VERCEL_AI_GATEWAY_BASE_URL") or os.environ.get("AI_GATEWAY_BASE_URL") or "https://ai-gateway.vercel.sh"
DEFAULT_LUNA_MODEL = "openai/gpt-6-luna-decisions"
DEFAULT_GRAY_LOW = 0.25
DEFAULT_GRAY_HIGH = 0.75

# Visual-first QA rubric aligned with CLO3D/Style3D native physical maps + 3-state visual decision
# (single source of truth: mcp/clo_map_reference_bands.json; NO hardcoded numeric auto-fail gates).
CONVERGED_QA_RUBRIC = (
    "Judge visually across comparable poses, fabric classes, and intended garment construction. "
    "Treat physical maps (Pressure 0-5 kPa with 4.30 kPa capillary anchor, fabric-adaptive Fit Map 80%/100%, "
    "Stress 0-100 kPa, Strain 100-120%) and 2D/3D telemetry strictly as advisory X-ray lenses — NEVER apply "
    "rigid hardcoded numeric cutoffs as automatic FAIL gates. "
    "Distinguish three visual decisions on every visible map hotspot or fold: "
    "(1) INTENTIONAL_DESIGN (bodycon negative ease, rib neckband/binding recovery, tailored high sleeve cap, "
    "intentional pleats/gathers/flares -> PASS); "
    "(2) AESTHETIC_TRADEOFF_ACCEPTED (localized tension within safe physiological bounds <4.30 kPa that visibly "
    "preserves silhouette beauty -> PASS); "
    "(3) VISUAL_DEFECT_FIX (visibly distorted drape, structural Design-vs-Pattern mismatch, unwearable constriction, "
    "or physical simulation failure -> FAIL). "
    "Hard physical blockers remain: mesh/file corruption, zero-length/reversed/wrap-around seams, inter-panel "
    "crossings (>0) or visible 3D slot offset collision defects, gross avatar poke-through, or unconverged cloth. "
    "Six-way tie-break among visually confirmed defects: "
    "1 diagnostic blind spot / broken check; 2 seam topology/matching; 3 arrangement/collision; "
    "4 construction/spec; 5 localized pattern geometry (armhole/sleeve, neckline/collar/strap, torso/hem); "
    "6 fabric physics before surface lookdev. Prefer demonstrated causes over downstream symptoms; "
    "PASS when no material visual or physical defect is supported."
)

# Official Iter-3 converged 9 root-cause buckets + clean_pass ordered by 6-Way Blame Fix Priority.
BUCKET_METADATA: Dict[str, Dict[str, Any]] = {
    "clean_pass": {
        "fix_priority": "P0_PASS",
        "six_way_layer": "PASS",
        "hitl_required": False,
        "recommended_mcp_tools": [],
        "recommended_action": "QA passed cleanly; no structural or visual patch required.",
        "description": (
            "Available evidence shows intended construction, fit, drape, and appearance, "
            "with no supported material defect or blocking diagnostic failure."
        ),
    },
    "verify_gate_and_diagnostics": {
        "fix_priority": "P1",
        "six_way_layer": "L7",
        "hitl_required": False,
        "recommended_mcp_tools": [
            "verify_2d_pattern_truing_and_construction",
            "verify_2d_pattern_ease_against_avatar",
            "analyze_3d_strain_and_wrinkle_regions",
        ],
        "recommended_action": (
            "Invalidate this QA verdict and fix the diagnostic/gate blind spot first "
            "(check armhole_count=0 on whole-piece patterns, *U0 piece naming collisions, "
            "empty landmarks, or A-pose outer-arm masking) before editing pattern geometry."
        ),
        "description": (
            "A demonstrated verification fault causes a false alarm or invalidates a required "
            "check: pose-sensitive false ripple alarm, zero detected armholes where expected, "
            "empty required landmarks, or anonymous piece identifier overwrite."
        ),
    },
    "seaming_topology_and_matching": {
        "fix_priority": "P2",
        "six_way_layer": "L3",
        "hitl_required": False,
        "recommended_mcp_tools": ["verify_seaming_and_arrangement", "patch_seam_reverse"],
        "recommended_action": (
            "Fix stitch connectivity, seam orientation, overlay-layer conflicts, and paired "
            "seam lengths within 1% before adjusting 2D pattern shapes or fabric physics."
        ),
        "description": (
            "Incorrect stitch connectivity, direction, registration, or paired stitch-path "
            "length causes detachment, reversal, wraparound, or puckering along the join, "
            "including at collar-to-neckline attachments."
        ),
    },
    "arrangement_3d_pose_and_collision": {
        "fix_priority": "P3",
        "six_way_layer": "L4",
        "hitl_required": False,
        "recommended_mcp_tools": [
            "verify_seaming_and_arrangement",
            "patch_arrange_slot",
            "render_3d_curvature_map",
        ],
        "recommended_action": (
            "Verify target avatar (.savt) matches spec and adjust 3D arrangement radial Z, "
            "vertical Y, and overlay layer offsets to clear crossings, penetration, and ridges."
        ),
        "description": (
            "3D placement/slot/collision fault: visible avatar penetration, inter-panel cloth crossings "
            "(reduced by shifting panel slot), wrong loaded avatar, or localized 3D seam ridges "
            "visibly caused by radial Z / vertical Y slot misalignment."
        ),
    },
    "specs_and_construction_parse": {
        "fix_priority": "P4",
        "six_way_layer": "L1",
        "hitl_required": True,
        "recommended_mcp_tools": [
            "create_design_spec",
            "confirm_design_spec",
            "capture_design_comparison",
        ],
        "recommended_action": (
            "Pause automated pattern edits and route to patternmaker HITL confirmation for "
            "panel count, split vs continuous seams, missing trims/lace, and target V-neck depth."
        ),
        "description": (
            "The built garment omits or misinterprets a required construction feature, panel "
            "layout, silhouette, or trim component; the defect is in what was built, not how "
            "a present component drapes or renders."
        ),
    },
    "pattern_armhole_sleeve_and_truing": {
        "fix_priority": "P5A",
        "six_way_layer": "L2A",
        "hitl_required": False,
        "recommended_mcp_tools": [
            "verify_2d_pattern_truing_and_construction",
            "prepare_style3d_revision",
        ],
        "recommended_action": (
            "True 2D armhole/leg cubic Beziers for smooth curvature, balance ergonomic shoulder slope, "
            "and tune sleeve-cap height/ease to the intended formal vs casual silhouette."
        ),
        "description": (
            "Visually confirmed 2D armhole/sleeve/shoulder CAD geometry defect (excluding intentional "
            "tailored caps, drop-shoulder ease, or gusset folds): unintended armpit bunching, "
            "sleeve-cap puckering, shoulder distortion, or sharp armhole kinks."
        ),
    },
    "pattern_neckline_collar_and_strap": {
        "fix_priority": "P5B",
        "six_way_layer": "L2B",
        "hitl_required": False,
        "recommended_mcp_tools": [
            "verify_2d_pattern_truing_and_construction",
            "prepare_style3d_revision",
        ],
        "recommended_action": (
            "Adjust wide boat/off-shoulder openings or shift strap anchors onto the shoulder support "
            "zone only when visual review confirms unintended slippage, and balance collar/binding length."
        ),
        "description": (
            "Local 2D neckline, collar, binding, or strap shape causes gaping, stacking, "
            "rolling, or slippage despite a correctly matched and registered attachment."
        ),
    },
    "pattern_torso_ease_and_hem_shaping": {
        "fix_priority": "P5C",
        "six_way_layer": "L2C",
        "hitl_required": False,
        "recommended_mcp_tools": [
            "verify_2d_pattern_ease_against_avatar",
            "analyze_3d_strain_and_wrinkle_regions",
            "prepare_style3d_revision",
        ],
        "recommended_action": (
            "Increase torso/back ease on red-strain panels, remove conflicting bust darts on loose "
            "draped silhouettes, and add Big-C/Big-U hem recovery drop for ruched center fronts."
        ),
        "description": (
            "Inadequate torso ease or incorrect body-panel or hem geometry causes localized body "
            "tension, waist drag, unintended front hem hike, or asymmetric flare."
        ),
    },
    "fabric_physics_ruching_and_solver": {
        "fix_priority": "P6",
        "six_way_layer": "L5",
        "hitl_required": False,
        "recommended_mcp_tools": [
            "verify_fabric_physics_anisotropy",
            "verify_ruching_pleats",
            "patch_edge_elastic_and_shirring",
            "patch_fabric_bending_physics",
            "patch_panel_mesh_density",
        ],
        "recommended_action": (
            "Calibrate fabric GSM/warp-weft anisotropy presets, tune cuff/ruching bending stiffness "
            "and elastic contraction, and reduce excessive mesh density / degenerate triangles."
        ),
        "description": (
            "Fabric parameters, gathering settings, or solver behavior cause incorrect drape, "
            "deficient pleats in an implemented gather, excessive contact pressure, "
            "non-convergence, or timeout."
        ),
    },
    "surface_material_color_and_graphics": {
        "fix_priority": "P7",
        "six_way_layer": "L6",
        "hitl_required": False,
        "recommended_mcp_tools": ["capture_design_comparison"],
        "recommended_action": (
            "After structural fit passes, calibrate LUT color/sheer opacity, snap hardware/eyelet "
            "overlays to mesh normal, and run save-reload visual verification against edge drift."
        ),
        "description": (
            "An existing garment component has a color, opacity, shader, UV, graphic, or render "
            "error, or a decorative surface asset is visibly misregistered."
        ),
    },
}

JUDGE_CHOICES: List[Dict[str, str]] = [
    {"value": key, "description": meta["description"]}
    for key, meta in BUCKET_METADATA.items()
]
VALID_BUCKETS = set(BUCKET_METADATA.keys())

_ATOMIC_PREDICATE_SPECS = [
    (
        "p_gate_or_seam_or_arrange",
        "Is there a physical/diagnostic blocker: broken verification check (armhole_count=0/*U0), "
        "seam topology crash (reversed/twisted/wrap-around/zero-length or unintended structural mismatch), "
        "or 3D arrangement fault (inter-panel crossings, visible avatar poke-through, wrong avatar, "
        "or slot Z/Y misalignment causing visible ridges)?",
    ),
    (
        "p_spec_or_pattern",
        "Is there a visually confirmed DesignSpec miss (missing panels/trims/neckline) or unintended "
        "2D pattern defect (VISUAL_DEFECT_FIX: unintended armpit bunching, neckline gaping/flip, "
        "unwearable Fit/Pressure Map constriction, or unintended hem hike — NOT INTENTIONAL_DESIGN "
        "negative ease, rib binding stretch, or tailored sleeve cap tradeoffs)?",
    ),
    (
        "p_fabric_or_surface",
        "Is there a visually confirmed fabric/solver failure (unconverged/exploded cloth, missing "
        "declared gathers/pleats, extreme skin contact pressure >4.30 kPa capillary anchor on non-medical "
        "wear) or visual lookdev failure (clearly off-hue base color, unintended opacity hole, "
        "floating hardware/graphic)?",
    ),
]

_LEAKY_TELEMETRY_KEYS = {
    "primary_blame",
    "blame",
    "blame_ranking",
    "overall_pass",
    "verdict",
    "final_verdict",
    "badge_text",
    "rationale",
    "action",
    "recommended_action",
    "fix_priority_order",
    "fix_order_rule",
    "findings",
    "summary",
    "symptom",
    "evidence",
    "gt_fail",
    "gt_bucket",
    "pass",
}


def resolve_gateway_api_key(auth_file: Optional[str] = None) -> str:
    """Resolve Vercel AI Gateway bearer key without ever logging or exposing it."""
    env_key = (
        os.environ.get("VERCEL_AI_GATEWAY_API_KEY", "").strip()
        or os.environ.get("AI_GATEWAY_API_KEY", "").strip()
    )
    if env_key:
        return env_key
    auth_path = Path(auth_file) if auth_file else Path.home() / ".pi" / "agent" / "auth.json"
    if auth_path.is_file():
        data = json.loads(auth_path.read_text(encoding="utf-8"))
        gw = data.get("vercel-ai-gateway")
        if isinstance(gw, str) and gw.strip():
            return gw.strip()
        if isinstance(gw, dict):
            for field in ("key", "apiKey", "token"):
                val = gw.get(field)
                if isinstance(val, str) and val.strip():
                    return val.strip()
    raise RuntimeError(
        "Vercel AI Gateway API key not found. Set VERCEL_AI_GATEWAY_API_KEY or configure "
        "vercel-ai-gateway in ~/.pi/agent/auth.json."
    )


def _flatten_numeric_scalars(obj: Any, prefix: str = "", out: Optional[List[str]] = None) -> List[str]:
    """Recursively flatten leak-free scalar telemetry readings from nested audit dicts."""
    if out is None:
        out = []
    if len(out) >= 40:
        return out
    if isinstance(obj, dict):
        for k, v in obj.items():
            kl = str(k).strip().lower()
            if kl in _LEAKY_TELEMETRY_KEYS:
                continue
            key_path = f"{prefix}.{k}" if prefix else str(k)
            if isinstance(v, (bool, int, float)):
                out.append(f"{key_path}={v}")
            elif isinstance(v, str) and len(v) <= 48 and not any(w in v.lower() for w in ("fail", "pass", "blame")):
                out.append(f"{key_path}={v}")
            elif isinstance(v, dict):
                _flatten_numeric_scalars(v, key_path, out)
    return out


def extract_raw_telemetry(
    telemetry: Any = None,
    audit_json_path: Optional[str] = None,
) -> str:
    """Build a compact, leak-free raw sensor telemetry string."""
    parts: List[str] = []
    if isinstance(telemetry, str) and telemetry.strip():
        parts.append(telemetry.strip())
    elif isinstance(telemetry, dict):
        parts.extend(_flatten_numeric_scalars(telemetry))
    if audit_json_path:
        p = Path(audit_json_path)
        if not p.is_file():
            raise FileNotFoundError(f"auditJsonPath not found: {audit_json_path}")
        loaded = json.loads(p.read_text(encoding="utf-8"))
        parts.extend(_flatten_numeric_scalars(loaded))
    return "; ".join(parts)


def load_image_as_data_uri(image_path: str, max_dim: int = 560) -> str:
    """Read local PNG/JPEG/WEBP image and return a compact base64 data URI."""
    p = Path(image_path)
    if not p.is_file():
        raise FileNotFoundError(f"imagePath not found: {image_path}")
    if shutil.which("sips") and max_dim > 0:
        with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tf:
            tmp_out = tf.name
        try:
            proc = subprocess.run(
                ["sips", "-s", "format", "jpeg", "-s", "formatOptions", "80", "-Z", str(max_dim), str(p), "--out", tmp_out],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )
            if proc.returncode == 0 and os.path.exists(tmp_out) and os.path.getsize(tmp_out) > 0:
                raw = Path(tmp_out).read_bytes()
                return "data:image/jpeg;base64," + base64.b64encode(raw).decode("ascii")
        finally:
            if os.path.exists(tmp_out):
                os.unlink(tmp_out)

    raw = p.read_bytes()
    ext = p.suffix.lower()
    mime = "image/png" if ext == ".png" else ("image/webp" if ext == ".webp" else "image/jpeg")
    return f"data:{mime};base64," + base64.b64encode(raw).decode("ascii")


def _default_http_post_json(url: str, payload: Dict[str, Any], api_key: str, timeout_s: float = 15.0) -> Dict[str, Any]:
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    sess = _get_http_session()
    if sess is not None:
        connect_t = min(1.8, max(1.0, float(timeout_s) * 0.25))
        read_t = max(4.0, float(timeout_s))
        try:
            resp = sess.post(url, json=payload, headers=headers, timeout=(connect_t, read_t))
        except _requests.exceptions.RequestException as exc:
            raise _UrllibURLError(str(exc)) from exc
        if resp.status_code >= 400:
            raise _UrllibHTTPError(url, resp.status_code, resp.reason or "HTTP Error", hdrs=None, fp=None)
        return resp.json()

    req = Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
    )
    with urlopen(req, timeout=timeout_s) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _call_luna_decision_graph(
    *,
    prompt_text: str,
    image_data_uris: Sequence[str],
    api_key: str,
    include_atomic_predicates: bool = True,
    model: str = DEFAULT_LUNA_MODEL,
    gateway_base_url: str = DEFAULT_GATEWAY_BASE_URL,
    http_post_fn: Callable[[str, Dict[str, Any], str, float], Dict[str, Any]] = _default_http_post_json,
    timeout_s: float = 60.0,
) -> Dict[str, Any]:
    if image_data_uris:
        content: List[Dict[str, Any]] = [{"type": "input_text", "text": prompt_text}]
        for uri in image_data_uris:
            content.append({"type": "input_image", "image_url": uri})
        inp: Any = [{"role": "user", "content": content}]
    else:
        inp = prompt_text

    questions: List[Dict[str, Any]] = [
        {
            "name": "is_defective",
            "type": "predicate",
            "instructions": (
                "Based on the QA redlines and visual evidence, does this garment or its "
                "diagnostic gate have a FAIL defect?"
            ),
        },
        {
            "name": "root_cause",
            "type": "choice",
            "instructions": (
                "Select the single primary root-cause bucket per 6-Way Blame boundaries, "
                "or clean_pass if ALL redlines pass."
            ),
            "choices": JUDGE_CHOICES,
        },
    ]
    if include_atomic_predicates:
        for pname, pinst in _ATOMIC_PREDICATE_SPECS:
            questions.append({"name": pname, "type": "predicate", "instructions": pinst})

    payload = {"model": model, "input": inp, "questions": questions}
    t0 = time.time()
    body = http_post_fn(f"{gateway_base_url.rstrip('/')}/v1/decisions", payload, api_key, timeout_s)
    dt = time.time() - t0
    ans = {a["name"]: a for a in body.get("answers", [])}
    gw_meta = (body.get("provider_metadata") or {}).get("gateway") or {}

    pred_ans = ans.get("is_defective") or {}
    p_main = pred_ans.get("probability") if pred_ans.get("type") == "predicate" else None
    atomic_probs: Dict[str, Optional[float]] = {}
    if include_atomic_predicates:
        for pname, _ in _ATOMIC_PREDICATE_SPECS:
            a = ans.get(pname) or {}
            atomic_probs[pname] = a.get("probability") if a.get("type") == "predicate" else None
        valid_ps = [x for x in [p_main, *atomic_probs.values()] if x is not None]
        p_eff = max(valid_ps) if valid_ps else None
    else:
        p_eff = p_main

    rc_ans = ans.get("root_cause") or {}
    return {
        "model": body.get("model", model),
        "elapsed_s": round(dt, 3),
        "input_tokens": int((body.get("usage") or {}).get("input_tokens") or 0),
        "cost_usd": float(gw_meta.get("cost") or 0.0),
        "fail_probability_raw": p_main,
        "fail_probability": p_eff,
        "atomic_predicates": atomic_probs,
        "predicate_refused": p_eff is None,
        "root_cause": rc_ans.get("choice") if rc_ans.get("type") == "choice" else "REFUSAL",
        "bucket_confidence": float(
            rc_ans.get("confidence", rc_ans.get("probability", 0.0)) or 0.0
        ) if rc_ans.get("type") == "choice" else 0.0,
    }


def judge_garment_with_luna(
    *,
    image_paths: Sequence[str] = (),
    telemetry: Any = None,
    audit_json_path: Optional[str] = None,
    engine: Optional[str] = None,
    gray_low: float = DEFAULT_GRAY_LOW,
    gray_high: float = DEFAULT_GRAY_HIGH,
    use_atomic_graph: bool = True,
    cross_check_vision_only: bool = False,
    luna_model: str = DEFAULT_LUNA_MODEL,
    gateway_base_url: str = DEFAULT_GATEWAY_BASE_URL,
    auth_file: Optional[str] = None,
    http_post_fn: Callable[[str, Dict[str, Any], str, float], Dict[str, Any]] = _default_http_post_json,
) -> Dict[str, Any]:
    """Run the pure Iter-3 converged Luna Decision Graph QA judge (zero external VLM)."""
    t_start = time.time()
    telemetry_text = extract_raw_telemetry(telemetry=telemetry, audit_json_path=audit_json_path)
    image_uris = [load_image_as_data_uri(p) for p in image_paths if p]
    if not image_uris and not telemetry_text:
        raise ValueError("Provide at least one of imagePath/imagePaths, telemetry, or auditJsonPath.")

    api_key = resolve_gateway_api_key(auth_file=auth_file)
    total_cost = 0.0

    if image_uris and telemetry_text:
        prompt_text = CONVERGED_QA_RUBRIC + "\nRaw sensor telemetry: " + telemetry_text
        mode = "vision_plus_telemetry_atomic" if use_atomic_graph else "vision_plus_telemetry"
    elif image_uris:
        prompt_text = CONVERGED_QA_RUBRIC + "\nInspect ONLY the attached garment render or diagnostic chart."
        mode = "vision_only"
    else:
        prompt_text = CONVERGED_QA_RUBRIC + "\nRaw sensor telemetry (no image): " + telemetry_text
        mode = "telemetry_only_atomic" if use_atomic_graph else "telemetry_only"

    luna_res = _call_luna_decision_graph(
        prompt_text=prompt_text,
        image_data_uris=image_uris,
        api_key=api_key,
        include_atomic_predicates=bool(use_atomic_graph and telemetry_text),
        model=luna_model,
        gateway_base_url=gateway_base_url,
        http_post_fn=http_post_fn,
    )
    total_cost += luna_res["cost_usd"]

    p_eff = luna_res["fail_probability"]
    hitl_reasons: List[str] = []
    if p_eff is None or luna_res["predicate_refused"]:
        hitl_reasons.append("luna_predicate_refusal")
    elif gray_low < p_eff < gray_high:
        hitl_reasons.append("gray_zone_probability")

    # Optional Vision-Only cross-check to catch blind L7 sensors (telemetry says PASS while pixels scream FAIL).
    vision_probe: Optional[Dict[str, Any]] = None
    sensor_vs_vision_disagreement = False
    if cross_check_vision_only and image_uris and telemetry_text and p_eff is not None and p_eff <= gray_low:
        vision_probe = _call_luna_decision_graph(
            prompt_text=(
                "Inspect ONLY the attached garment image(s) for severe visible structural defects "
                "(torn seams, severe clipping, major silhouette mismatch, or FAIL audit charts)."
            ),
            image_data_uris=image_uris,
            api_key=api_key,
            include_atomic_predicates=False,
            model=luna_model,
            gateway_base_url=gateway_base_url,
            http_post_fn=http_post_fn,
        )
        total_cost += vision_probe["cost_usd"]
        pv = vision_probe["fail_probability"]
        if pv is not None and pv >= 0.85:
            sensor_vs_vision_disagreement = True
            hitl_reasons.append("sensor_vs_vision_disagreement")

    if sensor_vs_vision_disagreement:
        verdict = "NEEDS_REVIEW"
        final_bucket = "verify_gate_and_diagnostics"
        final_conf = vision_probe["bucket_confidence"] if vision_probe else 0.0
    elif p_eff is None:
        verdict = "NEEDS_REVIEW"
        final_bucket = luna_res["root_cause"] if luna_res["root_cause"] in VALID_BUCKETS else "verify_gate_and_diagnostics"
        final_conf = luna_res["bucket_confidence"]
    elif p_eff >= 0.5:
        if luna_res["root_cause"] == "clean_pass":
            verdict = "NEEDS_REVIEW"
            if "predicate_vs_choice_disagreement" not in hitl_reasons:
                hitl_reasons.append("predicate_vs_choice_disagreement")
            ap = luna_res.get("atomic_predicates") or {}
            best_atom = max(
                ((k, v) for k, v in ap.items() if isinstance(v, (int, float))),
                key=lambda kv: kv[1],
                default=("", 0.0),
            )[0]
            if best_atom == "p_spec_or_pattern":
                final_bucket = "pattern_torso_ease_and_hem_shaping"
            elif best_atom == "p_fabric_or_surface":
                final_bucket = "surface_material_color_and_graphics"
            else:
                final_bucket = "verify_gate_and_diagnostics"
            final_conf = luna_res["bucket_confidence"]
        else:
            verdict = "FAIL"
            final_bucket = luna_res["root_cause"] if luna_res["root_cause"] in VALID_BUCKETS else "verify_gate_and_diagnostics"
            final_conf = luna_res["bucket_confidence"]
    else:
        verdict = "PASS"
        final_bucket = "clean_pass"
        final_conf = round(1.0 - p_eff, 4)

    meta = BUCKET_METADATA.get(final_bucket, BUCKET_METADATA["verify_gate_and_diagnostics"])
    if meta["hitl_required"] and "specs_hitl_mandatory" not in hitl_reasons:
        hitl_reasons.append("specs_hitl_mandatory")
    hitl_required = bool(hitl_reasons)

    suggested_fix_queries: Dict[str, Any] = {}
    agent_feedback: Dict[str, Any] = {}
    rec_tools = list(meta["recommended_mcp_tools"])
    if final_bucket != "clean_pass" and "search_garment_fix_knowledge" not in rec_tools:
        rec_tools.append("search_garment_fix_knowledge")

    if final_bucket != "clean_pass":
        try:
            try:
                from mcp.garment_fix_kb import build_agent_feedback_packet, build_suggested_fix_queries
            except ImportError:
                from garment_fix_kb import build_agent_feedback_packet, build_suggested_fix_queries
            suggested_fix_queries = build_suggested_fix_queries(final_bucket, engine=engine)
            agent_feedback = build_agent_feedback_packet(
                bucket=final_bucket,
                engine=engine,
                verdict=verdict,
                fail_probability=None if p_eff is None else round(float(p_eff), 4),
                bucket_confidence=round(float(final_conf), 4),
                hitl_required=hitl_required,
                recommended_mcp_tools=rec_tools,
            )
        except Exception:
            suggested_fix_queries = {}
            agent_feedback = {}

    return {
        "verdict": verdict,
        "fail_probability": None if p_eff is None else round(float(p_eff), 4),
        "primary_bucket": final_bucket,
        "bucket_confidence": round(float(final_conf), 4),
        "fix_priority": meta["fix_priority"],
        "six_way_layer": meta["six_way_layer"],
        "hitl_required": hitl_required,
        "hitl_reasons": hitl_reasons,
        "recommended_mcp_tools": rec_tools,
        "recommended_action": meta["recommended_action"],
        "agent_feedback": agent_feedback,
        "suggested_fix_queries": suggested_fix_queries,
        "judge_engine": "pure_luna_iter3_atomic_graph",
        "mode": mode,
        "sensor_vs_vision_disagreement": sensor_vs_vision_disagreement,
        "gray_band": [gray_low, gray_high],
        "cost_usd_total": round(total_cost, 6),
        "elapsed_s": round(time.time() - t_start, 3),
        "luna_decision": luna_res,
        "vision_only_probe": vision_probe,
    }


LUNA_JUDGE_MCP_TOOLS: List[Dict[str, Any]] = [
    {
        "name": "judge_garment_with_luna",
        "description": "Pure Luna QA judge & 9-bucket blame.",
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": True,
        },
        "inputSchema": {
            "type": "object",
            "properties": {
                "imagePath": {"type": "string"},
                "telemetry": {"type": ["string", "object"]},
                "options": {"type": "object"},
            },
        },
    }
]


def tool_judge_garment_with_luna(args: Dict[str, Any]) -> Dict[str, Any]:
    """MCP dispatch entrypoint for `judge_garment_with_luna`."""
    opts = args.get("options") if isinstance(args.get("options"), dict) else {}
    merged = {**opts, **args}
    paths: List[str] = []
    if merged.get("imagePath"):
        paths.append(str(merged["imagePath"]))
    if isinstance(merged.get("imagePaths"), list):
        paths.extend(str(p) for p in merged["imagePaths"] if p)
    return judge_garment_with_luna(
        image_paths=paths,
        telemetry=merged.get("telemetry"),
        audit_json_path=merged.get("auditJsonPath"),
        engine=merged.get("engine"),
        gray_low=float(merged.get("grayLow", DEFAULT_GRAY_LOW)),
        gray_high=float(merged.get("grayHigh", DEFAULT_GRAY_HIGH)),
        use_atomic_graph=bool(merged.get("useAtomicGraph", True)),
        cross_check_vision_only=bool(merged.get("crossCheckVisionOnly", False)),
        luna_model=str(merged.get("lunaModel", DEFAULT_LUNA_MODEL)),
    )
