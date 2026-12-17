def run_pixel(ctx, out):
    rt = ctx.rt
    U = ctx.uniforms
    T = ctx.textures
    class _G:
        pass
    g = _G()
    _u_inputTex = T["inputTex"]
    _u_time = U.get("time", rt.f(0.0))
    _u_speed = U.get("speed", rt.f(0.0))
    _u_range = U.get("range", rt.f(0.0))
    _u_wrap = U.get("wrap", rt.f(0.0))
    g.fragColor = rt.construct(4, 0.0)
    g.TAU = rt.f(6.28318530717959)
    g.X_NOISE_SEED = rt.construct(3, rt.f(17.0), rt.f(29.0), rt.f(11.0))
    g.Y_NOISE_SEED = rt.construct(3, rt.f(41.0), rt.f(23.0), rt.f(7.0))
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
    def hash31__ivec3(cell):
        cell = rt.copy(cell, "int")
        folded = rt.construct(3, rt.construct(1, (rt.binary("*", rt.swizzle(cell, "x"), rt.i(2), 1, "int") if rt.binary(">=", rt.swizzle(cell, "x"), rt.i(0)) else rt.binary("+", rt.binary("*", rt.unary("-", rt.swizzle(cell, "x")), rt.i(2), 1, "int"), rt.i(1), 1, "int")), base="uint"), rt.construct(1, (rt.binary("*", rt.swizzle(cell, "y"), rt.i(2), 1, "int") if rt.binary(">=", rt.swizzle(cell, "y"), rt.i(0)) else rt.binary("+", rt.binary("*", rt.unary("-", rt.swizzle(cell, "y")), rt.i(2), 1, "int"), rt.i(1), 1, "int")), base="uint"), rt.construct(1, (rt.binary("*", rt.swizzle(cell, "z"), rt.i(2), 1, "int") if rt.binary(">=", rt.swizzle(cell, "z"), rt.i(0)) else rt.binary("+", rt.binary("*", rt.unary("-", rt.swizzle(cell, "z")), rt.i(2), 1, "int"), rt.i(1), 1, "int")), base="uint"), base="uint")
        return rt.binary("/", rt.construct(1, rt.swizzle(nm_pcg3d__uvec3(folded), "x")), rt.construct(1, rt.i(4294967295)), 1, "float")
    def noise3d__vec3(p):
        p = rt.copy(p, "float")
        i = rt.construct(3, rt.component_wise("floor", p, width=3), base="int")
        f = rt.component_wise("fract", p, width=3)
        ((_vector_write_0_0 := rt.swizzle(rt.binary("*", rt.binary("*", f, f, 3, 'float'), rt.binary("-", rt.f(3.0), rt.binary("*", rt.f(2.0), f, 3, 'float'), 3, 'float'), 3, 'float'), "x")), (_vector_write_0_1 := rt.swizzle(rt.binary("*", rt.binary("*", f, f, 3, 'float'), rt.binary("-", rt.f(3.0), rt.binary("*", rt.f(2.0), f, 3, 'float'), 3, 'float'), 3, 'float'), "y")), (_vector_write_0_2 := rt.swizzle(rt.binary("*", rt.binary("*", f, f, 3, 'float'), rt.binary("-", rt.f(3.0), rt.binary("*", rt.f(2.0), f, 3, 'float'), 3, 'float'), 3, 'float'), "z")), f.__setitem__(0, _vector_write_0_0), f.__setitem__(1, _vector_write_0_1), f.__setitem__(2, _vector_write_0_2), f)[-1]
        n000 = hash31__ivec3(i)
        n100 = hash31__ivec3(rt.binary("+", i, rt.construct(3, rt.i(1), rt.i(0), rt.i(0), base="int"), 3, "int"))
        n010 = hash31__ivec3(rt.binary("+", i, rt.construct(3, rt.i(0), rt.i(1), rt.i(0), base="int"), 3, "int"))
        n110 = hash31__ivec3(rt.binary("+", i, rt.construct(3, rt.i(1), rt.i(1), rt.i(0), base="int"), 3, "int"))
        n001 = hash31__ivec3(rt.binary("+", i, rt.construct(3, rt.i(0), rt.i(0), rt.i(1), base="int"), 3, "int"))
        n101 = hash31__ivec3(rt.binary("+", i, rt.construct(3, rt.i(1), rt.i(0), rt.i(1), base="int"), 3, "int"))
        n011 = hash31__ivec3(rt.binary("+", i, rt.construct(3, rt.i(0), rt.i(1), rt.i(1), base="int"), 3, "int"))
        n111 = hash31__ivec3(rt.binary("+", i, rt.construct(3, rt.i(1), rt.i(1), rt.i(1), base="int"), 3, "int"))
        x0 = rt.component_wise("mix", n000, n100, rt.swizzle(f, "x"), width=1)
        x1 = rt.component_wise("mix", n010, n110, rt.swizzle(f, "x"), width=1)
        x2 = rt.component_wise("mix", n001, n101, rt.swizzle(f, "x"), width=1)
        x3 = rt.component_wise("mix", n011, n111, rt.swizzle(f, "x"), width=1)
        y0 = rt.component_wise("mix", x0, x1, rt.swizzle(f, "y"), width=1)
        y1 = rt.component_wise("mix", x2, x3, rt.swizzle(f, "y"), width=1)
        return rt.component_wise("mix", y0, y1, rt.swizzle(f, "z"), width=1)
    def simplexValue__float_float_vec3(t, spd, seed):
        seed = rt.copy(seed, "float")
        angle = rt.binary("*", t, g.TAU, 1, "float")
        z = rt.binary("+", rt.binary("+", rt.binary("*", rt.component_wise("cos", angle, width=1), spd, 1, "float"), rt.swizzle(seed, "x"), 1, "float"), rt.binary("*", spd, rt.f(0.317), 1, "float"), 1, "float")
        w = rt.binary("+", rt.binary("+", rt.binary("*", rt.component_wise("sin", angle, width=1), spd, 1, "float"), rt.swizzle(seed, "y"), 1, "float"), rt.binary("*", spd, rt.f(0.519), 1, "float"), 1, "float")
        n = noise3d__vec3(rt.construct(3, z, w, rt.binary("+", rt.swizzle(seed, "z"), rt.binary("*", spd, rt.f(0.1), 1, "float"), 1, "float")))
        return rt.component_wise("clamp", n, rt.f(0.0), rt.f(1.0), width=1)
    def applyWrap__vec2(uv):
        uv = rt.copy(uv, "float")
        mode = rt.construct(1, _u_wrap, base="int")
        if rt.binary("==", mode, rt.i(0)):
            return rt.component_wise("abs", rt.construct(2, rt.binary("-", uv, rt.construct(2, rt.binary("*", rt.f(2.0), rt.component_wise("floor", rt.binary("*", rt.binary("+", uv, rt.f(1.0), 2, 'float'), rt.f(0.5), 2, 'float'), width=2), 2, 'float')), 2, 'float')), width=2)
        else:
            if rt.binary("==", mode, rt.i(1)):
                return rt.component_wise("fract", uv, width=2)
        return rt.component_wise("clamp", uv, rt.f(0.0), rt.f(1.0), width=2)
    def main__void():
        spd = rt.component_wise("max", _u_speed, rt.f(0.001), width=1)
        r = rt.component_wise("max", _u_range, rt.f(0.0), width=1)
        xRandom = simplexValue__float_float_vec3(rt.binary("+", _u_time, rt.binary("*", _u_speed, rt.f(0.1), 1, "float"), 1, "float"), spd, g.X_NOISE_SEED)
        yRandom = simplexValue__float_float_vec3(rt.binary("+", _u_time, rt.binary("*", _u_speed, rt.f(0.1), 1, "float"), 1, "float"), spd, g.Y_NOISE_SEED)
        offsetScale = rt.binary("*", r, rt.binary("+", rt.f(0.01), rt.binary("*", _u_speed, rt.f(0.02), 1, "float"), 1, "float"), 1, "float")
        offset = rt.construct(2, rt.binary("*", rt.binary("-", rt.construct_raw(2, xRandom, yRandom), rt.f(0.5), 2, 'float'), offsetScale, 2, 'float'))
        sampleCoord = rt.construct(2, rt.binary("+", ctx.uv, offset, 2, 'float'))
        sampleCoord[:] = applyWrap__vec2(sampleCoord)
        sampled = rt.texture(_u_inputTex, sampleCoord)
        g.fragColor[:] = sampled
    main__void()
    _c = g.fragColor
    out[0] = rt.f32(_c[0]); out[1] = rt.f32(_c[1]); out[2] = rt.f32(_c[2]); out[3] = rt.f32(_c[3])
run_pixel.output_names = ('fragColor',)
