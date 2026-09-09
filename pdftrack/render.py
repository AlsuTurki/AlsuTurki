"""Render every page of the credentials PDF to JPEG images for the web viewer.

Usage:
    python -m pdftrack.render path/to/deck.pdf [--width 1600] [--quality 80]

Writes:
    pdftrack/static/pages/p001.jpg ... pNNN.jpg   full-size page images
    pdftrack/static/pages/cover.jpg               1200px cover for WhatsApp / OG preview
    pdftrack/static/pages/manifest.json           {"pages": N, "width": W, "height": H}
"""
from __future__ import annotations

import argparse
import json
import os
import sys

import pymupdf

STATIC_PAGES = os.path.join(os.path.dirname(__file__), "static", "pages")


def render(pdf_path: str, width: int = 1600, quality: int = 80, out_dir: str = STATIC_PAGES) -> int:
    doc = pymupdf.open(pdf_path)
    os.makedirs(out_dir, exist_ok=True)

    first = doc[0].rect
    scale = width / first.width
    height = round(first.height * scale)
    mat = pymupdf.Matrix(scale, scale)

    for i, page in enumerate(doc, start=1):
        pix = page.get_pixmap(matrix=mat, alpha=False)
        pix.save(os.path.join(out_dir, f"p{i:03d}.jpg"), jpg_quality=quality)
        if i == 1 or i % 25 == 0 or i == doc.page_count:
            print(f"  rendered {i}/{doc.page_count}", file=sys.stderr)

    # Cover for link previews (WhatsApp prefers < 300 KB, 1.91:1 or 16:9 is fine).
    cover_scale = 1200 / first.width
    doc[0].get_pixmap(matrix=pymupdf.Matrix(cover_scale, cover_scale), alpha=False).save(
        os.path.join(out_dir, "cover.jpg"), jpg_quality=75
    )

    manifest = {"pages": doc.page_count, "width": width, "height": height}
    with open(os.path.join(out_dir, "manifest.json"), "w") as f:
        json.dump(manifest, f)
    return doc.page_count


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pdf")
    ap.add_argument("--width", type=int, default=1600, help="image width in px (default 1600)")
    ap.add_argument("--quality", type=int, default=80, help="JPEG quality 1-100 (default 80)")
    ap.add_argument("--out", default=STATIC_PAGES)
    args = ap.parse_args(argv)
    n = render(args.pdf, args.width, args.quality, args.out)
    total = sum(os.path.getsize(os.path.join(args.out, f)) for f in os.listdir(args.out))
    print(f"{n} pages -> {args.out}  ({total/1e6:.1f} MB total)")


if __name__ == "__main__":
    main()
