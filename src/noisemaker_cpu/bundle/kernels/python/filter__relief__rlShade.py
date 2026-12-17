def run_pixel(ctx, out):
    rt = ctx.rt
    U = ctx.uniforms
    T = ctx.textures
    class _G:
        pass
    g = _G()
    _u_MODE = U.get("MODE", 0)
    _u_inputTex = T["inputTex"]
    _u_blurTex = T["blurTex"]
    _u_resolution = U.get("resolution", rt.construct(2, 0.0))
    _u_tileOffset = U.get("tileOffset", rt.construct(2, 0.0))
    _u_detail = U.get("detail", rt.f(0.0))
    _u_lightAngle = U.get("lightAngle", rt.f(0.0))
    _u_balance = U.get("balance", rt.f(0.0))
    _u_graininess = U.get("graininess", rt.f(0.0))
    _u_inkColor = U.get("inkColor", rt.construct(3, 0.0))
    _u_paperColor = U.get("paperColor", rt.construct(3, 0.0))
    g.fragColor = rt.construct(4, 0.0)
    def nm_hash_u32__uint(u):
        state = rt.binary("+", rt.binary("*", u, rt.i(747796405), 1, "uint"), rt.i(2891336453), 1, "uint")
        word = rt.binary("*", rt.binary("^", rt.binary(">>", state, rt.binary("+", rt.binary(">>", state, rt.i(28), 1, "uint"), rt.i(4), 1, "uint"), 1, "uint"), state, 1, "uint"), rt.i(277803737), 1, "uint")
        return rt.binary("^", rt.binary(">>", word, rt.i(22), 1, "uint"), word, 1, "uint")
    def nm_hash_uvec2__uvec2(v):
        v = rt.copy(v, "uint")
        return nm_hash_u32__uint(rt.binary("^", rt.swizzle(v, "x"), nm_hash_u32__uint(rt.swizzle(v, "y")), 1, "uint"))
    def nm_hash_uvec3__uvec3(v):
        v = rt.copy(v, "uint")
        return nm_hash_u32__uint(rt.binary("^", rt.swizzle(v, "x"), nm_hash_u32__uint(rt.binary("^", rt.swizzle(v, "y"), nm_hash_u32__uint(rt.swizzle(v, "z")), 1, "uint")), 1, "uint"))
    def nm_hash_uvec4__uvec4(v):
        v = rt.copy(v, "uint")
        return nm_hash_u32__uint(rt.binary("^", rt.swizzle(v, "x"), nm_hash_u32__uint(rt.binary("^", rt.swizzle(v, "y"), nm_hash_u32__uint(rt.binary("^", rt.swizzle(v, "z"), nm_hash_u32__uint(rt.swizzle(v, "w")), 1, "uint")), 1, "uint")), 1, "uint"))
    def nm_pcg3d__uvec3(v):
        v = rt.copy(v, "uint")
        (v.__setitem__(0, rt.binary("+", rt.binary("*", rt.swizzle(v, "x"), rt.i(1664525), 1, "uint"), rt.i(1013904223), 1, "uint")), v.__setitem__(1, rt.binary("+", rt.binary("*", rt.swizzle(v, "y"), rt.i(1664525), 1, "uint"), rt.i(1013904223), 1, "uint")), v.__setitem__(2, rt.binary("+", rt.binary("*", rt.swizzle(v, "z"), rt.i(1664525), 1, "uint"), rt.i(1013904223), 1, "uint")), v)[-1]
        v = rt.assign_swizzle(v, "x", rt.binary("+", rt.swizzle(v, "x"), rt.binary("*", rt.swizzle(v, "y"), rt.swizzle(v, "z"), 1, "uint"), 1, "uint"))
        v = rt.assign_swizzle(v, "y", rt.binary("+", rt.swizzle(v, "y"), rt.binary("*", rt.swizzle(v, "z"), rt.swizzle(v, "x"), 1, "uint"), 1, "uint"))
        v = rt.assign_swizzle(v, "z", rt.binary("+", rt.swizzle(v, "z"), rt.binary("*", rt.swizzle(v, "x"), rt.swizzle(v, "y"), 1, "uint"), 1, "uint"))
        (v.__setitem__(0, rt.binary("^", rt.swizzle(v, "x"), rt.binary(">>", rt.swizzle(v, "x"), rt.i(16), 1, "uint"), 1, "uint")), v.__setitem__(1, rt.binary("^", rt.swizzle(v, "y"), rt.binary(">>", rt.swizzle(v, "y"), rt.i(16), 1, "uint"), 1, "uint")), v.__setitem__(2, rt.binary("^", rt.swizzle(v, "z"), rt.binary(">>", rt.swizzle(v, "z"), rt.i(16), 1, "uint"), 1, "uint")), v)[-1]
        v = rt.assign_swizzle(v, "x", rt.binary("+", rt.swizzle(v, "x"), rt.binary("*", rt.swizzle(v, "y"), rt.swizzle(v, "z"), 1, "uint"), 1, "uint"))
        v = rt.assign_swizzle(v, "y", rt.binary("+", rt.swizzle(v, "y"), rt.binary("*", rt.swizzle(v, "z"), rt.swizzle(v, "x"), 1, "uint"), 1, "uint"))
        v = rt.assign_swizzle(v, "z", rt.binary("+", rt.swizzle(v, "z"), rt.binary("*", rt.swizzle(v, "x"), rt.swizzle(v, "y"), 1, "uint"), 1, "uint"))
        return v
    def nm_hash_to_unorm__uint(h):
        return rt.binary("*", rt.construct(1, rt.binary(">>", h, rt.i(8), 1, "uint")), rt.f(5.960464477539063e-08), 1, "float")
    def nm_seed_u32__int(seed):
        return rt.construct(1, seed, base="uint")
    def nm_rand_u32__uint_uint(seed, index):
        return nm_hash_uvec2__uvec2(rt.construct(2, seed, index, base="uint"))
    def nm_rand_f32__uint_uint(seed, index):
        return nm_hash_to_unorm__uint(nm_rand_u32__uint_uint(seed, index))
    def nm_lattice_i32__float(x):
        return rt.construct(1, rt.component_wise("floor", x, width=1), base="int")
    def nm_lattice_ivec2__vec2(p):
        p = rt.copy(p, "float")
        return rt.construct(2, rt.component_wise("floor", p, width=2), base="int")
    def nm_lattice_ivec3__vec3(p):
        p = rt.copy(p, "float")
        return rt.construct(3, rt.component_wise("floor", p, width=3), base="int")
    def nm_cell_hash2__ivec2_uint(cell, seed):
        cell = rt.copy(cell, "int")
        return nm_hash_uvec3__uvec3(rt.construct(3, rt.construct(1, rt.swizzle(cell, "x"), base="uint"), rt.construct(1, rt.swizzle(cell, "y"), base="uint"), seed, base="uint"))
    def nm_cell_hash3__ivec3_uint(cell, seed):
        cell = rt.copy(cell, "int")
        return nm_hash_uvec4__uvec4(rt.construct(4, rt.construct(1, rt.swizzle(cell, "x"), base="uint"), rt.construct(1, rt.swizzle(cell, "y"), base="uint"), rt.construct(1, rt.swizzle(cell, "z"), base="uint"), seed, base="uint"))
    def lum__vec3(c):
        c = rt.copy(c, "float")
        return rt.dot(c, rt.construct(3, rt.f(0.2126), rt.f(0.7152), rt.f(0.0722)))
    def hash12__ivec2(cell):
        cell = rt.copy(cell, "int")
        folded = rt.construct(3, rt.construct(1, (rt.binary("*", rt.swizzle(cell, "x"), rt.i(2), 1, "int") if rt.binary(">=", rt.swizzle(cell, "x"), rt.i(0)) else rt.binary("+", rt.binary("*", rt.unary("-", rt.swizzle(cell, "x")), rt.i(2), 1, "int"), rt.i(1), 1, "int")), base="uint"), rt.construct(1, (rt.binary("*", rt.swizzle(cell, "y"), rt.i(2), 1, "int") if rt.binary(">=", rt.swizzle(cell, "y"), rt.i(0)) else rt.binary("+", rt.binary("*", rt.unary("-", rt.swizzle(cell, "y")), rt.i(2), 1, "int"), rt.i(1), 1, "int")), base="uint"), rt.i(0), base="uint")
        return nm_hash_to_unorm__uint(rt.swizzle(nm_pcg3d__uvec3(folded), "x"))
    def reliefShade__float_float_float_float_float(hC, hR, hT, strength, lightAngleDeg):
        grad = rt.construct(2, rt.binary("*", rt.construct_raw(2, rt.binary("-", hR, hC, 1, "float"), rt.binary("-", hT, hC, 1, "float")), strength, 2, 'float'))
        n = rt.normalize(rt.construct(3, rt.unary("-", grad), rt.f(1.0)))
        a = rt.component_wise("radians", lightAngleDeg, width=1)
        L = rt.normalize(rt.construct(3, rt.component_wise("cos", a, width=1), rt.component_wise("sin", a, width=1), rt.f(0.75)))
        return rt.component_wise("clamp", rt.dot(n, L), rt.f(0.0), rt.f(1.0), width=1)
    def tonemap2__float_vec3_vec3(t, ink, paper):
        ink = rt.copy(ink, "float")
        paper = rt.copy(paper, "float")
        return rt.component_wise("mix", ink, paper, rt.component_wise("clamp", t, rt.f(0.0), rt.f(1.0), width=1), width=3)
    def main__void():
        uv = rt.construct(2, rt.fdiv(rt.swizzle(ctx.frag_coord, "xy"), _u_resolution, 2))
        texel = rt.construct(2, rt.fdiv(rt.f(1.0), _u_resolution, 2))
        src = rt.texture(_u_inputTex, uv)
        hC = lum__vec3(rt.swizzle(rt.texture(_u_blurTex, uv), "rgb"))
        hR = lum__vec3(rt.swizzle(rt.texture(_u_blurTex, rt.binary("+", uv, rt.construct_raw(2, rt.swizzle(texel, "x"), rt.f(0.0)), 2, 'float')), "rgb"))
        hT = lum__vec3(rt.swizzle(rt.texture(_u_blurTex, rt.binary("+", uv, rt.construct_raw(2, rt.f(0.0), rt.swizzle(texel, "y")), 2, 'float')), "rgb"))
        strength = rt.binary("*", _u_detail, rt.f(0.2), 1, "float")
        outColor = rt.construct(3, 0.0)
        shade = rt.f(0.0)
        hhC = rt.f(0.0)
        hhR = rt.f(0.0)
        hhT = rt.f(0.0)
        glossy = rt.f(0.0)
        threshold = rt.f(0.0)
        m = rt.f(0.0)
        sheet = rt.construct(3, 0.0)
        gradMag = rt.f(0.0)
        bandHeight = rt.f(0.0)
        edge = rt.f(0.0)
        beveled = rt.construct(3, 0.0)
        sheetOut = rt.construct(3, 0.0)
        globalCoord = rt.construct(2, 0.0)
        grain = rt.f(0.0)
        if rt.binary("==", _u_MODE, rt.i(0)):
            shade = reliefShade__float_float_float_float_float(hC, hR, hT, strength, _u_lightAngle)
            outColor[:] = tonemap2__float_vec3_vec3(rt.component_wise("mix", hC, shade, rt.f(0.75), width=1), _u_inkColor, _u_paperColor)
        else:
            if rt.binary("==", _u_MODE, rt.i(1)):
                hhC = rt.binary("-", rt.f(1.0), rt.component_wise("smoothstep", rt.f(0.35), rt.f(0.65), hC, width=1), 1, "float")
                hhR = rt.binary("-", rt.f(1.0), rt.component_wise("smoothstep", rt.f(0.35), rt.f(0.65), hR, width=1), 1, "float")
                hhT = rt.binary("-", rt.f(1.0), rt.component_wise("smoothstep", rt.f(0.35), rt.f(0.65), hT, width=1), 1, "float")
                shade = reliefShade__float_float_float_float_float(hhC, hhR, hhT, strength, _u_lightAngle)
                glossy = rt.component_wise("pow", shade, rt.f(2.0), width=1)
                outColor[:] = tonemap2__float_vec3_vec3(rt.component_wise("mix", hhC, glossy, rt.f(0.75), width=1), _u_inkColor, _u_paperColor)
            else:
                if rt.binary("==", _u_MODE, rt.i(2)):
                    threshold = rt.binary("/", _u_balance, rt.f(100.0), 1, "float")
                    m = rt.component_wise("step", threshold, hC, width=1)
                    sheet = rt.component_wise("mix", rt.binary("+", rt.binary("*", _u_inkColor, rt.f(0.9), 3, 'float'), rt.f(0.1), 3, 'float'), _u_paperColor, m, width=3)
                    shade = reliefShade__float_float_float_float_float(hC, hR, hT, strength, _u_lightAngle)
                    gradMag = rt.length(rt.construct(2, rt.binary("-", hR, hC, 1, "float"), rt.binary("-", hT, hC, 1, "float")))
                    bandHeight = rt.component_wise("max", rt.binary("*", gradMag, rt.f(2.0), 1, "float"), rt.f(1e-05), width=1)
                    edge = rt.binary("-", rt.f(1.0), rt.component_wise("smoothstep", rt.f(0.0), bandHeight, rt.component_wise("abs", rt.binary("-", hC, threshold, 1, "float"), width=1), width=1), 1, "float")
                    beveled = rt.component_wise("clamp", rt.binary("*", sheet, rt.component_wise("mix", rt.f(0.6), rt.f(1.4), shade, width=1), 3, 'float'), rt.f(0.0), rt.f(1.0), width=3)
                    sheetOut = rt.component_wise("mix", sheet, beveled, edge, width=3)
                    globalCoord = rt.construct(2, rt.binary("+", rt.swizzle(ctx.frag_coord, "xy"), _u_tileOffset, 2, 'float'))
                    grain = rt.binary("*", rt.binary("*", rt.binary("-", hash12__ivec2(rt.construct(2, rt.component_wise("floor", globalCoord, width=2), base="int")), rt.f(0.5), 1, "float"), rt.binary("/", _u_graininess, rt.f(100.0), 1, "float"), 1, "float"), rt.f(0.15), 1, "float")
                    outColor[:] = rt.component_wise("clamp", rt.binary("+", sheetOut, rt.construct_raw(3, grain), 3, 'float'), rt.f(0.0), rt.f(1.0), width=3)
        g.fragColor[:] = rt.construct(4, outColor, rt.swizzle(src, "a"))
    main__void()
    _c = g.fragColor
    out[0] = rt.f32(_c[0]); out[1] = rt.f32(_c[1]); out[2] = rt.f32(_c[2]); out[3] = rt.f32(_c[3])
run_pixel.output_names = ('fragColor',)
