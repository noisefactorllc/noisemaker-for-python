def run_pixel(ctx, out):
    rt = ctx.rt
    U = ctx.uniforms
    T = ctx.textures
    class _G:
        pass
    g = _G()
    _u_LOOP_A_OFFSET = U.get("LOOP_A_OFFSET", 0)
    _u_LOOP_B_OFFSET = U.get("LOOP_B_OFFSET", 0)
    _u_resolution = U.get("resolution", rt.construct(2, 0.0))
    _u_tileOffset = U.get("tileOffset", rt.construct(2, 0.0))
    _u_fullResolution = U.get("fullResolution", rt.construct(2, 0.0))
    _u_time = U.get("time", rt.f(0.0))
    _u_seed = U.get("seed", 0)
    _u_wrap = U.get("wrap", False)
    _u_loopAScale = U.get("loopAScale", rt.f(0.0))
    _u_loopBScale = U.get("loopBScale", rt.f(0.0))
    _u_speedA = U.get("speedA", rt.f(0.0))
    _u_speedB = U.get("speedB", rt.f(0.0))
    g.fragColor = rt.construct(4, 0.0)
    g.PI = rt.f(3.14159265359)
    g.TAU = rt.f(6.28318530718)
    g.aspectRatio = rt.f(0.0)
    g.globalCoord = rt.construct(2, 0.0)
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
    def map__float_float_float_float_float(value, inMin, inMax, outMin, outMax):
        return rt.binary("+", outMin, rt.binary("/", rt.binary("*", rt.binary("-", outMax, outMin, 1, "float"), rt.binary("-", value, inMin, 1, "float"), 1, "float"), rt.binary("-", inMax, inMin, 1, "float"), 1, "float"), 1, "float")
    def positiveModulo__int_int(a, b):
        result = rt.binary("-", a, rt.binary("*", rt.binary("/", a, b, 1, "int"), b, 1, "int"), 1, "int")
        if rt.binary("<", result, rt.i(0)):
            result = rt.binary("+", result, b, 1, "int")
        return result
    def prng_i32__ivec3(p):
        p = rt.copy(p, "int")
        folded = rt.construct(3, (rt.binary("*", rt.construct(1, rt.swizzle(p, "x"), base="uint"), rt.i(2), 1, "uint") if rt.binary(">=", rt.swizzle(p, "x"), rt.i(0)) else rt.binary("+", rt.binary("*", rt.construct(1, rt.unary("-", rt.swizzle(p, "x")), base="uint"), rt.i(2), 1, "uint"), rt.i(1), 1, "uint")), (rt.binary("*", rt.construct(1, rt.swizzle(p, "y"), base="uint"), rt.i(2), 1, "uint") if rt.binary(">=", rt.swizzle(p, "y"), rt.i(0)) else rt.binary("+", rt.binary("*", rt.construct(1, rt.unary("-", rt.swizzle(p, "y")), base="uint"), rt.i(2), 1, "uint"), rt.i(1), 1, "uint")), (rt.binary("*", rt.construct(1, rt.swizzle(p, "z"), base="uint"), rt.i(2), 1, "uint") if rt.binary(">=", rt.swizzle(p, "z"), rt.i(0)) else rt.binary("+", rt.binary("*", rt.construct(1, rt.unary("-", rt.swizzle(p, "z")), base="uint"), rt.i(2), 1, "uint"), rt.i(1), 1, "uint")), base="uint")
        return rt.construct(3, rt.binary("/", rt.construct(3, nm_pcg3d__uvec3(folded)), rt.construct(1, rt.i(4294967295)), 3, 'float'))
    def periodicFunction__float(p):
        x = rt.binary("*", g.TAU, p, 1, "float")
        return map__float_float_float_float_float(rt.component_wise("sin", x, width=1), rt.unary("-", rt.f(1.0)), rt.f(1.0), rt.f(0.0), rt.f(1.0))
    def randomFromLatticeCell__ivec2_int(cell, freqInt):
        cell = rt.copy(cell, "int")
        xi = rt.binary("+", rt.swizzle(cell, "x"), _u_seed, 1, "int")
        yi = rt.swizzle(cell, "y")
        if _u_wrap:
            if rt.binary(">", freqInt, rt.i(0)):
                xi = positiveModulo__int_int(xi, freqInt)
                yi = positiveModulo__int_int(yi, freqInt)
        xBits = rt.construct(1, xi, base="uint")
        yBits = rt.construct(1, yi, base="uint")
        seedBits = rt.construct(1, _u_seed, base="uint")
        fracBits = rt.i(0)
        jitter = rt.construct(3, rt.binary("^", rt.binary("*", fracBits, rt.i(374761393), 1, "uint"), rt.i(2654435769), 1, "uint"), rt.binary("^", rt.binary("*", fracBits, rt.i(668265263), 1, "uint"), rt.i(2135587861), 1, "uint"), rt.binary("^", rt.binary("*", fracBits, rt.i(2246822519), 1, "uint"), rt.i(2496678324), 1, "uint"), base="uint")
        state = rt.binary("^", rt.construct(3, xBits, yBits, seedBits, base="uint"), jitter, 3, "uint")
        prngState = nm_pcg3d__uvec3(state)
        denom = rt.construct(1, rt.i(4294967295))
        return rt.construct(3, rt.binary("/", rt.construct(1, rt.swizzle(prngState, "x")), denom, 1, "float"), rt.binary("/", rt.construct(1, rt.swizzle(prngState, "y")), denom, 1, "float"), rt.binary("/", rt.construct(1, rt.swizzle(prngState, "z")), denom, 1, "float"))
    def constant__vec2_float_float(st, freq, speed):
        st = rt.copy(st, "float")
        base = rt.construct(2, rt.component_wise("floor", rt.binary("*", st, freq, 2, 'float'), width=2), base="int")
        freqInt = rt.construct(1, rt.binary("+", freq, rt.f(0.5), 1, "float"), base="int")
        randTime = randomFromLatticeCell__ivec2_int(rt.binary("+", base, rt.construct(2, rt.i(40), rt.i(0), base="int"), 2, "int"), freqInt)
        scaledTime = rt.binary("*", periodicFunction__float(rt.binary("-", rt.swizzle(randTime, "x"), _u_time, 1, "float")), map__float_float_float_float_float(rt.component_wise("abs", speed, width=1), rt.f(0.0), rt.f(100.0), rt.f(0.0), rt.f(0.33)), 1, "float")
        rand = randomFromLatticeCell__ivec2_int(base, freqInt)
        return periodicFunction__float(rt.binary("-", rt.swizzle(rand, "y"), scaledTime, 1, "float"))
    def quadratic3__float_float_float_float(p0, p1, p2, t):
        t2 = rt.binary("*", t, t, 1, "float")
        return rt.binary("+", rt.binary("+", rt.binary("*", rt.binary("*", rt.binary("*", p0, rt.f(0.5), 1, "float"), rt.binary("-", rt.f(1.0), t, 1, "float"), 1, "float"), rt.binary("-", rt.f(1.0), t, 1, "float"), 1, "float"), rt.binary("*", rt.binary("*", p1, rt.f(0.5), 1, "float"), rt.binary("+", rt.binary("+", rt.binary("*", rt.unary("-", rt.f(2.0)), t2, 1, "float"), rt.binary("*", rt.f(2.0), t, 1, "float"), 1, "float"), rt.f(1.0), 1, "float"), 1, "float"), 1, "float"), rt.binary("*", rt.binary("*", p2, rt.f(0.5), 1, "float"), t2, 1, "float"), 1, "float")
    def catmullRom3__float_float_float_float(p0, p1, p2, t):
        t2 = rt.binary("*", t, t, 1, "float")
        t3 = rt.binary("*", t2, t, 1, "float")
        return rt.binary("+", rt.binary("+", rt.binary("+", p1, rt.binary("*", rt.binary("*", rt.f(0.5), t, 1, "float"), rt.binary("-", p2, p0, 1, "float"), 1, "float"), 1, "float"), rt.binary("*", rt.binary("*", rt.f(0.5), t2, 1, "float"), rt.binary("-", rt.binary("+", rt.binary("-", rt.binary("*", rt.f(2.0), p0, 1, "float"), rt.binary("*", rt.f(5.0), p1, 1, "float"), 1, "float"), rt.binary("*", rt.f(4.0), p2, 1, "float"), 1, "float"), p0, 1, "float"), 1, "float"), 1, "float"), rt.binary("*", rt.binary("*", rt.f(0.5), t3, 1, "float"), rt.binary("+", rt.binary("-", rt.binary("+", rt.unary("-", p0), rt.binary("*", rt.f(3.0), p1, 1, "float"), 1, "float"), rt.binary("*", rt.f(3.0), p2, 1, "float"), 1, "float"), p0, 1, "float"), 1, "float"), 1, "float")
    def quadratic3x3Value__vec2_float_float(st, freq, speed):
        st = rt.copy(st, "float")
        lattice = rt.construct(2, rt.binary("*", st, freq, 2, 'float'))
        f = rt.component_wise("fract", lattice, width=2)
        nd = rt.binary("/", rt.f(1.0), freq, 1, "float")
        v00 = constant__vec2_float_float(rt.construct(2, rt.binary("+", st, rt.construct_raw(2, rt.unary("-", nd), rt.unary("-", nd)), 2, 'float')), freq, speed)
        v10 = constant__vec2_float_float(rt.construct(2, rt.binary("+", st, rt.construct_raw(2, rt.f(0.0), rt.unary("-", nd)), 2, 'float')), freq, speed)
        v20 = constant__vec2_float_float(rt.construct(2, rt.binary("+", st, rt.construct_raw(2, nd, rt.unary("-", nd)), 2, 'float')), freq, speed)
        v01 = constant__vec2_float_float(rt.construct(2, rt.binary("+", st, rt.construct_raw(2, rt.unary("-", nd), rt.f(0.0)), 2, 'float')), freq, speed)
        v11 = constant__vec2_float_float(st, freq, speed)
        v21 = constant__vec2_float_float(rt.construct(2, rt.binary("+", st, rt.construct_raw(2, nd, rt.f(0.0)), 2, 'float')), freq, speed)
        v02 = constant__vec2_float_float(rt.construct(2, rt.binary("+", st, rt.construct_raw(2, rt.unary("-", nd), nd), 2, 'float')), freq, speed)
        v12 = constant__vec2_float_float(rt.construct(2, rt.binary("+", st, rt.construct_raw(2, rt.f(0.0), nd), 2, 'float')), freq, speed)
        v22 = constant__vec2_float_float(rt.construct(2, rt.binary("+", st, rt.construct_raw(2, nd, nd), 2, 'float')), freq, speed)
        y0 = quadratic3__float_float_float_float(v00, v10, v20, rt.swizzle(f, "x"))
        y1 = quadratic3__float_float_float_float(v01, v11, v21, rt.swizzle(f, "x"))
        y2 = quadratic3__float_float_float_float(v02, v12, v22, rt.swizzle(f, "x"))
        return quadratic3__float_float_float_float(y0, y1, y2, rt.swizzle(f, "y"))
    def catmullRom3x3Value__vec2_float_float(st, freq, speed):
        st = rt.copy(st, "float")
        lattice = rt.construct(2, rt.binary("*", st, freq, 2, 'float'))
        f = rt.component_wise("fract", lattice, width=2)
        nd = rt.binary("/", rt.f(1.0), freq, 1, "float")
        v00 = constant__vec2_float_float(rt.construct(2, rt.binary("+", st, rt.construct_raw(2, rt.unary("-", nd), rt.unary("-", nd)), 2, 'float')), freq, speed)
        v10 = constant__vec2_float_float(rt.construct(2, rt.binary("+", st, rt.construct_raw(2, rt.f(0.0), rt.unary("-", nd)), 2, 'float')), freq, speed)
        v20 = constant__vec2_float_float(rt.construct(2, rt.binary("+", st, rt.construct_raw(2, nd, rt.unary("-", nd)), 2, 'float')), freq, speed)
        v01 = constant__vec2_float_float(rt.construct(2, rt.binary("+", st, rt.construct_raw(2, rt.unary("-", nd), rt.f(0.0)), 2, 'float')), freq, speed)
        v11 = constant__vec2_float_float(st, freq, speed)
        v21 = constant__vec2_float_float(rt.construct(2, rt.binary("+", st, rt.construct_raw(2, nd, rt.f(0.0)), 2, 'float')), freq, speed)
        v02 = constant__vec2_float_float(rt.construct(2, rt.binary("+", st, rt.construct_raw(2, rt.unary("-", nd), nd), 2, 'float')), freq, speed)
        v12 = constant__vec2_float_float(rt.construct(2, rt.binary("+", st, rt.construct_raw(2, rt.f(0.0), nd), 2, 'float')), freq, speed)
        v22 = constant__vec2_float_float(rt.construct(2, rt.binary("+", st, rt.construct_raw(2, nd, nd), 2, 'float')), freq, speed)
        y0 = catmullRom3__float_float_float_float(v00, v10, v20, rt.swizzle(f, "x"))
        y1 = catmullRom3__float_float_float_float(v01, v11, v21, rt.swizzle(f, "x"))
        y2 = catmullRom3__float_float_float_float(v02, v12, v22, rt.swizzle(f, "x"))
        return catmullRom3__float_float_float_float(y0, y1, y2, rt.swizzle(f, "y"))
    def blendBicubic__float_float_float_float_float(p0, p1, p2, p3, t):
        t2 = rt.binary("*", t, t, 1, "float")
        t3 = rt.binary("*", t2, t, 1, "float")
        b0 = rt.binary("/", rt.binary("*", rt.binary("*", rt.binary("-", rt.f(1.0), t, 1, "float"), rt.binary("-", rt.f(1.0), t, 1, "float"), 1, "float"), rt.binary("-", rt.f(1.0), t, 1, "float"), 1, "float"), rt.f(6.0), 1, "float")
        b1 = rt.binary("/", rt.binary("+", rt.binary("-", rt.binary("*", rt.f(3.0), t3, 1, "float"), rt.binary("*", rt.f(6.0), t2, 1, "float"), 1, "float"), rt.f(4.0), 1, "float"), rt.f(6.0), 1, "float")
        b2 = rt.binary("/", rt.binary("+", rt.binary("+", rt.binary("+", rt.binary("*", rt.unary("-", rt.f(3.0)), t3, 1, "float"), rt.binary("*", rt.f(3.0), t2, 1, "float"), 1, "float"), rt.binary("*", rt.f(3.0), t, 1, "float"), 1, "float"), rt.f(1.0), 1, "float"), rt.f(6.0), 1, "float")
        b3 = rt.binary("/", t3, rt.f(6.0), 1, "float")
        return rt.binary("+", rt.binary("+", rt.binary("+", rt.binary("*", p0, b0, 1, "float"), rt.binary("*", p1, b1, 1, "float"), 1, "float"), rt.binary("*", p2, b2, 1, "float"), 1, "float"), rt.binary("*", p3, b3, 1, "float"), 1, "float")
    def catmullRom4__float_float_float_float_float(p0, p1, p2, p3, t):
        return rt.binary("+", p1, rt.binary("*", rt.binary("*", rt.f(0.5), t, 1, "float"), rt.binary("+", rt.binary("-", p2, p0, 1, "float"), rt.binary("*", t, rt.binary("+", rt.binary("-", rt.binary("+", rt.binary("-", rt.binary("*", rt.f(2.0), p0, 1, "float"), rt.binary("*", rt.f(5.0), p1, 1, "float"), 1, "float"), rt.binary("*", rt.f(4.0), p2, 1, "float"), 1, "float"), p3, 1, "float"), rt.binary("*", t, rt.binary("-", rt.binary("+", rt.binary("*", rt.f(3.0), rt.binary("-", p1, p2, 1, "float"), 1, "float"), p3, 1, "float"), p0, 1, "float"), 1, "float"), 1, "float"), 1, "float"), 1, "float"), 1, "float"), 1, "float")
    def blendLinearOrCosine__float_float_float_int(a, b, amount, interp):
        if rt.binary("==", interp, rt.i(1)):
            return rt.component_wise("mix", a, b, amount, width=1)
        return rt.component_wise("mix", a, b, rt.component_wise("smoothstep", rt.f(0.0), rt.f(1.0), amount, width=1), width=1)
    def mod289__vec3(x):
        x = rt.copy(x, "float")
        return rt.construct(3, rt.binary("-", x, rt.construct(3, rt.binary("*", rt.component_wise("floor", rt.binary("*", x, rt.f(0.0034602076124567475), 3, 'float'), width=3), rt.f(289.0), 3, 'float')), 3, 'float'))
    def mod289__vec2(x):
        x = rt.copy(x, "float")
        return rt.construct(2, rt.binary("-", x, rt.construct(2, rt.binary("*", rt.component_wise("floor", rt.binary("*", x, rt.f(0.0034602076124567475), 2, 'float'), width=2), rt.f(289.0), 2, 'float')), 2, 'float'))
    def permute__vec3(x):
        x = rt.copy(x, "float")
        return mod289__vec3(rt.construct(3, rt.binary("*", rt.binary("+", rt.binary("*", x, rt.f(34.0), 3, 'float'), rt.f(1.0), 3, 'float'), x, 3, 'float')))
    def simplexValue__vec2_float_float_float(st, freq, s, blend):
        st = rt.copy(st, "float")
        C = rt.construct(4, rt.f(0.211324865405187), rt.f(0.366025403784439), rt.unary("-", rt.f(0.577350269189626)), rt.f(0.024390243902439))
        uv = rt.construct(2, rt.binary("*", st, freq, 2, 'float'))
        uv = rt.assign_swizzle(uv, "x", rt.binary("+", rt.swizzle(uv, "x"), s, 1, "float"))
        i = rt.component_wise("floor", rt.binary("+", uv, rt.dot(uv, rt.swizzle(C, "yy")), 2, 'float'), width=2)
        x0 = rt.construct(2, rt.binary("+", rt.binary("-", uv, i, 2, 'float'), rt.dot(i, rt.swizzle(C, "xx")), 2, 'float'))
        i1 = rt.construct(2, 0.0)
        i1[:] = (rt.construct(2, rt.f(1.0), rt.f(0.0)) if rt.binary(">", rt.swizzle(x0, "x"), rt.swizzle(x0, "y")) else rt.construct(2, rt.f(0.0), rt.f(1.0)))
        x12 = rt.construct(4, rt.binary("+", rt.swizzle(x0, "xyxy"), rt.swizzle(C, "xxzz"), 4, 'float'))
        x12 = rt.assign_swizzle(x12, "xy", rt.binary("-", rt.swizzle(x12, "xy"), i1, 2, "float"))
        i[:] = mod289__vec2(i)
        p = permute__vec3(rt.construct(3, rt.binary("+", rt.construct(3, rt.binary("+", permute__vec3(rt.construct(3, rt.binary("+", rt.swizzle(i, "y"), rt.construct_raw(3, rt.f(0.0), rt.swizzle(i1, "y"), rt.f(1.0)), 3, 'float'))), rt.swizzle(i, "x"), 3, 'float')), rt.construct(3, rt.f(0.0), rt.swizzle(i1, "x"), rt.f(1.0)), 3, 'float')))
        m = rt.component_wise("max", rt.binary("-", rt.f(0.5), rt.construct_raw(3, rt.dot(x0, x0), rt.dot(rt.swizzle(x12, "xy"), rt.swizzle(x12, "xy")), rt.dot(rt.swizzle(x12, "zw"), rt.swizzle(x12, "zw"))), 3, 'float'), rt.f(0.0), width=3)
        ((_vector_write_0_0 := rt.swizzle(rt.binary("*", m, m, 3, 'float'), "x")), (_vector_write_0_1 := rt.swizzle(rt.binary("*", m, m, 3, 'float'), "y")), (_vector_write_0_2 := rt.swizzle(rt.binary("*", m, m, 3, 'float'), "z")), m.__setitem__(0, _vector_write_0_0), m.__setitem__(1, _vector_write_0_1), m.__setitem__(2, _vector_write_0_2), m)[-1]
        ((_vector_write_1_0 := rt.swizzle(rt.binary("*", m, m, 3, 'float'), "x")), (_vector_write_1_1 := rt.swizzle(rt.binary("*", m, m, 3, 'float'), "y")), (_vector_write_1_2 := rt.swizzle(rt.binary("*", m, m, 3, 'float'), "z")), m.__setitem__(0, _vector_write_1_0), m.__setitem__(1, _vector_write_1_1), m.__setitem__(2, _vector_write_1_2), m)[-1]
        x = rt.construct(3, rt.binary("-", rt.construct(3, rt.binary("*", rt.f(2.0), rt.component_wise("fract", rt.binary("*", p, rt.swizzle(C, "www"), 3, 'float'), width=3), 3, 'float')), rt.f(1.0), 3, 'float'))
        h = rt.construct(3, rt.binary("-", rt.component_wise("abs", x, width=3), rt.f(0.5), 3, 'float'))
        ox = rt.component_wise("floor", rt.binary("+", x, rt.f(0.5), 3, 'float'), width=3)
        a0 = rt.construct(3, rt.binary("-", x, ox, 3, 'float'))
        m[:] = rt.binary("*", m, rt.binary("-", rt.f(1.79284291400159), rt.binary("*", rt.f(0.85373472095314), rt.binary("+", rt.binary("*", a0, a0, 3, 'float'), rt.binary("*", h, h, 3, 'float'), 3, 'float'), 3, 'float'), 3, 'float'), 3, "float")
        _g = rt.construct(3, 0.0)
        _g = rt.assign_swizzle(_g, "x", rt.binary("+", rt.binary("*", rt.swizzle(a0, "x"), rt.swizzle(x0, "x"), 1, "float"), rt.binary("*", rt.swizzle(h, "x"), rt.swizzle(x0, "y"), 1, "float"), 1, "float"))
        _g = rt.assign_swizzle(_g, "yz", rt.binary("+", rt.binary("*", rt.swizzle(a0, "yz"), rt.swizzle(x12, "xz"), 2, 'float'), rt.binary("*", rt.swizzle(h, "yz"), rt.swizzle(x12, "yw"), 2, 'float'), 2, 'float'))
        v = rt.binary("*", rt.f(130.0), rt.dot(m, _g), 1, "float")
        return periodicFunction__float(rt.binary("-", map__float_float_float_float_float(v, rt.unary("-", rt.f(1.0)), rt.f(1.0), rt.f(0.0), rt.f(1.0)), blend, 1, "float"))
    def sineNoise__vec2_float_float_float(st, freq, s, blend):
        st = rt.copy(st, "float")
        st[:] = rt.binary("*", st, freq, 2, "float")
        st = rt.assign_swizzle(st, "x", rt.binary("+", rt.swizzle(st, "x"), s, 1, "float"))
        a = blend
        b = blend
        c = rt.binary("-", rt.f(1.0), blend, 1, "float")
        r1 = rt.construct(3, rt.binary("+", rt.construct(3, rt.binary("*", prng_i32__ivec3(rt.construct(3, s, base="int")), rt.f(0.75), 3, 'float')), rt.f(0.125), 3, 'float'))
        r2 = rt.construct(3, rt.binary("+", rt.construct(3, rt.binary("*", prng_i32__ivec3(rt.construct(3, rt.binary("+", s, rt.f(10.0), 1, "float"), base="int")), rt.f(0.75), 3, 'float')), rt.f(0.125), 3, 'float'))
        x = rt.component_wise("sin", rt.binary("+", rt.binary("+", rt.binary("+", rt.binary("*", rt.swizzle(r1, "x"), rt.swizzle(st, "y"), 1, "float"), rt.component_wise("sin", rt.binary("+", rt.binary("*", rt.swizzle(r1, "y"), rt.swizzle(st, "x"), 1, "float"), a, 1, "float"), width=1), 1, "float"), rt.component_wise("sin", rt.binary("+", rt.binary("*", rt.swizzle(r1, "z"), rt.swizzle(st, "x"), 1, "float"), b, 1, "float"), width=1), 1, "float"), c, 1, "float"), width=1)
        y = rt.component_wise("sin", rt.binary("+", rt.binary("+", rt.binary("+", rt.binary("*", rt.swizzle(r2, "x"), rt.swizzle(st, "x"), 1, "float"), rt.component_wise("sin", rt.binary("+", rt.binary("*", rt.swizzle(r2, "y"), rt.swizzle(st, "y"), 1, "float"), b, 1, "float"), width=1), 1, "float"), rt.component_wise("sin", rt.binary("+", rt.binary("*", rt.swizzle(r2, "z"), rt.swizzle(st, "y"), 1, "float"), c, 1, "float"), width=1), 1, "float"), a, 1, "float"), width=1)
        return rt.binary("+", rt.binary("*", rt.binary("+", x, y, 1, "float"), rt.f(0.5), 1, "float"), rt.f(0.5), 1, "float")
    def bicubicValue__vec2_float_float(st, freq, speed):
        st = rt.copy(st, "float")
        ndX = rt.binary("/", rt.f(1.0), freq, 1, "float")
        ndY = rt.binary("/", rt.f(1.0), freq, 1, "float")
        u0 = rt.binary("-", rt.swizzle(st, "x"), ndX, 1, "float")
        u1 = rt.swizzle(st, "x")
        u2 = rt.binary("+", rt.swizzle(st, "x"), ndX, 1, "float")
        u3 = rt.binary("+", rt.binary("+", rt.swizzle(st, "x"), ndX, 1, "float"), ndX, 1, "float")
        v0 = rt.binary("-", rt.swizzle(st, "y"), ndY, 1, "float")
        v1 = rt.swizzle(st, "y")
        v2 = rt.binary("+", rt.swizzle(st, "y"), ndY, 1, "float")
        v3 = rt.binary("+", rt.binary("+", rt.swizzle(st, "y"), ndY, 1, "float"), ndY, 1, "float")
        x0y0 = constant__vec2_float_float(rt.construct(2, u0, v0), freq, speed)
        x0y1 = constant__vec2_float_float(rt.construct(2, u0, v1), freq, speed)
        x0y2 = constant__vec2_float_float(rt.construct(2, u0, v2), freq, speed)
        x0y3 = constant__vec2_float_float(rt.construct(2, u0, v3), freq, speed)
        x1y0 = constant__vec2_float_float(rt.construct(2, u1, v0), freq, speed)
        x1y1 = constant__vec2_float_float(st, freq, speed)
        x1y2 = constant__vec2_float_float(rt.construct(2, u1, v2), freq, speed)
        x1y3 = constant__vec2_float_float(rt.construct(2, u1, v3), freq, speed)
        x2y0 = constant__vec2_float_float(rt.construct(2, u2, v0), freq, speed)
        x2y1 = constant__vec2_float_float(rt.construct(2, u2, v1), freq, speed)
        x2y2 = constant__vec2_float_float(rt.construct(2, u2, v2), freq, speed)
        x2y3 = constant__vec2_float_float(rt.construct(2, u2, v3), freq, speed)
        x3y0 = constant__vec2_float_float(rt.construct(2, u3, v0), freq, speed)
        x3y1 = constant__vec2_float_float(rt.construct(2, u3, v1), freq, speed)
        x3y2 = constant__vec2_float_float(rt.construct(2, u3, v2), freq, speed)
        x3y3 = constant__vec2_float_float(rt.construct(2, u3, v3), freq, speed)
        uv = rt.construct(2, rt.binary("*", st, freq, 2, 'float'))
        y0 = blendBicubic__float_float_float_float_float(x0y0, x1y0, x2y0, x3y0, rt.component_wise("fract", rt.swizzle(uv, "x"), width=1))
        y1 = blendBicubic__float_float_float_float_float(x0y1, x1y1, x2y1, x3y1, rt.component_wise("fract", rt.swizzle(uv, "x"), width=1))
        y2 = blendBicubic__float_float_float_float_float(x0y2, x1y2, x2y2, x3y2, rt.component_wise("fract", rt.swizzle(uv, "x"), width=1))
        y3 = blendBicubic__float_float_float_float_float(x0y3, x1y3, x2y3, x3y3, rt.component_wise("fract", rt.swizzle(uv, "x"), width=1))
        return blendBicubic__float_float_float_float_float(y0, y1, y2, y3, rt.component_wise("fract", rt.swizzle(uv, "y"), width=1))
    def catmullRom4x4Value__vec2_float_float(st, freq, speed):
        st = rt.copy(st, "float")
        ndX = rt.binary("/", rt.f(1.0), freq, 1, "float")
        ndY = rt.binary("/", rt.f(1.0), freq, 1, "float")
        u0 = rt.binary("-", rt.swizzle(st, "x"), ndX, 1, "float")
        u1 = rt.swizzle(st, "x")
        u2 = rt.binary("+", rt.swizzle(st, "x"), ndX, 1, "float")
        u3 = rt.binary("+", rt.binary("+", rt.swizzle(st, "x"), ndX, 1, "float"), ndX, 1, "float")
        v0 = rt.binary("-", rt.swizzle(st, "y"), ndY, 1, "float")
        v1 = rt.swizzle(st, "y")
        v2 = rt.binary("+", rt.swizzle(st, "y"), ndY, 1, "float")
        v3 = rt.binary("+", rt.binary("+", rt.swizzle(st, "y"), ndY, 1, "float"), ndY, 1, "float")
        x0y0 = constant__vec2_float_float(rt.construct(2, u0, v0), freq, speed)
        x0y1 = constant__vec2_float_float(rt.construct(2, u0, v1), freq, speed)
        x0y2 = constant__vec2_float_float(rt.construct(2, u0, v2), freq, speed)
        x0y3 = constant__vec2_float_float(rt.construct(2, u0, v3), freq, speed)
        x1y0 = constant__vec2_float_float(rt.construct(2, u1, v0), freq, speed)
        x1y1 = constant__vec2_float_float(st, freq, speed)
        x1y2 = constant__vec2_float_float(rt.construct(2, u1, v2), freq, speed)
        x1y3 = constant__vec2_float_float(rt.construct(2, u1, v3), freq, speed)
        x2y0 = constant__vec2_float_float(rt.construct(2, u2, v0), freq, speed)
        x2y1 = constant__vec2_float_float(rt.construct(2, u2, v1), freq, speed)
        x2y2 = constant__vec2_float_float(rt.construct(2, u2, v2), freq, speed)
        x2y3 = constant__vec2_float_float(rt.construct(2, u2, v3), freq, speed)
        x3y0 = constant__vec2_float_float(rt.construct(2, u3, v0), freq, speed)
        x3y1 = constant__vec2_float_float(rt.construct(2, u3, v1), freq, speed)
        x3y2 = constant__vec2_float_float(rt.construct(2, u3, v2), freq, speed)
        x3y3 = constant__vec2_float_float(rt.construct(2, u3, v3), freq, speed)
        uv = rt.construct(2, rt.binary("*", st, freq, 2, 'float'))
        y0 = catmullRom4__float_float_float_float_float(x0y0, x1y0, x2y0, x3y0, rt.component_wise("fract", rt.swizzle(uv, "x"), width=1))
        y1 = catmullRom4__float_float_float_float_float(x0y1, x1y1, x2y1, x3y1, rt.component_wise("fract", rt.swizzle(uv, "x"), width=1))
        y2 = catmullRom4__float_float_float_float_float(x0y2, x1y2, x2y2, x3y2, rt.component_wise("fract", rt.swizzle(uv, "x"), width=1))
        y3 = catmullRom4__float_float_float_float_float(x0y3, x1y3, x2y3, x3y3, rt.component_wise("fract", rt.swizzle(uv, "x"), width=1))
        return catmullRom4__float_float_float_float_float(y0, y1, y2, y3, rt.component_wise("fract", rt.swizzle(uv, "y"), width=1))
    def value__vec2_float_int_float(st, freq, interp, speed):
        st = rt.copy(st, "float")
        scaledTime = rt.f(0.0)
        if rt.binary("==", interp, rt.i(3)):
            return catmullRom3x3Value__vec2_float_float(st, freq, speed)
        else:
            if rt.binary("==", interp, rt.i(4)):
                return catmullRom4x4Value__vec2_float_float(st, freq, speed)
            else:
                if rt.binary("==", interp, rt.i(5)):
                    return quadratic3x3Value__vec2_float_float(st, freq, speed)
                else:
                    if rt.binary("==", interp, rt.i(6)):
                        return bicubicValue__vec2_float_float(st, freq, speed)
                    else:
                        if rt.binary("==", interp, rt.i(10)):
                            scaledTime = rt.binary("*", periodicFunction__float(_u_time), map__float_float_float_float_float(rt.component_wise("abs", speed, width=1), rt.f(0.0), rt.f(100.0), rt.f(0.0), rt.f(0.333)), 1, "float")
                            return simplexValue__vec2_float_float_float(st, freq, rt.construct(1, _u_seed), scaledTime)
                        else:
                            if rt.binary("==", interp, rt.i(11)):
                                scaledTime = rt.binary("*", periodicFunction__float(_u_time), map__float_float_float_float_float(rt.component_wise("abs", speed, width=1), rt.f(0.0), rt.f(100.0), rt.f(0.0), rt.f(0.333)), 1, "float")
                                return sineNoise__vec2_float_float_float(st, freq, rt.construct(1, _u_seed), scaledTime)
        x1y1 = constant__vec2_float_float(st, freq, speed)
        if rt.binary("==", interp, rt.i(0)):
            return x1y1
        ndX = rt.binary("/", rt.f(1.0), freq, 1, "float")
        ndY = rt.binary("/", rt.f(1.0), freq, 1, "float")
        x1y2 = constant__vec2_float_float(rt.construct(2, rt.swizzle(st, "x"), rt.binary("+", rt.swizzle(st, "y"), ndY, 1, "float")), freq, speed)
        x2y1 = constant__vec2_float_float(rt.construct(2, rt.binary("+", rt.swizzle(st, "x"), ndX, 1, "float"), rt.swizzle(st, "y")), freq, speed)
        x2y2 = constant__vec2_float_float(rt.construct(2, rt.binary("+", rt.swizzle(st, "x"), ndX, 1, "float"), rt.binary("+", rt.swizzle(st, "y"), ndY, 1, "float")), freq, speed)
        uv = rt.construct(2, rt.binary("*", st, freq, 2, 'float'))
        a = blendLinearOrCosine__float_float_float_int(x1y1, x2y1, rt.component_wise("fract", rt.swizzle(uv, "x"), width=1), interp)
        b = blendLinearOrCosine__float_float_float_int(x1y2, x2y2, rt.component_wise("fract", rt.swizzle(uv, "x"), width=1), interp)
        return blendLinearOrCosine__float_float_float_int(a, b, rt.component_wise("fract", rt.swizzle(uv, "y"), width=1), interp)
    def circles__vec2_float(st, freq):
        st = rt.copy(st, "float")
        dist = rt.length(rt.binary("-", st, rt.construct_raw(2, rt.binary("*", rt.f(0.5), g.aspectRatio, 1, "float"), rt.f(0.5)), 2, 'float'))
        return rt.binary("*", dist, freq, 1, "float")
    def rings__vec2_float(st, freq):
        st = rt.copy(st, "float")
        dist = rt.length(rt.binary("-", st, rt.construct_raw(2, rt.binary("*", rt.f(0.5), g.aspectRatio, 1, "float"), rt.f(0.5)), 2, 'float'))
        return rt.component_wise("cos", rt.binary("*", rt.binary("*", dist, g.PI, 1, "float"), freq, 1, "float"), width=1)
    def diamonds__vec2_float(st, freq):
        st = rt.copy(st, "float")
        stLocal = rt.construct(2, rt.fdiv(g.globalCoord, rt.swizzle(_u_fullResolution, "y"), 2))
        stLocal[:] = rt.binary("-", stLocal, rt.construct(2, rt.binary("*", rt.f(0.5), g.aspectRatio, 1, "float"), rt.f(0.5)), 2, "float")
        stLocal[:] = rt.binary("*", stLocal, freq, 2, "float")
        return rt.binary("+", rt.component_wise("cos", rt.binary("*", rt.swizzle(stLocal, "x"), g.PI, 1, "float"), width=1), rt.component_wise("cos", rt.binary("*", rt.swizzle(stLocal, "y"), g.PI, 1, "float"), width=1), 1, "float")
    def shape__vec2_int_float(st, sides, blend):
        st = rt.copy(st, "float")
        ((_vector_write_2_0 := rt.swizzle(rt.binary("-", rt.binary("*", st, rt.f(2.0), 2, 'float'), rt.construct_raw(2, g.aspectRatio, rt.f(1.0)), 2, 'float'), "x")), (_vector_write_2_1 := rt.swizzle(rt.binary("-", rt.binary("*", st, rt.f(2.0), 2, 'float'), rt.construct_raw(2, g.aspectRatio, rt.f(1.0)), 2, 'float'), "y")), st.__setitem__(0, _vector_write_2_0), st.__setitem__(1, _vector_write_2_1), st)[-1]
        a = rt.binary("+", rt.component_wise("atan", rt.swizzle(st, "x"), rt.swizzle(st, "y"), width=1), g.PI, 1, "float")
        r = rt.binary("/", g.TAU, rt.construct(1, sides), 1, "float")
        return rt.binary("*", rt.binary("*", rt.component_wise("cos", rt.binary("-", rt.binary("*", rt.component_wise("floor", rt.binary("+", rt.f(0.5), rt.binary("/", a, r, 1, "float"), 1, "float"), width=1), r, 1, "float"), a, 1, "float"), width=1), rt.length(st), 1, "float"), blend, 1, "float")
    def offset__vec2_float_int_float_float(st, freq, loopOffset, speed, seedVal):
        st = rt.copy(st, "float")
        sides = 0
        idx = 0
        interp = 0
        f = rt.f(0.0)
        if rt.binary("==", loopOffset, rt.i(10)):
            return circles__vec2_float(st, freq)
        else:
            if rt.binary("==", loopOffset, rt.i(20)):
                return shape__vec2_int_float(st, rt.i(3), rt.binary("*", freq, rt.f(0.5), 1, "float"))
            else:
                if (bool(rt.binary(">=", loopOffset, rt.i(40))) and bool(rt.binary("<=", loopOffset, rt.i(120)))):
                    sides = rt.binary("/", loopOffset, rt.i(10), 1, "int")
                    return shape__vec2_int_float(st, sides, rt.binary("*", freq, rt.f(0.5), 1, "float"))
                else:
                    if rt.binary("==", loopOffset, rt.i(30)):
                        return rt.binary("*", rt.binary("*", rt.binary("+", rt.component_wise("abs", rt.binary("-", rt.swizzle(st, "x"), rt.binary("*", rt.f(0.5), g.aspectRatio, 1, "float"), 1, "float"), width=1), rt.component_wise("abs", rt.binary("-", rt.swizzle(st, "y"), rt.f(0.5), 1, "float"), width=1), 1, "float"), freq, 1, "float"), rt.f(0.5), 1, "float")
                    else:
                        if rt.binary("==", loopOffset, rt.i(200)):
                            return rt.binary("*", rt.binary("*", rt.swizzle(st, "x"), freq, 1, "float"), rt.f(0.5), 1, "float")
                        else:
                            if rt.binary("==", loopOffset, rt.i(210)):
                                return rt.binary("*", rt.binary("*", rt.swizzle(st, "y"), freq, 1, "float"), rt.f(0.5), 1, "float")
                            else:
                                if (bool(rt.binary(">=", loopOffset, rt.i(300))) and bool(rt.binary("<=", loopOffset, rt.i(380)))):
                                    idx = rt.binary("/", rt.binary("-", loopOffset, rt.i(300), 1, "int"), rt.i(10), 1, "int")
                                    interp = (idx if rt.binary("<=", idx, rt.i(6)) else rt.binary("+", idx, rt.i(3), 1, "int"))
                                    f = (map__float_float_float_float_float(freq, rt.f(1.0), rt.f(6.0), rt.f(1.0), rt.f(20.0)) if rt.binary("==", loopOffset, rt.i(300)) else freq)
                                    return rt.binary("-", rt.f(1.0), value__vec2_float_int_float(rt.construct(2, rt.binary("+", st, seedVal, 2, 'float')), f, interp, speed), 1, "float")
                                else:
                                    if rt.binary("==", loopOffset, rt.i(400)):
                                        return rt.binary("-", rt.f(1.0), rings__vec2_float(st, freq), 1, "float")
                                    else:
                                        if rt.binary("==", loopOffset, rt.i(410)):
                                            return rt.binary("-", rt.f(1.0), diamonds__vec2_float(st, freq), 1, "float")
        return rt.f(0.0)
    def main__void():
        color = rt.construct(4, rt.f(0.0), rt.f(0.0), rt.f(0.0), rt.f(1.0))
        g.globalCoord[:] = rt.binary("+", rt.swizzle(ctx.frag_coord, "xy"), _u_tileOffset, 2, 'float')
        st = rt.construct(2, rt.fdiv(g.globalCoord, rt.swizzle(_u_fullResolution, "y"), 2))
        g.aspectRatio = rt.fdiv(rt.swizzle(_u_fullResolution, "x"), rt.swizzle(_u_fullResolution, "y"), 1)
        lf1 = map__float_float_float_float_float(_u_loopAScale, rt.f(1.0), rt.f(100.0), rt.f(6.0), rt.f(1.0))
        if _u_wrap:
            lf1 = rt.component_wise("floor", lf1, width=1)
            if (bool(rt.binary(">=", _u_LOOP_A_OFFSET, rt.i(200))) and bool(rt.binary("<", _u_LOOP_A_OFFSET, rt.i(300)))):
                lf1 = rt.binary("*", lf1, rt.f(2.0), 1, "float")
        amp1 = map__float_float_float_float_float(rt.component_wise("abs", _u_speedA, width=1), rt.f(0.0), rt.f(100.0), rt.f(0.0), rt.f(1.0))
        t1 = rt.f(1.0)
        if rt.binary("<", _u_speedA, rt.f(0.0)):
            t1 = rt.binary("+", _u_time, offset__vec2_float_int_float_float(st, lf1, _u_LOOP_A_OFFSET, amp1, rt.construct(1, _u_seed)), 1, "float")
        else:
            if rt.binary(">", _u_speedA, rt.f(0.0)):
                t1 = rt.binary("-", _u_time, offset__vec2_float_int_float_float(st, lf1, _u_LOOP_A_OFFSET, amp1, rt.construct(1, _u_seed)), 1, "float")
        lf2 = map__float_float_float_float_float(_u_loopBScale, rt.f(1.0), rt.f(100.0), rt.f(6.0), rt.f(1.0))
        if _u_wrap:
            lf2 = rt.component_wise("floor", lf2, width=1)
            if (bool(rt.binary(">=", _u_LOOP_B_OFFSET, rt.i(200))) and bool(rt.binary("<", _u_LOOP_B_OFFSET, rt.i(300)))):
                lf2 = rt.binary("*", lf2, rt.f(2.0), 1, "float")
        amp2 = map__float_float_float_float_float(rt.component_wise("abs", _u_speedB, width=1), rt.f(0.0), rt.f(100.0), rt.f(0.0), rt.f(1.0))
        t2 = rt.f(1.0)
        if rt.binary("<", _u_speedB, rt.f(0.0)):
            t2 = rt.binary("+", _u_time, offset__vec2_float_int_float_float(st, lf2, _u_LOOP_B_OFFSET, amp2, rt.binary("+", rt.construct(1, _u_seed), rt.f(10.0), 1, "float")), 1, "float")
        else:
            if rt.binary(">", _u_speedB, rt.f(0.0)):
                t2 = rt.binary("-", _u_time, offset__vec2_float_int_float_float(st, lf2, _u_LOOP_B_OFFSET, amp2, rt.binary("+", rt.construct(1, _u_seed), rt.f(10.0), 1, "float")), 1, "float")
        a = rt.binary("*", periodicFunction__float(t1), amp1, 1, "float")
        b = rt.binary("*", periodicFunction__float(t2), amp2, 1, "float")
        d = rt.component_wise("abs", rt.binary("-", rt.binary("+", a, b, 1, "float"), rt.f(1.0), 1, "float"), width=1)
        color = rt.assign_swizzle(color, "rgb", rt.construct(3, d))
        g.fragColor[:] = color
    main__void()
    _c = g.fragColor
    out[0] = rt.f32(_c[0]); out[1] = rt.f32(_c[1]); out[2] = rt.f32(_c[2]); out[3] = rt.f32(_c[3])
run_pixel.output_names = ('fragColor',)
