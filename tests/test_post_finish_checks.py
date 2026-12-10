"""Strict finishing and the retake verdict on synthetic PNGs."""
import json

import pytest
from PIL import Image, ImageDraw

from forge_testutils import assert_valid_contract, load_script, run_cli, script_path


def frame(path, *, size=(64, 64), x=0, y=0, height=20, color=(200, 30, 40, 255)):
    image = Image.new("RGBA", size, (0, 0, 0, 0))
    if height:
        ImageDraw.Draw(image).rectangle((27 + x, 60 + y - height, 36 + x, 59 + y), fill=color)
    image.save(path)
    return path


def by_name(results):
    assert all(set(result) == {"name", "pass", "detail"} for result in results)
    return {result["name"]: result for result in results}


def test_post_finish_checks(tmp_path):
    checks = load_script("video2dsprite", "checks")
    palette = tmp_path / "palette.png"
    swatch = Image.new("RGBA", (3, 1))
    swatch.putdata([(200, 30, 40, 255), (0, 200, 0, 0), (0, 0, 200, 128)])
    swatch.save(palette)
    region = tmp_path / "region.png"
    mask = Image.new("L", (64, 64))
    ImageDraw.Draw(mask).rectangle((26, 36, 37, 60), fill=255)
    mask.save(region)
    original = frame(tmp_path / "original.png")
    drift = frame(tmp_path / "drift.png", x=1, y=1)
    peer = frame(tmp_path / "peer.png", height=22)
    kwargs = {"palette": palette, "anchor": (32, 60), "peers": {"N": peer}, "region": region}
    good = by_name(checks.check_frames([original, drift], **kwargs))
    assert set(good) == {"palette", "grid", "foot-anchor", "cross-direction-height", "part-region"}
    assert all(result["pass"] for result in good.values())

    for color in [(0, 200, 0, 255), (0, 0, 200, 255)]:
        wrong = frame(tmp_path / "bad-color.png", color=color)
        assert not by_name(checks.check_frames([wrong], **kwargs))["palette"]["pass"]
    partial = frame(tmp_path / "partial.png", color=(0, 0, 200, 128))
    assert by_name(checks.check_frames([original, partial], **kwargs))["palette"]["pass"]
    partial_outside = frame(tmp_path / "partial-outside.png", x=2, color=(0, 0, 200, 128))
    assert not by_name(checks.check_frames([original, partial_outside], **kwargs))["part-region"]["pass"]

    indexed_palette = tmp_path / "palette.json"
    indexed_palette.write_text(json.dumps({"colors": ["#c81e28", "#00c800"], "transparent_index": 1}),
                               encoding="utf-8")
    transparent_slot = frame(tmp_path / "transparent-slot.png", color=(0, 200, 0, 255))
    result = by_name(checks.check_frames([transparent_slot], **{**kwargs, "palette": indexed_palette}))
    assert not result["palette"]["pass"]

    for offset in [{"x": 2}, {"y": 2}]:
        bad_drift = frame(tmp_path / "bad-drift.png", **offset)
        bad = by_name(checks.check_frames([original, bad_drift], **kwargs))
        assert not bad["foot-anchor"]["pass"]
        assert not bad["part-region"]["pass"]
    empty = frame(tmp_path / "empty.png", height=0)
    anchor = by_name(checks.check_frames([original, empty], **kwargs))["foot-anchor"]
    assert not anchor["pass"] and "transparent" in anchor["detail"]
    wrong_size = frame(tmp_path / "wrong-size.png", size=(65, 64))
    assert not by_name(checks.check_frames([original, wrong_size], **kwargs))["grid"]["pass"]
    frame(peer, height=23)
    assert not by_name(checks.check_frames([original], **kwargs))["cross-direction-height"]["pass"]


def test_strict_canvas_refuses_shrink(tmp_path):
    frames = tmp_path / "frames"
    frames.mkdir()
    image = Image.new("RGBA", (110, 110))
    ImageDraw.Draw(image).rectangle((10, 10, 99, 99), fill=(200, 30, 40, 255))
    image.save(frames / "001.png")
    script = script_path("video2dsprite", "finish_frames")
    args = ["hd", "--frames", frames, "--canvas", "64x64", "--target-height", "70"]
    cli_options = {"timeout": 30, "env": {"OPENBLAS_NUM_THREADS": "1"}}
    strict = run_cli([script, *args, "--output-dir", tmp_path / "strict", "--strict-canvas"], **cli_options)
    assert strict.returncode == 4, strict.stderr
    assert "70x70" in strict.stderr and "64x64" in strict.stderr
    assert not (tmp_path / "strict").exists()
    legacy = run_cli([script, *args, "--output-dir", tmp_path / "legacy"], **cli_options)
    assert legacy.returncode == 0, legacy.stderr
    assert "canvas-fit" in legacy.stderr
    assert json.loads(legacy.stdout)["targetHeight"] < 70


@pytest.mark.parametrize("repair", [True, False])
def test_failed_finished_pixels_retake_with_prompt_fix(tmp_path, monkeypatch, capsys, repair):
    ss = load_script("video2dsprite", "sprite_set")
    finisher = load_script("video2dsprite", "finish_frames")
    palette = tmp_path / "palette.json"
    palette.write_text(json.dumps({"colors": ["#c81e28"]}), encoding="utf-8")
    library = ss.load_library()
    master = tmp_path / "master.json"
    master.write_text(json.dumps({
        "schema": ss.MASTER_SCHEMA, "name": "Hero", "facing": "left", "key": "magenta",
        "identity_recap": "red hero", "files": {"master": "master.png"},
    }), encoding="utf-8")
    frame(tmp_path / "master.png", size=(128, 128), y=40, height=70)
    region = tmp_path / "region.png"
    Image.new("L", (64, 64), 255).save(region)
    options = ["plan", "--master", str(master), "--output-dir", str(tmp_path / "set"), "--actions", "idle",
               "--finish", "pixel", "--strict-canvas", "--no-colour-lock", "--outline", "none",
               "--region-mask", str(region)]
    with pytest.raises(ValueError, match="fixed --palette"):
        ss.cmd_plan(ss.build_parser().parse_args(options))
    args = ss.build_parser().parse_args([*options, "--palette", str(palette)])
    ss.cmd_plan(args)
    runner = ss.SetRunner(tmp_path / "set")
    assert_valid_contract(runner.plan, "video", "sprite_set_plan_v1", skill="video2dsprite")
    assert runner.plan["finish"]["canvas"] == [64, 64]
    assert runner.plan["generation"]["maxTakes"] == 3
    monkeypatch.delenv(ss.FINISH_ENV, raising=False)

    def run_finisher(script, args, *, label):
        assert script == script_path("video2dsprite", "finish_frames")
        status = finisher.main([str(arg) for arg in args])
        stdout, stderr = capsys.readouterr()
        assert status == 0, stderr
        return json.loads(stdout.splitlines()[-1]), stderr.splitlines()

    monkeypatch.setattr(ss, "run_tool", run_finisher)

    def complete_stage(_ident, _record, out, *_args):
        out.mkdir()
        return {"fps": "12"}

    def register(_ident, _record, out, _window):
        (out / "frames").mkdir(parents=True)
        frame(out / "frames" / "001.png", size=(128, 128), y=40, height=70)
        return {"frames": 1}

    def finish(ident, record, out, tag):
        result = original_finish(ident, record, out, tag)
        if record["take"] == 1 or not repair:
            path, = (runner.root / result["framesDir"]).glob("*.png")
            with Image.open(path) as image:
                corrupt = image.convert("RGBA")
            x, y = corrupt.getchannel("A").getbbox()[:2]
            corrupt.putpixel((x, y), (0, 255, 0, 255))
            corrupt.save(path)
        return result

    original_finish = runner.run_finish
    for method in ("run_key", "run_motion", "run_timed"):
        monkeypatch.setattr(runner, method, complete_stage)
    monkeypatch.setattr(runner, "run_register", register)

    def qc(_ident, record):
        record["qc"] = {"status": "pass", "usableWindow": [0, 1]}
        return record["qc"]

    monkeypatch.setattr(runner, "run_qc", qc)
    monkeypatch.setattr(runner, "run_finish", finish)
    first = runner.open_take("idle")
    runner.evaluate("idle", first, 3)
    assert first["status"] == "rejected"
    assert runner.astate("idle")["status"] == "retake"
    assert first["fixNext"] == ["keep-colours"]
    assert runner.wants_take("idle", 3, {})
    second = runner.open_take("idle")
    prompt = (runner.root / second["prompt"]["path"]).read_text(encoding="utf-8")
    assert library.clauses["keep-colours"] in prompt
    runner.evaluate("idle", second, 3)
    if repair:
        assert runner.astate("idle")["chosen"]["take"] == 2
        assert all(check["pass"] for check in second["postFinishChecks"]["full"])
    else:
        third = runner.open_take("idle")
        runner.evaluate("idle", third, 3)
        assert runner.astate("idle")["status"] == "failed"
        assert runner.astate("idle")["chosen"] is None
        assert not runner.wants_take("idle", 3, {})
        assert not by_name(third["postFinishChecks"]["-w0-1"])["palette"]["pass"]

    logged = [json.loads(line) for line in (runner.root / ss.TAKES_FILE).read_text().splitlines()]
    reported = ss.build_report(runner)["actions"][0]["takes"]
    for takes in (logged, reported):
        assert not by_name(takes[0]["postFinishChecks"]["full"])["palette"]["pass"]
        assert by_name(takes[1]["postFinishChecks"]["full"])["palette"]["pass"] is repair
