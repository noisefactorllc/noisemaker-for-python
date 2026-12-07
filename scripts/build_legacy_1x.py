#!/usr/bin/env python3
"""Build (or verify with `--check`) the immutable, edition-specific 1.x bundles
under `src/noisemaker_cpu/legacy_1x/` directly from pinned upstream 1.x git commits.

Each bundled 1.x release (`1.5.48`, `1.0.359`, `1.0.353`) records its exact
upstream git commit, its `shaders/effects` source-manifest SHA-256, and its own
content-addressed effect definitions and transpiled Python kernels.
Nothing under `src/noisemaker_cpu/legacy_1x/` reads rolling `bundle/`.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(PROJECT_ROOT, "src"))
sys.path.insert(0, PROJECT_ROOT)

from noisemaker_cpu.kernel_loader import load_kernel  # noqa: E402
from noisemaker_cpu.portable import assert_supported_portable_definition, normalize_passes  # noqa: E402
from transpiler.build import (  # noqa: E402
    _ATOMIC_COMPOUND_KEYS,
    _JS_VECTOR_STORAGE_KEYS,
    _adapt_source,
    _key,
    _pass_metadata,
    _resolve_shared_enums,
    infer_domain,
    infer_kind,
    preserve_matrix_self_assignments,
    preserve_vector_assignment_reads,
    runtime_defines,
)
from transpiler.codegen import emit_python  # noqa: E402
from transpiler.parser import parse  # noqa: E402
from transpiler.preprocess import normalize  # noqa: E402

RENDER_ALLOWLIST = {
    "loopBegin", "loopEnd", "meshLoader", "meshRender",
    "pointsEmit", "pointsRender", "pointsBillboardRender",
    "render3d", "renderCubemap3d", "renderCubemapSurface",
    "renderLit3d", "renderLandscape3d",
}

ITERATED_IDS = {
    "filter/convolutionFeedback", "filter/feedback", "filter/motionBlur", "filter/temporalAberration",
    "filter3d/flow3d",
    "points/attractor", "points/buddhabrot", "points/dla", "points/flock", "points/flow", "points/hydraulic",
    "points/lenia", "points/life", "points/physarum", "points/physical",
    "render/loopBegin", "render/pointsBillboardRender", "render/pointsEmit", "render/pointsRender",
    "synth/cellularAutomata", "synth/mnca", "synth/navierStokes", "synth/reactionDiffusion",
    "synth3d/cellularAutomata3d", "synth3d/reactionDiffusion3d",
}

OUTPUT_DIR = os.path.join(PROJECT_ROOT, "src", "noisemaker_cpu", "legacy_1x")

SOURCES = [
    {"version": "1.5.48", "revision": "8fe30fe6729f520fbb06951d0df7c2b86c2583c2"},
    {"version": "1.0.359", "revision": "bd38cd7f91caab0914711022da72b24526640a16"},
    {"version": "1.0.353", "revision": "7c1ec2270057f89981b336aebad505fad351bc63"},
]

LINE_MAP = {
    "1": "1.5.48",
    "1.5": "1.5.48",
    "1.5.48": "1.5.48",
    "1.0": "1.0.359",
    "1.0.359": "1.0.359",
    "1.0.353": "1.0.353",
}

NAMESPACES = ["classicNoisedeck", "filter", "filter3d", "mixer", "points", "render", "synth", "synth3d"]

NODE_DUMP_SCRIPT = r"""
import { existsSync, readdirSync, readFileSync } from 'node:fs'
import { extname, join } from 'node:path'
import { pathToFileURL } from 'node:url'

const treeDir = process.argv[1]
const namespaces = JSON.parse(process.argv[2])
const renderAllow = new Set(JSON.parse(process.argv[3]))
const effectsRoot = join(treeDir, 'shaders', 'effects')
const { stdEnums } = await import(pathToFileURL(join(treeDir, 'shaders', 'src', 'lang', 'std_enums.js')).href)

function resolveGlobals(globals) {
  const out = {}
  for (const [k, raw] of Object.entries(globals || {})) {
    if (!raw || typeof raw !== 'object') continue
    const spec = structuredClone(raw)
    if (spec.type === 'member' && !spec.choices && spec.enum && stdEnums?.[spec.enum]) {
      spec.choices = structuredClone(stdEnums[spec.enum])
    }
    out[k] = spec
  }
  return out
}

const effects = {}
for (const ns of namespaces) {
  const nsDir = join(effectsRoot, ns)
  if (!existsSync(nsDir)) continue
  for (const dirName of readdirSync(nsDir).sort()) {
    if (ns === 'render' && !renderAllow.has(dirName)) continue
    const id = `${ns}/${dirName}`
    const defPath = join(effectsRoot, id, 'definition.js')
    if (!existsSync(defPath)) continue
    let def = (await import(pathToFileURL(defPath).href)).default
    if (typeof def === 'function') def = new def()
    const params = resolveGlobals(def.globals)
    const glslDir = join(effectsRoot, id, 'glsl')
    const programs = {}
    if (existsSync(glslDir)) {
      for (const f of readdirSync(glslDir).sort()) {
        const ext = extname(f)
        if (ext !== '.glsl' && ext !== '.frag') continue
        programs[f.slice(0, -ext.length)] = readFileSync(join(glslDir, f), 'utf8')
      }
    }
    const entry = {
      id,
      namespace: def.namespace || ns,
      func: def.func || dirName,
      params,
      passes: def.passes || [],
      textures: def.textures || {},
      programs,
    }
    for (const field of [
      'externalTexture', 'outputTex', 'outputTex3d', 'outputGeo',
      'outputXyz', 'outputVel', 'outputRgba', 'cooperatingGroups',
      'starter', 'tiling', 'samplingRadius', 'loopLevel', 'paramAliases',
      'format', 'version',
    ]) {
      if (def[field] !== undefined && def[field] !== null) entry[field] = def[field]
    }
    effects[id] = entry
  }
}
process.stdout.write(JSON.stringify(effects))
"""


def sha256_hex(data: bytes | str) -> str:
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def compute_effects_tree_digest(tree_root: str) -> str:
    effects_dir = os.path.join(tree_root, "shaders", "effects")
    files = []
    for root, dirs, fnames in os.walk(effects_dir):
        dirs.sort()
        for fn in sorted(fnames):
            files.append(os.path.join(root, fn))
    files.sort()
    h = hashlib.sha256()
    for full in files:
        rel = os.path.relpath(full, tree_root).replace(os.sep, "/")
        with open(full, "rb") as f:
            raw = f.read()
        h.update(f"{rel}\0{len(raw)}\0{sha256_hex(raw)}\n".encode("utf-8"))
    return h.hexdigest()


def extract_revision(ref_repo: str, revision: str, dest_dir: str) -> None:
    os.makedirs(dest_dir, exist_ok=True)
    tar_path = os.path.join(dest_dir, ".archive.tar")
    subprocess.run(
        [
            "git", "-C", ref_repo, "archive", "--format=tar", "-o", tar_path,
            revision, "--", "shaders/effects", "shaders/src", "share/palettes.json",
        ],
        check=True,
        capture_output=True,
    )
    subprocess.run(["tar", "-xf", tar_path, "-C", dest_dir], check=True, capture_output=True)
    os.unlink(tar_path)
    with open(os.path.join(dest_dir, "package.json"), "w", encoding="utf-8") as f:
        f.write('{"type":"module"}\n')


def add_iteration_metadata(eid: str, eff: dict) -> None:
    if eid not in ITERATED_IDS:
        return
    eff["iterated"] = True
    eff["params"].setdefault(
        "iterationCount",
        {"type": "int", "default": 60, "min": 0, "max": 10000, "cpuOnly": True},
    )
    if eid == "render/pointsEmit" or eid.startswith("points/"):
        eff.setdefault("outputXyz", "global_xyz")
        eff.setdefault("outputVel", "global_vel")
        eff.setdefault("outputRgba", "global_rgba")


_NO_BACKPORT_LEGACY_KEYS = frozenset({
    "synth3d/heightmap3d:precompute",
    "render/renderLandscape3d:landscape",
    "points/heightGrid:agent",
})


def adapt_legacy_source(eid: str, program: str, glsl: str) -> str:
    # Never backport newer 1.x behavior onto older immutable 1.x releases.
    if f"{eid}:{program}" in _NO_BACKPORT_LEGACY_KEYS:
        return preserve_vector_assignment_reads(preserve_matrix_self_assignments(glsl))
    try:
        return _adapt_source(eid, program, glsl)
    except Exception:
        return preserve_vector_assignment_reads(preserve_matrix_self_assignments(glsl))


def build(ref_repo: str, *, check_only: bool = False) -> None:
    catalog_store: dict[str, dict] = {}
    kernel_store: dict[str, str] = {}
    editions: dict[str, dict] = {}

    with tempfile.TemporaryDirectory(prefix="nm-py-legacy-1x-") as temp_root:
        for src in SOURCES:
            version = src["version"]
            revision = src["revision"]
            resolved = subprocess.check_output(
                ["git", "-C", ref_repo, "rev-parse", f"{revision}^{{commit}}"], text=True
            ).strip()
            if resolved != revision:
                raise RuntimeError(f"Revision mismatch for {version}: {resolved} != {revision}")

            tree_dir = os.path.join(temp_root, f"rev-{version}")
            extract_revision(ref_repo, revision, tree_dir)
            manifest_digest = compute_effects_tree_digest(tree_dir)
            raw_out = subprocess.check_output(
                [
                    "node", "--input-type=module", "-e", NODE_DUMP_SCRIPT,
                    tree_dir, json.dumps(NAMESPACES), json.dumps(sorted(RENDER_ALLOWLIST)),
                ],
                text=True,
            )
            raw_effects = json.loads(raw_out)

            edition_effects: dict[str, str] = {}
            edition_kernels: dict[str, str] = {}

            for eid in sorted(raw_effects):
                eff = raw_effects[eid]
                add_iteration_metadata(eid, eff)
                assert_supported_portable_definition(eff, eid)
                _resolve_shared_enums(eff["params"])
                defines = runtime_defines(eff["params"])
                source_passes = normalize_passes(eff["passes"])
                for p in source_passes:
                    for dname, dval in (p.get("defines") or {}).items():
                        defines.setdefault(dname, "int" if isinstance(dval, int) and not isinstance(dval, bool) else "float")

                passes = []
                for p in source_passes:
                    key = _key(eid, p["program"])
                    glsl = eff["programs"].get(p["program"])
                    if p.get("drawMode") or glsl is None:
                        if p.get("drawMode"):
                            passes.append(_pass_metadata(p, None))
                            continue
                        raise RuntimeError(f"{version}: missing shader source for {key}")

                    kinput = json.dumps(
                        {"eid": eid, "program": p["program"], "defines": defines, "glsl": glsl},
                        sort_keys=True,
                    )
                    khash = sha256_hex(kinput)[:16]
                    if khash not in kernel_store:
                        adapted = adapt_legacy_source(eid, p["program"], glsl)
                        norm = normalize(adapted, defines, roots=[tree_dir])
                        ast = parse(norm["source"])
                        py_src = emit_python(
                            ast,
                            norm.get("outputs"),
                            norm.get("varyings"),
                            js_vector_storage=key in _JS_VECTOR_STORAGE_KEYS,
                            atomic_compound=key in _ATOMIC_COMPOUND_KEYS,
                            effect_id=eid,
                            constant_divisors=defines,
                        )
                        load_kernel(py_src)
                        kernel_store[khash] = py_src
                    edition_kernels[key] = khash
                    passes.append(_pass_metadata(p, key))

                if not passes:
                    raise RuntimeError(f"{version}: no renderable passes for {eid}")

                meta_rec = {
                    "namespace": eff.get("namespace") or eid.split("/", 1)[0],
                    "func": eff["func"],
                    "kind": infer_kind(eff.get("namespace") or eid.split("/", 1)[0], source_passes, eff.get("textures", {})),
                    "domain": eff.get("domain", infer_domain(eid)),
                    "params": eff["params"],
                    "textures": eff.get("textures", {}),
                    "passes": passes,
                }
                if eff.get("iterated"):
                    meta_rec["iterated"] = True
                if eid == "render/loopBegin":
                    meta_rec["loopRole"] = "begin"
                elif eid == "render/loopEnd":
                    meta_rec["loopRole"] = "end"
                for field in (
                    "externalTexture", "outputTex", "outputTex3d", "outputGeo",
                    "outputXyz", "outputVel", "outputRgba", "cooperatingGroups",
                    "starter", "tiling", "samplingRadius", "loopLevel", "paramAliases",
                    "format", "version",
                ):
                    if eff.get(field) is not None:
                        meta_rec[field] = eff[field]

                dhash = sha256_hex(json.dumps(meta_rec, sort_keys=True))[:16]
                catalog_store.setdefault(dhash, meta_rec)
                edition_effects[eid] = dhash

            editions[version] = {
                "version": version,
                "revision": revision,
                "sourceManifestDigest": manifest_digest,
                "effects": edition_effects,
                "kernels": edition_kernels,
            }

    expected_files: dict[str, bytes] = {
        "editions.json": (json.dumps({"lineMap": LINE_MAP, "editions": editions}, indent=2, sort_keys=True) + "\n").encode("utf-8"),
        "catalog.json": (json.dumps(catalog_store, indent=2, sort_keys=True) + "\n").encode("utf-8"),
    }
    for khash in sorted(kernel_store):
        expected_files[f"kernels/{khash}.py"] = kernel_store[khash].encode("utf-8")

    if check_only:
        for rel, expected in sorted(expected_files.items()):
            full = os.path.join(OUTPUT_DIR, *rel.split("/"))
            if not os.path.isfile(full):
                raise RuntimeError(f"missing legacy 1.x artifact: {rel}")
            with open(full, "rb") as f:
                if f.read() != expected:
                    raise RuntimeError(f"legacy 1.x artifact drift: {rel}")
        actual_k = sorted(
            f"kernels/{fn}" for fn in os.listdir(os.path.join(OUTPUT_DIR, "kernels")) if fn.endswith(".py")
        )
        expected_k = sorted(k for k in expected_files if k.startswith("kernels/"))
        if actual_k != expected_k:
            raise RuntimeError("unexpected legacy 1.x kernel files on disk")
        print(
            f"Verified {len(editions)} immutable legacy 1.x editions "
            f"({len(catalog_store)} unique definitions, {len(kernel_store)} unique kernels)"
        )
    else:
        if os.path.exists(OUTPUT_DIR):
            shutil.rmtree(OUTPUT_DIR)
        for rel, content in sorted(expected_files.items()):
            full = os.path.join(OUTPUT_DIR, *rel.split("/"))
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "wb") as f:
                f.write(content)
        print(
            f"Built {len(editions)} immutable legacy 1.x editions "
            f"({len(catalog_store)} unique definitions, {len(kernel_store)} unique kernels)"
        )


if __name__ == "__main__":
    check_only = "--check" in sys.argv
    ref_repo = None
    if "--reference" in sys.argv:
        idx = sys.argv.index("--reference")
        ref_repo = sys.argv[idx + 1]
    if not ref_repo:
        ref_repo = os.environ.get("NM_REFERENCE_ROOT") or os.path.abspath(os.path.join(PROJECT_ROOT, "..", "noisemaker-2.x"))
    build(ref_repo, check_only=check_only)
