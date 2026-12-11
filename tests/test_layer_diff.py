"""CLI coverage for extracting a paper-doll layer from aligned frames."""
from __future__ import annotations

import json

import pytest
from PIL import Image

from forge_testutils import SKILLS_DIR, run_cli

SCRIPT = SKILLS_DIR / "generate2dsprite" / "scripts" / "layer_diff.py"
SIZE = (6, 5)
BODY = (30, 60, 90, 255)
HAIR = (120, 74, 32, 255)


def extract(tmp_path, base, edited, region, *flags):
    out = tmp_path / "layer.png"
    args = [SCRIPT, "--out", out]
    for name, image in (("base", base), ("edited", edited), ("region", region)):
        path = tmp_path / f"{name}.png"
        image.save(path)
        args.extend([f"--{name}", path])
    return run_cli([*args, *flags]), out


@pytest.mark.parametrize("mask_alpha", [1, 255])
def test_only_changed_hair_pixels_are_kept(tmp_path, mask_alpha):
    base = Image.new("RGBA", SIZE, BODY)
    edited = base.copy()
    edited.putpixel((1, 0), HAIR)
    region = Image.new("RGBA", SIZE, (255, 255, 255, 0))
    region.putpixel((1, 0), (0, 0, 0, mask_alpha))
    region.putpixel((2, 0), (0, 0, 0, mask_alpha))

    result, out = extract(tmp_path, base, edited, region)

    assert result.returncode == 0, result.stderr
    assert len(result.stdout.splitlines()) == 1
    assert json.loads(result.stdout) == {
        "layer": str(out), "changed_inside": 1, "changed_outside": 0,
        "outside_bbox": None, "pass": True,
    }
    expected = Image.new("RGBA", SIZE)
    expected.putpixel((1, 0), HAIR)
    with Image.open(out) as layer:
        assert layer.mode == "RGBA"
        assert layer.size == SIZE
        assert layer.tobytes() == expected.tobytes()


@pytest.mark.parametrize(("flags", "exit_code"), [
    ((), 4),
    (("--max-outside", "8"), 4),
    (("--max-outside", "9"), 0),
])
def test_outside_changes_are_rejected_or_dropped(tmp_path, flags, exit_code):
    base = Image.new("RGBA", SIZE, BODY)
    edited = base.copy()
    edited.paste(HAIR, (2, 2, 5, 5))
    edited.putpixel((1, 0), HAIR)
    region = Image.new("L", SIZE)
    region.putpixel((1, 0), 255)

    result, out = extract(tmp_path, base, edited, region, *flags)

    assert result.returncode == exit_code, result.stderr
    assert json.loads(result.stdout) == {
        "layer": str(out) if exit_code == 0 else None,
        "changed_inside": 1, "changed_outside": 9,
        "outside_bbox": [2, 2, 5, 5], "pass": exit_code == 0,
    }
    if exit_code == 0:
        with Image.open(out) as layer:
            assert layer.getbbox() == (1, 0, 2, 1)
    else:
        assert not out.exists()


@pytest.mark.parametrize("indexed", [False, True])
def test_identical_colours_produce_an_empty_layer(tmp_path, indexed):
    if indexed:
        base = Image.new("P", SIZE, 0)
        edited = Image.new("P", SIZE, 1)
        for image in (base, edited):
            image.putpalette(list(BODY[:3]) * 2)
    else:
        base = Image.new("RGBA", SIZE, BODY)
        edited = base.copy()

    result, out = extract(tmp_path, base, edited, Image.new("L", SIZE, 255))

    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report["pass"] is True
    assert report["changed_inside"] == report["changed_outside"] == 0
    with Image.open(out) as layer:
        assert layer.getbbox() is None


@pytest.mark.parametrize("mismatched", ["edited", "region"])
def test_size_mismatch_is_an_error(tmp_path, mismatched):
    images = {
        "base": Image.new("RGBA", SIZE, BODY),
        "edited": Image.new("RGBA", SIZE, BODY),
        "region": Image.new("L", SIZE, 255),
    }
    images[mismatched] = images[mismatched].crop((0, 0, 5, 5))

    result, out = extract(tmp_path, **images)

    assert result.returncode == 2
    assert f"{mismatched} size" in result.stderr
    assert not out.exists()
