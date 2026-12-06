import os
from pathlib import Path

import click
import pytest
from click.testing import CliRunner

from noisemaker_cpu import cli
from noisemaker_cpu.png import decode_png
from noisemaker_cpu.renderer import _meta


def run(*args):
    return CliRunner().invoke(cli.main, list(args))


def _png(path):
    with open(path, "rb") as handle:
        return decode_png(handle.read())


def test_help_and_version():
    assert run("--help").exit_code == 0
    version = run("--version")
    assert version.exit_code == 0
    assert "noisemaker-py" in version.output
    for cmd in ("generate", "apply", "animate"):
        assert run(cmd, "--help").exit_code == 0


def test_parse_params_ok_and_error():
    assert cli._parse_params(("a=1", "b=x=y")) == {"a": "1", "b": "x=y"}  # value keeps trailing '='
    with pytest.raises(click.BadParameter):
        cli._parse_params(("nokey",))


def test_resolve_effect_unknown():
    with pytest.raises(click.BadParameter):
        cli._resolve_effect("no/such/effect")


def test_resolve_single_effect_command_rejects_typed_volume_effect():
    with pytest.raises(click.BadParameter, match="DSL run command"):
        cli._resolve_effect("synth3d/noise3d", "generator")


def test_resolve_random_is_partitioned_by_kind():
    effects = _meta()["effects"]
    for _ in range(25):
        assert effects[cli._resolve_effect("random", "generator")]["kind"] == "generator"
        assert effects[cli._resolve_effect("random", "filter")]["kind"] == "filter"


def test_resolve_random_excludes_non_image_iterated_and_external_texture_effects(monkeypatch):
    effects = _meta()["effects"]
    captured = []

    def choose(pool):
        captured.extend(pool)
        return pool[0]

    monkeypatch.setattr(cli.random, "choice", choose)

    cli._resolve_effect("random", "generator")
    cli._resolve_effect("random", "filter")

    assert captured
    assert all(effects[effect_id].get("domain", "image") == "image" for effect_id in captured)
    assert all(not effects[effect_id].get("iterated") for effect_id in captured)
    assert all(not effects[effect_id].get("externalTexture") for effect_id in captured)
    # External-input effects (reactive synth/roll|scope|spectrum, mesh
    # render/meshLoader|meshRender) are excluded too: the CLI binds no
    # MIDI, audio or mesh input, so a random pick would show only
    # silent-input or empty-mesh output.
    assert not (set(captured) & set(cli.EXTERNAL_INPUT_EFFECT_IDS))
    # Catalog drift guard: the reactive/mesh effects are catalog members now
    # (noisemaker-for-cpu reactive/mesh import), so the exclusion is live.
    assert set(cli.EXTERNAL_INPUT_EFFECT_IDS) <= set(effects)


def test_run_renders_every_external_input_effect():
    """The upstream pipeline binds zero MIDI/audio state and creates mesh0 as
    zero-filled textures, so the run command renders every external-input
    effect with no fixture bound (mirror of the sibling's kit-README test)."""
    fixtures = Path(__file__).parent / "data" / "reactive-mesh-oracle"
    with CliRunner().isolated_filesystem():
        for name in ("synth__roll", "synth__scope", "synth__spectrum", "render__meshLoader", "render__meshRender"):
            result = CliRunner().invoke(
                cli.main,
                ["run", "--width", "8", "--height", "8", "--filename", "out.png"],
                input=(fixtures / f"{name}.dsl").read_text(),
            )
            assert result.exit_code == 0, f"{name}: {result.output}"
            assert _png("out.png").width == 8


def test_generate_writes_a_png():
    with CliRunner().isolated_filesystem():
        result = run("generate", "synth/curl", "--width", "8", "--height", "8", "--seed", "1", "--filename", "out.png")
        assert result.exit_code == 0, result.output
        surface = _png("out.png")
        assert (surface.width, surface.height) == (8, 8)


def test_generate_creates_missing_output_dirs():
    with CliRunner().isolated_filesystem():
        result = run("generate", "synth/solid", "--width", "4", "--height", "4", "--filename", "a/b/out.png")
        assert result.exit_code == 0, result.output
        assert os.path.exists("a/b/out.png")


def test_generate_random_picks_a_generator():
    with CliRunner().isolated_filesystem():
        result = run("generate", "random", "--width", "8", "--height", "8", "--seed", "1", "--filename", "r.png")
        assert result.exit_code == 0, result.output
        chosen = result.output.splitlines()[0]  # first echo line is the effect id
        assert _meta()["effects"][chosen]["kind"] == "generator"


def test_generate_param_vec_and_color():
    with CliRunner().isolated_filesystem():
        result = run(
            "generate", "synth/solid", "--param", "color=#f30", "--width", "4", "--height", "4", "--filename", "c.png"
        )
        assert result.exit_code == 0, result.output
        px = _png("c.png").to_rgba8()[:3]
        assert list(px) == [0xFF, 0x33, 0x00]


def test_apply_renders_at_input_dimensions():
    with CliRunner().isolated_filesystem():
        run("generate", "synth/curl", "--width", "12", "--height", "10", "--seed", "1", "--filename", "in.png")
        result = run("apply", "filter/invert", "in.png", "--filename", "out.png")
        assert result.exit_code == 0, result.output
        surface = _png("out.png")
        assert (surface.width, surface.height) == (12, 10)


def test_animate_writes_frames():
    with CliRunner().isolated_filesystem():
        result = run(
            "animate",
            "synth/curl",
            "--width",
            "8",
            "--height",
            "8",
            "--frame-count",
            "3",
            "--seed",
            "1",
            "--save-frames",
            "frames",
            "--filename",
            "a.mp4",
        )
        assert result.exit_code == 0, result.output
        assert os.path.exists("frames/frame_0000.png")
        assert os.path.exists("frames/frame_0002.png")


def test_animate_without_ffmpeg_gives_clean_error(monkeypatch):
    monkeypatch.setattr(cli.shutil, "which", lambda _name: None)
    with CliRunner().isolated_filesystem():
        result = run("animate", "synth/curl", "--width", "8", "--height", "8", "--frame-count", "2", "--seed", "1")
        assert result.exit_code != 0
        assert "ffmpeg not found" in result.output


def test_error_paths():
    assert "Unknown effect" in run("generate", "no/such").output
    assert run("generate", "synth/curl", "--param", "nokey").exit_code != 0
    assert run("apply", "filter/invert", "does-not-exist.png").exit_code != 0
    assert run("generate", "synth/curl", "--width", "0").exit_code != 0  # POSITIVE IntRange


@pytest.mark.parametrize("value", ["nan", "inf", "-inf", "1e999"])
def test_cli_param_strings_reject_non_finite_floats(value):
    # --param values stay strings through _parse_params, so the numeric-string
    # conversion path must reject a non-finite result, not render it.
    with CliRunner().isolated_filesystem():
        result = run(
            "generate", "synth/noise", "--param", f"scaleX={value}",
            "--width", "4", "--height", "4", "--seed", "1", "--filename", "x.png",
        )
        assert result.exit_code != 0
        assert 'Parameter "scaleX" must be a finite number' in str(result.exception)
        assert not os.path.exists("x.png")
        finite = run(
            "generate", "synth/noise", "--param", "scaleX=50",
            "--width", "4", "--height", "4", "--seed", "1", "--filename", "f.png",
        )
        assert finite.exit_code == 0, finite.output
        assert os.path.exists("f.png")


def test_run_reads_dsl_from_stdin():
    program = "search synth\nsolid(color: #336699).write(o0)\nrender(o0)\n"
    with CliRunner().isolated_filesystem():
        result = CliRunner().invoke(
            cli.main, ["run", "--width", "8", "--height", "8", "--filename", "out.png"], input=program
        )
        assert result.exit_code == 0, result.output
        surface = _png("out.png")
        assert (surface.width, surface.height) == (8, 8)
        assert list(surface.to_rgba8()[:4]) == [0x33, 0x66, 0x99, 0xFF]


def test_run_chain_and_dsl_errors():
    with CliRunner().isolated_filesystem():
        chain = "search synth, filter\nnoise(seed: 3).vignette().write(o0)\nrender(o0)\n"
        assert CliRunner().invoke(cli.main, ["run", "--width", "8", "--height", "8"], input=chain).exit_code == 0
        # A program with no `search` directive is a DSL error and exits non-zero.
        bad = CliRunner().invoke(cli.main, ["run"], input="solid().write(o0)\nrender(o0)\n")
        assert bad.exit_code != 0
