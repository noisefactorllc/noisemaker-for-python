import hashlib

import numpy as np

from noisemaker_cpu.renderer import render_dsl, render_effect
from noisemaker_cpu.surface import Surface


def test_error_diffusion_dither_matches_the_pinned_cpu_frame():
    result = render_dsl(
        "search synth, filter\nnoise(seed: 1, ridges: true).dither(type: errorDiffusion).write(o0)\nrender(o0)",
        width=8,
        height=8,
        time=0.25,
    )

    assert hashlib.sha256(result.to_rgba8()).hexdigest() == (
        "800dd44f9f0fff87585ff05e1b54d9bbf4fd2855ebdb08b571b46a8e15f9fe02"
    )


def test_median_matches_latest_cpu_compatibility_route_for_every_radius():
    width, height = 6, 5
    data = np.empty(width * height * 4, dtype=np.float32)
    for y in range(height):
        for x in range(width):
            index = (y * width + x) * 4
            data[index] = (((31 * x + 17 * y + 7) % 97) + 1) / 101
            data[index + 1] = (((13 * x + 37 * y + 11) % 89) + 2) / 97
            data[index + 2] = (((43 * x + 5 * y + 3) % 83) + 3) / 91
            data[index + 3] = 1
    input_surface = Surface(width, height, data)
    expected = {
        1: "c977bad100bc84f0c6d14246860ab5084b4ce23208701cf88c51322c51335bda",
        2: "a36571e1856f4e964b4f14f3957915dcee87a9381e944f6104df329e6914bcd7",
        3: "73d5a67ab88331c89b89f6e95fbb4fa63101e340e92e94ecc2e15a12f9f57b69",
    }

    for radius, expected_hash in expected.items():
        program = f"search filter\nread(o0).median(radius: {radius}).write(o7)\nrender(o7)"
        result = render_dsl(program, width=width, height=height, seed_surfaces={"o0": input_surface})
        assert hashlib.sha256(result.to_rgba8()).hexdigest() == expected_hash


def test_median_preserves_negative_packed_channels():
    input_surface = Surface(3, 3).clear([-0.5, 0.25, 0.5, 1])

    result = render_effect(
        "filter/median",
        {"radius": 3},
        {"inputTex": input_surface},
        width=3,
        height=3,
    )

    assert result.data[:4].tolist() == [-0.5, 0.25, 0.5, 1.0]


def test_chrome_blur_reciprocal_matches_pinned_cpu_oracle_across_smoothness():
    # Pinned noisemaker-for-cpu authority frames (32x32, seed 1, time 0.25) for
    # `noise(seed: 1).chrome(smoothness: S).write(o0)`. Metal lowers
    # `smoothness / 100.0` to `float(smoothness) * float(1.0 / 100.0)`, which
    # changes the tap-count threshold at smoothness 20/40/60/80.
    expected = {
        20: "a5d074f8101cbd2411ae41db63bcbfe3dbd3901d58d163c58855a656d999090c",
        40: "71f7c1be06acbf75ee0715fa6f12e3b22ff659268a5f0020b09f097ffef52491",
        60: "09fc647b956c2dcd6fb787a3d75eb18d55c09e69c144449ba51f4e9a7b0a3a66",
        80: "9a5e3144a6c4fe28bbd9c4b9051166a8780f7e042194eb3e1b7c9584de32eb51",
    }

    for smoothness, expected_hash in expected.items():
        program = (
            f"search synth, filter\n"
            f"noise(seed: 1).chrome(smoothness: {smoothness}).write(o0)\n"
            f"render(o0)\n"
        )
        result = render_dsl(program, width=32, height=32, seed=1, time=0.25)
        assert hashlib.sha256(result.to_rgba8()).hexdigest() == expected_hash, f"smoothness={smoothness}"


def test_rotate_matches_pinned_cpu_oracle_across_angles_and_options():
    # Pinned noisemaker-for-cpu authority frames (seed 1, time 0.25) covering
    # filter/rotate's folded `TAU * float(1.0 / 360.0)` factor, Metal
    # quarter-turn trig lowering, and fused 2x2 rotation multiply-add schedule.
    cases = [
        ("default", 32, 32, "search synth, filter\nnoise(seed: 1).rotate().write(o0)\nrender(o0)\n",
         "e077226c9f54837f843992a11314c4288e805f6d31aeaa0bb1af4145bc44b556"),
        ("rot_45", 32, 32, "search synth, filter\nnoise(seed: 1).rotate(rotation: 45).write(o0)\nrender(o0)\n",
         "e077226c9f54837f843992a11314c4288e805f6d31aeaa0bb1af4145bc44b556"),
        ("rot_0", 32, 32, "search synth, filter\nnoise(seed: 1).rotate(rotation: 0).write(o0)\nrender(o0)\n",
         "7d985039bc12452de53837cf39629545ac3d7ea6c07dcff5428432b20e78f9cd"),
        ("rot_10", 32, 32, "search synth, filter\nnoise(seed: 1).rotate(rotation: 10).write(o0)\nrender(o0)\n",
         "ced0180b36b4d29eb2d8c0a6310bb7d8afcb237c2926145ee7f177eec4dfad21"),
        ("rot_33", 32, 32, "search synth, filter\nnoise(seed: 1).rotate(rotation: 33).write(o0)\nrender(o0)\n",
         "4d76dbee0886d2172154d5738a5f86ab509f1c9394e8a8dc3929bd3773df66bf"),
        ("rot_90", 32, 32, "search synth, filter\nnoise(seed: 1).rotate(rotation: 90).write(o0)\nrender(o0)\n",
         "b9b4fd75b93d0de2c697842324032d80e952f8bff697ab56281adf8d2ab9ef83"),
        ("rot_123", 32, 32, "search synth, filter\nnoise(seed: 1).rotate(rotation: 123).write(o0)\nrender(o0)\n",
         "1f352bb0b94b82e2173050490998f7788607479cf0ef3b9aafe27b3496aa7e7c"),
        ("rot_180", 32, 32, "search synth, filter\nnoise(seed: 1).rotate(rotation: 180).write(o0)\nrender(o0)\n",
         "059b87cda5789e9da85654bf1254d858bd1ecaed9d63292448b718b88d45de0c"),
        ("rot_neg45", 32, 32, "search synth, filter\nnoise(seed: 1).rotate(rotation: -45).write(o0)\nrender(o0)\n",
         "618165bf0c52bd5087858c736c9554e1fec1730b608e5b94e814deb22cbfda09"),
        ("rot_neg135", 32, 32, "search synth, filter\nnoise(seed: 1).rotate(rotation: -135).write(o0)\nrender(o0)\n",
         "05f31a40bd77ec225c5db22c20ed8361c5e2ac8679dd538324f0af9b2427537a"),
        ("rot_speed", 32, 32,
         "search synth, filter\nnoise(seed: 1).rotate(rotation: 45, speed: 1).write(o0)\nrender(o0)\n",
         "7a0203e2dd8eda743d3b2989ed2dbca66ba3a78cb4e05982e31b4b8383e17cd3"),
        ("rot_mirror", 32, 32,
         "search synth, filter\nnoise(seed: 1).rotate(rotation: 45, wrap: mirror).write(o0)\nrender(o0)\n",
         "0585a6e5e8c4a9846929344289b8e72beb9f4c720a61d05018828ca2277a251e"),
        ("rot_45_32x24", 32, 24,
         "search synth, filter\nnoise(seed: 1).rotate(rotation: 45).write(o0)\nrender(o0)\n",
         "2e7597a53c7684ea0731de8da965eca57eb03486df94c81af252e02a1d77bc38"),
    ]

    for label, width, height, program, expected_hash in cases:
        result = render_dsl(program, width=width, height=height, seed=1, time=0.25)
        assert hashlib.sha256(result.to_rgba8()).hexdigest() == expected_hash, label


def test_halftone_matches_pinned_cpu_oracle_across_modes():
    # Pinned noisemaker-for-cpu authority frames (32x32, seed 1, time 0.25)
    # covering filter/halftone's fused Metal 2x2 rotation multiply-add order.
    cases = [
        ("default_cmyk",
         "search synth, filter\nnoise(seed: 1).halftone().write(o0)\nrender(o0)\n",
         "a9e02f5aaaeb10c139bd6edc38161f401160beedf5d243c4ae44fe0a43ff20c0"),
        ("cmyk_f6",
         "search synth, filter\nnoise(seed: 1).halftone(frequency: 6).write(o0)\nrender(o0)\n",
         "0928ebfb18af43933de9a52b70ac942ca2c5a0f87004ad991552f28e0d9fbf9c"),
        ("mono_dot",
         "search synth, filter\nnoise(seed: 1).halftone(mode: mono, pattern: dot).write(o0)\nrender(o0)\n",
         "195d2b1a0a042c6c5bc7a03e8f61ebf0727d59f014c99113e0ddd0ffce024c4b"),
        ("mono_line",
         "search synth, filter\nnoise(seed: 1).halftone(mode: mono, pattern: line).write(o0)\nrender(o0)\n",
         "da2ae9e8563af4f5f5a728552f9969319fdf264fd2318b996db3e80091f45e9a"),
        ("mono_45_f6",
         "search synth, filter\n"
         "noise(seed: 1).halftone(mode: mono, monoAngle: 45, frequency: 6).write(o0)\n"
         "render(o0)\n",
         "a72ab738415d08b8be93f04a0c57deeae8e904712f607409b2bc378df8e7d69e"),
        ("mono_30_f4",
         "search synth, filter\n"
         "noise(seed: 1).halftone(mode: mono, monoAngle: 30, frequency: 4).write(o0)\n"
         "render(o0)\n",
         "b22f036c197981984c2839e235b248e1d322b4154ebdae26806c49859c151983"),
    ]

    for label, program, expected_hash in cases:
        result = render_dsl(program, width=32, height=32, seed=1, time=0.25)
        assert hashlib.sha256(result.to_rgba8()).hexdigest() == expected_hash, label
