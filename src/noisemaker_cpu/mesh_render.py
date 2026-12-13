"""CPU triangle-mesh rasterizer for ``drawMode: 'triangles'`` passes
(``render/meshRender``).

Port of noisemaker-for-cpu ``src/effects/cpu/mesh-render.js``. Supports both
the 2.x ViewContext camera path (``meshOffset`` present) and the legacy 1.x
scalar-transform path (``meshOffsetX``/``rotateX``/``viewScale``).
"""

from __future__ import annotations

import math

import numpy as np

from .draw_ops import image_to_clip, resolve_scatter_view
from .external_input import empty_mesh_data

_F32 = np.float32


def _f32(x) -> float:
    return float(_F32(x))


def _vec3(x, y, z):
    return [_f32(x), _f32(y), _f32(z)]


def _length_squared(v) -> float:
    return _f32(_f32(_f32(v[0] * v[0]) + _f32(v[1] * v[1])) + _f32(v[2] * v[2]))


def _vec3_normalize(v):
    len_sq = _length_squared(v)
    if len_sq == 0:
        return _vec3(0, 0, 0)
    inv_len = _f32(1 / math.sqrt(len_sq))
    return _vec3(_f32(v[0] * inv_len), _f32(v[1] * inv_len), _f32(v[2] * inv_len))


def _sin_cos_degrees(degrees: float) -> tuple[float, float]:
    q = math.floor(_f32(_f32(degrees * _f32(1.0 / 90.0)) + 0.5))
    x = _f32(_f32(degrees - _f32(q * 90.0)) * _f32(math.pi / 180.0))
    z = _f32(x * x)
    p = _f32(_f32(_f32(-1.9515295891e-4) * z) + _f32(8.3321608736e-3))
    p = _f32(_f32(p * z) - _f32(1.6666654611e-1))
    s = _f32(_f32(p * _f32(z * x)) + x)
    p = _f32(_f32(_f32(2.443315711809948e-5) * z) - _f32(1.388731625493765e-3))
    p = _f32(_f32(p * z) + _f32(4.166664568298827e-2))
    c = _f32(_f32(_f32(p * _f32(z * z)) - _f32(0.5 * z)) + 1.0)
    quad = q - 4 * math.floor(q / 4)
    if quad == 1:
        return c, -s
    if quad == 2:
        return -s, -c
    if quad == 3:
        return -c, s
    return s, c


def _make_mesh_vertex_stage(uniforms, view):
    rotation = uniforms["rotation"]
    mesh_scale = float(uniforms["meshScale"])
    mesh_offset = uniforms["meshOffset"]
    translation = uniforms["translation"]
    aspect = float(uniforms["aspect"])
    zoom = float(uniforms["zoom"])
    m = [float(v) for v in view["viewMatrix"]]
    view_ortho_height = float(view["viewOrthoHeight"])
    view_near = float(view["viewNear"])
    view_far = float(view["viewFar"])
    sx, cx = _sin_cos_degrees(float(rotation[0]))
    sy, cy = _sin_cos_degrees(float(rotation[1]))
    sz, cz = _sin_cos_degrees(float(rotation[2]))

    def rotate(v):
        x, y, z = float(v[0]), float(v[1]), float(v[2])
        y1 = _f32(_f32(y * cx) - _f32(z * sx))
        z1 = _f32(_f32(y * sx) + _f32(z * cx))
        x2 = _f32(_f32(x * cy) + _f32(z1 * sy))
        z2 = _f32(_f32(z1 * cy) - _f32(x * sy))
        return _vec3(_f32(x2 * cz) - _f32(y1 * sz), _f32(x2 * sz) + _f32(y1 * cz), z2)

    height = max(view_ortho_height, 0.0001)
    z_range = max(_f32(view_far - view_near), 0.0001)

    def stage(position, normal, _uniforms):
        scaled = [_f32(_f32(float(position[i]) * mesh_scale) + float(mesh_offset[i])) for i in range(3)]
        rotated = rotate(scaled)
        rotated_pos = [_f32(rotated[i] + float(translation[i])) for i in range(3)]
        x, y, z = rotated_pos

        def row(i):
            return _f32(_f32(_f32(_f32(m[i] * x) + _f32(m[i + 4] * y)) + _f32(m[i + 8] * z)) + m[i + 12])

        ndc_x = _f32(_f32(2.0 * row(0) / _f32(height * aspect)) * zoom)
        ndc_y = _f32(_f32(2.0 * row(1) / height) * zoom)
        clip_x, clip_y, clip_w = image_to_clip(ndc_x, ndc_y, view)
        z_gl = _f32(_f32(-2.0 * row(2) - _f32(view_far + view_near)) / z_range)
        return {
            "clipX": _f32(clip_x / clip_w),
            "clipY": _f32(clip_y / clip_w),
            "ndcZ": _f32((z_gl + 1.0) * 0.5),
            "rotatedNormal": rotate(normal),
            "rotatedPos": rotated_pos,
        }

    return stage


def _legacy_vertex_stage(pos_data, normal_data, uniforms):
    position = _vec3(pos_data[0], pos_data[1], pos_data[2])
    normal = _vec3(normal_data[0], normal_data[1], normal_data[2])
    mesh_scale = uniforms["meshScale"]
    position = _vec3(_f32(position[0] * mesh_scale), _f32(position[1] * mesh_scale), _f32(position[2] * mesh_scale))
    position = _vec3(
        _f32(position[0] + uniforms["meshOffsetX"]),
        _f32(position[1] + uniforms["meshOffsetY"]),
        _f32(position[2] + uniforms["meshOffsetZ"]),
    )
    deg2rad = _f32(3.14159265 / 180.0)
    rx = _f32(uniforms["rotateX"] * deg2rad)
    ry = _f32(uniforms["rotateY"] * deg2rad)
    rz = _f32(uniforms["rotateZ"] * deg2rad)
    cx, sx = _f32(math.cos(rx)), _f32(math.sin(rx))
    cy, sy = _f32(math.cos(ry)), _f32(math.sin(ry))
    cz, sz = _f32(math.cos(rz)), _f32(math.sin(rz))
    rot_x = [1, 0, 0, 0, cx, sx, 0, -sx, cx]
    rot_y = [cy, 0, sy, 0, 1, 0, -sy, 0, cy]
    rot_z = [cz, -sz, 0, sz, cz, 0, 0, 0, 1]

    def mul(a, b):
        out = [0.0] * 9
        for col in range(3):
            for row in range(3):
                out[col * 3 + row] = _f32(
                    _f32(a[row] * b[col * 3])
                    + _f32(a[3 + row] * b[col * 3 + 1])
                    + _f32(a[6 + row] * b[col * 3 + 2])
                )
        return out

    def apply(m, v):
        return _vec3(
            _f32(_f32(m[0] * v[0]) + _f32(m[3] * v[1]) + _f32(m[6] * v[2])),
            _f32(_f32(m[1] * v[0]) + _f32(m[4] * v[1]) + _f32(m[7] * v[2])),
            _f32(_f32(m[2] * v[0]) + _f32(m[5] * v[1]) + _f32(m[8] * v[2])),
        )

    rotation = mul(mul(rot_z, rot_y), rot_x)
    rotated_pos = apply(rotation, position)
    rotated_normal = apply(rotation, normal)
    rotated_pos[0] = _f32(rotated_pos[0] + uniforms["posX"])
    rotated_pos[1] = _f32(rotated_pos[1] + uniforms["posY"])
    clip_x = _f32(rotated_pos[0] * uniforms["viewScale"])
    clip_y = _f32(rotated_pos[1] * uniforms["viewScale"])
    clip_x = _f32(clip_x / uniforms["aspect"])
    near_z = -10.0
    far_z = 10.0
    ndc_z = _f32(_f32(rotated_pos[2] - near_z) / _f32(far_z - near_z))
    return {"clipX": clip_x, "clipY": clip_y, "ndcZ": ndc_z, "rotatedNormal": rotated_normal, "rotatedPos": rotated_pos}


def _fragment_stage(v_normal, _v_position, uniforms):
    normal = _vec3_normalize(v_normal)
    light_dir = uniforms["lightDir"]
    view_dir = uniforms["viewDir"]
    current = uniforms["current"]
    mesh_color = _vec3(uniforms["meshColor"][0], uniforms["meshColor"][1], uniforms["meshColor"][2])
    ambient = _vec3(
        _f32(uniforms["ambientColor"][0] * mesh_color[0]),
        _f32(uniforms["ambientColor"][1] * mesh_color[1]),
        _f32(uniforms["ambientColor"][2] * mesh_color[2]),
    )
    diffuse_factor = max(_f32(normal[0] * light_dir[0] + normal[1] * light_dir[1] + normal[2] * light_dir[2]), 0)
    diffuse = _vec3(
        _f32(_f32(uniforms["diffuseColor"][0] * diffuse_factor) * mesh_color[0] * uniforms["diffuseIntensity"]),
        _f32(_f32(uniforms["diffuseColor"][1] * diffuse_factor) * mesh_color[1] * uniforms["diffuseIntensity"]),
        _f32(_f32(uniforms["diffuseColor"][2] * diffuse_factor) * mesh_color[2] * uniforms["diffuseIntensity"]),
    )
    half_dir = uniforms["halfDir"]
    spec_angle = max(_f32(half_dir[0] * normal[0] + half_dir[1] * normal[1] + half_dir[2] * normal[2]), 0)
    if current and spec_angle <= 0:
        specular_factor = 0.0
    elif not current and spec_angle == 0 and uniforms["shininess"] == 0:
        specular_factor = 1.0
    else:
        specular_factor = math.pow(spec_angle, uniforms["shininess"])
    specular = _vec3(
        _f32(_f32(uniforms["specularColor"][0] * _f32(specular_factor)) * uniforms["specularIntensity"]),
        _f32(_f32(uniforms["specularColor"][1] * _f32(specular_factor)) * uniforms["specularIntensity"]),
        _f32(_f32(uniforms["specularColor"][2] * _f32(specular_factor)) * uniforms["specularIntensity"]),
    )
    rim_base = _f32(1 - max(_f32(normal[0] * view_dir[0] + normal[1] * view_dir[1] + normal[2] * view_dir[2]), 0))
    if current and rim_base <= 0:
        rim = 0.0
    elif not current and rim_base == 0 and uniforms["rimPower"] == 0:
        rim = 1.0
    else:
        rim = math.pow(rim_base, uniforms["rimPower"])
    rim_light = _vec3(
        _f32(rim * uniforms["rimIntensity"]),
        _f32(rim * uniforms["rimIntensity"]),
        _f32(rim * uniforms["rimIntensity"]),
    )
    color = _vec3(
        _f32(_f32(ambient[0] + diffuse[0]) + _f32(specular[0] + rim_light[0])),
        _f32(_f32(ambient[1] + diffuse[1]) + _f32(specular[1] + rim_light[1])),
        _f32(_f32(ambient[2] + diffuse[2]) + _f32(specular[2] + rim_light[2])),
    )
    if uniforms["wireframe"] == 1:
        ndx = uniforms["_dFdxNormal"]
        ndy = uniforms["_dFdyNormal"]
        normal_edge = _f32(
            _f32(
                math.hypot(_f32(ndx[0]), _f32(ndx[1]), _f32(ndx[2]))
                + math.hypot(_f32(ndy[0]), _f32(ndy[1]), _f32(ndy[2]))
            )
        )
        if normal_edge < 0.1:
            return None
        color = _vec3(mesh_color[0], mesh_color[1], mesh_color[2])
    gamma = _f32(1 / 2.2)
    return [
        _f32(math.pow(max(0.0, ch) if current else ch, gamma))
        for ch in color
    ]


MESH_DRAW_OPS = {"render/meshRender:render"}


def get_mesh_op(effect_id, program):
    return mesh_render_triangles_draw if f"{effect_id}:{program}" in MESH_DRAW_OPS else None


def mesh_render_triangles_draw(inputs, destination, uniforms, render_pass, external_inputs=None):
    mesh_data = (external_inputs or {}).get("meshData")
    if mesh_data is None:
        mesh_data = empty_mesh_data()
    positions = mesh_data.get("positions")
    if positions is None:
        positions = mesh_data["positionData"]
    normals = mesh_data["normalData"]
    width = destination.width
    height = destination.height
    data = destination.data
    full_resolution = uniforms.get("fullResolution")
    if full_resolution is not None and float(full_resolution[0]) > 0 and float(full_resolution[1]) > 0:
        aspect = _f32(float(full_resolution[0]) / float(full_resolution[1]))
    else:
        aspect = _f32(width / height)
    current = uniforms.get("meshOffset") is not None
    view = resolve_scatter_view(uniforms, width, height)
    view["aspect"] = aspect
    m = view["viewMatrix"]
    view_dir = _vec3_normalize(_vec3(m[2], m[6], m[10])) if current else _vec3(0, 0, 1)
    light = _vec3(uniforms["lightDirection"][0], uniforms["lightDirection"][1], uniforms["lightDirection"][2])
    light_dir = _vec3(0, 1, 0) if (current and _length_squared(light) <= 0.000001) else _vec3_normalize(light)
    half = [_f32(light_dir[i] + view_dir[i]) for i in range(3)]
    half_dir = _vec3(0, 0, 0) if (current and _length_squared(half) <= 0.000001) else _vec3_normalize(half)
    wireframe = uniforms.get("wireframe")
    wireframe = 0 if wireframe is None else int(wireframe)
    resolved = dict(uniforms)
    resolved["aspect"] = aspect
    resolved["current"] = current
    resolved["viewDir"] = view_dir
    resolved["lightDir"] = light_dir
    resolved["halfDir"] = half_dir
    resolved["wireframe"] = wireframe
    vertex_stage = _make_mesh_vertex_stage(resolved, view) if current else _legacy_vertex_stage

    depth = np.ones(width * height, dtype=np.float32)
    covered = 0
    count_uniform_name = (render_pass or {}).get("countUniform")
    uniform_count = uniforms.get(count_uniform_name) if count_uniform_name else None
    if isinstance(uniform_count, (int, float)) and not isinstance(uniform_count, bool) and uniform_count > 0:
        vertex_count = int(uniform_count)
    else:
        pass_count = (render_pass or {}).get("count") or 3
        if pass_count in ("auto", "input", "screen"):
            mesh_texture = inputs.get("meshPositions") or inputs.get("inputTex")
            vertex_count = mesh_texture.width * mesh_texture.height if mesh_texture is not None else 3
        else:
            vertex_count = int(pass_count)
    triangle_count = min(vertex_count, len(positions) // 4) // 3
    for tri in range(triangle_count):
        verts = []
        all_invalid = True
        for v in range(3):
            pi = (tri * 3 + v) * 4
            pos_data = [positions[pi], positions[pi + 1], positions[pi + 2], positions[pi + 3]]
            normal_data = [normals[pi], normals[pi + 1], normals[pi + 2], normals[pi + 3]]
            if pos_data[3] != 0:
                all_invalid = False
            stage = vertex_stage(pos_data, normal_data, resolved)
            px = _f32(_f32(_f32(stage["clipX"] + 1) * 0.5) * width)
            py = _f32(_f32(_f32(stage["clipY"] + 1) * 0.5) * height)
            verts.append(
                {
                    "px": px,
                    "py": py,
                    "z": stage["ndcZ"],
                    "normal": stage["rotatedNormal"],
                    "position": stage["rotatedPos"],
                }
            )
        if all_invalid:
            continue
        v0, v1, v2 = verts
        area = _f32(
            _f32(_f32(v1["px"] - v0["px"]) * _f32(v2["py"] - v0["py"]))
            - _f32(_f32(v2["px"] - v0["px"]) * _f32(v1["py"] - v0["py"]))
        )
        if not area > 0:
            continue
        det = _f32(
            _f32(_f32(v0["px"] * _f32(v1["py"] - v2["py"])) + _f32(v1["px"] * _f32(v2["py"] - v0["py"])))
            + _f32(v2["px"] * _f32(v0["py"] - v1["py"]))
        )
        d_fdx_normal = [0, 0, 0]
        d_fdy_normal = [0, 0, 0]
        if resolved["wireframe"] == 1 and det != 0:

            def dndx(comp):
                return _f32(
                    (
                        _f32(
                            _f32(v0["normal"][comp] * _f32(v1["py"] - v2["py"]))
                            + _f32(v1["normal"][comp] * _f32(v2["py"] - v0["py"]))
                        )
                        + _f32(v2["normal"][comp] * _f32(v0["py"] - v1["py"]))
                    )
                    / det
                )

            def dndy(comp):
                return _f32(
                    (
                        _f32(
                            _f32(v0["normal"][comp] * _f32(v2["px"] - v1["px"]))
                            + _f32(v1["normal"][comp] * _f32(v0["px"] - v2["px"]))
                        )
                        + _f32(v2["normal"][comp] * _f32(v1["px"] - v0["px"]))
                    )
                    / det
                )

            d_fdx_normal = [dndx(0), dndx(1), dndx(2)]
            d_fdy_normal = [dndy(0), dndy(1), dndy(2)]
        frag_uniforms = dict(resolved)
        if resolved["wireframe"] == 1:
            frag_uniforms["_dFdxNormal"] = d_fdx_normal
            frag_uniforms["_dFdyNormal"] = d_fdy_normal
        min_x = max(0, math.floor(min(v0["px"], v1["px"], v2["px"]) - 0.5))
        max_x = min(width - 1, math.ceil(max(v0["px"], v1["px"], v2["px"]) - 0.5))
        min_y_gl = max(0, math.floor(min(v0["py"], v1["py"], v2["py"]) - 0.5))
        max_y_gl = min(height - 1, math.ceil(max(v0["py"], v1["py"], v2["py"]) - 0.5))
        for py_gl in range(min_y_gl, max_y_gl + 1):
            row = height - 1 - py_gl
            cy = _f32(py_gl + 0.5)
            for px_gl in range(min_x, max_x + 1):
                cx = _f32(px_gl + 0.5)
                edge01 = (
                    _f32(
                        _f32(_f32(v1["px"] - v0["px"]) * _f32(cy - v0["py"]))
                        - _f32(_f32(v1["py"] - v0["py"]) * _f32(cx - v0["px"]))
                    )
                    / area
                )
                edge12 = (
                    _f32(
                        _f32(_f32(v2["px"] - v1["px"]) * _f32(cy - v1["py"]))
                        - _f32(_f32(v2["py"] - v1["py"]) * _f32(cx - v1["px"]))
                    )
                    / area
                )
                edge20 = 1 - _f32(edge01 + edge12)
                b0 = edge12 if current else edge01
                b1 = edge20 if current else edge12
                b2 = edge01 if current else edge20
                if not (b0 >= 0 and b1 >= 0 and b2 >= 0):
                    continue
                z = _f32(_f32(_f32(b0 * v0["z"]) + _f32(b1 * v1["z"])) + _f32(b2 * v2["z"]))
                depth_index = row * width + px_gl
                if (current and z < 0) or not z < depth[depth_index]:
                    continue
                depth[depth_index] = z
                v_normal = [
                    _f32(_f32(_f32(b0 * v0["normal"][0]) + _f32(b1 * v1["normal"][0])) + _f32(b2 * v2["normal"][0])),
                    _f32(_f32(_f32(b0 * v0["normal"][1]) + _f32(b1 * v1["normal"][1])) + _f32(b2 * v2["normal"][1])),
                    _f32(_f32(_f32(b0 * v0["normal"][2]) + _f32(b1 * v1["normal"][2])) + _f32(b2 * v2["normal"][2])),
                ]
                v_position = [
                    _f32(_f32(_f32(b0 * v0["position"][0]) + _f32(b1 * v1["position"][0])) + _f32(b2 * v2["position"][0])),
                    _f32(_f32(_f32(b0 * v0["position"][1]) + _f32(b1 * v1["position"][1])) + _f32(b2 * v2["position"][1])),
                    _f32(_f32(_f32(b0 * v0["position"][2]) + _f32(b1 * v1["position"][2])) + _f32(b2 * v2["position"][2])),
                ]
                color = _fragment_stage(v_normal, v_position, frag_uniforms)
                if color is None:
                    continue
                out_index = depth_index * 4
                data[out_index] = color[0]
                data[out_index + 1] = color[1]
                data[out_index + 2] = color[2]
                data[out_index + 3] = 1
                covered += 1
    return covered
