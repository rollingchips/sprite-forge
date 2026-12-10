import json
import subprocess
import sys
from itertools import product
from pathlib import Path

import pytest
from PIL import Image

SCRIPT = Path(__file__).resolve().parents[1] / "skills/generate2dsprite/scripts/export_ours.py"


@pytest.fixture
def sprite_set(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    takes = []
    for index, (direction, action, layer) in enumerate(
        product(("S", "NE"), ("idle", "attack"), ("body", "sword"))
    ):
        count = 2 if index == 0 else 3
        paths = []
        for frame in range(count):
            path = source / f"{direction}-{action}-{layer}-{frame}.png"
            image = Image.new("RGBA", (64, 64), (index, frame, 170, 255))
            image.putpixel((17, 29), (100, 200, index, 0))
            image.putpixel((63, 63), (frame, index, 10, 128))
            image.save(path)
            paths.append(path.name)
        take = {
            "direction": direction,
            "action": action,
            "layer": layer,
            "fps": 12,
            "durationsMs": [83, 91, 76][:count],
            "loop": action == "idle",
            "hit_frame": None if action == "idle" else 2,
            "size_px": 64,
            "frames": paths,
        }
        if layer == "body":
            take["attach"] = {"hand": [39, 31]}
        takes.append(take)
    return source, takes


def run_export(source, takes, out):
    (source / "set.json").write_text(json.dumps({"sets": takes}), encoding="utf-8")
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--set", str(source), "--out", str(out)],
        capture_output=True, text=True, timeout=30,
    )


def test_export_preserves_takes_and_pixels(sprite_set, tmp_path):
    source, takes = sprite_set
    out = tmp_path / "export"
    result = run_export(source, takes, out)
    assert result.returncode == 0, result.stderr
    assert len(result.stdout.splitlines()) == 1
    assert json.loads(result.stdout) == {
        "atlas": str(out / "atlas.png"), "manifest": str(out / "manifest.json"),
        "sets": 8, "frames": 23,
    }
    assert {path.name for path in out.iterdir()} == {"atlas.png", "manifest.json"}

    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert set(manifest) == {"kind", "sets"}
    assert manifest["kind"] == "anim"
    assert len(manifest["sets"]) == len(takes)
    with Image.open(out / "atlas.png") as atlas:
        for entry, take in zip(manifest["sets"], takes):
            expected_fields = {**take, "attach": take.get("attach", {})}
            assert entry.keys() == expected_fields.keys()
            assert {**entry, "frames": take["frames"]} == expected_fields
            assert len(entry["frames"]) == len(entry["durationsMs"])
            for rect, path in zip(entry["frames"], take["frames"]):
                assert set(rect) == {"x", "y", "w", "h"}
                x, y, w, h = (rect[key] for key in ("x", "y", "w", "h"))
                assert all(type(value) is int for value in (x, y, w, h))
                assert (w, h) == (64, 64)
                assert 0 <= x <= atlas.width - w and 0 <= y <= atlas.height - h
                with Image.open(source / path) as frame:
                    assert atlas.crop((x, y, x + w, y + h)).tobytes() == frame.tobytes()


def test_missing_frame_names_its_take(sprite_set, tmp_path):
    source, takes = sprite_set
    filename = takes[-1]["frames"][1]
    (source / filename).unlink()
    out = tmp_path / "export"
    result = run_export(source, takes, out)
    assert result.returncode == 1
    for part in ("NE", "attack", "sword", filename):
        assert part in result.stderr
    assert result.stdout == ""
    assert not out.exists()


@pytest.mark.parametrize(("field", "value"), [
    ("durationsMs", [83, 91]),
    ("durationsMs", [83, 0, 76]),
    ("hit_frame", 3),
    ("hit_frame", -1),
    ("hit_frame", True),
    ("direction", "W"),
])
def test_invalid_take_is_refused(sprite_set, tmp_path, field, value):
    source, takes = sprite_set
    takes[-1][field] = value
    out = tmp_path / "export"
    result = run_export(source, takes, out)
    assert result.returncode == 1
    assert field in result.stderr
    assert not out.exists()
