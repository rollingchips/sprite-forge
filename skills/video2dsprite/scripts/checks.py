"""Checks on the finished pixels of a strict sprite-set take."""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Mapping, Sequence

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import forge_palette  # noqa: E402

CANVAS = (64, 64)
FOOT_TOLERANCE = 1
HEIGHT_TOLERANCE = 2


def _result(name: str, passed: bool, detail: str) -> dict:
    return {"name": name, "pass": passed, "detail": detail}


def _region_mask(path: Path) -> np.ndarray:
    with Image.open(path) as image:
        if "A" in image.getbands() or "transparency" in image.info:
            image = image.convert("RGBA").getchannel("A")
        else:
            image = image.convert("L")
        return np.asarray(image) > 0


def _opaque_height(opaque: np.ndarray) -> int:
    rows = np.flatnonzero(opaque.any(axis=1))
    return int(rows[-1] - rows[0] + 1) if rows.size else 0


def check_frames(frames: Sequence[Path], *, palette: Path, anchor: Sequence[float],
                 peers: Mapping[str, Path] | None = None, region: Path | None = None) -> list[dict]:
    """Check all frames, comparing frame zero (the rest pose) with each available peer rest pose.

    The foot point uses the midpoint of the opaque span on the lowest row and
    the bottom edge of that row, in the finisher's pixel-edge coordinates.
    A region mask uses nonzero alpha, or nonzero luminance without an alpha channel.
    """
    if not frames:
        raise ValueError("post-finish checks need at least one frame")
    pal = forge_palette.read_palette(palette)
    allowed = {pal.colors[index] for index in pal.usable}
    mask = _region_mask(region) if region is not None else None
    failures: dict[str, str] = {}
    rest_height = 0
    for index, path in enumerate(frames):
        with Image.open(path) as image:
            rgba = np.asarray(image.convert("RGBA"))
            size = image.size
        if size != CANVAS:
            failures.setdefault("grid", f"{path.name}: measured {size[0]}x{size[1]} px, expected 64x64 px")
        alpha = rgba[..., 3]
        opaque = alpha == 255
        if index == 0:
            rest_height = _opaque_height(opaque)
        if "palette" not in failures:
            extra = sorted(set(map(tuple, np.unique(rgba[..., :3][opaque], axis=0))) - allowed)
            if extra:
                color = "#{:02x}{:02x}{:02x}".format(*extra[0])
                failures["palette"] = f"{path.name}: opaque colour {color} is outside the fixed palette"
        rows = np.flatnonzero(opaque.any(axis=1))
        if not rows.size:
            reason = "transparent frame" if not alpha.any() else "no fully opaque pixels"
            failures.setdefault("foot-anchor", f"{path.name}: {reason}")
        else:
            y = int(rows[-1]) + 1
            feet = np.flatnonzero(opaque[y - 1])
            x = (int(feet[0]) + int(feet[-1]) + 1) / 2
            if abs(x - anchor[0]) > FOOT_TOLERANCE or abs(y - anchor[1]) > FOOT_TOLERANCE:
                failures.setdefault("foot-anchor",
                                    f"{path.name}: foot ({x:g}, {y}) is over 1 px from anchor "
                                    f"({anchor[0]:g}, {anchor[1]:g})")
        if mask is not None:
            if mask.shape != alpha.shape:
                failures.setdefault("part-region",
                                    f"{path.name}: region is {mask.shape[1]}x{mask.shape[0]} px, "
                                    f"frame is {size[0]}x{size[1]} px")
            else:
                outside = int(np.count_nonzero((alpha > 0) & ~mask))
                if outside:
                    failures.setdefault("part-region", f"{path.name}: {outside} visible pixels outside the region")

    heights = {"this view": rest_height}
    for view, path in (peers or {}).items():
        with Image.open(path) as image:
            heights[view] = _opaque_height(np.asarray(image.convert("RGBA").getchannel("A")) == 255)
    measured = ", ".join(f"{view}: {height} px" for view, height in heights.items())
    if peers and (not all(heights.values()) or max(heights.values()) - min(heights.values()) > HEIGHT_TOLERANCE):
        failures["cross-direction-height"] = f"{measured} (each body must be visible and heights within 2 px)"

    success = {
        "palette": "all opaque pixels use the fixed palette",
        "grid": "all frames are 64x64 px",
        "foot-anchor": "all feet are within 1 px of the anchor",
        "cross-direction-height": measured if peers else f"{measured}; no peer view available",
    }
    if mask is not None:
        success["part-region"] = "all visible pixels are inside the region"
    return [_result(name, name not in failures, failures.get(name, detail)) for name, detail in success.items()]
