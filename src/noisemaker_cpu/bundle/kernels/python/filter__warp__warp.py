def run_pixel(ctx, out):
    rt = ctx.rt
    U = ctx.uniforms
    T = ctx.textures
    class _G:
        pass
    g = _G()
    _u_inputTex = T["inputTex"]
    _u_resolution = U.get("resolution", rt.construct(2, 0.0))
    _u_tileOffset = U.get("tileOffset", rt.construct(2, 0.0))
    _u_fullResolution = U.get("fullResolution", rt.construct(2, 0.0))
    _u_time = U.get("time", rt.f(0.0))
    _u_strength = U.get("strength", rt.f(0.0))
    _u_scale = U.get("scale", rt.f(0.0))
    _u_seed = U.get("seed", 0)
    _u_speed = U.get("speed", 0)
    _u_wrap = U.get("wrap", 0)
    _u_antialias = U.get("antialias", False)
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
    def lattice_fold__int(v):
        return rt.construct(1, (rt.binary("*", v, rt.i(2), 1, "int") if rt.binary(">=", v, rt.i(0)) else rt.binary("+", rt.binary("*", rt.unary("-", v), rt.i(2), 1, "int"), rt.i(1), 1, "int")), base="uint")
    def cell_gradient_random__ivec2(cell):
        cell = rt.copy(cell, "int")
        r = nm_pcg3d__uvec3(rt.construct(3, lattice_fold__int(rt.swizzle(cell, "x")), lattice_fold__int(rt.swizzle(cell, "y")), rt.i(2), base="uint"))
        return rt.binary("/", rt.construct(1, rt.swizzle(r, "x")), rt.construct(1, rt.i(4294967295)), 1, "float")
    def smootherstep__float(x):
        return rt.binary("*", rt.binary("*", rt.binary("*", x, x, 1, "float"), x, 1, "float"), rt.binary("+", rt.binary("*", x, rt.binary("-", rt.binary("*", x, rt.f(6.0), 1, "float"), rt.f(15.0), 1, "float"), 1, "float"), rt.f(10.0), 1, "float"), 1, "float")
    def smoothlerp__float_float_float(x, a, b):
        return rt.binary("+", a, rt.binary("*", smootherstep__float(x), rt.binary("-", b, a, 1, "float"), 1, "float"), 1, "float")
    def grid__vec2_ivec2(st, cell):
        st = rt.copy(st, "float")
        cell = rt.copy(cell, "int")
        angle = rt.binary("*", cell_gradient_random__ivec2(cell), rt.f(6.28318530718), 1, "float")
        angle = rt.binary("+", angle, rt.binary("*", rt.binary("*", _u_time, rt.f(6.28318530718), 1, "float"), rt.construct(1, _u_speed), 1, "float"), 1, "float")
        gradient = rt.construct(2, rt.component_wise("cos", angle, width=1), rt.component_wise("sin", angle, width=1))
        dist = rt.construct(2, rt.binary("-", st, rt.construct_raw(2, rt.construct(2, cell)), 2, 'float'))
        return rt.dot(gradient, dist)
    def perlinNoise__vec2_vec2(st, noiseScale):
        st = rt.copy(st, "float")
        noiseScale = rt.copy(noiseScale, "float")
        st[:] = rt.binary("*", st, noiseScale, 2, "float")
        cell = rt.construct(2, rt.component_wise("floor", st, width=2), base="int")
        tl = grid__vec2_ivec2(st, cell)
        tr = grid__vec2_ivec2(st, rt.binary("+", cell, rt.construct(2, rt.i(1), rt.i(0), base="int"), 2, "int"))
        bl = grid__vec2_ivec2(st, rt.binary("+", cell, rt.construct(2, rt.i(0), rt.i(1), base="int"), 2, "int"))
        br = grid__vec2_ivec2(st, rt.binary("+", cell, rt.construct(2, rt.i(1), rt.i(1), base="int"), 2, "int"))
        upper = smoothlerp__float_float_float(rt.binary("-", rt.swizzle(st, "x"), rt.construct(1, rt.swizzle(cell, "x")), 1, "float"), tl, tr)
        lower = smoothlerp__float_float_float(rt.binary("-", rt.swizzle(st, "x"), rt.construct(1, rt.swizzle(cell, "x")), 1, "float"), bl, br)
        val = smoothlerp__float_float_float(rt.binary("-", rt.swizzle(st, "y"), rt.construct(1, rt.swizzle(cell, "y")), 1, "float"), upper, lower)
        return rt.binary("+", rt.binary("*", val, rt.f(0.5), 1, "float"), rt.f(0.5), 1, "float")
    def main__void():
        fullRes = rt.construct(2, (_u_fullResolution if rt.binary(">", rt.swizzle(_u_fullResolution, "x"), rt.f(0.0)) else _u_resolution))
        aspectRatio = rt.fdiv(rt.swizzle(fullRes, "x"), rt.swizzle(fullRes, "y"), 1)
        uv = rt.construct(2, rt.fdiv(rt.binary("+", rt.swizzle(ctx.frag_coord, "xy"), _u_tileOffset, 2, 'float'), fullRes, 2))
        noiseCoord = rt.construct(2, rt.binary("*", uv, rt.construct_raw(2, aspectRatio, rt.f(1.0)), 2, 'float'))
        noiseScale = rt.construct(2, rt.component_wise("abs", rt.binary("*", _u_scale, rt.f(3.0), 1, "float"), width=1))
        dx = rt.binary("*", rt.binary("*", rt.binary("-", perlinNoise__vec2_vec2(rt.construct(2, rt.binary("+", noiseCoord, rt.construct(1, _u_seed), 2, 'float')), noiseScale), rt.f(0.5), 1, "float"), _u_strength, 1, "float"), rt.f(0.01), 1, "float")
        dy = rt.binary("*", rt.binary("*", rt.binary("-", perlinNoise__vec2_vec2(rt.construct(2, rt.binary("+", rt.binary("+", noiseCoord, rt.construct(1, _u_seed), 2, 'float'), rt.f(10.0), 2, 'float')), noiseScale), rt.f(0.5), 1, "float"), _u_strength, 1, "float"), rt.f(0.01), 1, "float")
        uv = rt.assign_swizzle(uv, "x", rt.binary("+", rt.swizzle(uv, "x"), dx, 1, "float"))
        uv = rt.assign_swizzle(uv, "y", rt.binary("+", rt.swizzle(uv, "y"), dy, 1, "float"))
        if rt.binary("==", _u_wrap, rt.i(0)):
            uv[:] = rt.component_wise("abs", rt.construct(2, rt.binary("-", uv, rt.construct(2, rt.binary("*", rt.f(2.0), rt.component_wise("floor", rt.binary("*", rt.binary("+", uv, rt.f(1.0), 2, 'float'), rt.f(0.5), 2, 'float'), width=2), 2, 'float')), 2, 'float')), width=2)
        else:
            if rt.binary("==", _u_wrap, rt.i(1)):
                uv[:] = rt.component_wise("mod", uv, rt.f(1.0), width=2)
            else:
                uv[:] = rt.component_wise("clamp", uv, rt.f(0.0), rt.f(1.0), width=2)
        col = rt.construct(4, 0.0)
        if _u_antialias:
            dx = rt.dFdx(uv)
            dy = rt.dFdy(uv)
            col = rt.construct(4, rt.f(0.0))
            col[:] = rt.binary("+", col, rt.texture(_u_inputTex, rt.binary("+", rt.binary("+", uv, rt.binary("*", dx, rt.unary("-", rt.f(0.375)), 2, 'float'), 2, 'float'), rt.binary("*", dy, rt.unary("-", rt.f(0.125)), 2, 'float'), 2, 'float')), 4, "float")
            col[:] = rt.binary("+", col, rt.texture(_u_inputTex, rt.binary("+", rt.binary("+", uv, rt.binary("*", dx, rt.f(0.125), 2, 'float'), 2, 'float'), rt.binary("*", dy, rt.unary("-", rt.f(0.375)), 2, 'float'), 2, 'float')), 4, "float")
            col[:] = rt.binary("+", col, rt.texture(_u_inputTex, rt.binary("+", rt.binary("+", uv, rt.binary("*", dx, rt.f(0.375), 2, 'float'), 2, 'float'), rt.binary("*", dy, rt.f(0.125), 2, 'float'), 2, 'float')), 4, "float")
            col[:] = rt.binary("+", col, rt.texture(_u_inputTex, rt.binary("+", rt.binary("+", uv, rt.binary("*", dx, rt.unary("-", rt.f(0.125)), 2, 'float'), 2, 'float'), rt.binary("*", dy, rt.f(0.375), 2, 'float'), 2, 'float')), 4, "float")
            g.fragColor[:] = rt.binary("*", col, rt.f(0.25), 4, 'float')
        else:
            g.fragColor[:] = rt.texture(_u_inputTex, uv)
    main__void()
    _c = g.fragColor
    out[0] = rt.f32(_c[0]); out[1] = rt.f32(_c[1]); out[2] = rt.f32(_c[2]); out[3] = rt.f32(_c[3])
run_pixel.output_names = ('fragColor',)
run_pixel.uses_derivatives = True
