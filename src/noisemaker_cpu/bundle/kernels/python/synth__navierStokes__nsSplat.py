def run_pixel(ctx, out):
    rt = ctx.rt
    U = ctx.uniforms
    T = ctx.textures
    class _G:
        pass
    g = _G()
    _u_resolution = U.get("resolution", rt.construct(2, 0.0))
    _u_seed = U.get("seed", 0)
    _u_speed = U.get("speed", rt.f(0.0))
    _u_inputForce = U.get("inputForce", rt.f(0.0))
    _u_inputDye = U.get("inputDye", rt.f(0.0))
    _u_resetState = U.get("resetState", False)
    _u_bufTex = T["bufTex"]
    _u_inputTex = T["inputTex"]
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
        return rt.binary("+", rt.binary("+", rt.binary("*", rt.f(0.2126), rt.swizzle(c, "r"), 1, "float"), rt.binary("*", rt.f(0.7152), rt.swizzle(c, "g"), 1, "float"), 1, "float"), rt.binary("*", rt.f(0.0722), rt.swizzle(c, "b"), 1, "float"), 1, "float")
    def main__void():
        texSize = rt.texture_size(_u_bufTex)
        fragCoord = rt.swizzle(ctx.frag_coord, "xy")
        uv = rt.construct(2, rt.fdiv(fragCoord, rt.construct_raw(2, rt.construct(2, texSize)), 2))
        prev = rt.texture(_u_bufTex, uv)
        bufferEmpty = rt.binary("==", rt.swizzle(prev, "a"), rt.f(0.0))
        vel = rt.construct(2, 0.0)
        dye = rt.f(0.0)
        seedU = 0
        if (bool(_u_resetState) or bool(bufferEmpty)):
            vel = rt.construct(2, rt.f(0.0))
            dye = rt.f(0.0)
            seedU = nm_seed_u32__int(_u_seed)
            i = rt.i(0)
            _for0_first = True
            for _for0 in range(1048576):
                if not _for0_first:
                    i = rt.binary("+", i, rt.i(1), 1, "int")
                _for0_first = False
                if not (rt.binary("<", i, rt.i(9))):
                    break
                baseIdx = rt.binary("*", rt.construct(1, i, base="uint"), rt.i(4), 1, "uint")
                c = rt.construct(2, nm_rand_f32__uint_uint(seedU, baseIdx), nm_rand_f32__uint_uint(seedU, rt.binary("+", baseIdx, rt.i(1), 1, "uint")))
                sign = (rt.f(1.0) if rt.binary(">", nm_rand_f32__uint_uint(seedU, rt.binary("+", baseIdx, rt.i(2), 1, "uint")), rt.f(0.5)) else rt.unary("-", rt.f(1.0)))
                radius = rt.binary("+", rt.f(0.1), rt.binary("*", rt.f(0.06), nm_rand_f32__uint_uint(seedU, rt.binary("+", baseIdx, rt.i(3), 1, "uint")), 1, "float"), 1, "float")
                d = rt.construct(2, rt.binary("-", uv, c, 2, 'float'))
                r2 = rt.dot(d, d)
                falloff = rt.component_wise("exp", rt.fdiv(rt.unary("-", r2), rt.binary("*", rt.binary("*", rt.f(2.0), radius, 1, "float"), radius, 1, "float"), 1), width=1)
                tangent = rt.construct(2, rt.unary("-", rt.swizzle(d, "y")), rt.swizzle(d, "x"))
                vel[:] = rt.binary("+", vel, rt.binary("*", rt.binary("*", rt.binary("*", tangent, sign, 2, 'float'), falloff, 2, 'float'), rt.f(12.0), 2, 'float'), 2, "float")
                dye = rt.binary("+", dye, falloff, 1, "float")
            g.fragColor[:] = rt.construct(4, vel, rt.component_wise("clamp", dye, rt.f(0.0), rt.f(1.0), width=1), rt.f(1.0))
            return
        vel = rt.swizzle(prev, "rg")
        dye = rt.swizzle(prev, "b")
        dt = rt.binary("*", rt.component_wise("clamp", _u_speed, rt.f(0.0), rt.f(200.0), width=1), rt.f(0.0001), 1, "float")
        iForce = rt.binary("*", rt.component_wise("clamp", _u_inputForce, rt.f(0.0), rt.f(100.0), width=1), rt.f(0.01), 1, "float")
        iDye = rt.binary("*", rt.component_wise("clamp", _u_inputDye, rt.f(0.0), rt.f(100.0), width=1), rt.f(0.01), 1, "float")
        texel = rt.construct(2, 0.0)
        lc = rt.f(0.0)
        lr = rt.f(0.0)
        lu = rt.f(0.0)
        grad = rt.construct(2, 0.0)
        if (bool(rt.binary(">", iForce, rt.f(0.0))) or bool(rt.binary(">", iDye, rt.f(0.0)))):
            texel = rt.construct(2, rt.fdiv(rt.f(1.0), rt.construct_raw(2, rt.construct(2, texSize)), 2))
            lc = lum__vec3(rt.swizzle(rt.texture(_u_inputTex, uv), "rgb"))
            lr = lum__vec3(rt.swizzle(rt.texture(_u_inputTex, rt.binary("+", uv, rt.construct_raw(2, rt.swizzle(texel, "x"), rt.f(0.0)), 2, 'float')), "rgb"))
            lu = lum__vec3(rt.swizzle(rt.texture(_u_inputTex, rt.binary("+", uv, rt.construct_raw(2, rt.f(0.0), rt.swizzle(texel, "y")), 2, 'float')), "rgb"))
            grad = rt.construct(2, rt.binary("-", lr, lc, 1, "float"), rt.binary("-", lu, lc, 1, "float"))
            vel[:] = rt.binary("+", vel, rt.binary("*", rt.binary("*", grad, iForce, 2, 'float'), rt.f(50.0), 2, 'float'), 2, "float")
            dye = rt.binary("+", dye, rt.binary("*", rt.binary("*", rt.binary("*", lc, iDye, 1, "float"), dt, 1, "float"), rt.f(60.0), 1, "float"), 1, "float")
        dye = rt.component_wise("clamp", dye, rt.f(0.0), rt.f(2.0), width=1)
        g.fragColor[:] = rt.construct(4, vel, dye, rt.f(1.0))
    main__void()
    _c = g.fragColor
    out[0] = rt.f32(_c[0]); out[1] = rt.f32(_c[1]); out[2] = rt.f32(_c[2]); out[3] = rt.f32(_c[3])
run_pixel.output_names = ('fragColor',)
