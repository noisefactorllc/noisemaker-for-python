def run_pixel(ctx, out):
    rt = ctx.rt
    U = ctx.uniforms
    T = ctx.textures
    class _G:
        pass
    g = _G()
    _u_resolution = U.get("resolution", rt.construct(2, 0.0))
    _u_tileOffset = U.get("tileOffset", rt.construct(2, 0.0))
    _u_fullResolution = U.get("fullResolution", rt.construct(2, 0.0))
    _u_aspect = U.get("aspect", rt.f(0.0))
    _u_time = U.get("time", rt.f(0.0))
    _u_oscType = U.get("oscType", 0)
    _u_frequency = U.get("frequency", 0)
    _u_speed = U.get("speed", rt.f(0.0))
    _u_rotation = U.get("rotation", rt.f(0.0))
    _u_seed = U.get("seed", 0)
    g.fragColor = rt.construct(4, 0.0)
    g.PI = rt.f(3.141592653589793)
    g.TAU = rt.f(6.283185307179586)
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
    def hash11__int_int(p, s):
        return nm_hash_to_unorm__uint(nm_hash_uvec2__uvec2(rt.construct(2, rt.construct(1, p, base="uint"), rt.construct(1, s, base="uint"), base="uint")))
    def tilingNoise1D__float_float_int(x, freq, s):
        p = rt.binary("*", x, freq, 1, "float")
        i = rt.component_wise("floor", p, width=1)
        f = rt.component_wise("fract", p, width=1)
        f = rt.binary("*", rt.binary("*", f, f, 1, "float"), rt.binary("-", rt.f(3.0), rt.binary("*", rt.f(2.0), f, 1, "float"), 1, "float"), 1, "float")
        i0 = rt.component_wise("mod", i, freq, width=1)
        i1 = rt.component_wise("mod", rt.binary("+", i, rt.f(1.0), 1, "float"), freq, width=1)
        a = hash11__int_int(rt.construct(1, i0, base="int"), s)
        b = hash11__int_int(rt.construct(1, i1, base="int"), s)
        return rt.component_wise("mix", a, b, f, width=1)
    def periodicValue__float_float(t, v):
        return rt.binary("*", rt.binary("+", rt.component_wise("sin", rt.binary("*", rt.binary("-", t, v, 1, "float"), g.TAU, 1, "float"), width=1), rt.f(1.0), 1, "float"), rt.f(0.5), 1, "float")
    def rotate2D__vec2_float(p, angle):
        p = rt.copy(p, "float")
        s = rt.component_wise("sin", angle, width=1)
        c = rt.component_wise("cos", angle, width=1)
        return rt.construct(2, rt.binary("-", rt.binary("*", rt.swizzle(p, "x"), c, 1, "float"), rt.binary("*", rt.swizzle(p, "y"), s, 1, "float"), 1, "float"), rt.binary("+", rt.binary("*", rt.swizzle(p, "x"), s, 1, "float"), rt.binary("*", rt.swizzle(p, "y"), c, 1, "float"), 1, "float"))
    def oscSine__float(t):
        return rt.component_wise("sin", rt.binary("*", rt.component_wise("fract", t, width=1), g.PI, 1, "float"), width=1)
    def oscLinear__float(t):
        t = rt.component_wise("fract", t, width=1)
        return rt.binary("-", rt.f(1.0), rt.component_wise("abs", rt.binary("-", rt.binary("*", t, rt.f(2.0), 1, "float"), rt.f(1.0), 1, "float"), width=1), 1, "float")
    def oscSawtooth__float(t):
        return rt.component_wise("fract", t, width=1)
    def oscSawtoothInv__float(t):
        return rt.binary("-", rt.f(1.0), rt.component_wise("fract", t, width=1), 1, "float")
    def oscSquare__float(t):
        return rt.component_wise("step", rt.f(0.5), rt.component_wise("fract", t, width=1), width=1)
    def main__void():
        globalCoord = rt.construct(2, rt.binary("+", rt.swizzle(ctx.frag_coord, "xy"), _u_tileOffset, 2, 'float'))
        res = rt.copy_decl(_u_fullResolution, "float")
        if rt.binary("<", rt.swizzle(res, "x"), rt.f(1.0)):
            (res.__setitem__(0, rt.f(1024.0)), res.__setitem__(1, rt.f(1024.0)), res)[-1]
        st = rt.construct(2, rt.fdiv(rt.binary("+", rt.swizzle(ctx.frag_coord, "xy"), _u_tileOffset, 2, 'float'), res, 2))
        st[:] = rt.binary("-", st, rt.f(0.5), 2, "float")
        st = rt.assign_swizzle(st, "x", rt.binary("*", rt.swizzle(st, "x"), _u_aspect, 1, "float"))
        rotRad = rt.binary("/", rt.binary("*", _u_rotation, g.PI, 1, "float"), rt.f(180.0), 1, "float")
        st[:] = rotate2D__vec2_float(st, rotRad)
        spatialPos = rt.binary("+", rt.swizzle(st, "y"), rt.f(0.5), 1, "float")
        freq = rt.construct(1, _u_frequency)
        spatialPhase = rt.binary("*", rt.swizzle(st, "y"), freq, 1, "float")
        timePhase = rt.binary("*", _u_time, _u_speed, 1, "float")
        t = rt.binary("+", spatialPhase, timePhase, 1, "float")
        val = rt.f(0.0)
        scrollOffset = rt.f(0.0)
        scrolledPos = rt.f(0.0)
        timeNoise = rt.f(0.0)
        valueNoise = rt.f(0.0)
        scaledTime = rt.f(0.0)
        if rt.binary("==", _u_oscType, rt.i(0)):
            val = oscSine__float(t)
        else:
            if rt.binary("==", _u_oscType, rt.i(1)):
                val = oscLinear__float(t)
            else:
                if rt.binary("==", _u_oscType, rt.i(2)):
                    val = oscSawtooth__float(t)
                else:
                    if rt.binary("==", _u_oscType, rt.i(3)):
                        val = oscSawtoothInv__float(t)
                    else:
                        if rt.binary("==", _u_oscType, rt.i(4)):
                            val = oscSquare__float(t)
                        else:
                            if rt.binary("==", _u_oscType, rt.i(5)):
                                scrollOffset = rt.component_wise("fract", rt.binary("*", _u_time, _u_speed, 1, "float"), width=1)
                                scrolledPos = rt.component_wise("fract", rt.binary("+", spatialPos, scrollOffset, 1, "float"), width=1)
                                timeNoise = tilingNoise1D__float_float_int(scrolledPos, freq, rt.binary("+", _u_seed, rt.i(12345), 1, "int"))
                                valueNoise = tilingNoise1D__float_float_int(scrolledPos, freq, _u_seed)
                                scaledTime = rt.binary("*", periodicValue__float_float(rt.f(0.0), timeNoise), _u_speed, 1, "float")
                                val = periodicValue__float_float(scaledTime, valueNoise)
                            else:
                                timeNoise = tilingNoise1D__float_float_int(spatialPos, freq, rt.binary("+", _u_seed, rt.i(12345), 1, "int"))
                                valueNoise = tilingNoise1D__float_float_int(spatialPos, freq, _u_seed)
                                scaledTime = rt.binary("*", periodicValue__float_float(_u_time, timeNoise), _u_speed, 1, "float")
                                val = periodicValue__float_float(scaledTime, valueNoise)
        g.fragColor[:] = rt.construct(4, rt.construct(3, val), rt.f(1.0))
    main__void()
    _c = g.fragColor
    out[0] = rt.f32(_c[0]); out[1] = rt.f32(_c[1]); out[2] = rt.f32(_c[2]); out[3] = rt.f32(_c[3])
run_pixel.output_names = ('fragColor',)
