def run_pixel(ctx, out):
    rt = ctx.rt
    U = ctx.uniforms
    T = ctx.textures
    class _G:
        pass
    g = _G()
    _u_DIMENSIONS = U.get("DIMENSIONS", 0)
    _u_resolution = U.get("resolution", rt.construct(2, 0.0))
    _u_tileOffset = U.get("tileOffset", rt.construct(2, 0.0))
    _u_fullResolution = U.get("fullResolution", rt.construct(2, 0.0))
    _u_aspect = U.get("aspect", rt.f(0.0))
    _u_time = U.get("time", rt.f(0.0))
    _u_scale = U.get("scale", rt.f(0.0))
    _u_seed = U.get("seed", 0)
    _u_octaves = U.get("octaves", 0)
    _u_colorMode = U.get("colorMode", 0)
    _u_ridges = U.get("ridges", 0)
    _u_warpIterations = U.get("warpIterations", 0)
    _u_warpScale = U.get("warpScale", rt.f(0.0))
    _u_warpIntensity = U.get("warpIntensity", rt.f(0.0))
    _u_speed = U.get("speed", rt.f(0.0))
    g.fragColor = rt.construct(4, 0.0)
    g.TAU = rt.f(6.283185307179586)
    g.Z_PERIOD = rt.f(4.0)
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
    def foldIvec3__ivec3(p):
        p = rt.copy(p, "int")
        return rt.construct(3, (rt.binary("*", rt.construct(1, rt.swizzle(p, "x"), base="uint"), rt.i(2), 1, "uint") if rt.binary(">=", rt.swizzle(p, "x"), rt.i(0)) else rt.binary("+", rt.binary("*", rt.construct(1, rt.unary("-", rt.swizzle(p, "x")), base="uint"), rt.i(2), 1, "uint"), rt.i(1), 1, "uint")), (rt.binary("*", rt.construct(1, rt.swizzle(p, "y"), base="uint"), rt.i(2), 1, "uint") if rt.binary(">=", rt.swizzle(p, "y"), rt.i(0)) else rt.binary("+", rt.binary("*", rt.construct(1, rt.unary("-", rt.swizzle(p, "y")), base="uint"), rt.i(2), 1, "uint"), rt.i(1), 1, "uint")), (rt.binary("*", rt.construct(1, rt.swizzle(p, "z"), base="uint"), rt.i(2), 1, "uint") if rt.binary(">=", rt.swizzle(p, "z"), rt.i(0)) else rt.binary("+", rt.binary("*", rt.construct(1, rt.unary("-", rt.swizzle(p, "z")), base="uint"), rt.i(2), 1, "uint"), rt.i(1), 1, "uint")), base="uint")
    def latticeHash__ivec3_int_int(p, seed, k):
        p = rt.copy(p, "int")
        f = foldIvec3__ivec3(rt.binary("+", p, rt.construct(3, seed, base="int"), 3, "int"))
        f = rt.assign_swizzle(f, "z", rt.binary("^", rt.swizzle(f, "z"), rt.binary("*", rt.construct(1, k, base="uint"), rt.i(2654435769), 1, "uint"), 1, "uint"))
        return nm_hash_to_unorm__uint(nm_hash_uvec3__uvec3(f))
    def grad3__ivec3_int(p, seed):
        p = rt.copy(p, "int")
        _g = rt.construct(3, rt.binary("-", rt.binary("*", latticeHash__ivec3_int_int(p, seed, rt.i(0)), rt.f(2.0), 1, "float"), rt.f(1.0), 1, "float"), rt.binary("-", rt.binary("*", latticeHash__ivec3_int_int(p, seed, rt.i(1)), rt.f(2.0), 1, "float"), rt.f(1.0), 1, "float"), rt.binary("-", rt.binary("*", latticeHash__ivec3_int_int(p, seed, rt.i(2)), rt.f(2.0), 1, "float"), rt.f(1.0), 1, "float"))
        return rt.normalize(_g)
    def quintic__float(t):
        return rt.f32(rt.f32(rt.f32(t * t) * t) * rt.fma32(t, rt.fma32(t, 6.0, -15.0), 10.0))
    def smoothlerp__float_float_float(x, a, b):
        return rt.fma32(quintic__float(x), rt.f32(b - a), a)
    def wrapZ__float(z):
        return rt.component_wise("mod", z, g.Z_PERIOD, width=1)
    def grid2D__vec2_vec2_float_float(st, cell, timeAngle, channelOffset):
        st = rt.copy(st, "float")
        cell = rt.copy(cell, "float")
        cellI = rt.binary("+", rt.construct(2, cell, base="int"), rt.construct(2, _u_seed, _u_seed, base="int"), 2, "int")
        phase = rt.fma32(channelOffset, g.TAU, timeAngle)
        angle = rt.fma32(nm_hash_to_unorm__uint(nm_hash_uvec3__uvec3(foldIvec3__ivec3(rt.construct(3, cellI, rt.i(1), base="int")))), g.TAU, phase)
        gradient = rt.construct(2, rt.metal_cos(angle), rt.metal_sin(angle))
        dist = rt.construct(2, rt.binary("-", st, cell, 2, 'float'))
        return rt.dot(gradient, dist)
    def noise2D__vec2_float_float(st, timeAngle, channelOffset):
        st = rt.copy(st, "float")
        cell = rt.component_wise("floor", st, width=2)
        f = rt.component_wise("fract", st, width=2)
        tl = grid2D__vec2_vec2_float_float(st, cell, timeAngle, channelOffset)
        tr = grid2D__vec2_vec2_float_float(st, rt.construct(2, rt.binary("+", rt.swizzle(cell, "x"), rt.f(1.0), 1, "float"), rt.swizzle(cell, "y")), timeAngle, channelOffset)
        bl = grid2D__vec2_vec2_float_float(st, rt.construct(2, rt.swizzle(cell, "x"), rt.binary("+", rt.swizzle(cell, "y"), rt.f(1.0), 1, "float")), timeAngle, channelOffset)
        br = grid2D__vec2_vec2_float_float(st, rt.construct(2, rt.binary("+", cell, rt.f(1.0), 2, 'float')), timeAngle, channelOffset)
        upper = smoothlerp__float_float_float(rt.swizzle(f, "x"), tl, tr)
        lower = smoothlerp__float_float_float(rt.swizzle(f, "x"), bl, br)
        val = smoothlerp__float_float_float(rt.swizzle(f, "y"), upper, lower)
        return val
    def noise3D__vec3(p):
        p = rt.copy(p, "float")
        i = rt.component_wise("floor", p, width=3)
        f = rt.component_wise("fract", p, width=3)
        u = rt.construct(3, quintic__float(rt.swizzle(f, "x")), quintic__float(rt.swizzle(f, "y")), quintic__float(rt.swizzle(f, "z")))
        iz0 = wrapZ__float(rt.swizzle(i, "z"))
        iz1 = wrapZ__float(rt.binary("+", rt.swizzle(i, "z"), rt.f(1.0), 1, "float"))
        cellA = rt.construct(3, rt.construct(1, rt.swizzle(i, "x"), base="int"), rt.construct(1, rt.swizzle(i, "y"), base="int"), rt.construct(1, iz0, base="int"), base="int")
        cellB = rt.construct(3, rt.construct(1, rt.swizzle(i, "x"), base="int"), rt.construct(1, rt.swizzle(i, "y"), base="int"), rt.construct(1, iz1, base="int"), base="int")
        n000 = rt.dot(grad3__ivec3_int(rt.binary("+", cellA, rt.construct(3, rt.i(0), rt.i(0), rt.i(0), base="int"), 3, "int"), _u_seed), rt.binary("-", f, rt.construct_raw(3, rt.construct(1, rt.i(0)), rt.construct(1, rt.i(0)), rt.construct(1, rt.i(0))), 3, 'float'))
        n100 = rt.dot(grad3__ivec3_int(rt.binary("+", cellA, rt.construct(3, rt.i(1), rt.i(0), rt.i(0), base="int"), 3, "int"), _u_seed), rt.binary("-", f, rt.construct_raw(3, rt.construct(1, rt.i(1)), rt.construct(1, rt.i(0)), rt.construct(1, rt.i(0))), 3, 'float'))
        n010 = rt.dot(grad3__ivec3_int(rt.binary("+", cellA, rt.construct(3, rt.i(0), rt.i(1), rt.i(0), base="int"), 3, "int"), _u_seed), rt.binary("-", f, rt.construct_raw(3, rt.construct(1, rt.i(0)), rt.construct(1, rt.i(1)), rt.construct(1, rt.i(0))), 3, 'float'))
        n110 = rt.dot(grad3__ivec3_int(rt.binary("+", cellA, rt.construct(3, rt.i(1), rt.i(1), rt.i(0), base="int"), 3, "int"), _u_seed), rt.binary("-", f, rt.construct_raw(3, rt.construct(1, rt.i(1)), rt.construct(1, rt.i(1)), rt.construct(1, rt.i(0))), 3, 'float'))
        n001 = rt.dot(grad3__ivec3_int(rt.binary("+", cellB, rt.construct(3, rt.i(0), rt.i(0), rt.i(0), base="int"), 3, "int"), _u_seed), rt.binary("-", f, rt.construct_raw(3, rt.construct(1, rt.i(0)), rt.construct(1, rt.i(0)), rt.construct(1, rt.i(1))), 3, 'float'))
        n101 = rt.dot(grad3__ivec3_int(rt.binary("+", cellB, rt.construct(3, rt.i(1), rt.i(0), rt.i(0), base="int"), 3, "int"), _u_seed), rt.binary("-", f, rt.construct_raw(3, rt.construct(1, rt.i(1)), rt.construct(1, rt.i(0)), rt.construct(1, rt.i(1))), 3, 'float'))
        n011 = rt.dot(grad3__ivec3_int(rt.binary("+", cellB, rt.construct(3, rt.i(0), rt.i(1), rt.i(0), base="int"), 3, "int"), _u_seed), rt.binary("-", f, rt.construct_raw(3, rt.construct(1, rt.i(0)), rt.construct(1, rt.i(1)), rt.construct(1, rt.i(1))), 3, 'float'))
        n111 = rt.dot(grad3__ivec3_int(rt.binary("+", cellB, rt.construct(3, rt.i(1), rt.i(1), rt.i(0), base="int"), 3, "int"), _u_seed), rt.binary("-", f, rt.construct_raw(3, rt.construct(1, rt.i(1)), rt.construct(1, rt.i(1)), rt.construct(1, rt.i(1))), 3, 'float'))
        nx00 = rt.component_wise("mix", n000, n100, rt.swizzle(u, "x"), width=1)
        nx10 = rt.component_wise("mix", n010, n110, rt.swizzle(u, "x"), width=1)
        nx01 = rt.component_wise("mix", n001, n101, rt.swizzle(u, "x"), width=1)
        nx11 = rt.component_wise("mix", n011, n111, rt.swizzle(u, "x"), width=1)
        nxy0 = rt.component_wise("mix", nx00, nx10, rt.swizzle(u, "y"), width=1)
        nxy1 = rt.component_wise("mix", nx01, nx11, rt.swizzle(u, "y"), width=1)
        return rt.component_wise("mix", nxy0, nxy1, rt.swizzle(u, "z"), width=1)
    def fbm2D__vec2_float_float_int(st, timeAngle, channelOffset, ridgedMode):
        st = rt.copy(st, "float")
        MAX_OCT = rt.i(8)
        amplitude = rt.f(0.5)
        frequency = rt.f(1.0)
        sum = rt.f(0.0)
        weightNormAcc = rt.f(0.0)
        oct = _u_octaves
        if rt.binary("<", oct, rt.i(1)):
            oct = rt.i(1)
        i = rt.i(0)
        _for0_first = True
        for _for0 in range(1048576):
            if not _for0_first:
                i = rt.binary("+", i, rt.i(1), 1, "int")
            _for0_first = False
            if not (rt.binary("<", i, MAX_OCT)):
                break
            if rt.binary(">=", i, oct):
                break
            ps = rt.construct(2, rt.binary("*", st, frequency, 2, 'float'))
            if rt.binary("==", ridgedMode, rt.i(1)):
                ((_vector_write_0_0 := rt.swizzle(rt.construct(2, rt.binary("+", rt.component_wise("floor", ps, width=2), rt.construct(2, rt.binary("-", rt.f(1.0), rt.component_wise("abs", rt.construct(2, rt.binary("-", rt.construct(2, rt.binary("*", rt.f(2.0), rt.component_wise("fract", ps, width=2), 2, 'float')), rt.f(1.0), 2, 'float')), width=2), 2, 'float')), 2, 'float')), "x")), (_vector_write_0_1 := rt.swizzle(rt.construct(2, rt.binary("+", rt.component_wise("floor", ps, width=2), rt.construct(2, rt.binary("-", rt.f(1.0), rt.component_wise("abs", rt.construct(2, rt.binary("-", rt.construct(2, rt.binary("*", rt.f(2.0), rt.component_wise("fract", ps, width=2), 2, 'float')), rt.f(1.0), 2, 'float')), width=2), 2, 'float')), 2, 'float')), "y")), ps.__setitem__(0, _vector_write_0_0), ps.__setitem__(1, _vector_write_0_1), ps)[-1]
            n = noise2D__vec2_float_float(ps, timeAngle, channelOffset)
            n = rt.component_wise("clamp", rt.binary("*", n, rt.f(1.5), 1, "float"), rt.unary("-", rt.f(1.0)), rt.f(1.0), width=1)
            n = rt.binary("*", rt.binary("+", n, rt.f(1.0), 1, "float"), rt.f(0.5), 1, "float")
            sum = rt.binary("+", sum, rt.binary("*", rt.binary("-", n, rt.f(0.5), 1, "float"), amplitude, 1, "float"), 1, "float")
            weightNormAcc = rt.binary("+", weightNormAcc, rt.binary("*", amplitude, amplitude, 1, "float"), 1, "float")
            frequency = rt.binary("*", frequency, rt.f(2.0), 1, "float")
            amplitude = rt.binary("*", amplitude, rt.f(0.5), 1, "float")
        return rt.component_wise("clamp", rt.binary("+", rt.f(0.5), rt.binary("/", sum, rt.component_wise("sqrt", rt.component_wise("max", weightNormAcc, rt.f(1e-12), width=1), width=1), 1, "float"), 1, "float"), rt.f(0.0), rt.f(1.0), width=1)
    def fbm3D__vec2_float_float_int(st, timeAngle, channelOffset, ridgedMode):
        st = rt.copy(st, "float")
        MAX_OCT = rt.i(8)
        amplitude = rt.f(0.5)
        frequency = rt.f(1.0)
        sum = rt.f(0.0)
        weightNormAcc = rt.f(0.0)
        oct = _u_octaves
        if rt.binary("<", oct, rt.i(1)):
            oct = rt.i(1)
        z = rt.binary("+", rt.binary("*", rt.binary("/", timeAngle, g.TAU, 1, "float"), g.Z_PERIOD, 1, "float"), channelOffset, 1, "float")
        i = rt.i(0)
        _for1_first = True
        for _for1 in range(1048576):
            if not _for1_first:
                i = rt.binary("+", i, rt.i(1), 1, "int")
            _for1_first = False
            if not (rt.binary("<", i, MAX_OCT)):
                break
            if rt.binary(">=", i, oct):
                break
            p = rt.construct(3, rt.binary("*", st, frequency, 2, 'float'), z)
            if rt.binary("==", ridgedMode, rt.i(1)):
                p = rt.assign_swizzle(p, "xy", rt.construct(2, rt.binary("+", rt.component_wise("floor", rt.swizzle(p, "xy"), width=2), rt.construct(2, rt.binary("-", rt.f(1.0), rt.component_wise("abs", rt.construct(2, rt.binary("-", rt.construct(2, rt.binary("*", rt.f(2.0), rt.component_wise("fract", rt.swizzle(p, "xy"), width=2), 2, 'float')), rt.f(1.0), 2, 'float')), width=2), 2, 'float')), 2, 'float')))
            n = noise3D__vec3(p)
            n = rt.component_wise("clamp", rt.binary("*", n, rt.f(1.5), 1, "float"), rt.unary("-", rt.f(1.0)), rt.f(1.0), width=1)
            n = rt.binary("*", rt.binary("+", n, rt.f(1.0), 1, "float"), rt.f(0.5), 1, "float")
            sum = rt.binary("+", sum, rt.binary("*", rt.binary("-", n, rt.f(0.5), 1, "float"), amplitude, 1, "float"), 1, "float")
            weightNormAcc = rt.binary("+", weightNormAcc, rt.binary("*", amplitude, amplitude, 1, "float"), 1, "float")
            frequency = rt.binary("*", frequency, rt.f(2.0), 1, "float")
            amplitude = rt.binary("*", amplitude, rt.f(0.5), 1, "float")
        return rt.component_wise("clamp", rt.binary("+", rt.f(0.5), rt.binary("/", sum, rt.component_wise("sqrt", rt.component_wise("max", weightNormAcc, rt.f(1e-12), width=1), width=1), 1, "float"), 1, "float"), rt.f(0.0), rt.f(1.0), width=1)
    def warpNoise2D__vec2_float(p, timeAngle):
        p = rt.copy(p, "float")
        return noise2D__vec2_float_float(p, timeAngle, rt.f(0.0))
    def domainWarp2D__vec2_float_int_float_float(st, timeAngle, iterations, wScale, wIntensity):
        st = rt.copy(st, "float")
        wFreq = rt.component_wise("max", rt.f(0.1), rt.binary("/", rt.f(100.0), rt.component_wise("max", wScale, rt.f(0.01), width=1), 1, "float"), width=1)
        disp = rt.binary("*", wIntensity, rt.f(0.02), 1, "float")
        p = rt.copy_decl(st, "float")
        i = rt.i(0)
        _for2_first = True
        for _for2 in range(1048576):
            if not _for2_first:
                i = rt.binary("+", i, rt.i(1), 1, "int")
            _for2_first = False
            if not (rt.binary("<", i, rt.i(4))):
                break
            if rt.binary(">=", i, iterations):
                break
            fi = rt.construct(1, i)
            nx = warpNoise2D__vec2_float(rt.construct(2, rt.binary("+", rt.binary("*", p, wFreq, 2, 'float'), rt.construct_raw(2, rt.binary("+", rt.binary("*", fi, rt.f(5.2), 1, "float"), rt.f(1.7), 1, "float"), rt.binary("+", rt.binary("*", fi, rt.f(1.3), 1, "float"), rt.f(13.7), 1, "float")), 2, 'float')), timeAngle)
            ny = warpNoise2D__vec2_float(rt.construct(2, rt.binary("+", rt.binary("*", p, wFreq, 2, 'float'), rt.construct_raw(2, rt.binary("+", rt.binary("*", fi, rt.f(2.8), 1, "float"), rt.f(7.3), 1, "float"), rt.binary("+", rt.binary("*", fi, rt.f(4.1), 1, "float"), rt.f(3.9), 1, "float")), 2, 'float')), timeAngle)
            p[:] = rt.binary("+", p, rt.binary("*", rt.construct_raw(2, nx, ny), disp, 2, 'float'), 2, "float")
        return p
    def warpNoise3D__vec2_float(p, z):
        p = rt.copy(p, "float")
        return noise3D__vec3(rt.construct(3, p, z))
    def domainWarp3D__vec2_float_int_float_float(st, z, iterations, wScale, wIntensity):
        st = rt.copy(st, "float")
        wFreq = rt.component_wise("max", rt.f(0.1), rt.binary("/", rt.f(100.0), rt.component_wise("max", wScale, rt.f(0.01), width=1), 1, "float"), width=1)
        disp = rt.binary("*", wIntensity, rt.f(0.02), 1, "float")
        p = rt.copy_decl(st, "float")
        i = rt.i(0)
        _for3_first = True
        for _for3 in range(1048576):
            if not _for3_first:
                i = rt.binary("+", i, rt.i(1), 1, "int")
            _for3_first = False
            if not (rt.binary("<", i, rt.i(4))):
                break
            if rt.binary(">=", i, iterations):
                break
            fi = rt.construct(1, i)
            nx = warpNoise3D__vec2_float(rt.construct(2, rt.binary("+", rt.binary("*", p, wFreq, 2, 'float'), rt.construct_raw(2, rt.binary("+", rt.binary("*", fi, rt.f(5.2), 1, "float"), rt.f(1.7), 1, "float"), rt.binary("+", rt.binary("*", fi, rt.f(1.3), 1, "float"), rt.f(13.7), 1, "float")), 2, 'float')), z)
            ny = warpNoise3D__vec2_float(rt.construct(2, rt.binary("+", rt.binary("*", p, wFreq, 2, 'float'), rt.construct_raw(2, rt.binary("+", rt.binary("*", fi, rt.f(2.8), 1, "float"), rt.f(7.3), 1, "float"), rt.binary("+", rt.binary("*", fi, rt.f(4.1), 1, "float"), rt.f(3.9), 1, "float")), 2, 'float')), z)
            p[:] = rt.binary("+", p, rt.binary("*", rt.construct_raw(2, nx, ny), disp, 2, 'float'), 2, "float")
        return p
    def main__void():
        globalCoord = rt.construct(2, rt.binary("+", rt.swizzle(ctx.frag_coord, "xy"), _u_tileOffset, 2, 'float'))
        res = rt.copy_decl(_u_fullResolution, "float")
        if rt.binary("<", rt.swizzle(res, "x"), rt.f(1.0)):
            (res.__setitem__(0, rt.f(1024.0)), res.__setitem__(1, rt.f(1024.0)), res)[-1]
        st = rt.construct(2, rt.fdiv(rt.binary("+", rt.swizzle(ctx.frag_coord, "xy"), _u_tileOffset, 2, 'float'), res, 2))
        st[:] = rt.binary("-", st, rt.f(0.5), 2, "float")
        st = rt.assign_swizzle(st, "x", rt.binary("*", rt.swizzle(st, "x"), _u_aspect, 1, "float"))
        freq = rt.component_wise("max", rt.f(0.1), rt.fdiv(rt.f(100.0), rt.component_wise("max", _u_scale, rt.f(0.01), width=1), 1), width=1)
        st[:] = rt.binary("*", st, freq, 2, "float")
        st[:] = rt.binary("+", st, rt.f(1000.0), 2, "float")
        timeAngle = rt.f32(rt.f32(_u_time * _u_speed) * g.TAU)
        zWarp = rt.f(0.0)
        if rt.binary("==", _u_DIMENSIONS, rt.i(2)):
            if rt.binary(">", _u_warpIterations, rt.i(0)):
                st[:] = domainWarp2D__vec2_float_int_float_float(st, timeAngle, _u_warpIterations, _u_warpScale, _u_warpIntensity)
        else:
            zWarp = rt.binary("*", rt.binary("/", timeAngle, g.TAU, 1, "float"), g.Z_PERIOD, 1, "float")
            if rt.binary(">", _u_warpIterations, rt.i(0)):
                st[:] = domainWarp3D__vec2_float_int_float_float(st, zWarp, _u_warpIterations, _u_warpScale, _u_warpIntensity)
        r = rt.f(0.0)
        _g = rt.f(0.0)
        b = rt.f(0.0)
        if rt.binary("==", _u_DIMENSIONS, rt.i(2)):
            r = fbm2D__vec2_float_float_int(st, timeAngle, rt.f(0.0), _u_ridges)
            _g = fbm2D__vec2_float_float_int(st, timeAngle, rt.f(0.333), _u_ridges)
            b = fbm2D__vec2_float_float_int(st, timeAngle, rt.f(0.667), _u_ridges)
        else:
            r = fbm3D__vec2_float_float_int(st, timeAngle, rt.f(0.0), _u_ridges)
            _g = fbm3D__vec2_float_float_int(st, timeAngle, rt.f(1.33), _u_ridges)
            b = fbm3D__vec2_float_float_int(st, timeAngle, rt.f(2.67), _u_ridges)
        col = rt.construct(3, 0.0)
        if rt.binary("==", _u_colorMode, rt.i(0)):
            col[:] = rt.construct(3, r)
        else:
            (col.__setitem__(0, r), col.__setitem__(1, _g), col.__setitem__(2, b), col)[-1]
        g.fragColor[:] = rt.construct(4, col, rt.f(1.0))
    main__void()
    _c = g.fragColor
    out[0] = rt.f32(_c[0]); out[1] = rt.f32(_c[1]); out[2] = rt.f32(_c[2]); out[3] = rt.f32(_c[3])
run_pixel.output_names = ('fragColor',)
