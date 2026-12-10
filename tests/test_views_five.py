"""Drawn directions are independent sprite-set views."""
import json

import pytest

from forge_testutils import assert_valid_contract, load_script, require_ffmpeg, run_cli
from test_sprite_set import SPRITE_SET, cli, fake, fake_env, log_lines, ss, write_master


@pytest.mark.ffmpeg
def test_five_views_plan_and_run(ss, fake, tmp_path):
    require_ffmpeg()
    views = ("S", "SE", "E", "NE", "N")
    masters = {view: write_master(tmp_path / view, fake, ss, facing=view, name=f"hero-{view}")
               for view in views}
    out = tmp_path / "set"
    overrides = [arg for view in views if view != "E" for arg in ("--view-master", f"{view}={masters[view]}")]
    # Keep one full provider-to-package pass per view with a small PNG package.
    result, summary = cli("plan", "--master", masters["E"], "--output-dir", out, "--actions", "idle",
                          "--views", ",".join(views), "--formats", "png", "--target-height", 48,
                          "--max-takes", 1, *overrides)
    assert result.returncode == 0, result.stderr
    assert summary["actions"] == [f"{view}-idle" for view in views]
    path = out / "set_plan.json"
    plan = json.loads(path.read_text())
    assert_valid_contract(plan, "video", "sprite_set_plan_v1")
    assert plan["views"] == list(views)
    for view, record in plan["masters"].items():
        assert (out / record["json"]["path"]).read_bytes() == masters[view].read_bytes()
        assert record["png"]["path"] == f"master/{view}/master.png"
    assert "three-quarter front view facing down-right" in plan["actions"][1]["prompt"]
    assert "three-quarter rear view facing up-right" in plan["actions"][3]["prompt"]
    result = run_cli([SPRITE_SET, "run", "--plan", path, "--stagger", "0"],
                     env=fake_env(fake, tmp_path, OPENBLAS_NUM_THREADS=1), timeout=120)
    assert result.returncode == 0, result.stderr
    summary = json.loads(result.stdout.splitlines()[-1])
    assert summary["status"] == "complete"
    assert set(summary["actions"]) == {f"{view}-idle" for view in views}
    assert len(log_lines(tmp_path / "fake-media-calls")) == 5


def test_n_only_and_mixed_aliases(ss, fake, tmp_path):
    north = write_master(tmp_path / "north", fake, ss, facing="N")
    east = write_master(tmp_path / "east", fake, ss, facing="side")
    result, summary = cli("plan", "--master", north, "--output-dir", tmp_path / "north-only",
                          "--actions", "idle", "--views", "N")
    assert result.returncode == 0, result.stderr
    assert summary["actions"] == ["N-idle"]
    out = tmp_path / "mixed"
    result, summary = cli("plan", "--master", east, "--output-dir", out, "--actions", "idle",
                          "--views", "side,E,N,back", "--view-master", f"back={north}")
    assert result.returncode == 0, result.stderr
    assert summary["actions"] == ["idle", "N-idle"]
    plan = json.loads((out / "set_plan.json").read_text())
    assert list(plan["masters"]) == ["side", "N"]


@pytest.mark.parametrize("view", ["unknown", "SW", "W", "NW"])
def test_invalid_views_refused(ss, fake, tmp_path, view):
    master = write_master(tmp_path / "master", fake, ss)
    with pytest.raises(ValueError, match="S, SE, E, NE, N"):
        ss._parse_facing(view)
    for args in (("--views", view), ("--view-master", f"{view}={master}")):
        result, _ = cli("plan", "--master", master, "--output-dir", tmp_path / "set", *args)
        assert result.returncode == 1
        assert "S, SE, E, NE, N" in result.stderr


@pytest.mark.parametrize(("view", "words"), [
    ("SE", "three-quarter front view facing down-right"),
    ("NE", "three-quarter rear view facing up-right"),
])
def test_still_and_video_prompts_share_view_words(view, words):
    pixel = load_script("generate2dsprite", "pixel_look")
    master = load_script("generate2dsprite", "master_still")
    prep = load_script("video2dsprite", "prepare_i2v_input")
    assert pixel.view_words(view) == words
    spec, _ = master.normalise_spec({"name": "hero", "subject": "a knight", "identity": "Blue armour",
                                     "view": view}, attach=False)
    assert spec["facing"] == view
    assert words in master.build_prompt(spec)
    action = prep.ACTIONS["idle"]
    prompt = prep.build_prompt(action, subject="a knight", facing=view, key="green",
                               region=[20, 20, 300, 160], canvas=(320, 180), root=(160, 155), duration=6,
                               rows=prep.timeline(action, 6), pixel_art=False, extra=None)
    assert words in prompt


@pytest.mark.parametrize(("alias", "direction"), [("front", "S"), ("side", "E"), ("back", "N")])
def test_facing_aliases_use_the_same_prompt_words(ss, alias, direction):
    alias_words = ss.prompt_words(ss._parse_facing(alias), "magenta", "HD", "their", "idle")
    assert alias_words == ss.prompt_words(ss._parse_facing(direction), "magenta", "HD", "their", "idle")
