#!/usr/bin/env python3
"""Validate Pattern Search dataset integrity, asset files, and AAMA DXF rendering."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dxf_preview import drafting_svg


def resolve_data_dir(explicit: str | None) -> Path:
    raw = (explicit or os.environ.get("PATTERN_SEARCH_DATA_DIR", "")).strip()
    if raw:
        p = Path(raw).expanduser()
        return p if p.is_absolute() else (ROOT / p).resolve()
    return ROOT / "datasets" / "qsn-tops-benchmark-v2"


def resolve_asset(rel_or_abs: str | None) -> Path | None:
    if not rel_or_abs:
        return None
    p = Path(rel_or_abs)
    return p if p.is_absolute() else (ROOT / p)


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate a Pattern Search dataset directory.")
    parser.add_argument("--data-dir", default=None, help="Path to dataset folder containing retrieval_corpus.jsonl")
    parser.add_argument("--expected-count", type=int, default=None, help="Optional exact SPU count check")
    args = parser.parse_args()

    data_dir = resolve_data_dir(args.data_dir)
    required_files = [
        "retrieval_corpus.jsonl",
        "jev_features_199.json",
        "jev_dual_track_v3_index.json",
        "jev_multi_bucket_index.json",
        "v4_full_tag_catalog.json",
    ]
    errors: list[str] = []
    for fname in required_files:
        if not (data_dir / fname).is_file():
            errors.append(f"Missing required dataset file: {data_dir / fname}")

    if errors:
        print(json.dumps({"ok": False, "data_dir": str(data_dir), "errors": errors}, ensure_ascii=False, indent=2))
        return 1

    rows = [
        json.loads(line)
        for line in (data_dir / "retrieval_corpus.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    corpus_spus = [r["spu"] for r in rows]
    corpus_set = set(corpus_spus)

    if len(corpus_spus) != len(corpus_set):
        errors.append("Duplicate SPU entries detected in retrieval_corpus.jsonl")
    if args.expected_count is not None and len(corpus_spus) != args.expected_count:
        errors.append(f"Expected {args.expected_count} SPUs, found {len(corpus_spus)}")

    feat = json.loads((data_dir / "jev_features_199.json").read_text(encoding="utf-8"))
    v3 = json.loads((data_dir / "jev_dual_track_v3_index.json").read_text(encoding="utf-8"))
    mb = json.loads((data_dir / "jev_multi_bucket_index.json").read_text(encoding="utf-8"))
    v4 = json.loads((data_dir / "v4_full_tag_catalog.json").read_text(encoding="utf-8"))

    for label, mapping in [
        ("jev_features_199.json", feat.get("items") or {}),
        ("jev_dual_track_v3_index.json", v3.get("items") or {}),
        ("jev_multi_bucket_index.json", mb.get("items") or {}),
        ("v4_full_tag_catalog.json", v4.get("garment_expert_facts") or {}),
    ]:
        missing = sorted(corpus_set - set(mapping.keys()))
        extra = sorted(set(mapping.keys()) - corpus_set)
        if missing:
            errors.append(f"{label} missing corpus SPUs: {missing[:5]}")
        if extra:
            errors.append(f"{label} contains extra SPUs outside corpus: {extra[:5]}")

    checked_assets = {"design": 0, "finished": 0, "dxf": 0, "dxf_svg_ok": 0}
    for row in rows:
        spu = row["spu"]
        sg = row.get("strict_gt") or {}
        pi = sg.get("primary_images") or {}

        front = pi.get("model_front")
        if isinstance(front, list):
            front = front[0] if front else None
        front_p = resolve_asset(front)
        if front_p and front_p.is_file():
            checked_assets["design"] += 1
        else:
            errors.append(f"{spu}: missing model_front image ({front})")

        fin = pi.get("finished_garment") or []
        if isinstance(fin, str):
            fin = [fin]
        fin_p = resolve_asset(fin[0]) if fin else None
        if fin_p and fin_p.is_file():
            checked_assets["finished"] += 1
        else:
            errors.append(f"{spu}: missing finished_garment image ({fin})")

        dxf_p = resolve_asset(sg.get("dxf_path"))
        if dxf_p and dxf_p.is_file():
            checked_assets["dxf"] += 1
            try:
                svg = drafting_svg(dxf_p, 800, 600)
                if "<svg" in svg and len(svg) > 200:
                    checked_assets["dxf_svg_ok"] += 1
                else:
                    errors.append(f"{spu}: DXF rendered empty SVG")
            except Exception as exc:
                errors.append(f"{spu}: DXF render failed ({exc})")
        else:
            errors.append(f"{spu}: missing DXF file ({sg.get('dxf_path')})")

    active_v4_tags = sum(
        1
        for ax in (v4.get("axes") or [])
        for b in (ax.get("buckets") or [])
        if any(s in corpus_set for s in (b.get("member_spus") or []))
    )

    report = {
        "ok": len(errors) == 0,
        "data_dir": str(data_dir),
        "spu_count": len(corpus_spus),
        "spus": corpus_spus,
        "v4_axes_count": len(v4.get("axes") or []),
        "v4_active_tags": active_v4_tags,
        "assets": checked_assets,
        "errors": errors,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
