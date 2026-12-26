def run_pixel(ctx, out):
    rt = ctx.rt
    U = ctx.uniforms
    T = ctx.textures
    class _G:
        pass
    g = _G()
    _u_inputTex = T["inputTex"]
    _u_simplifiedTex = T["simplifiedTex"]
    _u_resolution = U.get("resolution", rt.construct(2, 0.0))
    _u_tileOffset = U.get("tileOffset", rt.construct(2, 0.0))
    _u_shadowIntensity = U.get("shadowIntensity", rt.f(0.0))
    _u_paperTexture = U.get("paperTexture", rt.f(0.0))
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
    def hash12__ivec2(cell):
        cell = rt.copy(cell, "int")
        folded = rt.construct(3, rt.construct(1, (rt.binary("*", rt.swizzle(cell, "x"), rt.i(2), 1, "int") if rt.binary(">=", rt.swizzle(cell, "x"), rt.i(0)) else rt.binary("+", rt.binary("*", rt.unary("-", rt.swizzle(cell, "x")), rt.i(2), 1, "int"), rt.i(1), 1, "int")), base="uint"), rt.construct(1, (rt.binary("*", rt.swizzle(cell, "y"), rt.i(2), 1, "int") if rt.binary(">=", rt.swizzle(cell, "y"), rt.i(0)) else rt.binary("+", rt.binary("*", rt.unary("-", rt.swizzle(cell, "y")), rt.i(2), 1, "int"), rt.i(1), 1, "int")), base="uint"), rt.i(0), base="uint")
        return nm_hash_to_unorm__uint(rt.swizzle(nm_pcg3d__uvec3(folded), "x"))
    def vnoise__vec2(p):
        p = rt.copy(p, "float")
        i = rt.construct(2, rt.component_wise("floor", p, width=2), base="int")
        f = rt.component_wise("fract", p, width=2)
        u = rt.construct(2, rt.binary("*", rt.binary("*", f, f, 2, 'float'), rt.binary("-", rt.f(3.0), rt.binary("*", rt.f(2.0), f, 2, 'float'), 2, 'float'), 2, 'float'))
        return rt.component_wise("mix", rt.component_wise("mix", hash12__ivec2(i), hash12__ivec2(rt.binary("+", i, rt.construct(2, rt.i(1), rt.i(0), base="int"), 2, "int")), rt.swizzle(u, "x"), width=1), rt.component_wise("mix", hash12__ivec2(rt.binary("+", i, rt.construct(2, rt.i(0), rt.i(1), base="int"), 2, "int")), hash12__ivec2(rt.binary("+", i, rt.construct(2, rt.i(1), rt.i(1), base="int"), 2, "int")), rt.swizzle(u, "x"), width=1), rt.swizzle(u, "y"), width=1)
    def lum__vec3(c):
        c = rt.copy(c, "float")
        return rt.dot(c, rt.construct(3, rt.f(0.2126), rt.f(0.7152), rt.f(0.0722)))
    def lumGradientSimplified__vec2(uv):
        uv = rt.copy(uv, "float")
        px = rt.construct(2, rt.fdiv(rt.f(1.0), _u_resolution, 2))
        tl = lum__vec3(rt.swizzle(rt.texture(_u_simplifiedTex, rt.binary("+", uv, rt.binary("*", px, rt.construct_raw(2, rt.unary("-", rt.f(1.0)), rt.f(1.0)), 2, 'float'), 2, 'float')), "rgb"))
        l = lum__vec3(rt.swizzle(rt.texture(_u_simplifiedTex, rt.binary("+", uv, rt.binary("*", px, rt.construct_raw(2, rt.unary("-", rt.f(1.0)), rt.f(0.0)), 2, 'float'), 2, 'float')), "rgb"))
        bl = lum__vec3(rt.swizzle(rt.texture(_u_simplifiedTex, rt.binary("+", uv, rt.binary("*", px, rt.construct_raw(2, rt.unary("-", rt.f(1.0)), rt.unary("-", rt.f(1.0))), 2, 'float'), 2, 'float')), "rgb"))
        tr = lum__vec3(rt.swizzle(rt.texture(_u_simplifiedTex, rt.binary("+", uv, rt.binary("*", px, rt.construct_raw(2, rt.f(1.0), rt.f(1.0)), 2, 'float'), 2, 'float')), "rgb"))
        r = lum__vec3(rt.swizzle(rt.texture(_u_simplifiedTex, rt.binary("+", uv, rt.binary("*", px, rt.construct_raw(2, rt.f(1.0), rt.f(0.0)), 2, 'float'), 2, 'float')), "rgb"))
        br = lum__vec3(rt.swizzle(rt.texture(_u_simplifiedTex, rt.binary("+", uv, rt.binary("*", px, rt.construct_raw(2, rt.f(1.0), rt.unary("-", rt.f(1.0))), 2, 'float'), 2, 'float')), "rgb"))
        t = lum__vec3(rt.swizzle(rt.texture(_u_simplifiedTex, rt.binary("+", uv, rt.binary("*", px, rt.construct_raw(2, rt.f(0.0), rt.f(1.0)), 2, 'float'), 2, 'float')), "rgb"))
        b = lum__vec3(rt.swizzle(rt.texture(_u_simplifiedTex, rt.binary("+", uv, rt.binary("*", px, rt.construct_raw(2, rt.f(0.0), rt.unary("-", rt.f(1.0))), 2, 'float'), 2, 'float')), "rgb"))
        return rt.construct(2, rt.binary("-", rt.binary("-", rt.binary("-", rt.binary("+", rt.binary("+", tr, rt.binary("*", rt.f(2.0), r, 1, "float"), 1, "float"), br, 1, "float"), tl, 1, "float"), rt.binary("*", rt.f(2.0), l, 1, "float"), 1, "float"), bl, 1, "float"), rt.binary("-", rt.binary("-", rt.binary("-", rt.binary("+", rt.binary("+", tl, rt.binary("*", rt.f(2.0), t, 1, "float"), 1, "float"), tr, 1, "float"), bl, 1, "float"), rt.binary("*", rt.f(2.0), b, 1, "float"), 1, "float"), br, 1, "float"))
    def main__void():
        uv = rt.construct(2, rt.fdiv(rt.swizzle(ctx.frag_coord, "xy"), _u_resolution, 2))
        src = rt.texture(_u_inputTex, uv)
        simplified = rt.swizzle(rt.texture(_u_simplifiedTex, uv), "rgb")
        edge = rt.length(lumGradientSimplified__vec2(uv))
        pool = rt.binary("*", rt.binary("*", rt.binary("/", _u_shadowIntensity, rt.f(100.0), 1, "float"), rt.f(0.7), 1, "float"), rt.component_wise("smoothstep", rt.f(0.05), rt.f(0.4), edge, width=1), 1, "float")
        c = rt.construct(3, rt.binary("*", simplified, rt.binary("-", rt.f(1.0), pool, 1, "float"), 3, 'float'))
        gc = rt.construct(2, rt.binary("+", rt.component_wise("floor", rt.swizzle(ctx.frag_coord, "xy"), width=2), _u_tileOffset, 2, 'float'))
        c[:] = rt.binary("*", c, rt.component_wise("mix", rt.f(1.0), rt.binary("+", rt.f(0.92), rt.binary("*", rt.f(0.08), vnoise__vec2(rt.construct(2, rt.binary("/", gc, rt.f(3.5), 2, 'float'))), 1, "float"), 1, "float"), rt.binary("/", rt.component_wise("clamp", _u_paperTexture, rt.f(0.0), rt.f(100.0), width=1), rt.f(100.0), 1, "float"), width=1), 3, "float")
        c[:] = rt.component_wise("mix", c, rt.binary("*", c, rt.construct_raw(3, rt.f(1.02), rt.f(1.0), rt.f(0.95)), 3, 'float'), rt.binary("/", _u_paperTexture, rt.f(100.0), 1, "float"), width=3)
        flatness = rt.binary("-", rt.f(1.0), rt.component_wise("smoothstep", rt.f(0.0), rt.f(0.15), edge, width=1), 1, "float")
        c[:] = rt.component_wise("mix", c, rt.construct(3, lum__vec3(c)), rt.binary("*", flatness, rt.f(0.12), 1, "float"), width=3)
        c[:] = rt.binary("*", c, rt.binary("+", rt.f(1.0), rt.binary("*", flatness, rt.f(0.05), 1, "float"), 1, "float"), 3, "float")
        g.fragColor[:] = rt.construct(4, rt.component_wise("clamp", c, rt.f(0.0), rt.f(1.0), width=3), rt.swizzle(src, "a"))
    main__void()
    _c = g.fragColor
    out[0] = rt.f32(_c[0]); out[1] = rt.f32(_c[1]); out[2] = rt.f32(_c[2]); out[3] = rt.f32(_c[3])
run_pixel.output_names = ('fragColor',)
