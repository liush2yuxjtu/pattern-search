#!/usr/bin/env python3
"""V4.0 3-Source Expert V1.0 Luna-Decisions Extractor & Strict High-Confidence Gate.

Covers all 3 canonical tag pillars with explicit provenance:
  1. statistical_jev (统计演化) — 32 evolved LLM + JEV (luna-decision) tags
  2. expert_v1       (专家规范) — 235 official 女装款式识别规范 V1.0 tags
  3. clo3d_pitfall   (踩坑避坑) — 11 CLO3D 2D drafting failure-rule buckets

Strict Agent High-Confidence Gate:
  - Single-choice / nested tags require confidence >= choice_min_prob AND margin >= choice_min_margin.
  - Nested L2 failure with L1 pass emits ONLY L1 (L1_fallback) and strictly omits L2.
  - Multi-option predicates require confidence >= pred_min_prob.
  - CLO3D pitfall risk buckets require confidence >= risk_min_prob.
  - Archive/DXF-only expert tags are NEVER guessed from external photos; emitted ONLY from verified
    corpus archive/DXF facts when query_spu is known.
  - Medium/low-confidence candidates are NEVER returned (only integer omitted_medium_low_count).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import os
ROOT = Path(__file__).resolve().parents[1]
_DATA_DIR_ENV = os.environ.get("PATTERN_SEARCH_DATA_DIR", "").strip()
DEFAULT_DATA_DIR = (
    (Path(_DATA_DIR_ENV).expanduser() if Path(_DATA_DIR_ENV).expanduser().is_absolute() else (ROOT / _DATA_DIR_ENV).resolve())
    if _DATA_DIR_ENV
    else (ROOT / "datasets/qsn-tops-benchmark-v2")
)
DEFAULT_V4_FULL_CATALOG = DEFAULT_DATA_DIR / "v4_full_tag_catalog.json"

CONFIDENCE_GATE_PROFILES: dict[str, dict[str, float]] = {
    "G1_relaxed": {
        "choice_min_prob": 0.70,
        "choice_min_margin": 0.25,
        "pred_min_prob": 0.75,
        "risk_min_prob": 0.70,
    },
    "G2_balanced_strict": {
        "choice_min_prob": 0.80,
        "choice_min_margin": 0.35,
        "pred_min_prob": 0.82,
        "risk_min_prob": 0.78,
    },
    "G3_strict": {
        "choice_min_prob": 0.85,
        "choice_min_margin": 0.45,
        "pred_min_prob": 0.88,
        "risk_min_prob": 0.85,
    },
    "G4_extreme": {
        "choice_min_prob": 0.90,
        "choice_min_margin": 0.60,
        "pred_min_prob": 0.92,
        "risk_min_prob": 0.90,
    },
}

DEFAULT_CONFIDENCE_PROFILE = "G2_balanced_strict"

SOURCE_PILLAR_META: dict[str, dict[str, str]] = {
    "statistical_jev": {
        "pillar_id": "statistical_jev",
        "label_zh": "统计演化",
        "full_label_zh": "LLM + JEV (luna-decision) 闭环统计学标签",
        "badge_zh": "统计",
    },
    "expert_v1": {
        "pillar_id": "expert_v1",
        "label_zh": "专家规范",
        "full_label_zh": "《女装款式识别规范 V1.0》专家知识全量标签",
        "badge_zh": "专家",
    },
    "clo3d_pitfall": {
        "pillar_id": "clo3d_pitfall",
        "label_zh": "踩坑避坑",
        "full_label_zh": "Agent + CLO3D 真实踩坑规则均衡标签",
        "badge_zh": "避坑",
    },
}

_CATALOG_CACHE: dict[str, dict] = {}


def load_v4_full_catalog(path: str | Path = DEFAULT_V4_FULL_CATALOG) -> dict:
    p = Path(path).resolve()
    key = str(p)
    if key in _CATALOG_CACHE:
        return _CATALOG_CACHE[key]
    if not p.is_file():
        return {}
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(raw, dict) and isinstance(raw.get("axes"), list):
            _CATALOG_CACHE[key] = raw
            return raw
    except (OSError, ValueError):
        pass
    return {}


def resolve_gate_profile(profile_name: str | None) -> tuple[str, dict[str, float]]:
    name = (profile_name or DEFAULT_CONFIDENCE_PROFILE).strip()
    if name not in CONFIDENCE_GATE_PROFILES:
        valid = ", ".join(sorted(CONFIDENCE_GATE_PROFILES))
        raise ValueError(f"Unknown confidence_profile '{name}'. Allowed: {valid}")
    return name, dict(CONFIDENCE_GATE_PROFILES[name])


# ---------------------------------------------------------------------------
# Official V1.0 Hierarchical Question Definitions (Stage 2 Luna-Decisions)
# ---------------------------------------------------------------------------

EXP_CAT_L1_OPTIONS = [
    ("cat_knit_top", "针织上装（T恤/POLO/卫衣/毛衫/背心）", "Knitted women's top: tee, polo, sweatshirt, knit sweater, tank/cami"),
    ("cat_woven_shirt", "女式衬衫（梭织衬衫/罩衫）", "Woven women's shirt or blouse with shirt construction"),
    ("cat_outerwear", "外套夹克西装大衣羽绒", "Outerwear: jacket, blazer, coat, trench, puffer, windbreaker, vest"),
    ("cat_pants", "裤装（长裤/短裤/牛仔裤/运动裤）", "Lower-body pants, trousers, jeans, shorts, leggings"),
    ("cat_skirt", "半身裙（直筒/A字/百褶/伞裙/鱼尾裙）", "Separate lower-body skirt"),
    ("cat_dress", "连衣裙与连体装", "One-piece dress, shirt dress, slip dress, jumpsuit, overalls"),
    ("cat_special", "内衣泳衣礼服婚纱旗袍", "Intimates, bra, shapewear, evening gown, wedding dress, qipao"),
]

EXP_CAT_L2_BY_L1: dict[str, list[tuple[str, str, str]]] = {
    "cat_knit_top": [
        ("exp_cat_C001", "T恤", "Knit T-shirt, jersey tee, casual knit pullover top"),
        ("exp_cat_C002", "POLO衫", "Polo shirt with turn-down collar and short front button placket"),
        ("exp_cat_C003", "卫衣", "Sweatshirt or hoodie in heavy French terry/fleece"),
        ("exp_cat_C004", "毛衫", "Sweater knit, coarse/medium rib knit pullover or cardigan"),
        ("exp_cat_C005", "背心/吊带", "Sleeveless tank top, camisole, or halter vest top"),
        ("exp_cat_C006", "针织披肩", "Knit shawl, shrug, or bolero wrap"),
    ],
    "cat_woven_shirt": [
        ("exp_cat_C007", "女式衬衫", "Woven blouse or collared shirt"),
    ],
    "cat_outerwear": [
        ("exp_cat_C008", "女式外套", "General women's outer jacket/coat"),
        ("exp_cat_C011", "女式西装", "Tailored women's blazer or suit jacket"),
        ("exp_cat_C013", "梭织夹克", "Woven zip/snap casual jacket or bomber"),
        ("exp_cat_C014", "牛仔夹克", "Denim trucker jacket"),
        ("exp_cat_C017", "大衣", "Long tailored wool/heavy coat"),
        ("exp_cat_C018", "风衣", "Trench coat with lapel/storm flap"),
        ("exp_cat_C019", "羽绒服", "Quilted down puffer jacket"),
    ],
    "cat_dress": [
        ("exp_cat_C045", "梭织连衣裙", "Woven one-piece dress"),
        ("exp_cat_C046", "衬衫裙", "Shirt dress with front placket and collar"),
        ("exp_cat_C047", "吊带连衣裙", "Spaghetti-strap slip dress"),
        ("exp_cat_C048", "针织连衣裙", "Knit jersey or sweater dress"),
        ("exp_cat_C050", "连体裤", "One-piece jumpsuit"),
    ],
}

EXP_NECK_L1_OPTIONS = [
    ("neck_open", "无领开口类（圆/V/方/船/一字/U/心形）", "Collarless open neckline: crew, V, square, boat, off-shoulder, U, sweetheart"),
    ("neck_stand", "立领类（小立领/中式立领/衬衫立领/圆立领）", "Stand, mock, Mandarin, funnel, or band collar rising vertically"),
    ("neck_flat_turn", "翻平领类（衬衫领/彼得潘/古巴/娃娃/海军/荷叶领）", "Turn-down shirt collar, Peter Pan, Cuban camp, sailor, or flat ruffle collar"),
    ("neck_lapel_polo", "驳领与POLO领类（西装驳领/POLO领/风衣翻领）", "Notched/peaked/shawl lapel, POLO collar, or trench lapel"),
    ("neck_integrated", "连身领类（连身荡领/连立领/连帽领）", "Integrated cut-on cowl/draped neck, cut-on stand, or attached hood"),
    ("neck_trim", "装饰领类（蕾丝领/木耳边领/系带领/飘带领）", "Decorative lace collar, lettuce-edge trim collar, bow-tie or scarf collar"),
]

EXP_NECK_L2_BY_L1: dict[str, list[tuple[str, str, str]]] = {
    "neck_open": [
        ("exp_neck_N01", "圆领", "Standard round/crew neck near neck base"),
        ("exp_neck_N02", "V领", "Angular V-shaped front neckline"),
        ("exp_neck_N03", "方领", "Rectangular/square neckline with defined corners"),
        ("exp_neck_N04", "船领", "Wide horizontal boat/bateau neckline resting on shoulders"),
        ("exp_neck_N05", "一字领", "Straight horizontal collarless line sitting on collarbones without dropping off shoulders"),
        ("exp_neck_N06", "露肩一字领", "Off-shoulder Bardot neckline exposing both bare shoulders horizontally"),
        ("exp_neck_N07", "U领", "Deep curved U-shaped scoop neckline"),
        ("exp_neck_N08", "心形领", "Sweetheart neckline with dipped center front bust curve"),
        ("exp_neck_N09", "大圆领", "Wide and deep open round scoop neckline"),
    ],
    "neck_stand": [
        ("exp_neck_N10", "中式立领", "Mandarin stand collar with front-center split"),
        ("exp_neck_N11", "小立领", "Low-to-medium mock/half-high stand collar encircling the neck"),
        ("exp_neck_N12", "衬衫立领", "Shirt band/grandad collar with front button closure"),
        ("exp_neck_N13", "马丁领", "Tall structured funnel/turtleneck stand collar"),
        ("exp_neck_N14", "圆立领", "Soft curved low stand collar"),
    ],
    "neck_flat_turn": [
        ("exp_neck_N15", "衬衫领", "Classic pointed turn-down shirt collar"),
        ("exp_neck_N18", "彼得潘领", "Flat rounded-tip Peter Pan collar"),
        ("exp_neck_N19", "古巴领", "Open flat camp/Cuban notch collar without top button"),
        ("exp_neck_N20", "娃娃领", "Oversized rounded doll collar"),
        ("exp_neck_N21", "海军领", "Square-back flat sailor collar"),
        ("exp_neck_N22", "荷叶边领", "Flounced ruffle collar edge"),
    ],
    "neck_lapel_polo": [
        ("exp_neck_N23", "西装戗驳领", "Peak lapel pointing upward"),
        ("exp_neck_N24", "西装平驳领", "Standard notched suit lapel"),
        ("exp_neck_N25", "西装青果领", "Continuous curved shawl lapel"),
        ("exp_neck_N26", "POLO领", "Knit or woven polo collar with short front placket"),
        ("exp_neck_N27", "风衣翻领", "Wide storm-flap trench lapel"),
    ],
    "neck_integrated": [
        ("exp_neck_N28", "连立领", "Cut-on stand collar extended directly from bodice without neck seam"),
        ("exp_neck_N29", "连身荡领", "Soft draped cowl/waterfall neckline falling in folds at chest"),
        ("exp_neck_N30", "连帽领", "Attached hood rising from neckline"),
    ],
    "neck_trim": [
        ("exp_neck_N31", "蕾丝领", "Lace-trimmed or lace-panel collar"),
        ("exp_neck_N32", "木耳边领", "Lettuce-edge wavy micro-ruffle neckline"),
        ("exp_neck_N33", "系带领", "Tie-neck or bow-tie collar with self-fabric straps"),
        ("exp_neck_N34", "飘带领", "Long flowing scarf/pussy-bow collar"),
    ],
}

EXP_SLV_L1_OPTIONS = [
    ("slv_setin", "装袖类（圆装袖/平装袖/落肩袖/二片袖）", "Set-in sleeve with armhole seam: regular round set-in, flat casual set-in, drop-shoulder, or tailored 2-piece"),
    ("slv_shaped", "造型袖类（泡泡袖/羊腿袖/主教袖/喇叭袖/灯笼袖/荷叶袖）", "Volume or shaped sleeve: puff, leg-of-mutton, bishop, bell/flare, lantern, or flutter/ruffle"),
    ("slv_raglan_cuton", "插肩与连身袖类（插肩袖/连袖/蝙蝠袖/盖肩袖/花瓣袖）", "Raglan diagonal seam, kimono/dolman cut-on, batwing, cap, or tulip/petal sleeve"),
    ("slv_none", "无袖", "Sleeveless garment with no sleeves"),
]

EXP_SLV_L2_BY_L1: dict[str, list[tuple[str, str, str]]] = {
    "slv_setin": [
        ("exp_slv_N01", "圆装袖", "Standard fitted/regular set-in sleeve at natural shoulder with smooth sleeve cap"),
        ("exp_slv_N05", "平装袖", "Flatter casual knit/tee set-in sleeve with lower cap height"),
        ("exp_slv_N06", "落肩袖", "Drop-shoulder sleeve whose armhole seam falls clearly below the natural shoulder tip"),
        ("exp_slv_N02", "二片袖", "Tailored structured two-piece blazer/coat sleeve"),
    ],
    "slv_shaped": [
        ("exp_slv_N07", "泡泡袖", "Puff sleeve gathered at sleeve head (and often hem) for rounded volume"),
        ("exp_slv_N08", "羊腿袖", "Leg-of-mutton sleeve: full/puffed upper arm tapering tight to wrist"),
        ("exp_slv_N09", "主教袖", "Bishop sleeve: smooth upper arm flaring full into a gathered cuff"),
        ("exp_slv_N10", "喇叭袖", "Bell/flared sleeve widening openly toward the cuff"),
        ("exp_slv_N11", "灯笼袖", "Lantern/balloon sleeve with rounded volume gathered at wrist"),
        ("exp_slv_N12", "荷叶袖", "Flutter/ruffle flounce sleeve"),
    ],
    "slv_raglan_cuton": [
        ("exp_slv_N13", "插肩袖", "Raglan sleeve with diagonal seam from neckline to underarm"),
        ("exp_slv_N14", "连袖", "Kimono/dolman cut-on sleeve continuous with bodice"),
        ("exp_slv_N15", "蝙蝠袖", "Wide-underarm batwing sleeve tapering to wrist"),
        ("exp_slv_N16", "落肩连身袖", "Drop-shoulder cut-on extended sleeve"),
        ("exp_slv_N17", "盖肩袖", "Short cap sleeve barely covering top of shoulder"),
        ("exp_slv_N18", "花瓣袖", "Overlapping tulip/petal short sleeve"),
    ],
    "slv_none": [
        ("exp_slv_N19", "无袖", "Sleeveless"),
    ],
}

EXP_FLAT_CHOICE_SPECS: list[dict[str, Any]] = [
    {
        "qname": "exp_sil_top",
        "axis_label_zh": "女装廓形",
        "instructions": "Select the upper-body garment outer silhouette according to official women's silhouette definitions (H/X/A/O/T/Y).",
        "options": [
            ("exp_sil_top_H", "H型顺直", "Straight vertical box/H-line from shoulder to hem with minimal waist shaping"),
            ("exp_sil_top_X", "X型收腰", "Fitted or waist-cinched hourglass/X silhouette following body waist curve"),
            ("exp_sil_top_A", "A型外扩", "Trapeze/A-line flaring wider from bust/waist down to hem"),
            ("exp_sil_top_O", "O型茧形", "Cocoon/egg rounded volume widest at mid-body and curved in at hem"),
            ("exp_sil_top_T", "T型宽肩", "Broad exaggerated/padded shoulder line tapering straight down"),
            ("exp_sil_top_Y", "Y型收摆", "Relaxed/full upper body clearly tapering inward toward a narrower hem/hip"),
        ],
    },
    {
        "qname": "exp_neck_build",
        "axis_label_zh": "领构成",
        "instructions": "Classify the collar piece construction: collarless opening/binding, separate collar stand/leaf piece, or integrated cut-on collar.",
        "options": [
            ("exp_neck_build_none", "无领构成", "Collarless open neckline finished only with flat binding, facing, or rolled hem"),
            ("exp_neck_build_sep", "独立领体", "Separate attached collar piece: stand, turtleneck, shirt collar, lapel, or polo collar"),
            ("exp_neck_build_int", "连身领体", "Integrated cut-on collar/cowl/hood extended directly from bodice pieces"),
        ],
    },
    {
        "qname": "exp_slvlen",
        "axis_label_zh": "V1.0袖长",
        "instructions": "Select the exact V1.0 sleeve length tier (or sleeveless).",
        "options": [
            ("exp_slv_N19", "无袖", "Sleeveless"),
            ("exp_slvlen_cap", "盖肩袖长", "Cap sleeve barely covering upper shoulder"),
            ("exp_slvlen_short", "短袖长", "Short sleeve ending at upper arm above elbow"),
            ("exp_slvlen_elbow", "肘袖五分", "Elbow / 5-point half sleeve ending near elbow"),
            ("exp_slvlen_34", "七分袖长", "3/4 sleeve ending at mid-forearm"),
            ("exp_slvlen_9分", "九分袖长", "9-point cropped long sleeve ending just above wrist bone"),
            ("exp_slvlen_long", "常规长袖", "Standard full-length sleeve reaching wrist"),
            ("exp_slvlen_over", "超长覆手", "Extra-long sleeve extending over back of hand/knuckles"),
        ],
    },
    {
        "qname": "exp_shpos",
        "axis_label_zh": "肩位",
        "instructions": "Select the garment shoulder seam position relative to the natural shoulder tip.",
        "options": [
            ("exp_shpos_narrow", "内收肩", "Narrow/inward-set shoulder seam positioned inside natural shoulder point"),
            ("exp_shpos_normal", "正肩位", "Natural regular shoulder seam right at shoulder tip"),
            ("exp_shpos_drop", "落肩位", "Dropped shoulder seam falling visibly down the upper arm"),
        ],
    },
    {
        "qname": "exp_shcov",
        "axis_label_zh": "肩部覆盖",
        "instructions": "Classify how the garment covers the shoulders.",
        "options": [
            ("exp_shcov_regular", "常规覆肩", "Both shoulders normally covered"),
            ("exp_shcov_cutaway", "削肩挖窿", "Halter/cutaway armhole exposing outer shoulder blades"),
            ("exp_shcov_one_off", "单侧露肩", "Asymmetric one-shoulder exposed"),
            ("exp_shcov_two_off", "双侧露肩", "Both shoulders fully exposed horizontally (off-shoulder Bardot)"),
            ("exp_shcov_cutout", "肩部挖孔", "Cold-shoulder cutout openings on upper arm/shoulder while straps remain"),
            ("exp_shcov_strap", "吊带承托", "Held by narrow camisole/spaghetti straps"),
            ("exp_shcov_strapless", "抹胸无肩", "Completely strapless tube/bandeau top"),
        ],
    },
    {
        "qname": "exp_hem_outline",
        "axis_label_zh": "下摆轮廓",
        "instructions": "Select the primary bottom hem outline shape.",
        "options": [
            ("exp_hem_straight", "直摆", "Straight horizontal bottom hem"),
            ("exp_hem_curved", "圆弧摆", "Curved shirttail or rounded arch hem"),
            ("exp_hem_pointed", "尖摆", "Pointed handkerchief or V-pointed front hem"),
            ("exp_hem_wave", "波浪摆", "Wavy peplum, flounce, or lettuce-edge ruffled hem"),
            ("exp_hem_irreg", "不规则摆", "Asymmetric diagonal, stepped, or irregular hem contour"),
        ],
    },
    {
        "qname": "exp_hem_length_rel",
        "axis_label_zh": "摆长关系",
        "instructions": "Select the front/back and left/right hem height relationship.",
        "options": [
            ("exp_hem_even", "齐摆", "Even uniform hem height all around"),
            ("exp_hem_hi_lo", "前短后长", "High-low hem visibly shorter in front and longer in back"),
            ("exp_hem_lo_hi", "前长后短", "Visibly longer in front and shorter in back"),
            ("exp_hem_lr_diff", "左右高低", "Left-right asymmetric sloped hem height"),
        ],
    },
    {
        "qname": "exp_cuff_shape",
        "axis_label_zh": "袖口形态",
        "instructions": "Select the sleeve cuff opening shape (pick 无袖无袖口 if sleeveless).",
        "options": [
            ("exp_cuff_straight", "直口袖口", "Straight ungathered plain sleeve opening"),
            ("exp_cuff_gathered", "收拢袖口", "Gathered, ribbed, elastic, or fitted narrowed cuff"),
            ("exp_cuff_flared", "外张袖口", "Flared, bell, or trumpet widening cuff"),
            ("__na_sleeveless__", "无袖无袖口", "Garment is sleeveless so cuff shape does not apply"),
        ],
    },
    {
        "qname": "exp_open_pos",
        "axis_label_zh": "开口位置",
        "instructions": "Identify the primary garment wearing opening position.",
        "options": [
            ("exp_open_pullover", "套头无开", "Pullover garment with no front/back/side opening placket or zipper"),
            ("exp_open_cf", "前中开口", "Center-front opening with buttons, snaps, zipper, or open cardigan front"),
            ("exp_open_cb", "后中开口", "Center-back opening with zipper, keyhole button, or split"),
            ("exp_open_side", "侧缝开口", "Side-seam concealed zipper or opening"),
            ("exp_open_offset", "偏开斜襟", "Off-center asymmetric or wrap-over diagonal opening"),
        ],
    },
    {
        "qname": "exp_layer_type",
        "axis_label_zh": "层级结构",
        "instructions": "Identify the visible fabric layer structure of the garment.",
        "options": [
            ("exp_layer_single", "可见单层", "Standard single-layer top"),
            ("exp_layer_multi", "叠层双层", "Multi-tier layered overlay, cape overlay, or sheer mesh over inner layer"),
            ("exp_layer_faux", "假两件", "Faux two-piece styling simulating two garments sewn into one"),
        ],
    },
]

# 12 high-signal visual V1.0 component predicates -> total Stage 2 questions <= 28!
EXP_PREDICATE_SPECS: list[tuple[str, str]] = [
    ("exp_hem_slit", "Does the bottom hem have a visible side slit, front slit, or vent opening?"),
    ("exp_cuff_build_cuff", "Does the sleeve end in a separate attached cuff band / shirt cuff / tall fold-back cuff piece?"),
    ("exp_close_button", "Does the garment have visible functional or decorative buttons along a front/neck placket?"),
    ("exp_close_zipper", "Does the garment have a visible zipper closure (full-zip, half-zip, or back zip)?"),
    ("exp_close_tie", "Does the garment have functional self-fabric tie straps, lacing, or bow ties?"),
    ("exp_placket_visible", "Does the garment feature a visible front button placket or half-placket band?"),
    ("exp_panel_princess", "Does the bodice show curved vertical princess seams or vertical contoured panel seams?"),
    ("exp_local_gather", "Does the garment have intentional ruching, shirring, or gathered pleats along neckline, bust, or side seams?"),
    ("exp_local_wrap", "Does the front bodice feature a surplice wrap-over or crossed overlapping panel?"),
    ("exp_local_cutout", "Does the garment have deliberate cutout holes or open skin-baring slits at chest, shoulder, or waist?"),
    ("exp_local_lace_mesh", "Does the garment visibly incorporate lace trim, sheer mesh, or translucent tulle panels?"),
    ("exp_comp_pocket_patch", "Does the garment have one or more visible external patch pockets on chest or lower front?"),
]


def _pick_neck_l2_branches(v3_stage1: dict | None) -> list[str]:
    """Select 1-2 most relevant V1.0 collar L2 sub-branches from Stage 1 V3.0 probabilities."""
    if not v3_stage1:
        return ["neck_open", "neck_stand"]
    ax = ((v3_stage1.get("track1_axes") or {}).get("t1_neckline") or {})
    lp = ax.get("leaf_probs") or {}
    scores = {
        "neck_open": (
            float(lp.get("t1_neck_crew", 0.0))
            + float(lp.get("t1_neck_v", 0.0))
            + float(lp.get("t1_neck_wide_open", 0.0))
            + float(lp.get("t1_neck_off_shoulder", 0.0))
            + float(lp.get("t1_neck_asymmetric", 0.0)) * 0.5
        ),
        "neck_stand": float(lp.get("t1_neck_stand_mock", 0.0)),
        "neck_flat_turn": float(lp.get("t1_neck_turn_down", 0.0)),
        "neck_lapel_polo": float(lp.get("t1_neck_turn_down", 0.0)) * 0.9,
        "neck_integrated": float(lp.get("t1_neck_draped_wrap", 0.0)),
        "neck_trim": (
            float((v3_stage1.get("track1_multi_probs") or {}).get("t1_multi_lace_mesh", 0.0)) * 0.5
            + float(lp.get("t1_neck_draped_wrap", 0.0)) * 0.3
        ),
    }
    ordered = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
    picked = [ordered[0][0]]
    if len(ordered) > 1 and ordered[1][1] >= 0.12:
        picked.append(ordered[1][0])
    return picked[:2]


def _pick_sleeve_l2_branches(v3_stage1: dict | None) -> list[str]:
    """Select 1-2 most relevant V1.0 sleeve L2 sub-branches from Stage 1 V3.0 probabilities."""
    if not v3_stage1:
        return ["slv_setin", "slv_shaped"]
    ax_s = ((v3_stage1.get("track1_axes") or {}).get("t1_shoulder_sleeve") or {})
    lp_s = ax_s.get("leaf_probs") or {}
    ax_r = ((v3_stage1.get("track1_axes") or {}).get("t1_sleeve_reach") or {})
    lp_r = ax_r.get("leaf_probs") or {}
    multi_p = v3_stage1.get("track1_multi_probs") or {}
    if float(lp_r.get("t1_slv_none", 0.0)) >= 0.78:
        return []
    scores = {
        "slv_setin": (
            float(lp_s.get("t1_sh_regular_setin", 0.0))
            + float(lp_s.get("t1_sh_drop_relaxed", 0.0))
        ),
        "slv_shaped": (
            float(multi_p.get("t1_multi_ruched_drape", 0.0)) * 0.45
            + float(lp_s.get("t1_sh_regular_setin", 0.0)) * 0.35
        ),
        "slv_raglan_cuton": float(lp_s.get("t1_sh_raglan_cuton", 0.0)),
    }
    ordered = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
    picked = [ordered[0][0]]
    if len(ordered) > 1 and ordered[1][1] >= 0.12:
        picked.append(ordered[1][0])
    return picked[:2]


def _pick_cat_l2_branches(v3_stage1: dict | None, query_text: str | None) -> list[str]:
    branches = ["cat_knit_top"]
    txt = (query_text or "").lower()
    if any(k in txt for k in ("外套", "西装", "夹克", "大衣", "风衣", "羽绒", "coat", "jacket", "blazer")):
        branches.append("cat_outerwear")
    elif any(k in txt for k in ("连衣裙", "长裙", "连体", "dress", "jumpsuit")):
        branches.append("cat_dress")
    return branches[:2]


def _top2_and_margin(dist: dict[str, float]) -> tuple[str | None, float, float]:
    if not dist:
        return None, 0.0, 0.0
    ordered = sorted(dist.items(), key=lambda kv: (-float(kv[1]), kv[0]))
    k1, p1 = ordered[0][0], float(ordered[0][1])
    p2 = float(ordered[1][1]) if len(ordered) > 1 else 0.0
    return k1, round(p1, 4), round(p1 - p2, 4)


def extract_expert_v1_luna_jev(
    *,
    query_text: str | None = None,
    query_image_path: str | Path | None = None,
    query_image_uri: str | None = None,
    v3_stage1: dict | None = None,
    timeout_s: float = 15.0,
    api_key: str,
    image_dir: Path | None = None,
) -> tuple[dict, dict]:
    """Run Stage 2 official Expert V1.0 extraction in 1 single 0-output-token Luna-Decisions call."""
    if __package__:
        from .jev_tournament_retrieval import (
            _v3_extract_choice_dist_mapped,
            gateway_request,
            predicate,
            resize_jpeg,
        )
        from .style3d_luna_judge import load_image_as_data_uri
    else:
        from jev_tournament_retrieval import (
            _v3_extract_choice_dist_mapped,
            gateway_request,
            predicate,
            resize_jpeg,
        )
        from style3d_luna_judge import load_image_as_data_uri

    questions: list[dict] = []
    # 1. Nested Category
    questions.append({
        "name": "exp_cat__L1",
        "type": "choice",
        "instructions": "Select the broad official women's garment family (V1.0 Category L1).",
        "choices": [{"value": lbl, "description": desc} for _, lbl, desc in EXP_CAT_L1_OPTIONS],
    })
    cat_l2_branches = _pick_cat_l2_branches(v3_stage1, query_text)
    for l1_id in cat_l2_branches:
        opts = EXP_CAT_L2_BY_L1.get(l1_id) or []
        if len(opts) > 1:
            questions.append({
                "name": f"exp_cat__L2__{l1_id}",
                "type": "choice",
                "instructions": f"Assuming the garment belongs to '{l1_id}', select the SINGLE exact V1.0 category.",
                "choices": [{"value": lbl, "description": desc} for _, lbl, desc in opts],
            })

    # 2. Nested Collar Parts (N01-N34)
    questions.append({
        "name": "exp_neck__L1",
        "type": "choice",
        "instructions": "Select the official V1.0 collar family (L1) based on visible neckline construction.",
        "choices": [{"value": lbl, "description": desc} for _, lbl, desc in EXP_NECK_L1_OPTIONS],
    })
    neck_l2_branches = _pick_neck_l2_branches(v3_stage1)
    for l1_id in neck_l2_branches:
        opts = EXP_NECK_L2_BY_L1.get(l1_id) or []
        if len(opts) > 1:
            questions.append({
                "name": f"exp_neck__L2__{l1_id}",
                "type": "choice",
                "instructions": f"Within collar group '{l1_id}', select the SINGLE exact V1.0 collar part (N01-N34).",
                "choices": [{"value": lbl, "description": desc} for _, lbl, desc in opts],
            })

    # 3. Nested Sleeve Parts (N01-N19)
    questions.append({
        "name": "exp_slv__L1",
        "type": "choice",
        "instructions": "Select the official V1.0 sleeve family (L1) based on armhole and sleeve volume.",
        "choices": [{"value": lbl, "description": desc} for _, lbl, desc in EXP_SLV_L1_OPTIONS],
    })
    slv_l2_branches = _pick_sleeve_l2_branches(v3_stage1)
    for l1_id in slv_l2_branches:
        opts = EXP_SLV_L2_BY_L1.get(l1_id) or []
        if len(opts) > 1:
            questions.append({
                "name": f"exp_slv__L2__{l1_id}",
                "type": "choice",
                "instructions": f"Within sleeve group '{l1_id}', select the SINGLE exact V1.0 sleeve part (N01-N19).",
                "choices": [{"value": lbl, "description": desc} for _, lbl, desc in opts],
            })

    # 4. Flat visual V1.0 axes
    for spec in EXP_FLAT_CHOICE_SPECS:
        questions.append({
            "name": f"{spec['qname']}__FLAT",
            "type": "choice",
            "instructions": spec["instructions"],
            "choices": [{"value": lbl, "description": desc} for _, lbl, desc in spec["options"]],
        })

    # 5. High-signal V1.0 component predicates (cap total questions at 28)
    remaining_slots = max(0, 28 - len(questions))
    active_pred_specs = EXP_PREDICATE_SPECS[:remaining_slots]
    for bid, instr in active_pred_specs:
        questions.append({"name": bid, "type": "predicate", "instructions": instr})

    media = []
    if query_image_uri:
        media = [{"type": "input_image", "image_url": query_image_uri}]
    elif query_image_path:
        img_p = Path(query_image_path)
        if image_dir is not None:
            thumb_p = image_dir / "v4_expert_query_thumb.jpg"
            try:
                resize_jpeg(img_p, thumb_p, 384)
                img_p = thumb_p
            except Exception:
                pass
        media = [{"type": "input_image", "image_url": load_image_as_data_uri(img_p, max_dim=0)}]

    prompt = (
        "Inspect this women's garment target strictly following the official Women's Garment Style "
        "Recognition Specification V1.0 (女装款式识别规范 V1.0). "
        "Answer ONLY from clearly visible garment structure or explicit text brief. "
        "Do NOT guess hidden garment measurements, fabric composition, or unseen back details."
    )
    if query_text:
        prompt += f"\nDesign brief: {query_text}"

    answers, receipt = gateway_request(prompt, media, questions, api_key, timeout_s)

    def _parse_nested(prefix: str, l1_opts: list[tuple[str, str, str]], l2_map: dict[str, list[tuple[str, str, str]]], asked_l2: list[str]) -> dict:
        l1_id_to_lbl = {cid: lbl for cid, lbl, _ in l1_opts}
        l1_probs = _v3_extract_choice_dist_mapped(answers.get(f"{prefix}__L1", {}), l1_id_to_lbl)
        top_l1, p1_l1, m_l1 = _top2_and_margin(l1_probs)
        l2_dists: dict[str, dict[str, float]] = {}
        leaf_probs: dict[str, float] = {}
        for l1_id, _, _ in l1_opts:
            p_l1 = float(l1_probs.get(l1_id, 0.0))
            opts = l2_map.get(l1_id) or []
            if len(opts) == 1:
                only_id = opts[0][0]
                l2_dists[l1_id] = {only_id: 1.0}
                leaf_probs[only_id] = round(p_l1, 5)
            elif l1_id in asked_l2 and len(opts) > 1:
                c_map = {cid: lbl for cid, lbl, _ in opts}
                c_dist = _v3_extract_choice_dist_mapped(answers.get(f"{prefix}__L2__{l1_id}", {}), c_map)
                l2_dists[l1_id] = {k: round(v, 5) for k, v in c_dist.items()}
                for cid, cp in c_dist.items():
                    leaf_probs[cid] = round(p_l1 * cp, 5)
        top_l2_cond = None
        p1_l2_cond = 0.0
        m_l2_cond = 0.0
        if top_l1 and top_l1 in l2_dists:
            top_l2_cond, p1_l2_cond, m_l2_cond = _top2_and_margin(l2_dists[top_l1])
        return {
            "l1_probs": {k: round(v, 4) for k, v in l1_probs.items()},
            "top_l1": top_l1,
            "top_l1_label_zh": l1_id_to_lbl.get(top_l1 or "", top_l1 or ""),
            "l1_prob": p1_l1,
            "l1_margin": m_l1,
            "asked_l2_branches": asked_l2,
            "l2_cond_dists": l2_dists,
            "top_l2_cond": top_l2_cond,
            "top_l2_cond_prob": p1_l2_cond,
            "top_l2_cond_margin": m_l2_cond,
            "leaf_probs": leaf_probs,
        }

    nested_out = {
        "exp_category": _parse_nested("exp_cat", EXP_CAT_L1_OPTIONS, EXP_CAT_L2_BY_L1, cat_l2_branches),
        "exp_collar_parts": _parse_nested("exp_neck", EXP_NECK_L1_OPTIONS, EXP_NECK_L2_BY_L1, neck_l2_branches),
        "exp_sleeve_parts": _parse_nested("exp_slv", EXP_SLV_L1_OPTIONS, EXP_SLV_L2_BY_L1, slv_l2_branches),
    }

    flat_out: dict[str, dict] = {}
    for spec in EXP_FLAT_CHOICE_SPECS:
        qn = spec["qname"]
        c_map = {cid: lbl for cid, lbl, _ in spec["options"]}
        dist = _v3_extract_choice_dist_mapped(answers.get(f"{qn}__FLAT", {}), c_map)
        top_k, p1, margin = _top2_and_margin(dist)
        flat_out[qn] = {
            "axis_label_zh": spec["axis_label_zh"],
            "primary": top_k,
            "primary_prob": p1,
            "margin": margin,
            "probs": {k: round(v, 4) for k, v in dist.items()},
        }

    pred_out: dict[str, float] = {}
    for bid, _ in active_pred_specs:
        p = predicate(answers, bid)
        pred_out[bid] = round(float(p if p is not None else 0.0), 4)

    parsed = {
        "schema_version": "4.0-expert-v1-luna-stage2",
        "question_count": len(questions),
        "nested_axes": nested_out,
        "flat_axes": flat_out,
        "predicates": pred_out,
    }
    trace_event = {
        "stage": "expert_v1_stage2_extraction",
        "evidence": "visual_and_text" if (media and query_text) else ("original_image" if media else "text_only"),
        "seed": None,
        "round": 0,
        "group": 3,
        "comparison": 1,
        "open_slots": 0,
        "candidates": {},
        "winner": None,
        "probabilities": None,
        "confidence": None,
        "has_strong_match": None,
        "selection": "expert_v1_stage2_extraction",
        "advanced_spus": [],
        **receipt,
    }
    return parsed, trace_event


# ---------------------------------------------------------------------------
# Strict High-Confidence Agent Output Gate (Zero Medium/Low Leakage)
# ---------------------------------------------------------------------------

def _index_catalog_buckets(v4_catalog: dict | None) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for ax in (v4_catalog or {}).get("axes") or []:
        for b in ax.get("buckets") or []:
            out[b["bucket_id"]] = b
    return out


def _index_v3_parents(v3_index: dict | None) -> dict[str, dict]:
    out: dict[str, dict] = {}
    t1 = ((v3_index or {}).get("schema") or {}).get("track1_classification") or {}
    for ax in t1.get("choice_axes") or []:
        for p in ax.get("parents") or []:
            out[p["parent_id"]] = {
                "parent_id": p["parent_id"],
                "parent_name_zh": p.get("parent_name_zh") or p["parent_id"],
                "axis_id": ax["axis_id"],
                "axis_label_zh": ax.get("axis_name_zh") or ax["axis_id"],
            }
    return out


def build_agent_high_confidence_tags(
    *,
    dual_track_v3: dict | None = None,
    expert_v1_raw: dict | None = None,
    v4_catalog: dict | None = None,
    v3_index: dict | None = None,
    query_spu: str | None = None,
    gate_profile: str = DEFAULT_CONFIDENCE_PROFILE,
    model_name: str = "openai/gpt-6-luna-decisions",
) -> dict:
    """Apply strict High-Confidence Gate across all 3 tag pillars.

    GUARANTEE: Medium and low-confidence tags are strictly OMITTED from every returned list.
    Only `omitted_medium_low_count` (integer) is reported.
    """
    profile_name, thr = resolve_gate_profile(gate_profile)
    c_min = thr["choice_min_prob"]
    c_margin = thr["choice_min_margin"]
    p_min = thr["pred_min_prob"]
    r_min = thr["risk_min_prob"]

    if v4_catalog is None:
        v4_catalog = load_v4_full_catalog()
    bucket_meta = _index_catalog_buckets(v4_catalog)
    v3_parents = _index_v3_parents(v3_index)

    confirmed_map: dict[str, dict] = {}
    confirmed_risks: list[dict] = []
    omitted_count = 0

    def _add_tag(
        *,
        tag_id: str,
        source_pillar: str,
        label_zh: str,
        axis_id: str,
        axis_label_zh: str,
        confidence: float,
        margin: float | None,
        level: str,
        evidence_source: str,
        v1_code: str | None = None,
        full_label_zh: str | None = None,
    ) -> None:
        meta = SOURCE_PILLAR_META[source_pillar]
        entry = {
            "tag_id": tag_id,
            "source_pillar": source_pillar,
            "source_label_zh": meta["label_zh"],
            "source_badge_zh": meta["badge_zh"],
            "axis_id": axis_id,
            "axis_label_zh": axis_label_zh,
            "label_zh": label_zh,
            "full_label_zh": full_label_zh or label_zh,
            "v1_code": v1_code,
            "confidence": round(float(confidence), 4),
            "margin": round(float(margin), 4) if margin is not None else None,
            "level": level,
            "evidence_source": evidence_source,
        }
        prev = confirmed_map.get(tag_id)
        if prev is None or entry["confidence"] > prev["confidence"]:
            confirmed_map[tag_id] = entry

    # -----------------------------------------------------------------------
    # Pillar 1: statistical_jev (统计演化) from Stage 1 Dual-Track V3.0
    # -----------------------------------------------------------------------
    if isinstance(dual_track_v3, dict):
        t1_axes = dual_track_v3.get("track1_axes") or {}
        for aid, ax_data in t1_axes.items():
            if not isinstance(ax_data, dict):
                continue
            leaf_probs = ax_data.get("leaf_probs") or {}
            parent_probs = ax_data.get("parent_probs")
            top_leaf, p1, margin = _top2_and_margin(leaf_probs)
            if top_leaf and p1 >= c_min and margin >= c_margin:
                bm = bucket_meta.get(top_leaf) or {}
                _add_tag(
                    tag_id=top_leaf,
                    source_pillar="statistical_jev",
                    label_zh=bm.get("short_label_zh") or top_leaf,
                    full_label_zh=bm.get("full_label_zh") or bm.get("short_label_zh") or top_leaf,
                    axis_id=bm.get("axis_id") or aid,
                    axis_label_zh=bm.get("axis_label_zh") or aid,
                    confidence=p1,
                    margin=margin,
                    level="L2" if parent_probs else "flat",
                    evidence_source="luna_decision_stage1",
                )
            elif isinstance(parent_probs, dict) and parent_probs:
                omitted_count += 1  # L2 leaf failed strict gate
                top_p, p1_l1, m_l1 = _top2_and_margin(parent_probs)
                if top_p and p1_l1 >= c_min and m_l1 >= c_margin:
                    pm = v3_parents.get(top_p) or {}
                    _add_tag(
                        tag_id=f"parent:{top_p}",
                        source_pillar="statistical_jev",
                        label_zh=pm.get("parent_name_zh") or top_p,
                        full_label_zh=f"{pm.get('parent_name_zh') or top_p}（L1大类回退）",
                        axis_id=pm.get("axis_id") or aid,
                        axis_label_zh=pm.get("axis_label_zh") or aid,
                        confidence=p1_l1,
                        margin=m_l1,
                        level="L1_fallback",
                        evidence_source="luna_decision_stage1",
                    )
                else:
                    omitted_count += 1
            else:
                omitted_count += 1

        # Statistical multi-option predicates (11)
        for bid, raw_p in (dual_track_v3.get("track1_multi_probs") or {}).items():
            pv = float(raw_p or 0.0)
            if pv >= p_min:
                bm = bucket_meta.get(bid) or {}
                _add_tag(
                    tag_id=bid,
                    source_pillar="statistical_jev",
                    label_zh=bm.get("short_label_zh") or bid,
                    full_label_zh=bm.get("full_label_zh") or bm.get("short_label_zh") or bid,
                    axis_id=bm.get("axis_id") or "t1_multi",
                    axis_label_zh=bm.get("axis_label_zh") or "工艺",
                    confidence=pv,
                    margin=None,
                    level="predicate",
                    evidence_source="luna_decision_stage1",
                )
            elif pv >= 0.30:
                omitted_count += 1

        # -------------------------------------------------------------------
        # Pillar 3: clo3d_pitfall (踩坑避坑) from Stage 1 Track-2 Error Risks
        # -------------------------------------------------------------------
        rules_map = (v3_index or {}).get("track2_failure_rules_by_bucket") or {}
        for bid, raw_p in (dual_track_v3.get("track2_error_probs") or {}).items():
            pv = float(raw_p or 0.0)
            if pv >= r_min:
                bm = bucket_meta.get(bid) or {}
                rules = rules_map.get(bid) or []
                top_rules = [
                    {
                        "rule_id": r.get("rule_id"),
                        "rule_title_cn": r.get("rule_title_cn"),
                        "anti_mistake_cn": r.get("anti_mistake_cn"),
                    }
                    for r in rules[:3]
                ]
                _add_tag(
                    tag_id=bid,
                    source_pillar="clo3d_pitfall",
                    label_zh=bm.get("short_label_zh") or bid,
                    full_label_zh=bm.get("full_label_zh") or bm.get("short_label_zh") or bid,
                    axis_id=bm.get("axis_id") or "t2_clo3d_error",
                    axis_label_zh=bm.get("axis_label_zh") or "CLO3D避坑",
                    confidence=pv,
                    margin=None,
                    level="risk_predicate",
                    evidence_source="luna_decision_stage1",
                )
                confirmed_risks.append({
                    "tag_id": bid,
                    "source_pillar": "clo3d_pitfall",
                    "source_label_zh": "踩坑避坑",
                    "label_zh": bm.get("short_label_zh") or bid,
                    "full_label_zh": bm.get("full_label_zh") or bm.get("short_label_zh") or bid,
                    "confidence": round(pv, 4),
                    "rule_count": len(rules),
                    "top_rule_title_cn": top_rules[0]["rule_title_cn"] if top_rules else None,
                    "top_anti_mistake_cn": top_rules[0]["anti_mistake_cn"] if top_rules else None,
                    "top_rules": top_rules,
                })
            elif pv >= 0.30:
                omitted_count += 1

    # -----------------------------------------------------------------------
    # Pillar 2: expert_v1 (专家规范) from Stage 2 Luna-Decisions
    # -----------------------------------------------------------------------
    if isinstance(expert_v1_raw, dict):
        # Nested V1.0 axes (category, collar N01-N34, sleeve N01-N19)
        nested_label_map = {
            "exp_category": "女装类目",
            "exp_collar_parts": "领部件库",
            "exp_sleeve_parts": "袖肩部件",
        }
        for ax_key, ax_data in (expert_v1_raw.get("nested_axes") or {}).items():
            if not isinstance(ax_data, dict):
                continue
            l1_id = ax_data.get("top_l1")
            l1_prob = float(ax_data.get("l1_prob") or 0.0)
            l1_margin = float(ax_data.get("l1_margin") or 0.0)
            l1_pass = bool(l1_id and l1_prob >= c_min and l1_margin >= c_margin)

            top_l2 = ax_data.get("top_l2_cond")
            l2_cond_p = float(ax_data.get("top_l2_cond_prob") or 0.0)
            l2_cond_m = float(ax_data.get("top_l2_cond_margin") or 0.0)
            joint_p = round(l1_prob * l2_cond_p, 4)

            # L2 passes only if BOTH L1 is confirmed AND conditional L2 + joint pass strict gate
            l2_pass = bool(
                l1_pass
                and top_l2
                and joint_p >= c_min
                and l2_cond_m >= c_margin
            )
            if l2_pass and top_l2 in bucket_meta:
                bm = bucket_meta[top_l2]
                _add_tag(
                    tag_id=top_l2,
                    source_pillar="expert_v1",
                    label_zh=bm.get("short_label_zh") or top_l2,
                    full_label_zh=bm.get("full_label_zh") or bm.get("short_label_zh") or top_l2,
                    axis_id=bm.get("axis_id") or ax_key,
                    axis_label_zh=bm.get("axis_label_zh") or nested_label_map.get(ax_key, ax_key),
                    confidence=joint_p,
                    margin=min(l1_margin, l2_cond_m),
                    level="L2",
                    evidence_source="luna_decision_stage2",
                    v1_code=bm.get("v1_code"),
                )
            elif l1_pass:
                omitted_count += 1  # L2 failed strict gate; return ONLY L1 fallback
                _add_tag(
                    tag_id=f"exp_l1:{l1_id}",
                    source_pillar="expert_v1",
                    label_zh=str(ax_data.get("top_l1_label_zh") or l1_id).split("（")[0],
                    full_label_zh=f"{ax_data.get('top_l1_label_zh') or l1_id}（L1回退）",
                    axis_id=ax_key,
                    axis_label_zh=nested_label_map.get(ax_key, ax_key),
                    confidence=l1_prob,
                    margin=l1_margin,
                    level="L1_fallback",
                    evidence_source="luna_decision_stage2",
                    v1_code=None,
                )
            else:
                omitted_count += 1

        # Flat visual V1.0 axes
        for qn, fdata in (expert_v1_raw.get("flat_axes") or {}).items():
            if not isinstance(fdata, dict):
                continue
            bid = fdata.get("primary")
            p1 = float(fdata.get("primary_prob") or 0.0)
            margin = float(fdata.get("margin") or 0.0)
            if not bid or str(bid).startswith("__na_"):
                continue
            if p1 >= c_min and margin >= c_margin and bid in bucket_meta:
                bm = bucket_meta[bid]
                _add_tag(
                    tag_id=bid,
                    source_pillar="expert_v1",
                    label_zh=bm.get("short_label_zh") or bid,
                    full_label_zh=bm.get("full_label_zh") or bm.get("short_label_zh") or bid,
                    axis_id=bm.get("axis_id") or qn,
                    axis_label_zh=bm.get("axis_label_zh") or fdata.get("axis_label_zh") or qn,
                    confidence=p1,
                    margin=margin,
                    level="flat",
                    evidence_source="luna_decision_stage2",
                    v1_code=bm.get("v1_code"),
                )
            else:
                omitted_count += 1

        # Visual V1.0 predicates
        for bid, raw_p in (expert_v1_raw.get("predicates") or {}).items():
            pv = float(raw_p or 0.0)
            if pv >= p_min and bid in bucket_meta:
                bm = bucket_meta[bid]
                _add_tag(
                    tag_id=bid,
                    source_pillar="expert_v1",
                    label_zh=bm.get("short_label_zh") or bid,
                    full_label_zh=bm.get("full_label_zh") or bm.get("short_label_zh") or bid,
                    axis_id=bm.get("axis_id") or "exp_components",
                    axis_label_zh=bm.get("axis_label_zh") or "部件工艺",
                    confidence=pv,
                    margin=None,
                    level="predicate",
                    evidence_source="luna_decision_stage2",
                    v1_code=bm.get("v1_code"),
                )
            elif pv >= 0.30:
                omitted_count += 1

    # -----------------------------------------------------------------------
    # Deterministic Archive / DXF Facts (ONLY when query_spu is in corpus!)
    # NEVER guessed from external photos!
    # -----------------------------------------------------------------------
    if query_spu and isinstance(v4_catalog, dict):
        facts = (v4_catalog.get("garment_expert_facts") or {}).get(query_spu)
        if isinstance(facts, dict):
            ev_map = facts.get("evidence") or {}
            for bid in facts.get("tags") or []:
                bm = bucket_meta.get(bid)
                if not bm or bm.get("source_pillar") != "expert_v1":
                    continue
                ev_type = bm.get("evidence_type") or ""
                # Only auto-emit deterministic archive/DXF facts (or high-precision catalog facts when no stage2 ran)
                is_archive_fact = ev_type in ("archive_measure", "archive_fabric", "dxf_piece")
                if is_archive_fact or (expert_v1_raw is None and ev_type in ("visual_and_catalog", "dxf_or_visual")):
                    _add_tag(
                        tag_id=bid,
                        source_pillar="expert_v1",
                        label_zh=bm.get("short_label_zh") or bid,
                        full_label_zh=bm.get("full_label_zh") or bm.get("short_label_zh") or bid,
                        axis_id=bm.get("axis_id") or "exp_evidence",
                        axis_label_zh=bm.get("axis_label_zh") or "档案纸样",
                        confidence=1.0,
                        margin=1.0,
                        level="archive_fact",
                        evidence_source=ev_map.get(bid) or ev_type or "corpus_archive",
                        v1_code=bm.get("v1_code"),
                    )

    # Sort confirmed tags cleanly
    all_confirmed = sorted(
        confirmed_map.values(),
        key=lambda t: (-t["confidence"], t["source_pillar"], t["axis_id"], t["tag_id"]),
    )
    by_source = {
        "statistical_jev": [t for t in all_confirmed if t["source_pillar"] == "statistical_jev"],
        "expert_v1": [t for t in all_confirmed if t["source_pillar"] == "expert_v1"],
        "clo3d_pitfall": [t for t in all_confirmed if t["source_pillar"] == "clo3d_pitfall"],
    }
    confirmed_risks.sort(key=lambda r: (-r["confidence"], -r["rule_count"], r["tag_id"]))

    return {
        "schema_version": "sewproof.agent_hc_tags.v4",
        "model": model_name,
        "output_tokens": 0,
        "gate_profile": profile_name,
        "thresholds": thr,
        "source_pillars": SOURCE_PILLAR_META,
        "confirmed_count": len(all_confirmed),
        "confirmed_counts_by_source": {k: len(v) for k, v in by_source.items()},
        "omitted_medium_low_count": omitted_count,
        "confirmed_tags": all_confirmed,
        "by_source": by_source,
        "confirmed_clo3d_risks": confirmed_risks,
    }
