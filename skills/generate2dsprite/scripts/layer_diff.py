"""Extract a paper-doll part layer from two aligned sprite frames."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image


def extract_layer(base_path: Path, edited_path: Path, region_path: Path,
                  out_path: Path, max_outside: int) -> dict:
    with Image.open(base_path) as image:
        size = image.size
        base = np.asarray(image.convert("RGBA"))
    with Image.open(edited_path) as image:
        if image.size != size:
            raise ValueError(f"edited size {image.size} must match base size {size}")
        edited = np.asarray(image.convert("RGBA"))
    with Image.open(region_path) as image:
        if image.size != size:
            raise ValueError(f"region size {image.size} must match base size {size}")
        # Match the video finisher's part-region check.
        if "A" in image.getbands() or "transparency" in image.info:
            mask = image.convert("RGBA").getchannel("A")
        else:
            mask = image.convert("L")
        inside = np.asarray(mask) > 0

    changed = np.any(base != edited, axis=-1)
    changed_inside = changed & inside
    changed_outside = changed & ~inside
    outside_count = int(np.count_nonzero(changed_outside))
    passed = outside_count <= max_outside
    outside_bbox = Image.fromarray(changed_outside).getbbox()

    if passed:
        layer = np.zeros_like(edited)
        layer[changed_inside] = edited[changed_inside]
        Image.fromarray(layer).save(out_path, format="PNG")

    return {
        "layer": str(out_path) if passed else None,
        "changed_inside": int(np.count_nonzero(changed_inside)),
        "changed_outside": outside_count,
        "outside_bbox": outside_bbox,
        "pass": passed,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True, type=Path, help="Aligned base frame")
    parser.add_argument("--edited", required=True, type=Path, help="Aligned edited frame")
    parser.add_argument("--region", required=True, type=Path,
                        help="Part mask with nonzero alpha, or nonzero luminance without alpha")
    parser.add_argument("--out", required=True, type=Path, help="Output layer PNG")
    parser.add_argument("--max-outside", type=int, default=8,
                        help="Maximum number of changed pixels to discard outside the region (default: 8)")
    args = parser.parse_args()
    if args.max_outside < 0:
        parser.error("--max-outside must be nonnegative")
    try:
        report = extract_layer(args.base, args.edited, args.region, args.out, args.max_outside)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps(report))
    return 0 if report["pass"] else 4


if __name__ == "__main__":
    raise SystemExit(main())
