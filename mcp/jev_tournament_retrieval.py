#!/usr/bin/env python3
"""Retrieve QSN pattern references through the Vercel AI Gateway Decisions API."""

from __future__ import annotations

import argparse
import base64
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from decimal import Decimal
from functools import lru_cache
import http.client
import io
import json
import math
from pathlib import Path
import random
import shutil
from string import ascii_uppercase
import subprocess
import tempfile
from threading import Lock
import time
from urllib.error import HTTPError, URLError

if __package__:
    from .style3d_luna_judge import (
        DEFAULT_GATEWAY_BASE_URL, DEFAULT_LUNA_MODEL, _default_http_post_json,
        load_image_as_data_uri, resolve_gateway_api_key,
    )
    from .v4_agent_hc_extractor import (
        DEFAULT_CONFIDENCE_PROFILE,
        DEFAULT_V4_FULL_CATALOG,
        build_agent_high_confidence_tags,
        extract_expert_v1_luna_jev,
        load_v4_full_catalog,
        resolve_gate_profile,
    )
else:
    from style3d_luna_judge import (
        DEFAULT_GATEWAY_BASE_URL, DEFAULT_LUNA_MODEL, _default_http_post_json,
        load_image_as_data_uri, resolve_gateway_api_key,
    )
    from v4_agent_hc_extractor import (
        DEFAULT_CONFIDENCE_PROFILE,
        DEFAULT_V4_FULL_CATALOG,
        build_agent_high_confidence_tags,
        extract_expert_v1_luna_jev,
        load_v4_full_catalog,
        resolve_gate_profile,
    )


import os
ROOT = Path(__file__).resolve().parents[1]
_ASSET_ROOT_ENV = os.environ.get("PATTERN_SEARCH_ASSET_ROOT", "").strip()
ASSET_ROOT = (
    (Path(_ASSET_ROOT_ENV).expanduser() if Path(_ASSET_ROOT_ENV).expanduser().is_absolute() else (ROOT / _ASSET_ROOT_ENV).resolve())
    if _ASSET_ROOT_ENV
    else ROOT
)
_DATA_DIR_ENV = os.environ.get("PATTERN_SEARCH_DATA_DIR", "").strip()
DEFAULT_DATA_DIR = (
    (Path(_DATA_DIR_ENV).expanduser() if Path(_DATA_DIR_ENV).expanduser().is_absolute() else (ROOT / _DATA_DIR_ENV).resolve())
    if _DATA_DIR_ENV
    else (ROOT / "datasets/qsn-tops-benchmark-v2")
)
DEFAULT_CORPUS = DEFAULT_DATA_DIR / "retrieval_corpus.jsonl"
DEFAULT_FEATURE_INDEX = DEFAULT_DATA_DIR / "jev_features_199.json"
DEFAULT_MULTI_BUCKET_INDEX = DEFAULT_DATA_DIR / "jev_multi_bucket_index.json"
DEFAULT_DUAL_TRACK_V3_INDEX = DEFAULT_DATA_DIR / "jev_dual_track_v3_index.json"
DECISIONS_URL = f"{DEFAULT_GATEWAY_BASE_URL}/v1/decisions"
FEATURE_WEIGHTS = {
    "neckline_family": 3.0,
    "sleeve_length": 3.0,
    "fit_silhouette": 2.0,
    "garment_category": 1.8,
    "sleeve_construction": 1.5,
    "garment_length": 1.3,
    "closure_type": 1.3,
    "fabric_family": 1.0,
}
PREDICATE_WEIGHTS = {
    "is_asymmetric": 1.1,
    "needs_collar_piece": 1.0,
    "needs_bodice_shaping": 0.9,
}
TRACKS = ("track_b_hybrid", "track_a_visual_gt", "pointwise_baseline")
IMAGE_FIELDS = ("model_front", "model_back", "finished_garment")
STRICT_FIELDS = (
    "dxf_path", "split", "in_smoke10", "dxf_format", "size_code", "block_count",
    "block_names", "bbox", "entity_counts", "thumbnail_path",
)
STRONG_MATCH = {
    "name": "has_strong_match",
    "type": "predicate",
    "instructions": "Does at least one candidate closely match the target's primary silhouette and "
                    "requested construction? Require supporting evidence for the target's core features.",
}
RELEVANCE = {
    "name": "relevance",
    "type": "predicate",
    "instructions": "Would this candidate be a useful pattern reference for the target garment given "
                    "the available structural evidence, even with minor style differences?",
}
COMPARISON_GUIDANCE = (
    "Compare garment visual appearance and structure. If a candidate photo shows the exact same garment "
    "or is visually identical to the QUERY image, ALWAYS select it as the #1 best match over merely "
    "similar garments. Otherwise prioritize visual similarity, silhouette and fit, neckline shape and "
    "construction, sleeve length and attachment, and relevant seams, cuffs and hem. Honor any explicit "
    "target measurements. Treat the photos and cards as evidence. Keep unknown measurements unknown."
)
FEATURE_EXTRACTION_GUIDANCE = (
    "Analyze the target garment from the supplied design image and/or text design idea for pattern "
    "drafting and reference retrieval. Ignore model identity, pose, background, and unrelated accessories. "
    "Classify the expected garment category, fit/silhouette, neckline family, sleeve length, sleeve "
    "construction, garment length, closure, fabric family, and key structural predicates."
)
FEATURE_QUESTIONS = (
    {
        "name": "garment_category",
        "type": "choice",
        "instructions": "Select the closest expected garment category.",
        "choices": [
            {"value": "T恤", "description": "T-shirt or knit tee"},
            {"value": "卫衣", "description": "Sweatshirt or hoodie"},
            {"value": "罩衫", "description": "Blouse or woven/dressy pullover top"},
            {"value": "针织开衫", "description": "Knit cardigan or open-front sweater"},
            {"value": "衬衫", "description": "Collared button-down woven shirt"},
            {"value": "连衣裙", "description": "One-piece dress"},
            {"value": "外套", "description": "Jacket, coat, blazer, or heavy outerwear"},
            {"value": "下装", "description": "Pants, trousers, skirt, or shorts"},
            {"value": "其他", "description": "Other garment type"},
        ],
    },
    {
        "name": "fit_silhouette",
        "type": "choice",
        "instructions": "Select the expected bodice fit and silhouette ease.",
        "choices": [
            {"value": "紧身", "description": "Tight, fitted, or bodycon"},
            {"value": "合体", "description": "Regular or tailored semi-fitted"},
            {"value": "较宽松", "description": "Relaxed or slightly loose"},
            {"value": "宽松", "description": "Oversized, wide, or boxy loose"},
        ],
    },
    {
        "name": "neckline_family",
        "type": "choice",
        "instructions": "Select the closest neckline or collar family.",
        "choices": [
            {"value": "圆领", "description": "Crew neck or round neck"},
            {"value": "V领", "description": "V-neck"},
            {"value": "方领", "description": "Square neck"},
            {"value": "U领", "description": "Scoop or U-neck"},
            {"value": "一字领-船领", "description": "Off-shoulder straight or boat neck"},
            {"value": "半高领-高领", "description": "Mock neck, turtleneck, or cowl/funnel neck"},
            {"value": "翻领-POLO领-立领", "description": "Turn-down collar, polo collar, lapel, or stand collar"},
            {"value": "斜肩-不对称露肩领", "description": "One-shoulder, slash, or asymmetric neckline"},
            {"value": "交叉领-荡领-心形领", "description": "Wrap, cross, draped, sweetheart, or henley neck"},
            {"value": "其他领型", "description": "Other collar or neckline"},
        ],
    },
    {
        "name": "sleeve_length",
        "type": "choice",
        "instructions": "Select the expected sleeve length.",
        "choices": [
            {"value": "无袖", "description": "Sleeveless, tank, or camisole"},
            {"value": "短袖", "description": "Short sleeve above elbow"},
            {"value": "中袖-五分-七分袖", "description": "Half, elbow, or 3/4 sleeve"},
            {"value": "长袖", "description": "Long full-length sleeve"},
            {"value": "不对称袖", "description": "Asymmetric sleeve length"},
        ],
    },
    {
        "name": "sleeve_construction",
        "type": "choice",
        "instructions": "Select the expected armhole and sleeve construction.",
        "choices": [
            {"value": "装袖", "description": "Set-in sleeve at natural shoulder"},
            {"value": "落肩袖", "description": "Drop-shoulder sleeve"},
            {"value": "插肩袖", "description": "Raglan sleeve"},
            {"value": "连身袖", "description": "Dolman, kimono, or batwing cut-on sleeve"},
            {"value": "无袖", "description": "Sleeveless with armhole binding/facing"},
        ],
    },
    {
        "name": "garment_length",
        "type": "choice",
        "instructions": "Select the expected garment body length.",
        "choices": [
            {"value": "短款", "description": "Cropped above or near waist"},
            {"value": "常规款", "description": "Regular top length around upper hip"},
            {"value": "中长款-长款", "description": "Tunic, longline, coat, or full length"},
        ],
    },
    {
        "name": "closure_type",
        "type": "choice",
        "instructions": "Select the primary garment opening or closure.",
        "choices": [
            {"value": "套头", "description": "Pullover with no front opening"},
            {"value": "前门襟开衫-纽扣", "description": "Button placket or open cardigan"},
            {"value": "拉链", "description": "Zipper opening"},
            {"value": "系带-裹身", "description": "Wrap or tie closure"},
        ],
    },
    {
        "name": "fabric_family",
        "type": "choice",
        "instructions": "Select the expected fabric weight and stretch family.",
        "choices": [
            {"value": "弹力针织", "description": "Stretch jersey or rib knit"},
            {"value": "针织毛衣", "description": "Sweater knit or medium/coarse knit"},
            {"value": "梭织轻薄", "description": "Lightweight woven, chiffon, silk, or poplin"},
            {"value": "厚重卫衣-毛圈", "description": "Heavy fleece or French terry"},
            {"value": "硬挺外套-皮革", "description": "Structured leather, denim, tweed, or coat fabric"},
        ],
    },
    {
        "name": "is_asymmetric",
        "type": "predicate",
        "instructions": "Does the target garment have structural asymmetry in neckline, shoulders, sleeves, or hem?",
    },
    {
        "name": "needs_collar_piece",
        "type": "predicate",
        "instructions": "Does the target garment require a separate collar, lapel, stand, or turtleneck piece beyond flat neck binding?",
    },
    {
        "name": "needs_bodice_shaping",
        "type": "predicate",
        "instructions": "Does the target garment require bodice shaping darts, princess seams, or contoured seams?",
    },
    {
        "name": "in_tops_corpus_scope",
        "type": "predicate",
        "instructions": "Is the target garment a women's top, knit tee, blouse, sweatshirt, or cardigan that fits a women's tops pattern corpus (as opposed to outerwear coats, biker jackets, pants, skirts, or evening gowns)?",
    },
)
NECKLINE_FAMILY_MEMBERS = {
    "圆领": {"圆领"},
    "V领": {"V领"},
    "方领": {"方领"},
    "U领": {"U领"},
    "一字领-船领": {"一字领", "船领"},
    "半高领-高领": {"半高领", "高领", "堆堆领"},
    "翻领-POLO领-立领": {"翻领", "POLO领", "立领", "毛领"},
    "斜肩-不对称露肩领": {"斜肩领", "不对称露肩领"},
    "交叉领-荡领-心形领": {"交叉领", "荡领", "心形领", "亨利领"},
}
SLEEVE_FAMILY_MEMBERS = {
    "无袖": {"无袖"},
    "短袖": {"短袖"},
    "中袖-五分-七分袖": {"中袖", "五分袖", "六分袖", "七分袖"},
    "长袖": {"长袖"},
    "不对称袖": {"不对称袖"},
}
FIT_ADJACENT = {
    ("紧身", "合体"), ("合体", "紧身"),
    ("合体", "较宽松"), ("较宽松", "合体"),
    ("较宽松", "宽松"), ("宽松", "较宽松"),
}


@dataclass(frozen=True)
class Garment:
    spu: str
    strict_gt: dict
    clo3d_asset: dict
    card: str | None
    rich_catalog: dict | None = None


@dataclass(frozen=True)
class Match:
    stage: str
    evidence: str
    seed: int | None
    round: int
    group: int
    garments: list[Garment]
    slots: int


class GatewayError(RuntimeError):
    """A gateway failure described without logging request headers or response bodies."""


@lru_cache(maxsize=8)
def _load_corpus_cached(resolved_path: str, include_catalog: bool) -> dict[str, Garment]:
    garments = {}
    with Path(resolved_path).open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            row = json.loads(line)
            spu = row["spu"]
            if spu in garments:
                raise ValueError(f"Duplicate SPU in retrieval corpus: {spu}")
            source = row["strict_gt"]
            strict_gt = {field: source[field] for field in STRICT_FIELDS}
            strict_gt["primary_images"] = {field: source["primary_images"].get(field) for field in IMAGE_FIELDS}
            raw_catalog = row.get("rich_catalog") or {}
            card = raw_catalog.get("card_text") if include_catalog else None
            catalog_meta = {
                key: raw_catalog.get(key)
                for key in ("title", "category", "facets", "craft", "fabric", "measure", "body", "parts")
                if key in raw_catalog
            }
            garments[spu] = Garment(spu, strict_gt, row["clo3d_asset"], card, catalog_meta)
    return garments


def load_corpus(path, include_catalog):
    return dict(_load_corpus_cached(str(Path(path).resolve()), bool(include_catalog)))


@lru_cache(maxsize=512)
def _cached_image_data_uri(resolved_path: str, max_dim: int = 384, quality: int = 80) -> str:
    """In-memory Pillow JPEG resize + base64 cache (zero subprocess spawns on repeat hits)."""
    p = Path(resolved_path)
    if not p.is_file():
        raise FileNotFoundError(f"Image unavailable: {p}")
    try:
        from PIL import Image, ImageOps
        with Image.open(p) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            if max_dim > 0:
                im.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            im.save(buf, format="JPEG", quality=quality, optimize=False)
            return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception:
        return load_image_as_data_uri(str(p), max_dim=max_dim)


def _image_uri_for_path(path: Path | str, max_dim: int = 384, quality: int = 80) -> str:
    p = Path(path).resolve()
    # Temp uploaded query images live in /tmp or /var/folders; don't pollute long-lived LRU with temp files
    p_str = str(p)
    if "/tmp/" in p_str or "/var/folders/" in p_str:
        try:
            from PIL import Image, ImageOps
            with Image.open(p) as im:
                im = ImageOps.exif_transpose(im).convert("RGB")
                if max_dim > 0:
                    im.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
                buf = io.BytesIO()
                im.save(buf, format="JPEG", quality=quality, optimize=False)
                return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
        except Exception:
            return load_image_as_data_uri(p_str, max_dim=max_dim)
    return _cached_image_data_uri(p_str, max_dim, quality)


def front_reference(garment):
    paths = garment.strict_gt["primary_images"]
    path = paths["model_front"] or next(iter(paths["finished_garment"]), paths["model_back"])
    if not path:
        raise ValueError(f"No raw reference image for {garment.spu}")
    return path


def geometry_text(garment):
    gt = garment.strict_gt
    names = [name.removeprefix(f"{garment.spu}.") for name in gt["block_names"]]
    return (f"DXF format={gt['dxf_format']}, size={gt['size_code']}, blocks={gt['block_count']}, "
            f"piece names={', '.join(names) or 'unavailable'}")


def resize_jpeg(source, output, limit):
    if not source.is_file():
        raise FileNotFoundError(f"Image unavailable: {source}")
    if shutil.which("sips"):
        result = subprocess.run(
            ["sips", "-s", "format", "jpeg", "-s", "formatOptions", "85",
             "-Z", str(limit), str(source), "--out", str(output)],
            capture_output=True, timeout=30,
        )
        if result.returncode or not output.is_file() or not output.stat().st_size:
            raise ValueError(f"Could not resize image: {source}")
    else:
        from PIL import Image, ImageOps

        with Image.open(source) as image:
            resized = ImageOps.exif_transpose(image).convert("RGB")
            resized.thumbnail((limit, limit), Image.Resampling.LANCZOS)
            resized.save(output, "JPEG", quality=85)
    return output


def montage_image(paths, labels):
    """Build a labeled contact sheet with sips Canvas or Pillow."""
    columns = min(3, len(paths))
    rows = math.ceil(len(paths) / columns)
    tile, header, gap = 256, 34, 8
    width = columns * (tile + gap) + gap
    height = rows * (tile + header + gap) + gap
    with tempfile.TemporaryDirectory() as name:
        directory = Path(name)
        output = directory / "montage.jpg"
        if shutil.which("sips"):
            script = directory / "montage.js"
            script.write_text(f"""
const labels = {json.dumps(labels)};
const canvas = new Canvas({width}, {height});
const ctx = canvas.getContext("2d");
ctx.fillStyle = "#dbe2e8";
ctx.fillRect(0, 0, {width}, {height});
sips.images.forEach((image, i) => {{
  const x = {gap} + (i % {columns}) * {tile + gap};
  const y = {gap} + Math.floor(i / {columns}) * {tile + header + gap};
  const size = image.sizeToFitLongestEdge({tile});
  ctx.fillStyle = "#f5f5f5";
  ctx.fillRect(x, y + {header}, {tile}, {tile});
  ctx.drawImage(image, x + ({tile} - size.width) / 2,
    y + {header} + ({tile} - size.height) / 2, size.width, size.height);
  ctx.fillStyle = "#18272f";
  ctx.fillRect(x, y, {tile}, {header});
  ctx.fillStyle = "#ffffff";
  ctx.font = "bold 22px Helvetica";
  ctx.fillText(labels[i], x + 12, y + 25);
}});
if (sips.images.length === labels.length) {{
  new Output(ctx, "montage.jpg", "jpeg").addToQueue();
}}
""", encoding="utf-8")
            result = subprocess.run(
                ["sips", "--js", str(script), *(str(path) for path in paths), "--out", name],
                capture_output=True, timeout=30,
            )
            if result.returncode or not output.is_file() or not output.stat().st_size:
                raise ValueError("Could not render a contact sheet from the supplied ground-truth images")
        else:
            from PIL import Image, ImageDraw, ImageFont, ImageOps

            canvas = Image.new("RGB", (width, height), "#dbe2e8")
            draw = ImageDraw.Draw(canvas)
            try:
                font = ImageFont.truetype("DejaVuSans-Bold.ttf", 22)
            except OSError:
                font = ImageFont.load_default()
            for i, (path, label) in enumerate(zip(paths, labels)):
                x = gap + (i % columns) * (tile + gap)
                y = gap + (i // columns) * (tile + header + gap)
                with Image.open(path) as image:
                    panel = ImageOps.pad(ImageOps.exif_transpose(image).convert("RGB"),
                                         (tile, tile), Image.Resampling.LANCZOS, color="#f5f5f5")
                canvas.paste(panel, (x, y + header))
                draw.rectangle((x, y, x + tile - 1, y + header - 1), fill="#18272f")
                draw.text((x + 12, y + 3), label, fill="white", font=font)
            canvas.save(output, "JPEG", quality=88)
        return load_image_as_data_uri(str(output), max_dim=0)


def probability(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value <= 1:
        return float(value)
    return None


def choice_probabilities(answer, labels):
    """Read the observed list of {value, probability} entries only when complete."""
    raw = answer.get("probabilities")
    if isinstance(raw, list):
        values = {entry.get("value"): probability(entry.get("probability"))
                  for entry in raw if isinstance(entry, dict)}
        if len(raw) == len(labels) and values.keys() == set(labels) and None not in values.values():
            return values
    return None


def predicate(answers, name):
    answer = answers.get(name, {})
    return probability(answer.get("probability")) if answer.get("type") == "predicate" else None


def gateway_request(prompt, media, questions, api_key, timeout_s):
    content = [{"type": "input_text", "text": prompt}, *media]
    gateway_input = [{"role": "user", "content": content}] if media else prompt
    payload = {"model": DEFAULT_LUNA_MODEL, "input": gateway_input, "questions": questions}
    attempts = []
    start = time.perf_counter()
    max_attempts = 5
    answers = None
    receipt = None
    for attempt in range(max_attempts):
        attempt_start = time.perf_counter()
        status = None
        try:
            body = _default_http_post_json(DECISIONS_URL, payload, api_key, timeout_s)
        except HTTPError as error:
            status = error.code
            if status not in (429, 500, 502, 503, 504) or attempt == max_attempts - 1:
                raise GatewayError(f"JEV HTTP {status} after {attempt + 1} attempt(s)") from None
        except (URLError, TimeoutError, OSError, http.client.HTTPException) as error:
            if attempt == max_attempts - 1:
                raise GatewayError(
                    f"JEV network request failed ({type(error).__name__}) after {attempt + 1} attempts"
                ) from None
        except ValueError:
            status = "invalid_json"
            if attempt == max_attempts - 1:
                raise GatewayError(f"JEV returned invalid JSON after {attempt + 1} attempt(s)") from None
        else:
            try:
                if not isinstance(body, dict):
                    raise ValueError
                answers = {answer["name"]: answer for answer in body["answers"]}
                usage = body["usage"]
                cost = Decimal(str(body["provider_metadata"]["gateway"]["cost"]))
                if not cost.is_finite() or cost < 0:
                    raise ValueError
                attempts.append({"http_status": 200, "latency_s": round(time.perf_counter() - attempt_start, 6)})
                receipt = {
                    "http_attempts": attempts,
                    "latency_s": round(time.perf_counter() - start, 6),
                    "input_tokens": int(usage["input_tokens"]),
                    "output_tokens": int(usage["output_tokens"]),
                    "cost_usd": float(cost),
                }
                break
            except (AttributeError, KeyError, TypeError, ValueError, ArithmeticError):
                status = "malformed_body"
                if attempt == max_attempts - 1:
                    raise GatewayError(
                        f"JEV omitted answers or usable gateway accounting after {attempt + 1} attempt(s)"
                    ) from None
        attempts.append({"http_status": status, "latency_s": round(time.perf_counter() - attempt_start, 6)})
        time.sleep(min(1.0, 0.15 * (2 ** attempt)) + random.uniform(0.02, 0.08))

    return answers, receipt


def balanced_groups(garments, count):
    size, larger = divmod(len(garments), count)
    offset = 0
    for index in range(count):
        end = offset + size + (index < larger)
        yield garments[offset:end]
        offset = end


def elimination_pairs(garments, group_size, advance, target):
    count = max(math.ceil(len(garments) / group_size), math.ceil(target / advance))
    groups = list(balanced_groups(garments, count))
    quotas = [min(advance, len(group)) for group in groups]
    survivors = sum(quotas)
    if (survivors == len(garments) or survivors - target < advance
            or math.ceil(survivors / group_size) * advance < target):
        for _ in range(survivors - max(target, count)):
            quotas[max(range(count), key=quotas.__getitem__)] -= 1
    return zip(groups, quotas)


class JevTournamentRetriever:
    """Run a query with a shared network pool and two local image workers."""

    def __init__(self, *, api_key, query_text, query_image, custom_instructions,
                 group_size, advance_top_m, timeout_s, network, media, image_dir):
        self.api_key = api_key
        self.query_text = query_text
        self.query_image = query_image
        self.custom_instructions = custom_instructions
        self.group_size = group_size
        self.advance_top_m = advance_top_m
        self.timeout_s = timeout_s
        self.network = network
        self.media = media
        self.image_dir = image_dir
        self.image_jobs = {}
        self.image_lock = Lock()
        self.trace = []

    def bounded_image(self, path, limit):
        key = (path.resolve(), limit)
        with self.image_lock:
            if key not in self.image_jobs:
                output = self.image_dir / f"{len(self.image_jobs)}.jpg"
                self.image_jobs[key] = self.media.submit(resize_jpeg, path, output, limit)
            job = self.image_jobs[key]
        return job.result()

    def comparison_input(self, garments, mode):
        labels = list(ascii_uppercase[:len(garments)])
        cards = mode in ("catalog_cards", "catalog_and_originals")
        originals = mode in ("original_images", "catalog_and_originals")
        montage = mode == "strict_montage"
        details = {
            "mode": mode,
            "query_image": self.query_image is not None,
            "catalog_cards": len(garments) if cards else 0,
            "candidate_image_count": len(garments) if montage or originals else 0,
            "image_layout": "labeled_contact_sheet" if montage else "separate_images",
            "dxf_fields": ["dxf_format", "size_code", "block_count", "block_names"],
        }
        if not details["candidate_image_count"] and not self.query_image:
            details["image_layout"] = None

        lines = [COMPARISON_GUIDANCE]
        if self.query_text:
            lines.append(f"Target description: {self.query_text}")
        if self.query_image:
            lines.append("Use the image marked QUERY as the target reference.")
        for label, garment in zip(labels, garments):
            lines.append(f"Candidate {label}: {geometry_text(garment)}")
            if cards:
                lines.append(f"Catalog card {label}: {garment.card}")
        if montage:
            lines.append("Match each candidate to its letter in the contact sheet.")
        if self.custom_instructions:
            lines.append(f"Additional query instructions:\n{self.custom_instructions}")

        media = []
        if montage:
            paths = [ASSET_ROOT / garment.strict_gt["thumbnail_path"] for garment in garments]
            panel_labels = labels
            if self.query_image:
                paths.insert(0, self.bounded_image(self.query_image, 256))
                panel_labels = ["QUERY", *labels]
            uri = self.media.submit(montage_image, paths, panel_labels).result()
            media.append({"type": "input_image", "image_url": uri})
        else:
            if self.query_image:
                limit = 256 if mode == "catalog_cards" else 320
                uri = _image_uri_for_path(self.query_image, max_dim=limit, quality=78)
                media.extend([{"type": "input_text", "text": "QUERY reference photo"}, {"type": "input_image", "image_url": uri}])
            if originals:
                for label, garment in zip(labels, garments):
                    uri = _image_uri_for_path(ASSET_ROOT / front_reference(garment), max_dim=288, quality=78)
                    media.extend([{"type": "input_text", "text": f"Candidate {label} reference photo"}, {"type": "input_image", "image_url": uri}])

        return "\n".join(lines), media, details

    def play(self, match):
        remaining = list(match.garments)
        advanced = []
        events = []
        while len(advanced) < match.slots:
            slots = match.slots - len(advanced)
            labels = dict(zip(ascii_uppercase, remaining))
            event = {
                "stage": match.stage,
                "seed": match.seed,
                "round": match.round,
                "group": match.group,
                "comparison": len(events) + 1,
                "open_slots": slots,
                "candidates": {label: garment.spu for label, garment in labels.items()},
                "winner": None,
                "probabilities": None,
                "confidence": None,
                "has_strong_match": None,
                "http_attempts": [],
                "latency_s": 0.0,
                "input_tokens": 0,
                "output_tokens": 0,
                "cost_usd": 0.0,
            }
            score_single = len(match.garments) == 1 and match.stage in ("pointwise", "final_rank")
            if len(remaining) == 1 and not score_single:
                picked = remaining
                event["selection"] = "bye"
            else:
                prompt, media, details = self.comparison_input(remaining, match.evidence)
                event["evidence"] = details
                if len(remaining) == 1:
                    answers, receipt = gateway_request(
                        prompt, media, [RELEVANCE, STRONG_MATCH], self.api_key, self.timeout_s,
                    )
                    event["relevance"] = predicate(answers, "relevance")
                    if event["relevance"] is None:
                        raise GatewayError("JEV did not score pointwise relevance")
                    picked = remaining
                    event["selection"] = "relevance_predicate"
                else:
                    question = {
                        "name": "winner",
                        "type": "choice",
                        "instructions": "Choose the one candidate that best matches the target garment.",
                        "choices": [{"value": label, "description": f"Candidate {label}"} for label in labels],
                    }
                    answers, receipt = gateway_request(
                        prompt, media, [question, STRONG_MATCH], self.api_key, self.timeout_s,
                    )
                    choice = answers.get("winner", {})
                    if choice.get("type") == "refusal":
                        # A weak group may have no strong match. This round still needs a relative winner.
                        relative_question = {
                            **question,
                            "instructions": (
                                "Choose the closest candidate relative to this group for use as a sewing-pattern "
                                "reference. Even if every option matches poorly, choose the candidate with the "
                                "fewest construction differences. Use has_strong_match to convey whether any "
                                "option is a close match."
                            ),
                        }
                        answers, comparison = gateway_request(
                            prompt, media, [relative_question, STRONG_MATCH], self.api_key, self.timeout_s,
                        )
                        event["retry_reason"] = "relative_choice_after_refusal"
                        receipt["http_attempts"].extend(comparison["http_attempts"])
                        for field in ("latency_s", "input_tokens", "output_tokens", "cost_usd"):
                            receipt[field] += comparison[field]
                        choice = answers.get("winner", {})
                    winner = choice.get("choice")
                    if choice.get("type") != "choice" or not isinstance(winner, str) or winner not in labels:
                        raise GatewayError("JEV did not select a valid candidate")
                    event["winner"] = labels[winner].spu
                    event["confidence"] = probability(choice.get("confidence"))
                    probs = choice_probabilities(choice, labels)
                    if probs is not None:
                        order = sorted(labels, key=lambda label: (-probs[label], label != winner, label))
                        picked = [labels[label] for label in order[:slots]]
                        event["probabilities"] = {garment.spu: probs[label] for label, garment in labels.items()}
                        event["selection"] = "choice_probabilities"
                    else:
                        picked = [labels[winner]]
                        event["selection"] = "winner_only"
                event["has_strong_match"] = predicate(answers, "has_strong_match")
                event.update(receipt)
            event["advanced_spus"] = [garment.spu for garment in picked]
            events.append(event)
            advanced.extend(picked)
            remaining = [garment for garment in remaining if garment not in picked]
        return advanced, events

    def eliminate(self, pools, target, stage, evidence, advance):
        pools = dict(pools)
        shuffles = {seed: random.Random(1009 + seed if seed is not None else 2003) for seed in pools}
        round_number = 0
        while any(len(pool) > target for pool in pools.values()):
            round_number += 1
            games = []
            next_pools = {}
            for seed, pool in pools.items():
                if len(pool) <= target:
                    next_pools[seed] = pool
                    continue
                shuffled = list(pool)
                shuffles[seed].shuffle(shuffled)
                pairs = elimination_pairs(shuffled, self.group_size, advance, target)
                games.extend(Match(stage, evidence, seed, round_number, i, group, quota)
                             for i, (group, quota) in enumerate(pairs, 1))
                next_pools[seed] = []
            for game, (selected, events) in zip(games, self.network.map(self.play, games)):
                next_pools[game.seed].extend(selected)
                self.trace.extend(events)
            pools = next_pools
        return pools

    def rank_finalists(self, finalists, evidence):
        ranked = []
        remaining = list(finalists)
        while len(remaining) > self.group_size:
            stage = f"final_rank_{len(ranked) + 1}"
            winner, = self.eliminate({None: remaining}, 1, stage, evidence, 1)[None]
            ranked.append(winner)
            remaining.remove(winner)
        tail, events = self.play(Match("final_rank", evidence, None, 1, 1, remaining, len(remaining)))
        self.trace.extend(events)
        return [*ranked, *tail]

    def run(self, candidates, track, finalists_k, top_k, seeds):
        if track == "pointwise_baseline":
            games = [Match("pointwise", "catalog_and_originals", None, 1, i, [garment], 1)
                     for i, garment in enumerate(candidates, 1)]
            scored = []
            for (garment,), events in self.network.map(self.play, games):
                scored.append((events[0]["relevance"], garment.spu, garment))
                self.trace.extend(events)
            return [garment for _, _, garment in sorted(scored, key=lambda row: (-row[0], row[1]))[:top_k]], [], {}

        visuals = track == "track_a_visual_gt"
        image_only_query = self.query_image is not None and not self.query_text
        first_evidence = "strict_montage" if (visuals or image_only_query) else "catalog_cards"
        final_evidence = "original_images"
        brackets = self.eliminate(
            {seed: candidates for seed in range(seeds)}, finalists_k, "qualifiers", first_evidence, self.advance_top_m,
        )
        seed_finalists = {str(seed): [garment.spu for garment in pool] for seed, pool in brackets.items()}
        finalists = list({garment.spu: garment for pool in brackets.values() for garment in pool}.values())
        if len(finalists) > finalists_k:
            finalists = self.eliminate(
                {None: finalists}, finalists_k, "seed_playoff", first_evidence, self.advance_top_m,
            )[None]
        group_count = math.ceil(len(finalists) / self.group_size)
        finals_advance = min(self.group_size - 1, math.ceil(top_k / group_count))
        ranked_pool = self.eliminate({None: finalists}, top_k, "visual_finals", final_evidence, finals_advance)[None]
        return self.rank_finalists(ranked_pool, final_evidence), finalists, seed_finalists


def image_parts(label, path):
    return [
        {"type": "input_text", "text": label},
        {"type": "input_image", "image_url": load_image_as_data_uri(str(path), max_dim=0)},
    ]


def _existing_relpath(rel_or_abs: Path | str | None) -> str | None:
    if not rel_or_abs:
        return None
    p = Path(rel_or_abs)
    full = p if p.is_absolute() else (ROOT / p)
    if not full.is_file():
        return None
    try:
        return str(full.resolve().relative_to(ROOT.resolve()))
    except ValueError:
        return str(full.resolve())


def _summarize_design_spec(spec_path: Path) -> dict | None:
    if not spec_path.is_file():
        return None
    try:
        raw = json.loads(spec_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(raw, dict):
        return None
    return {
        "spu": raw.get("spu"),
        "category": raw.get("category"),
        "sleeve_bucket": raw.get("sleeve_bucket"),
        "allow_cropped": raw.get("allow_cropped"),
        "colorway": raw.get("colorway"),
        "fabric_presets": raw.get("fabric_presets"),
        "structural_pieces": raw.get("structural_pieces"),
        "drafted_dimensions_mm": raw.get("drafted_dimensions_mm"),
        "visual_observations": raw.get("visual_observations"),
    }


def resolve_pattern_assets(garment: Garment, include_design_specs: bool = True) -> dict:
    """Resolve verified local DXFs, design specs, 3D garments, and renders for pattern experts."""
    gt = garment.strict_gt
    ca = garment.clo3d_asset or {}
    gdir_raw = ca.get("garment_dir")
    gdir = (ROOT / gdir_raw) if gdir_raw else None
    spu = garment.spu

    clo3d_dxf = None
    zprj_path = None
    obj_path = None
    design_spec_path = None
    design_spec_summary = None
    pattern_2d_png = None
    render_front_png = None
    render_back_png = None
    verification_report_path = None

    if gdir is not None and gdir.is_dir():
        clo3d_dxf = _existing_relpath(gdir / f"{spu}_pattern.dxf")
        if clo3d_dxf is None:
            dxfs = sorted(gdir.glob("*.dxf"))
            if dxfs:
                clo3d_dxf = _existing_relpath(dxfs[0])
        zprj_path = _existing_relpath(gdir / f"{spu}_final.zprj")
        if zprj_path is None:
            zprjs = sorted(gdir.glob("*.zprj"))
            if zprjs:
                zprj_path = _existing_relpath(zprjs[0])
        obj_path = _existing_relpath(gdir / f"{spu}_garment.obj")
        spec_file = gdir / "design_spec.json"
        design_spec_path = _existing_relpath(spec_file)
        if include_design_specs and design_spec_path is not None:
            design_spec_summary = _summarize_design_spec(spec_file)
        pattern_2d_png = _existing_relpath(gdir / "pattern_2d.png")
        render_front_png = _existing_relpath(gdir / "render_front.png")
        render_back_png = _existing_relpath(gdir / "render_back.png")
        verification_report_path = _existing_relpath(gdir / "verification_report.json")

    factory_dxf_rel = _existing_relpath(gt.get("dxf_path"))
    return {
        "factory_dxf": {
            "path": factory_dxf_rel or gt.get("dxf_path"),
            "exists": factory_dxf_rel is not None,
            "dxf_format": gt.get("dxf_format"),
            "size_code": gt.get("size_code"),
            "block_count": gt.get("block_count"),
            "block_names": gt.get("block_names"),
        },
        "clo3d_dxf": clo3d_dxf,
        "zprj_path": zprj_path,
        "obj_path": obj_path,
        "design_spec_path": design_spec_path,
        "design_spec_summary": design_spec_summary,
        "pattern_2d_png": pattern_2d_png,
        "render_front_png": render_front_png,
        "render_back_png": render_back_png,
        "verification_report_path": verification_report_path,
        "viewer_slug": ca.get("viewer_slug"),
        "catalog_spec": garment.rich_catalog,
    }


def compare_expected_vs_candidate(expected_garment: dict | None, garment: Garment, pattern_assets: dict) -> dict | None:
    """Compare Stage-1 JEV expected garment features against a candidate's verified metadata."""
    if not expected_garment or not isinstance(expected_garment.get("features"), dict):
        return None
    feats = expected_garment["features"]
    rc = garment.rich_catalog or {}
    facets = rc.get("facets") or {}
    spec = pattern_assets.get("design_spec_summary") or {}

    matched = []
    deltas = []

    def check_feature(key, expected_val, cand_val, is_match, action_zh, action_en):
        if not expected_val or not cand_val:
            return
        conf = (feats.get(key) or {}).get("confidence")
        if is_match:
            matched.append({
                "feature": key,
                "expected": expected_val,
                "candidate": cand_val,
                "confidence": conf,
            })
        else:
            deltas.append({
                "feature": key,
                "expected": expected_val,
                "candidate": cand_val,
                "confidence": conf,
                "pattern_action_zh": action_zh,
                "pattern_action_en": action_en,
            })

    exp_cat = (feats.get("garment_category") or {}).get("value")
    cand_cat = rc.get("category")
    check_feature(
        "garment_category", exp_cat, cand_cat,
        exp_cat == cand_cat,
        f"底版品类为「{cand_cat}」，目标为「{exp_cat}」；导入前核对廓形松量与结构裁片数量。",
        f"Base category is {cand_cat} vs target {exp_cat}; verify silhouette ease and panel topology.",
    )

    exp_fit = (feats.get("fit_silhouette") or {}).get("value")
    cand_fit = facets.get("fit")
    fit_ok = (exp_fit == cand_fit)
    check_feature(
        "fit_silhouette", exp_fit, cand_fit,
        fit_ok,
        f"底版合体度为「{cand_fit}」，目标为「{exp_fit}」；{'仅微调侧缝松量' if (exp_fit, cand_fit) in FIT_ADJACENT else '需重调胸腰摆围度松量与袖窿深'}。",
        f"Base fit is {cand_fit} vs target {exp_fit}; adjust bodice ease and armhole depth accordingly.",
    )

    exp_neck = (feats.get("neckline_family") or {}).get("value")
    cand_neck = facets.get("neck")
    neck_members = NECKLINE_FAMILY_MEMBERS.get(exp_neck, {exp_neck})
    check_feature(
        "neckline_family", exp_neck, cand_neck,
        cand_neck in neck_members,
        f"底版领型为「{cand_neck}」，目标为「{exp_neck}」；需重绘前后领窝曲线并替换领条/领片。",
        f"Base neckline is {cand_neck} vs target {exp_neck}; re-draft front/back neck curves and collar/binding piece.",
    )

    exp_sleeve = (feats.get("sleeve_length") or {}).get("value")
    cand_sleeve = facets.get("sleeveLength")
    sleeve_members = SLEEVE_FAMILY_MEMBERS.get(exp_sleeve, {exp_sleeve})
    check_feature(
        "sleeve_length", exp_sleeve, cand_sleeve,
        cand_sleeve in sleeve_members,
        f"底版袖长为「{cand_sleeve}」，目标为「{exp_sleeve}」；需调整袖长与袖口围度或改无袖包边。",
        f"Base sleeve length is {cand_sleeve} vs target {exp_sleeve}; lengthen/shorten sleeve or convert armhole finish.",
    )

    exp_len = (feats.get("garment_length") or {}).get("value")
    if isinstance(spec.get("allow_cropped"), bool) and exp_len:
        cand_len = "短款" if spec["allow_cropped"] else "常规款"
        check_feature(
            "garment_length", exp_len, cand_len,
            exp_len == cand_len,
            f"底版衣长倾向「{cand_len}」，目标为「{exp_len}」；沿下摆加长或裁短并同步校正侧缝弧度。",
            f"Base length leans {cand_len} vs target {exp_len}; adjust hem length and side-seam taper.",
        )

    compared = len(matched) + len(deltas)
    return {
        "matched_features": matched,
        "adaptation_deltas": deltas,
        "match_count": len(matched),
        "compared_count": compared,
        "match_ratio": round(len(matched) / compared, 4) if compared else None,
    }


def extract_garment_features_jev(
    *,
    query_text: str | None = None,
    query_image_path: str | Path | None = None,
    query_image_uri: str | None = None,
    query_spu: str | None = None,
    corpus_path: str | Path = DEFAULT_CORPUS,
    timeout_s: float = 15.0,
    api_key: str | None = None,
    image_dir: Path | None = None,
    media_pool: ThreadPoolExecutor | None = None,
) -> dict:
    """Extract structured expected garment features in one 0-output-token JEV/Luna-Decision call."""
    query_text = (query_text or "").strip()
    if not (query_text or query_image_path or query_spu):
        raise ValueError("Provide query_text, query_image_path, or query_spu")

    image_path = Path(query_image_path) if query_image_path else None
    if query_spu and image_path is None:
        corpus = load_corpus(corpus_path, include_catalog=False)
        if query_spu not in corpus:
            raise ValueError(f"Query SPU is absent from the corpus: {query_spu}")
        image_path = ROOT / front_reference(corpus[query_spu])
    if image_path is not None and not image_path.is_file():
        raise FileNotFoundError(f"Query image unavailable: {image_path}")

    if api_key is None:
        try:
            api_key = resolve_gateway_api_key()
        except (OSError, ValueError, RuntimeError):
            raise GatewayError("Could not resolve Vercel AI Gateway credentials") from None

    lines = [FEATURE_EXTRACTION_GUIDANCE]
    if query_text:
        lines.append(f"Design idea / text brief: {query_text}")
    if image_path is not None:
        lines.append("Inspect the attached DESIGN reference image closely.")
    prompt = "\n".join(lines)

    media = []
    temp_ctx = None
    try:
        if query_image_uri:
            media = [{"type": "input_text", "text": "DESIGN reference image"}, {"type": "input_image", "image_url": query_image_uri}]
        elif image_path is not None:
            uri = _image_uri_for_path(image_path, max_dim=384, quality=80)
            media = [{"type": "input_text", "text": "DESIGN reference image"}, {"type": "input_image", "image_url": uri}]

        answers, receipt = gateway_request(
            prompt, media, list(FEATURE_QUESTIONS), api_key, timeout_s,
        )
    finally:
        if temp_ctx is not None:
            temp_ctx.cleanup()

    features = {}
    predicates = {}
    for question in FEATURE_QUESTIONS:
        qname = question["name"]
        answer = answers.get(qname, {})
        if question["type"] == "choice":
            choice_labels = [c["value"] for c in question["choices"]]
            probs = choice_probabilities(answer, choice_labels)
            selected = answer.get("choice") if answer.get("type") == "choice" else None
            conf = probability(answer.get("confidence"))
            if selected not in choice_labels and probs:
                selected = max(choice_labels, key=lambda lbl: probs[lbl])
                conf = probs[selected]
            top_alts = (
                [{"value": k, "probability": round(v, 4)}
                 for k, v in sorted(probs.items(), key=lambda item: -item[1])[:3]]
                if probs else []
            )
            features[qname] = {
                "value": selected,
                "confidence": round(conf, 4) if conf is not None else None,
                "top_alternatives": top_alts,
                "probabilities": probs,
            }
        else:
            prob = predicate(answers, qname)
            predicates[qname] = {
                "value": (prob >= 0.5) if prob is not None else None,
                "probability": round(prob, 4) if prob is not None else None,
            }

    def fval(name):
        return (features.get(name) or {}).get("value") or "未知"

    pred_tags_zh = []
    pred_tags_en = []
    if (predicates.get("is_asymmetric") or {}).get("value"):
        pred_tags_zh.append("不对称结构")
        pred_tags_en.append("asymmetric structure")
    if (predicates.get("needs_collar_piece") or {}).get("value"):
        pred_tags_zh.append("独立领片/驳领")
        pred_tags_en.append("separate collar/lapel piece")
    if (predicates.get("needs_bodice_shaping") or {}).get("value"):
        pred_tags_zh.append("大身省道/分割塑形")
        pred_tags_en.append("bodice darts/shaping seams")

    in_scope = (predicates.get("in_tops_corpus_scope") or {}).get("value")
    in_scope_prob = (predicates.get("in_tops_corpus_scope") or {}).get("probability")

    summary_zh = (
        f"预期款式：{fval('garment_category')}（{fval('fit_silhouette')} · {fval('neckline_family')} · "
        f"{fval('sleeve_length')}/{fval('sleeve_construction')} · {fval('garment_length')} · "
        f"{fval('closure_type')} · {fval('fabric_family')}"
        + (f" · {'/'.join(pred_tags_zh)}" if pred_tags_zh else "")
        + "）"
    )
    summary_en = (
        f"Expected garment: category={fval('garment_category')}, fit={fval('fit_silhouette')}, "
        f"neckline={fval('neckline_family')}, sleeve={fval('sleeve_length')} ({fval('sleeve_construction')}), "
        f"length={fval('garment_length')}, closure={fval('closure_type')}, fabric={fval('fabric_family')}"
        + (f", traits=[{', '.join(pred_tags_en)}]" if pred_tags_en else "")
    )

    guidance_lines = [
        f"JEV extracted target garment profile: {summary_en}.",
        "Prioritize candidates matching the extracted category, fit, neckline family, sleeve length, "
        "sleeve construction, closure, and asymmetry/collar traits.",
    ]
    if in_scope is False:
        guidance_lines.append(
            f"Note: extracted garment appears outside the women's tops corpus (in_tops_corpus_scope={in_scope_prob}); "
            "mark has_strong_match=false unless a candidate genuinely matches the target structure."
        )

    trace_event = {
        "stage": "feature_extraction",
        "seed": None,
        "round": 0,
        "group": 1,
        "comparison": 1,
        "open_slots": 0,
        "candidates": {},
        "winner": None,
        "probabilities": None,
        "confidence": None,
        "has_strong_match": None,
        "selection": "jev_feature_extraction",
        "advanced_spus": [],
        "evidence": {
            "mode": "visual_and_text" if (image_path and query_text) else ("visual_only" if image_path else "text_only"),
            "query_image": image_path is not None,
            "query_text": bool(query_text),
            "question_count": len(FEATURE_QUESTIONS),
        },
        **receipt,
    }
    return {
        "model": DEFAULT_LUNA_MODEL,
        "input_mode": trace_event["evidence"]["mode"],
        "query": {
            "text": query_text or None,
            "spu": query_spu,
            "image_path": str(image_path) if image_path else None,
        },
        "summary_zh": summary_zh,
        "summary_en": summary_en,
        "features": features,
        "predicates": predicates,
        "in_tops_corpus_scope": in_scope,
        "in_tops_corpus_scope_probability": in_scope_prob,
        "retrieval_guidance_text": "\n".join(guidance_lines),
        "gateway_receipt": receipt,
        "trace_event": trace_event,
    }


def export_pattern_expert_handoff(result: dict, output_dir: str | Path, *, factory_only: bool = False) -> dict:
    """Write dual-audience JSON + Markdown handoff pack for human patternmakers and AI agents."""
    dest = Path(output_dir)
    dest.mkdir(parents=True, exist_ok=True)
    json_path = dest / "pattern_expert_handoff.json"
    md_path = dest / "PATTERN_EXPERT_BRIEF.md"

    expected = result.get("expected_garment") or {}
    hits = result.get("top_k") or []
    asset_caption = "工厂原版 DXF" if factory_only else "工厂 DXF / CLO3D DXF / design_spec.json / .zprj"
    adaptation_workflow = "adapt_factory_dxf" if factory_only else "adapt_top_retrieved_base_pattern_and_design_spec"

    handoff_payload = {
        "schema_version": "sewproof.pattern_expert_handoff.v1",
        "retrieval_method": "jev_luna_decisions_tournament",
        "uses_rag_or_embeddings": False,
        "model": result.get("model", DEFAULT_LUNA_MODEL),
        "track": result.get("track"),
        "query": result.get("query"),
        "expected_garment": {
            key: expected.get(key)
            for key in ("input_mode", "summary_zh", "summary_en", "features", "predicates",
                        "in_tops_corpus_scope", "in_tops_corpus_scope_probability", "dual_track_v3")
        } if expected else None,
        "agent_high_confidence_tags": result.get("agent_high_confidence_tags"),
        "no_close_match": result.get("no_close_match"),
        "has_strong_match_max": result.get("has_strong_match_max"),
        "recommended_workflow": (
            "draft_from_scratch_no_close_base_pattern"
            if result.get("no_close_match")
            else adaptation_workflow
        ),
        "candidates": [
            {
                "rank": h.get("rank"),
                "spu": h.get("spu"),
                "score": h.get("score"),
                "rounds_won": h.get("rounds_won"),
                "pattern_assets": h.get("pattern_assets"),
                "feature_comparison": h.get("feature_comparison"),
                "strict_gt": h.get("strict_gt"),
            }
            for h in hits
        ],
        "telemetry": {
            "total_calls": result.get("total_calls"),
            "total_input_tokens": result.get("total_input_tokens"),
            "total_output_tokens": result.get("total_output_tokens"),
            "total_cost_usd": result.get("total_cost_usd"),
            "elapsed_s": result.get("elapsed_s"),
        },
    }

    lines = [
        "# SewProof 纸样参考检索与改版交接包（JEV / LUNA-Decision 锦标赛 · 零向量 RAG）",
        "",
        "## Human TL;DR",
        "",
        f"- **预期款式画像**：{expected.get('summary_zh') or '未运行阶段一特征提取'}",
        f"- **检索引擎**：`{result.get('model')}` · 轨道 `{result.get('track')}`（纯决策锦标赛，零 RAG / 零 Embedding / 0 输出 Token）",
        f"- **匹配结论**：{'⚠️ 库内无相近基版（no_close_match=true），建议从零起版。' if result.get('no_close_match') else f'✅ 已召回 Top-{len(hits)} 份可试版参考基版（含{asset_caption}）。'}",
        f"- **网关账单**：{result.get('total_calls', 0)} 次调用 · {result.get('total_output_tokens', 0)} 输出 Token · ${float(result.get('total_cost_usd') or 0):.4f} · {float(result.get('elapsed_s') or 0):.2f}s",
        "",
    ]

    if expected and expected.get("features"):
        lines.extend([
            "## 1. 阶段一提取的预期成衣特征（JEV Visual / Text Decisions）",
            "",
            "| 特征维度 | 判定值 | 置信度 |",
            "| --- | --- | --- |",
        ])
        for fname, fdata in expected["features"].items():
            conf = fdata.get("confidence")
            conf_str = f"{conf:.1%}" if isinstance(conf, (int, float)) else "—"
            lines.append(f"| `{fname}` | {fdata.get('value') or '—'} | {conf_str} |")
        lines.append("")

    v3_risks = ((expected or {}).get("dual_track_v3") or {}).get("triggered_clo3d_risks") or []
    if v3_risks:
        lines.extend([
            "## 1B. CLO3D 试版高发避坑提醒（V3.0 Track-2 风险轨）",
            "",
            "| 风险桶 | 触发概率 | 关联实测规则数 | 首要防错要点 |",
            "| --- | --- | --- | --- |",
        ])
        for rk in v3_risks[:6]:
            prob_str = f"{float(rk.get('probability') or 0.0):.0%}"
            lines.append(
                f"| {rk.get('short_label_zh') or rk.get('bucket_id')} | {prob_str} | "
                f"{rk.get('rule_count', 0)} 条 | {rk.get('top_anti_mistake_cn') or '—'} |"
            )
        lines.append("")

    if hits:
        columns = ["排名", "SPU", "工厂 DXF"]
        if not factory_only:
            columns.extend(["Design Spec", "3D ZPRJ"])
        columns.extend(["特征命中", "建议改版点"])
        lines.extend([
            "## 2. 阶段二锦标赛召回的参考款式与可试版资产",
            "",
            "| " + " | ".join(columns) + " |",
            "| " + " | ".join(["---"] * len(columns)) + " |",
        ])
        for h in hits:
            pa = h.get("pattern_assets") or {}
            fc = h.get("feature_comparison") or {}
            fdxf = (pa.get("factory_dxf") or {}).get("path") or "—"
            ratio = f"{fc.get('match_count', 0)}/{fc.get('compared_count', 0)}" if fc else "—"
            deltas = "; ".join(d["pattern_action_zh"] for d in (fc.get("adaptation_deltas") or [])[:2]) or "结构高度一致，可直接试版核对尺寸"
            cells = [f"Top-{h['rank']}", f"`{h['spu']}`", f"`{fdxf}`"]
            if not factory_only:
                cells.extend(f"`{pa.get(key) or '—'}`" for key in ("design_spec_path", "zprj_path"))
            lines.append("| " + " | ".join([*cells, ratio, deltas]) + " |")
        lines.append("")

    lines.extend([
        "<details><summary>Agent Spec（机器可执行详情）</summary>",
        "",
        "```json",
        json.dumps(handoff_payload, ensure_ascii=False, indent=2),
        "```",
        "",
        "</details>",
        "",
    ])

    json_path.write_text(json.dumps(handoff_payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    md_path.write_text("\n".join(lines), encoding="utf-8")
    return {
        "handoff_dir": str(dest),
        "json_path": str(json_path),
        "markdown_path": str(md_path),
    }


@lru_cache(maxsize=4)
def _load_json_cached(resolved_path: str) -> dict:
    p = Path(resolved_path)
    if not p.is_file():
        return {}
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except (OSError, ValueError):
        return {}


def load_jev_feature_index(path: str | Path = DEFAULT_FEATURE_INDEX) -> dict[str, dict]:
    raw = _load_json_cached(str(Path(path).resolve()))
    items = raw.get("items")
    return items if isinstance(items, dict) else {}


def load_multi_bucket_index(path: str | Path = DEFAULT_MULTI_BUCKET_INDEX) -> dict:
    raw = _load_json_cached(str(Path(path).resolve()))
    if isinstance(raw.get("items"), dict) and isinstance(raw.get("buckets"), list):
        return raw
    return {}


def load_dual_track_v3_index(path: str | Path = DEFAULT_DUAL_TRACK_V3_INDEX) -> dict:
    raw = _load_json_cached(str(Path(path).resolve()))
    if isinstance(raw.get("items"), dict) and isinstance(raw.get("schema"), dict):
        return raw
    return {}


def _v3_cosine_dict(a: dict[str, float], b: dict[str, float]) -> float:
    keys = a.keys() | b.keys()
    num = sum(float(a.get(k, 0.0)) * float(b.get(k, 0.0)) for k in keys)
    na = math.sqrt(sum(float(v) * float(v) for v in a.values()))
    nb = math.sqrt(sum(float(v) * float(v) for v in b.values()))
    return (num / (na * nb)) if (na > 1e-9 and nb > 1e-9) else 0.0


def _v3_smooth_multi_pair(
    q_probs: dict[str, float],
    c_probs: dict[str, float],
    bucket_weights: dict[str, float],
) -> float:
    num = q_norm = c_norm = agree_sum = w_sum = 0.0
    for bid, w in bucket_weights.items():
        wf = float(w)
        qp = float(q_probs.get(bid, 0.0))
        cp = float(c_probs.get(bid, 0.0))
        num += wf * qp * cp
        q_norm += wf * qp * qp
        c_norm += wf * cp * cp
        agree_sum += wf * (1.0 - abs(qp - cp))
        w_sum += wf
    if q_norm < 0.08 and c_norm < 0.08:
        cos = 1.0
    elif q_norm > 1e-9 and c_norm > 1e-9:
        cos = num / (math.sqrt(q_norm) * math.sqrt(c_norm))
    else:
        cos = 0.0
    l1_sim = agree_sum / w_sum if w_sum > 0 else 0.0
    return 0.55 * cos + 0.45 * l1_sim


def score_dual_track_v3_alignment(
    query_v3: dict | None,
    cand_v3: dict | None,
    v3_index: dict | None,
    *,
    include_track2: bool = True,
) -> float:
    """Canonical V3.0 Dual-Track similarity (0.76 Choice + 0.16 T1_Multi + 0.08 T2_Error)."""
    if not query_v3 or not cand_v3 or not v3_index:
        return 0.0
    schema = v3_index.get("schema") or {}
    choice_axes = (schema.get("track1_classification") or {}).get("choice_axes") or []
    t1_multi_weights = v3_index.get("track1_multi_weights") or {}
    t2_err_weights = v3_index.get("track2_err_weights") or {}

    ax_num = 0.0
    ax_den = 0.0
    for ax in choice_axes:
        aid = ax["axis_id"]
        w = float(ax.get("axis_weight") or 1.0)
        q_ax = (query_v3.get("track1_axes") or {}).get(aid) or {}
        c_ax = (cand_v3.get("track1_axes") or {}).get(aid) or {}
        qd = q_ax.get("leaf_probs") or {}
        cd = c_ax.get("leaf_probs") or {}
        if qd and cd:
            dot_l2 = sum(float(qd.get(k, 0.0)) * float(cd.get(k, 0.0)) for k in qd)
            cos_l2 = _v3_cosine_dict(qd, cd)
            sim_l2 = 0.65 * dot_l2 + 0.35 * cos_l2
            qp1 = q_ax.get("parent_probs")
            cp1 = c_ax.get("parent_probs")
            if isinstance(qp1, dict) and isinstance(cp1, dict) and qp1 and cp1:
                dot_l1 = sum(float(qp1.get(k, 0.0)) * float(cp1.get(k, 0.0)) for k in qp1)
                cos_l1 = _v3_cosine_dict(qp1, cp1)
                sim_l1 = 0.65 * dot_l1 + 0.35 * cos_l1
                sim = 0.65 * sim_l1 + 0.35 * sim_l2
            else:
                sim = sim_l2
            ax_num += w * sim
            ax_den += w
    s_choice = (ax_num / ax_den) if ax_den > 0 else 0.0

    s_multi = _v3_smooth_multi_pair(
        query_v3.get("track1_multi_probs") or {},
        cand_v3.get("track1_multi_probs") or {},
        t1_multi_weights,
    )
    if not include_track2 or not t2_err_weights:
        return round(0.82 * s_choice + 0.18 * s_multi, 6)

    s_err = _v3_smooth_multi_pair(
        query_v3.get("track2_error_probs") or {},
        cand_v3.get("track2_error_probs") or {},
        t2_err_weights,
    )
    return round(0.76 * s_choice + 0.16 * s_multi + 0.08 * s_err, 6)


def _v3_extract_choice_dist_mapped(ans: dict, id_to_label: dict[str, str]) -> dict[str, float]:
    labels = list(id_to_label.values())
    ids = list(id_to_label.keys())
    if len(set(labels)) == len(ids):
        raw_probs = choice_probabilities(ans, labels)
        if raw_probs is not None:
            s = sum(raw_probs.values())
            if s > 0:
                return {cid: raw_probs[lbl] / s for cid, lbl in id_to_label.items()}
        ch = ans.get("choice")
        if ch in labels:
            conf = float(ans.get("confidence") or 0.75)
            rem = (1.0 - conf) / max(1, len(ids) - 1) if len(ids) > 1 else 0.0
            return {cid: (conf if lbl == ch else rem) for cid, lbl in id_to_label.items()}
    raw_ids = choice_probabilities(ans, ids)
    if raw_ids is not None:
        s = sum(raw_ids.values())
        if s > 0:
            return {k: v / s for k, v in raw_ids.items()}
    ch = ans.get("choice")
    conf = float(ans.get("confidence") or 0.75)
    if ch in ids:
        rem = (1.0 - conf) / max(1, len(ids) - 1) if len(ids) > 1 else 0.0
        return {k: (conf if k == ch else rem) for k in ids}
    u = 1.0 / max(1, len(ids))
    return {k: u for k in ids}


def _v3_attach_triggered_risks(parsed: dict, v3_index: dict) -> list[dict]:
    rules_map = v3_index.get("track2_failure_rules_by_bucket") or {}
    t2_buckets = {
        b["bucket_id"]: b
        for b in ((v3_index.get("schema") or {}).get("track2_clo3d_error") or {}).get("buckets") or []
    }
    probs = parsed.get("track2_error_probs") or {}
    active = set(parsed.get("track2_error_buckets") or [])
    out = []
    for bid in active:
        b = t2_buckets.get(bid)
        if not b:
            continue
        rules = rules_map.get(bid) or []
        top_rule = rules[0] if rules else {}
        out.append({
            "bucket_id": bid,
            "short_label_zh": b.get("short_label_zh") or bid,
            "bucket_name_zh": b.get("bucket_name_zh") or bid,
            "probability": round(float(probs.get(bid, 0.0)), 4),
            "rule_count": len(rules),
            "top_rule_title_cn": top_rule.get("rule_title_cn"),
            "top_anti_mistake_cn": top_rule.get("anti_mistake_cn"),
        })
    out.sort(key=lambda x: (-x["probability"], -x["rule_count"], x["bucket_id"]))
    return out


def extract_dual_track_v3_jev(
    *,
    query_text: str | None = None,
    query_image_path: str | Path | None = None,
    query_image_uri: str | None = None,
    v3_index: dict,
    timeout_s: float = 15.0,
    api_key: str,
    image_dir: Path | None = None,
) -> tuple[dict, dict]:
    """Run V3.0 Dual-Track extraction (Classification + CLO3D Error-Risk) in 1 Luna-Decisions call."""
    schema = v3_index.get("schema") or {}
    t1 = schema.get("track1_classification") or {}
    t2 = schema.get("track2_clo3d_error") or {}
    questions: list[dict] = []
    for ax in t1.get("choice_axes") or []:
        aid = ax["axis_id"]
        aname = ax["axis_name_zh"]
        if ax.get("nested"):
            questions.append({
                "name": f"{aid}__L1",
                "type": "choice",
                "instructions": f"Inspect ONLY the garment structure for '{aname}'. Pick the SINGLE best parent category.",
                "choices": [{"value": p["parent_name_zh"], "description": p["desc_en"]} for p in ax["parents"]],
            })
            for p in ax["parents"]:
                if len(p["children"]) <= 1:
                    continue
                questions.append({
                    "name": f"{aid}__L2__{p['parent_id']}",
                    "type": "choice",
                    "instructions": (
                        f"Assuming this garment belongs to '{p['parent_name_zh']}' ({p['desc_en']}), "
                        f"pick the SINGLE most accurate sub-type."
                    ),
                    "choices": [{"value": c["bucket_name_zh"], "description": c["desc_en"]} for c in p["children"]],
                })
        else:
            questions.append({
                "name": f"{aid}__FLAT",
                "type": "choice",
                "instructions": f"Inspect ONLY the garment structure for '{aname}'. Pick the SINGLE best category.",
                "choices": [{"value": c["bucket_name_zh"], "description": c["desc_en"]} for c in ax["options"]],
            })
    for b in t1.get("multi_buckets") or []:
        questions.append({"name": b["bucket_id"], "type": "predicate", "instructions": b["question_en_zh"]})
    for b in t2.get("buckets") or []:
        questions.append({"name": b["bucket_id"], "type": "predicate", "instructions": b["visual_question_en"]})

    media = []
    if query_image_uri:
        media = [{"type": "input_image", "image_url": query_image_uri}]
    elif query_image_path:
        media = [{"type": "input_image", "image_url": _image_uri_for_path(query_image_path, max_dim=384, quality=80)}]

    prompt = (
        "Inspect this women's top target as a master 2D apparel patternmaker. "
        "Answer each structural choice axis accurately from visible construction or explicit design brief, "
        "and evaluate each multi-option style and CLO3D drafting-risk predicate independently as YES or NO."
    )
    if query_text:
        prompt += f"\nDesign brief: {query_text}"

    answers, receipt = gateway_request(prompt, media, questions, api_key, timeout_s)

    axes_out: dict = {}
    choice_probs_flat: dict[str, float] = {}
    primary_choice_buckets: list[str] = []
    multi_choice_buckets: list[str] = []
    for ax in t1.get("choice_axes") or []:
        aid = ax["axis_id"]
        sec_thr = float(ax.get("secondary_threshold", 0.31))
        leaf_probs: dict[str, float] = {}
        parent_probs: dict[str, float] = {}
        l1_conf = 0.0
        l2_conf = 0.0
        if ax.get("nested"):
            p_map = {p["parent_id"]: p["parent_name_zh"] for p in ax["parents"]}
            parent_probs = _v3_extract_choice_dist_mapped(answers.get(f"{aid}__L1", {}), p_map)
            top_pid = max(p_map.keys(), key=lambda x: parent_probs[x])
            l1_conf = parent_probs[top_pid]
            for p in ax["parents"]:
                pid = p["parent_id"]
                p_prob = parent_probs[pid]
                c_map = {c["bucket_id"]: c["bucket_name_zh"] for c in p["children"]}
                if len(c_map) == 1:
                    only_cid = next(iter(c_map.keys()))
                    leaf_probs[only_cid] = p_prob
                    if pid == top_pid:
                        l2_conf = p_prob
                else:
                    c_dist = _v3_extract_choice_dist_mapped(answers.get(f"{aid}__L2__{pid}", {}), c_map)
                    for cid in c_map:
                        leaf_probs[cid] = p_prob * c_dist[cid]
                    if pid == top_pid:
                        l2_conf = max(c_dist.values())
        else:
            c_map = {c["bucket_id"]: c["bucket_name_zh"] for c in ax["options"]}
            leaf_probs = _v3_extract_choice_dist_mapped(answers.get(f"{aid}__FLAT", {}), c_map)
            l1_conf = max(leaf_probs.values())
            l2_conf = l1_conf
        tot = sum(leaf_probs.values())
        if tot > 0:
            leaf_probs = {k: round(v / tot, 5) for k, v in leaf_probs.items()}
        ordered_leaves = sorted(leaf_probs.items(), key=lambda kv: (-kv[1], kv[0]))
        primary = ordered_leaves[0][0]
        active = [k for k, v in ordered_leaves if k == primary or v >= sec_thr]
        primary_choice_buckets.append(primary)
        multi_choice_buckets.extend(active)
        choice_probs_flat.update(leaf_probs)
        axes_out[aid] = {
            "primary": primary,
            "primary_prob": round(leaf_probs[primary], 4),
            "active_multi": active,
            "l1_conf": round(l1_conf, 4),
            "l2_conf": round(l2_conf, 4),
            "parent_probs": {k: round(v, 4) for k, v in parent_probs.items()} if parent_probs else None,
            "leaf_probs": leaf_probs,
        }

    t1_multi_probs: dict[str, float] = {}
    t1_multi_active: list[str] = []
    for b in t1.get("multi_buckets") or []:
        bid = b["bucket_id"]
        p = predicate(answers, bid)
        pv = round(float(p if p is not None else 0.0), 4)
        t1_multi_probs[bid] = pv
        if pv >= float(b.get("threshold", 0.45)):
            t1_multi_active.append(bid)

    t2_err_probs: dict[str, float] = {}
    t2_err_active: list[str] = []
    for b in t2.get("buckets") or []:
        bid = b["bucket_id"]
        p = predicate(answers, bid)
        pv = round(float(p if p is not None else 0.0), 4)
        t2_err_probs[bid] = pv
        if pv >= float(b.get("threshold", 0.50)):
            t2_err_active.append(bid)

    parsed = {
        "schema_version": v3_index.get("schema_version", "3.0-dual-track-nested-multi-evolved"),
        "selected_round": v3_index.get("selected_round"),
        "track1_axes": axes_out,
        "track1_choice_probs": choice_probs_flat,
        "track1_primary_choice_buckets": primary_choice_buckets,
        "track1_multi_choice_buckets": multi_choice_buckets,
        "track1_multi_probs": t1_multi_probs,
        "track1_multi_buckets": t1_multi_active,
        "track2_error_probs": t2_err_probs,
        "track2_error_buckets": t2_err_active,
    }
    parsed["triggered_clo3d_risks"] = _v3_attach_triggered_risks(parsed, v3_index)

    trace_event = {
        "stage": "dual_track_v3_extraction",
        "evidence": "visual_and_text" if (media and query_text) else ("original_image" if media else "text_only"),
        "seed": None,
        "round": 0,
        "group": 2,
        "comparison": 1,
        "open_slots": 0,
        "candidates": {},
        "winner": None,
        "probabilities": None,
        "confidence": None,
        "has_strong_match": None,
        "selection": "dual_track_v3_extraction",
        "advanced_spus": [],
        **receipt,
    }
    return parsed, trace_event


def score_multi_bucket_alignment(
    query_mb: dict | None,
    cand_mb: dict | None,
    bucket_weights: dict[str, float] | None,
) -> float:
    """Weighted multi-bucket probability alignment (0-output-token evolved multi-bucket space)."""
    if not query_mb or not cand_mb or not bucket_weights:
        return 0.0
    q_probs = query_mb.get("probs") or {}
    c_probs = cand_mb.get("probs") or {}
    num = 0.0
    q_norm = 0.0
    c_norm = 0.0
    agree_sum = 0.0
    w_sum = 0.0
    for bid, w in bucket_weights.items():
        qp = float(q_probs.get(bid, 0.0))
        cp = float(c_probs.get(bid, 0.0))
        num += w * qp * cp
        q_norm += w * qp * qp
        c_norm += w * cp * cp
        agree_sum += w * (1.0 - abs(qp - cp))
        w_sum += w
    cos = num / (math.sqrt(q_norm) * math.sqrt(c_norm)) if (q_norm > 1e-9 and c_norm > 1e-9) else 0.0
    l1_sim = agree_sum / w_sum if w_sum > 0 else 0.0
    return round(0.62 * cos + 0.38 * l1_sim, 5)


def extract_multi_buckets_jev(
    *,
    query_text: str | None = None,
    query_image_path: str | Path | None = None,
    mb_index: dict,
    timeout_s: float = 45.0,
    api_key: str,
    image_dir: Path | None = None,
) -> tuple[dict, dict]:
    """Assign query image/text to multiple evolved buckets in 1 single 0-output-token Luna-Decisions call."""
    buckets = mb_index.get("buckets") or []
    questions = [
        {"name": b["bucket_id"], "type": "predicate", "instructions": b["question_en_zh"]}
        for b in buckets
    ]
    media = []
    if query_image_path:
        img_p = Path(query_image_path)
        if image_dir is not None:
            thumb_p = image_dir / "mb_query_thumb.jpg"
            try:
                from PIL import Image
                with Image.open(img_p) as im:
                    im = im.convert("RGB")
                    im.thumbnail((320, 320))
                    im.save(thumb_p, format="JPEG", quality=85)
                img_p = thumb_p
            except Exception:
                pass
        media = [{"type": "input_image", "image_url": load_image_as_data_uri(img_p)}]
    prompt = (
        "Inspect this garment target as a master apparel patternmaker. "
        "Evaluate each structural/craft bucket independently as YES or NO. "
        "Multiple buckets may be YES simultaneously."
    )
    if query_text:
        prompt += f"\nDesign description: {query_text}"
    answers, receipt = gateway_request(prompt, media, questions, api_key, timeout_s)
    probs = {}
    matched = []
    matched_details = []
    counts_map = mb_index.get("bucket_counts") or {}
    for b in buckets:
        bid = b["bucket_id"]
        p = predicate(answers, bid)
        pv = round(float(p if p is not None else 0.0), 4)
        probs[bid] = pv
        if pv >= float(b.get("threshold", 0.50)):
            matched.append(bid)
            matched_details.append({
                "bucket_id": bid,
                "feature_id": b.get("feature_id"),
                "feature_name_zh": b.get("feature_name_zh"),
                "bucket_name_zh": b.get("bucket_name_zh"),
                "probability": pv,
                "corpus_count": int(counts_map.get(bid, 0)),
            })
    matched_details.sort(key=lambda x: (-x["probability"], x["bucket_id"]))
    trace_event = {
        "stage": "multi_bucket_extraction",
        "evidence": "original_image" if media else "text_only",
        "seed": None,
        "round": 0,
        "group": 2,
        "candidates": [],
        "winner": None,
        "has_strong_match": None,
        **receipt,
    }
    return {
        "schema_version": mb_index.get("schema_version", "2.0-multi-bucket-evolved"),
        "probs": probs,
        "buckets": matched,
        "matched_details": matched_details,
    }, trace_event


def _feature_prob(entry: dict, key: str, value: str) -> float:
    fdata = (entry.get("features") or {}).get(key) or {}
    probs = fdata.get("probabilities")
    if isinstance(probs, dict) and value in probs and isinstance(probs[value], (int, float)):
        return float(probs[value])
    return 1.0 if fdata.get("value") == value else 0.0


def _predicate_prob(entry: dict, key: str) -> float:
    pdata = (entry.get("predicates") or {}).get(key) or {}
    prob = pdata.get("probability")
    if isinstance(prob, (int, float)):
        return float(prob)
    return 1.0 if pdata.get("value") is True else 0.0


def score_jev_feature_alignment(
    expected_garment: dict | None,
    cand_entry: dict | None,
    *,
    focus_features: dict | None = None,
) -> float:
    """Compute pure JEV probability alignment (no embeddings, no RAG)."""
    if not cand_entry:
        return 0.0

    # Full-profile probability agreement between query JEV distribution and candidate JEV distribution
    full_num = 0.0
    full_den = 0.0
    if expected_garment:
        q_feats = expected_garment.get("features") or {}
        c_feats = cand_entry.get("features") or {}
        for key, weight in FEATURE_WEIGHTS.items():
            qf = q_feats.get(key) or {}
            cf = c_feats.get(key) or {}
            qprobs = qf.get("probabilities")
            cprobs = cf.get("probabilities")
            if isinstance(qprobs, dict) and isinstance(cprobs, dict):
                dot = sum(float(qprobs.get(v, 0.0)) * float(cprobs.get(v, 0.0)) for v in qprobs)
                full_num += weight * dot
                full_den += weight
            elif qf.get("value") and cf.get("value"):
                full_num += weight * (1.0 if qf["value"] == cf["value"] else 0.0)
                full_den += weight
        q_preds = expected_garment.get("predicates") or {}
        for pkey, weight in PREDICATE_WEIGHTS.items():
            qp = (q_preds.get(pkey) or {}).get("probability")
            cp = _predicate_prob(cand_entry, pkey)
            if isinstance(qp, (int, float)):
                full_num += weight * (1.0 - abs(float(qp) - cp))
                full_den += weight
    full_score = (full_num / full_den) if full_den > 0 else 0.0

    if not focus_features:
        return round(full_score, 5)

    # Focused feature query (e.g. "show me other 半高领" or "other 无袖" or both!)
    focus_scores = []
    for fkey, target in focus_features.items():
        if isinstance(target, bool):
            p = _predicate_prob(cand_entry, fkey)
            focus_scores.append(p if target else (1.0 - p))
        else:
            focus_scores.append(_feature_prob(cand_entry, fkey, str(target)))
    if not focus_scores:
        return round(full_score, 5)
    # Geometric-like product emphasizes matching ALL selected focus features,
    # with full_score as gentle tie-breaker for visual similarity.
    min_f = min(focus_scores)
    mean_f = sum(focus_scores) / len(focus_scores)
    combined = 0.55 * min_f + 0.30 * mean_f + 0.15 * full_score
    return round(combined, 5)


def compute_feature_counts(
    expected_garment: dict | None,
    feature_index: dict[str, dict],
    *,
    candidate_spus: set[str] | None = None,
) -> dict[str, int]:
    """Count how many library garments match each extracted JEV feature or trait."""
    if not expected_garment or not feature_index:
        return {}
    spus = candidate_spus if candidate_spus is not None else set(feature_index.keys())
    counts: dict[str, int] = {}
    for key, fdata in (expected_garment.get("features") or {}).items():
        val = (fdata or {}).get("value")
        if not val:
            continue
        cnt = 0
        for spu in spus:
            entry = feature_index.get(spu)
            if not entry:
                continue
            cf = (entry.get("features") or {}).get(key) or {}
            if cf.get("value") == val or _feature_prob(entry, key, val) >= 0.45:
                cnt += 1
        counts[f"{key}:{val}"] = cnt
    for pkey in ("is_asymmetric", "needs_collar_piece", "needs_bodice_shaping"):
        pdata = (expected_garment.get("predicates") or {}).get(pkey) or {}
        if pdata.get("value") is True:
            cnt = sum(
                1 for spu in spus
                if spu in feature_index and _predicate_prob(feature_index[spu], pkey) >= 0.5
            )
            counts[f"{pkey}:true"] = cnt
    mb_index = load_multi_bucket_index()
    mb_items = mb_index.get("items") or {}
    if mb_items:
        for b in mb_index.get("buckets") or []:
            bid = b["bucket_id"]
            cnt = sum(1 for spu in spus if spu in mb_items and bid in (mb_items[spu].get("buckets") or []))
            counts[f"bucket:{bid}"] = cnt
    return counts


def search_by_jev_features(
    *,
    expected_garment: dict | None = None,
    focus_features: dict | None = None,
    exclude_spus=(),
    top_k: int = 12,
    corpus_path: str | Path = DEFAULT_CORPUS,
    feature_index_path: str | Path = DEFAULT_FEATURE_INDEX,
    include_design_specs: bool = True,
) -> dict:
    """Instant pure-JEV feature & evolved multi-bucket search over the 199-garment index."""
    start = time.perf_counter()
    corpus = load_corpus(corpus_path, include_catalog=False)
    feature_index = load_jev_feature_index(feature_index_path)
    mb_index = load_multi_bucket_index()
    mb_items = mb_index.get("items") or {}
    mb_weights = mb_index.get("bucket_weights") or {}
    mb_thresholds = {b["bucket_id"]: float(b.get("threshold", 0.50)) for b in (mb_index.get("buckets") or [])}
    if not feature_index:
        raise FileNotFoundError(f"JEV feature index unavailable: {feature_index_path}")

    excluded = {exclude_spus} if isinstance(exclude_spus, str) else set(exclude_spus)
    eligible = [spu for spu in sorted(corpus.keys() - excluded) if spu in feature_index]

    regular_focus = {}
    bucket_focus = {}
    for fkey, target in (focus_features or {}).items():
        if str(fkey).startswith("bucket:"):
            bucket_focus[str(fkey)[len("bucket:"):]] = bool(target)
        else:
            regular_focus[fkey] = target

    query_mb = (expected_garment or {}).get("multi_buckets")
    scored = []
    for spu in eligible:
        entry = feature_index[spu]
        sc_v1 = score_jev_feature_alignment(expected_garment, entry, focus_features=regular_focus or None)
        cand_mb = mb_items.get(spu)
        sc_mb = score_multi_bucket_alignment(query_mb, cand_mb, mb_weights) if (query_mb and cand_mb) else 0.0
        base_sc = (0.55 * sc_v1 + 0.45 * sc_mb) if (query_mb and cand_mb) else sc_v1

        focus_hit = True
        b_probs = []
        if regular_focus:
            for fkey, target in regular_focus.items():
                if isinstance(target, bool):
                    p = _predicate_prob(entry, fkey)
                    if (p >= 0.5) != target:
                        focus_hit = False
                        break
                else:
                    cf = (entry.get("features") or {}).get(fkey) or {}
                    if cf.get("value") != str(target) and _feature_prob(entry, fkey, str(target)) < 0.35:
                        focus_hit = False
                        break
        if focus_hit and bucket_focus:
            for bid, want in bucket_focus.items():
                p = float((cand_mb or {}).get("probs", {}).get(bid, 0.0))
                thr = mb_thresholds.get(bid, 0.50)
                b_probs.append(p if want else (1.0 - p))
                if (p >= thr) != want:
                    focus_hit = False
                    break

        if b_probs:
            sc = round(0.55 * min(b_probs) + 0.30 * (sum(b_probs) / len(b_probs)) + 0.15 * base_sc, 5)
        else:
            sc = round(base_sc, 5)
        scored.append((1 if focus_hit else 0, sc, spu))

    scored.sort(key=lambda row: (-row[0], -row[1], row[2]))
    matched_only = [row for row in scored if row[0] == 1]
    selected = (matched_only if matched_only else scored)[:top_k]

    hits = []
    for rank, (is_exact, sc, spu) in enumerate(selected, 1):
        garment = corpus[spu]
        pa = resolve_pattern_assets(garment, include_design_specs=include_design_specs)
        fc = compare_expected_vs_candidate(expected_garment, garment, pa)
        hits.append({
            "rank": rank,
            "spu": spu,
            "score": sc,
            "rounds_won": 0,
            "focus_matched": bool(is_exact),
            "jev_features": feature_index[spu].get("features"),
            "strict_gt": garment.strict_gt,
            "clo3d_asset": garment.clo3d_asset,
            "pattern_assets": pa,
            "feature_comparison": fc,
            "match_stats": {"score_source": "jev_feature_index", "decision": None},
        })

    return {
        "track": "jev_feature_index",
        "mode": "feature_search",
        "model": DEFAULT_LUNA_MODEL,
        "retrieval_method": "jev_luna_decisions_feature_index",
        "uses_rag_or_embeddings": False,
        "expected_garment": expected_garment,
        "focus_features": focus_features or {},
        "feature_counts": compute_feature_counts(expected_garment, feature_index, candidate_spus=set(eligible)),
        "corpus_count": len(corpus),
        "candidate_count": len(eligible),
        "matched_count": len(matched_only),
        "excluded_spus": sorted(excluded),
        "top_k": hits,
        "no_close_match": len(matched_only) == 0 if focus_features else False,
        "has_strong_match_max": selected[0][1] if selected else None,
        "bracket_trace": [],
        "total_calls": 0,
        "total_input_tokens": 0,
        "total_output_tokens": 0,
        "total_cost_usd": 0.0,
        "usage_complete": True,
        "elapsed_s": round(time.perf_counter() - start, 6),
    }


def result_rows(ranked, trace, *, expected_garment=None, include_design_specs=True):
    wins = Counter(event["winner"] for event in trace if event["winner"] is not None)
    hits = []
    for rank, garment in enumerate(ranked, 1):
        score, source = None, "unscored"
        for event in reversed(trace):
            if garment.spu not in event["advanced_spus"]:
                continue
            if event.get("relevance") is not None:
                score, source = event["relevance"], "relevance_predicate"
            elif event["probabilities"] is not None:
                score, source = event["probabilities"][garment.spu], "choice_probability"
            elif event["winner"] == garment.spu and event["confidence"] is not None:
                score, source = event["confidence"], "winner_confidence"
            else:
                continue
            stats = {
                "stage": event["stage"], "round": event["round"], "group": event["group"],
                "comparison": event["comparison"], "seed": event["seed"],
                "has_strong_match": event["has_strong_match"],
            }
            break
        else:
            stats = None
        pattern_assets = resolve_pattern_assets(garment, include_design_specs=include_design_specs)
        feature_cmp = compare_expected_vs_candidate(expected_garment, garment, pattern_assets)
        hits.append({
            "rank": rank, "spu": garment.spu, "score": score, "rounds_won": wins[garment.spu],
            "strict_gt": garment.strict_gt, "clo3d_asset": garment.clo3d_asset,
            "pattern_assets": pattern_assets,
            "feature_comparison": feature_cmp,
            "match_stats": {"score_source": source, "decision": stats},
        })
    return hits


def retrieve_similar_garments_tournament(
    *,
    query_text: str | None = None,
    query_image_path: str | Path | None = None,
    query_spu: str | None = None,
    exclude_spus=(),
    exclude_query_spu: bool = True,
    track: str = "track_b_hybrid",
    group_size: int = 5,
    advance_top_m: int = 2,
    finalists_k: int = 10,
    top_k: int = 5,
    seeds: int = 1,
    max_concurrency: int = 5,
    custom_instructions: str = "",
    corpus_path: str | Path = DEFAULT_CORPUS,
    timeout_s: float = 45.0,
    extract_features: bool = True,
    features_only: bool = False,
    include_design_specs: bool = True,
    export_handoff_dir: str | Path | None = None,
    use_feature_shortlist: bool = False,
    feature_shortlist_k: int = 24,
    focus_features: dict | None = None,
    feature_index_path: str | Path = DEFAULT_FEATURE_INDEX,
    confidence_profile: str = DEFAULT_CONFIDENCE_PROFILE,
    include_agent_hc_tags: bool = True,
) -> dict:
    """Extract expected garment features via JEV/Luna-Decision, then run tournament retrieval.

    Tournament scores are conditional on the comparison identified in match_stats.
    Uses zero RAG and zero embedding models; every feature classification and bracket
    decision runs on Vercel AI Gateway `openai/gpt-6-luna-decisions` (0 output tokens).
    """
    start = time.perf_counter()
    if track not in TRACKS:
        raise ValueError(f"Unknown retrieval track: {track}")
    if not 2 <= group_size <= 10 or not 1 <= advance_top_m < group_size:
        raise ValueError("Use group_size 2–10 and advance_top_m between 1 and group_size - 1")
    if not 1 <= top_k <= finalists_k or seeds not in (1, 2):
        raise ValueError("Use 1 <= top_k <= finalists_k and seeds of 1 or 2")
    if not 1 <= max_concurrency <= 16 or not math.isfinite(timeout_s) or timeout_s <= 0:
        raise ValueError("Use max_concurrency 1–16 and a positive timeout_s")
    resolved_conf_profile, _ = resolve_gate_profile(confidence_profile)

    query_text = (query_text or "").strip()
    if not (query_text or query_image_path or query_spu):
        raise ValueError("Provide query_text, query_image_path, or query_spu")
    corpus = load_corpus(corpus_path, include_catalog=track != "track_a_visual_gt")
    excluded = {exclude_spus} if isinstance(exclude_spus, str) else set(exclude_spus)
    image_path = Path(query_image_path) if query_image_path else None
    auto_excluded = False
    if query_spu:
        if query_spu not in corpus:
            raise ValueError(f"Query SPU is absent from the corpus: {query_spu}")
        if image_path is None:
            image_path = ROOT / front_reference(corpus[query_spu])
        if exclude_query_spu:
            excluded.add(query_spu)
            auto_excluded = True
    if image_path is not None and not image_path.is_file():
        raise FileNotFoundError(f"Query image unavailable: {image_path}")
    candidates = [corpus[spu] for spu in sorted(corpus.keys() - excluded)]
    if not candidates and not features_only:
        raise ValueError("No candidates remain after applying exclude_spus")
    try:
        api_key = resolve_gateway_api_key()
    except (OSError, ValueError, RuntimeError):
        raise GatewayError("Could not resolve Vercel AI Gateway credentials") from None

    expected_garment = None
    agent_hc_tags = None
    pre_trace = []
    effective_instructions = (custom_instructions or "").strip()

    with tempfile.TemporaryDirectory(prefix="jev-images-") as name, \
            ThreadPoolExecutor(max_workers=2) as media, \
            ThreadPoolExecutor(max_workers=max_concurrency) as network:
        v3_index = load_dual_track_v3_index()
        v4_catalog = load_v4_full_catalog()
        if extract_features or features_only:
            shared_query_uri = _image_uri_for_path(image_path, max_dim=384, quality=80) if image_path is not None else None
            v3_future = None
            v3_cached = None
            if v3_index:
                if query_spu and not query_image_path and not query_text and query_spu in (v3_index.get("items") or {}):
                    base_v3 = dict(v3_index["items"][query_spu])
                    base_v3["schema_version"] = v3_index.get("schema_version", "3.0-dual-track-nested-multi-evolved")
                    base_v3["selected_round"] = v3_index.get("selected_round")
                    base_v3["triggered_clo3d_risks"] = _v3_attach_triggered_risks(base_v3, v3_index)
                    v3_cached = base_v3
                else:
                    v3_future = network.submit(
                        extract_dual_track_v3_jev,
                        query_text=query_text or None,
                        query_image_path=image_path,
                        query_image_uri=shared_query_uri,
                        v3_index=v3_index,
                        timeout_s=timeout_s,
                        api_key=api_key,
                        image_dir=Path(name),
                    )

            # Fire Stage 2 Expert V1.0 IN PARALLEL with Wave 1 (0 extra serial latency!)
            exp_future = None
            if include_agent_hc_tags:
                exp_future = network.submit(
                    extract_expert_v1_luna_jev,
                    query_text=query_text or None,
                    query_image_path=image_path,
                    query_image_uri=shared_query_uri,
                    v3_stage1=v3_cached,
                    timeout_s=timeout_s,
                    api_key=api_key,
                    image_dir=Path(name),
                )

            feat_res = extract_garment_features_jev(
                query_text=query_text or None,
                query_image_path=image_path,
                query_image_uri=shared_query_uri,
                query_spu=None,
                corpus_path=corpus_path,
                timeout_s=timeout_s,
                api_key=api_key,
                image_dir=Path(name),
                media_pool=media,
            )
            feat_res["query"]["spu"] = query_spu
            pre_trace.append(feat_res.pop("trace_event"))
            expected_garment = feat_res
            if v3_cached is not None:
                expected_garment["dual_track_v3"] = v3_cached
            elif v3_future is not None:
                try:
                    v3_res, v3_trace = v3_future.result()
                    expected_garment["dual_track_v3"] = v3_res
                    pre_trace.append(v3_trace)
                except Exception:
                    pass
            elif not features_only:
                mb_index = load_multi_bucket_index()
                if mb_index:
                    try:
                        mb_res, mb_trace = extract_multi_buckets_jev(
                            query_text=query_text or None,
                            query_image_path=image_path,
                            mb_index=mb_index,
                            timeout_s=timeout_s,
                            api_key=api_key,
                            image_dir=Path(name),
                        )
                        expected_garment["multi_buckets"] = mb_res
                        pre_trace.append(mb_trace)
                    except Exception:
                        pass

            # Note: for full tournament runs, keep exp_future flying in parallel during qualifiers/final_rank
            # and collect it after retriever.run() so Stage 2 adds ~0.0s wall latency!
            if include_agent_hc_tags and features_only:
                expert_v1_raw = None
                if exp_future is not None:
                    try:
                        expert_v1_raw, exp_trace = exp_future.result()
                        pre_trace.append(exp_trace)
                    except Exception:
                        expert_v1_raw = None
                    exp_future = None
                agent_hc_tags = build_agent_high_confidence_tags(
                    dual_track_v3=expected_garment.get("dual_track_v3"),
                    expert_v1_raw=expert_v1_raw,
                    v4_catalog=v4_catalog,
                    v3_index=v3_index,
                    query_spu=query_spu,
                    gate_profile=resolved_conf_profile,
                    model_name=DEFAULT_LUNA_MODEL,
                )
                expected_garment["agent_high_confidence_tags"] = agent_hc_tags

            guidance = expected_garment.get("retrieval_guidance_text") or ""
            if guidance:
                effective_instructions = f"{guidance}\n{effective_instructions}".strip()

        if features_only:
            decisions_pre = [event for event in pre_trace if event.get("http_attempts")]
            total_cost_pre = sum((Decimal(str(event["cost_usd"])) for event in decisions_pre), Decimal(0))
            return {
                "track": track,
                "mode": "features_only",
                "model": DEFAULT_LUNA_MODEL,
                "retrieval_method": "jev_luna_decisions_feature_extraction",
                "uses_rag_or_embeddings": False,
                "query": {
                    "text": query_text or None, "spu": query_spu,
                    "image_path": str(image_path) if image_path else None,
                    "auto_excluded_query_spu": auto_excluded,
                },
                "expected_garment": expected_garment,
                "agent_high_confidence_tags": agent_hc_tags,
                "corpus_count": len(corpus),
                "candidate_count": len(candidates),
                "excluded_spus": sorted(excluded),
                "top_k": [],
                "no_close_match": (expected_garment.get("in_tops_corpus_scope") is False),
                "has_strong_match_max": None,
                "bracket_trace": pre_trace,
                "total_calls": sum(len(event["http_attempts"]) for event in decisions_pre),
                "total_input_tokens": sum(event["input_tokens"] for event in decisions_pre),
                "total_output_tokens": sum(event["output_tokens"] for event in decisions_pre),
                "total_cost_usd": float(total_cost_pre),
                "usage_complete": all(
                    a["http_status"] == 200 for event in decisions_pre for a in event["http_attempts"]
                ),
                "elapsed_s": round(time.perf_counter() - start, 6),
            }

        feature_index = load_jev_feature_index(feature_index_path)
        v3_items = (v3_index.get("items") or {}) if v3_index else {}
        query_v3 = (expected_garment or {}).get("dual_track_v3")
        mb_index = load_multi_bucket_index()
        mb_items = mb_index.get("items") or {}
        mb_weights = mb_index.get("bucket_weights") or {}
        query_mb = (expected_garment or {}).get("multi_buckets")
        active_candidates = candidates
        if use_feature_shortlist and (feature_index or v3_items) and expected_garment and len(candidates) > feature_shortlist_k:
            def _hybrid_shortlist_score(g: Garment) -> float:
                s1 = score_jev_feature_alignment(
                    expected_garment, feature_index.get(g.spu), focus_features=focus_features,
                )
                if query_v3 and g.spu in v3_items:
                    s_v3 = score_dual_track_v3_alignment(query_v3, v3_items[g.spu], v3_index, include_track2=True)
                    return 0.65 * s_v3 + 0.35 * s1 if feature_index else s_v3
                if query_mb and g.spu in mb_items and mb_weights:
                    s2 = score_multi_bucket_alignment(query_mb, mb_items[g.spu], mb_weights)
                    return 0.55 * s1 + 0.45 * s2
                return s1

            scored_pool = sorted(
                candidates,
                key=lambda g: (-_hybrid_shortlist_score(g), g.spu),
            )
            active_candidates = scored_pool[: max(feature_shortlist_k, top_k)]
            if focus_features:
                focus_desc = ", ".join(f"{k}={v}" for k, v in focus_features.items())
                effective_instructions = (
                    f"Primary focus features requested by patternmaker: {focus_desc}.\n"
                    f"{effective_instructions}"
                ).strip()

        retriever = JevTournamentRetriever(
            api_key=api_key, query_text=query_text, query_image=image_path,
            custom_instructions=effective_instructions,
            group_size=group_size, advance_top_m=advance_top_m, timeout_s=timeout_s,
            network=network, media=media, image_dir=Path(name),
        )
        ranked, finalists, seed_finalists = retriever.run(
            active_candidates, track, finalists_k, min(top_k, len(active_candidates)), seeds,
        )

        # Collect Stage 2 Official Expert V1.0 that overlapped with the tournament
        if (extract_features or features_only) and include_agent_hc_tags and agent_hc_tags is None:
            expert_v1_raw = None
            if exp_future is not None:
                try:
                    expert_v1_raw, exp_trace = exp_future.result()
                    pre_trace.append(exp_trace)
                except Exception:
                    expert_v1_raw = None
            agent_hc_tags = build_agent_high_confidence_tags(
                dual_track_v3=(expected_garment or {}).get("dual_track_v3"),
                expert_v1_raw=expert_v1_raw,
                v4_catalog=v4_catalog,
                v3_index=v3_index,
                query_spu=query_spu,
                gate_profile=resolved_conf_profile,
                model_name=DEFAULT_LUNA_MODEL,
            )
            if expected_garment is not None:
                expected_garment["agent_high_confidence_tags"] = agent_hc_tags

    trace = [*pre_trace, *retriever.trace]
    decisions = [event for event in trace if event["http_attempts"]]
    assessed = [event["has_strong_match"] for event in decisions if event["has_strong_match"] is not None]
    strong = max(assessed, default=None)
    total_calls = sum(len(event["http_attempts"]) for event in decisions)
    total_cost = sum((Decimal(str(event["cost_usd"])) for event in decisions), Decimal(0))
    tournament_decisions = [event for event in retriever.trace if event["http_attempts"]]
    no_close_match = None
    if strong is not None and (strong >= 0.5 or len(assessed) == len(tournament_decisions)):
        no_close_match = strong < 0.5
    if expected_garment and expected_garment.get("in_tops_corpus_scope") is False and (strong is None or strong < 0.5):
        no_close_match = True

    result = {
        "track": track,
        "model": DEFAULT_LUNA_MODEL,
        "retrieval_method": "jev_luna_decisions_tournament",
        "uses_rag_or_embeddings": False,
        "query": {
            "text": query_text or None, "spu": query_spu,
            "image_path": str(image_path) if image_path else None,
            "auto_excluded_query_spu": auto_excluded,
        },
        "expected_garment": expected_garment,
        "agent_high_confidence_tags": agent_hc_tags,
        "feature_counts": compute_feature_counts(
            expected_garment, feature_index, candidate_spus={g.spu for g in candidates},
        ) if feature_index else {},
        "focus_features": focus_features or {},
        "config": {
            "group_size": group_size, "advance_top_m": advance_top_m, "finalists_k": finalists_k,
            "top_k": top_k, "seeds": seeds, "max_concurrency": max_concurrency,
            "custom_instructions": custom_instructions or None,
            "extract_features": extract_features,
            "include_design_specs": include_design_specs,
            "confidence_profile": resolved_conf_profile,
            "include_agent_hc_tags": include_agent_hc_tags,
        },
        "corpus_count": len(corpus), "candidate_count": len(candidates), "excluded_spus": sorted(excluded),
        "top_k": result_rows(
            ranked, trace, expected_garment=expected_garment, include_design_specs=include_design_specs,
        ),
        "no_close_match": no_close_match,
        "has_strong_match_max": strong,
        "finalists_spus": [garment.spu for garment in finalists],
        "seed_finalists": seed_finalists,
        "bracket_trace": trace,
        "total_calls": total_calls,
        "total_input_tokens": sum(event["input_tokens"] for event in decisions),
        "total_output_tokens": sum(event["output_tokens"] for event in decisions),
        "total_cost_usd": float(total_cost),
        "usage_complete": all(attempt["http_status"] == 200 for event in decisions for attempt in event["http_attempts"]),
        "elapsed_s": round(time.perf_counter() - start, 6),
    }
    if export_handoff_dir is not None:
        result["handoff_bundle"] = export_pattern_expert_handoff(result, export_handoff_dir)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--query-text")
    parser.add_argument("--query-image-path", type=Path)
    parser.add_argument("--query-spu")
    parser.add_argument("--exclude-spus", nargs="+", action="extend", default=[])
    parser.add_argument("--include-query-spu", dest="exclude_query_spu", action="store_false")
    parser.add_argument("--track", choices=TRACKS, default=TRACKS[0])
    parser.add_argument("--group-size", type=int, default=5)
    parser.add_argument("--advance-top-m", type=int, default=2)
    parser.add_argument("--finalists-k", type=int, default=10)
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--seeds", type=int, choices=(1, 2), default=1)
    parser.add_argument("--max-concurrency", type=int, default=16)
    parser.add_argument("--custom-instructions", default="")
    parser.add_argument("--corpus", dest="corpus_path", type=Path, default=DEFAULT_CORPUS)
    parser.add_argument("--timeout-s", type=float, default=30.0)
    parser.add_argument("--no-extract-features", dest="extract_features", action="store_false")
    parser.add_argument("--features-only", action="store_true")
    parser.add_argument("--no-design-specs", dest="include_design_specs", action="store_false")
    parser.add_argument("--confidence-profile", default=DEFAULT_CONFIDENCE_PROFILE)
    parser.add_argument("--no-agent-hc-tags", dest="include_agent_hc_tags", action="store_false")
    parser.add_argument("--export-handoff-dir", type=Path)
    parser.add_argument("--out", type=Path)
    args = vars(parser.parse_args())
    out = args.pop("out")
    try:
        result = retrieve_similar_garments_tournament(**args)
        serialized = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False)
        if out is None:
            print(serialized)
        else:
            out.parent.mkdir(parents=True, exist_ok=True)
            name = None
            try:
                with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=out.parent, delete=False) as handle:
                    name = Path(handle.name)
                    handle.write(serialized + "\n")
                name.replace(out)
            finally:
                if name is not None:
                    name.unlink(missing_ok=True)
            summary = {key: result[key] for key in (
                "track", "candidate_count", "no_close_match", "total_calls", "total_input_tokens",
                "total_output_tokens", "total_cost_usd", "elapsed_s",
            )}
            expected = result.get("expected_garment") or {}
            print(json.dumps({
                **summary,
                "expected_garment_zh": expected.get("summary_zh"),
                "top_spus": [hit["spu"] for hit in result["top_k"]],
                "handoff_bundle": result.get("handoff_bundle"),
                "out": str(out),
            }, ensure_ascii=False))
    except (GatewayError, OSError, ValueError, ImportError, subprocess.TimeoutExpired) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
