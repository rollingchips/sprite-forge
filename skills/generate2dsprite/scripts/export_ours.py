"""Export --set DIR/set.json to atlas.png and manifest.json under a new --out DIR.

set.json contains a "sets" array in take order. Each take declares direction,
action, layer, fps, durationsMs, loop, and an ordered "frames" list of paths
relative to the set directory. Frames are 64x64. Optional fields are size_px
(default 64), hit_frame (zero-based or null), and attach (named [x, y] points
in frame pixels, default {}).
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path, PureWindowsPath

from PIL import Image

import forge_core

DIRECTIONS = ("S", "SE", "E", "NE", "N")
SIZE_PX = 64


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def is_number(value: object) -> bool:
    return type(value) is int or (type(value) is float and math.isfinite(value))


def read_takes(source: Path) -> list[tuple[dict, list[str], str]]:
    path = source / "set.json"
    require(path.is_file(), f"set metadata is missing or is not a regular file: {path}")
    metadata = forge_core.read_json(path, strict=True)
    require(isinstance(metadata, dict), "set.json must be an object")
    sets = metadata.get("sets")
    require(isinstance(sets, list) and bool(sets), "set.json needs a non-empty sets array")
    takes = []
    seen = set()
    for index, take in enumerate(sets):
        require(isinstance(take, dict), f"sets[{index}] must be an object")
        direction, action, layer = (take.get(key) for key in ("direction", "action", "layer"))
        label = f"direction {direction!r}, action {action!r}, layer {layer!r}"
        require(direction in DIRECTIONS, f"{label}: direction must be one of {', '.join(DIRECTIONS)}")
        require(isinstance(action, str) and bool(action.strip()), f"{label}: action is required")
        require(isinstance(layer, str) and bool(layer.strip()), f"{label}: layer is required")
        identity = (direction, action, layer)
        require(identity not in seen, f"{label}: duplicate take")
        seen.add(identity)

        paths = take.get("frames")
        require(isinstance(paths, list) and bool(paths)
                and all(isinstance(path, str) and path.strip() for path in paths),
                f"{label}: frames must be a non-empty list of frame paths")
        fps, durations, loop = (take.get(key) for key in ("fps", "durationsMs", "loop"))
        require(is_number(fps) and fps > 0, f"{label}: fps must be a positive number")
        require(isinstance(durations, list) and len(durations) == len(paths)
                and all(type(ms) is int and ms > 0 for ms in durations),
                f"{label}: durationsMs must contain one positive integer per frame")
        require(isinstance(loop, bool), f"{label}: loop must be a boolean")
        hit = take.get("hit_frame")
        require(hit is None or (type(hit) is int and 0 <= hit < len(paths)),
                f"{label}: hit_frame must be null or a zero-based index in 0..{len(paths) - 1}")
        size = take.get("size_px", SIZE_PX)
        require(type(size) is int and size == SIZE_PX, f"{label}: size_px must be {SIZE_PX}")
        attach = take.get("attach", {})
        require(isinstance(attach, dict) and all(
            name.strip() and isinstance(point, list) and len(point) == 2 and all(map(is_number, point))
            for name, point in attach.items()
        ), f"{label}: attach must map names to [x, y] coordinates")

        takes.append(({
            "direction": direction, "action": action, "layer": layer, "fps": fps,
            "durationsMs": durations, "loop": loop, "hit_frame": hit,
            "size_px": size, "attach": attach, "frames": [],
        }, paths, label))
    return takes


def load_frame(source: Path, relative: str, label: str) -> Image.Image:
    path = (source / relative).resolve()
    require(not Path(relative).is_absolute() and not PureWindowsPath(relative).drive
            and "\\" not in relative and path.is_relative_to(source),
            f"{label}: frame path must be relative to the set directory: {relative!r}")
    require(path.is_file(), f"{label}: frame {relative!r} is missing or is not a regular file")
    try:
        image, _ = forge_core.load_rgba(path)
    except (OSError, ValueError, Image.DecompressionBombError) as error:
        raise ValueError(f"{label}: could not read frame {relative!r}: {error}") from error
    require(image.size == (SIZE_PX, SIZE_PX),
            f"{label}: frame {relative!r} is {image.width}x{image.height}, expected {SIZE_PX}x{SIZE_PX}")
    return image


def export(source: Path, out: Path) -> dict:
    source = source.resolve()
    takes = read_takes(source)
    count = sum(len(paths) for _, paths, _ in takes)
    columns = math.isqrt(count - 1) + 1
    rows = (count + columns - 1) // columns
    with forge_core.staged_output(out) as stage:
        with Image.new("RGBA", (columns * SIZE_PX, rows * SIZE_PX)) as atlas:
            slot = 0
            for entry, paths, label in takes:
                for relative in paths:
                    row, column = divmod(slot, columns)
                    x, y = column * SIZE_PX, row * SIZE_PX
                    with load_frame(source, relative, label) as frame:
                        atlas.paste(frame, (x, y))
                    entry["frames"].append({"x": x, "y": y, "w": SIZE_PX, "h": SIZE_PX})
                    slot += 1
            forge_core.save_png(atlas, stage / "atlas.png", zero_transparent_rgb=False)
        forge_core.write_json(stage / "manifest.json", {"kind": "anim", "sets": [entry for entry, _, _ in takes]})

    output = out.resolve()
    return {
        "atlas": str(output / "atlas.png"), "manifest": str(output / "manifest.json"),
        "sets": len(takes), "frames": count,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--set", type=Path, required=True, help="directory containing set.json and the source frames")
    parser.add_argument("--out", type=Path, required=True, help="new directory for the atlas and manifest")
    args = parser.parse_args(argv)
    print(json.dumps(export(args.set, args.out)))
    return 0


if __name__ == "__main__":
    raise SystemExit(forge_core.run_cli(main))
