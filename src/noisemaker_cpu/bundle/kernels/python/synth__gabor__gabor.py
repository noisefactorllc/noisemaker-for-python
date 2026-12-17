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
    _u_time = U.get("time", rt.f(0.0))
    _u_seed = U.get("seed", rt.f(0.0))
    _u_scale = U.get("scale", rt.f(0.0))
    _u_orientation = U.get("orientation", rt.f(0.0))
    _u_bandwidth = U.get("bandwidth", rt.f(0.0))
    _u_isotropy = U.get("isotropy", rt.f(0.0))
    _u_density = U.get("density", rt.f(0.0))
    _u_octaves = U.get("octaves", rt.f(0.0))
    _u_speed = U.get("speed", rt.f(0.0))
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
    def prng_i32__ivec3(p):
        p = rt.copy(p, "int")
        folded = rt.construct(3, (rt.binary("*", rt.construct(1, rt.swizzle(p, "x"), base="uint"), rt.i(2), 1, "uint") if rt.binary(">=", rt.swizzle(p, "x"), rt.i(0)) else rt.binary("+", rt.binary("*", rt.construct(1, rt.unary("-", rt.swizzle(p, "x")), base="uint"), rt.i(2), 1, "uint"), rt.i(1), 1, "uint")), (rt.binary("*", rt.construct(1, rt.swizzle(p, "y"), base="uint"), rt.i(2), 1, "uint") if rt.binary(">=", rt.swizzle(p, "y"), rt.i(0)) else rt.binary("+", rt.binary("*", rt.construct(1, rt.unary("-", rt.swizzle(p, "y")), base="uint"), rt.i(2), 1, "uint"), rt.i(1), 1, "uint")), (rt.binary("*", rt.construct(1, rt.swizzle(p, "z"), base="uint"), rt.i(2), 1, "uint") if rt.binary(">=", rt.swizzle(p, "z"), rt.i(0)) else rt.binary("+", rt.binary("*", rt.construct(1, rt.unary("-", rt.swizzle(p, "z")), base="uint"), rt.i(2), 1, "uint"), rt.i(1), 1, "uint")), base="uint")
        return rt.construct(3, rt.binary("/", rt.construct(3, nm_pcg3d__uvec3(folded)), rt.construct(1, rt.i(4294967295)), 3, 'float'))
    def map__float_float_float_float_float(value, inMin, inMax, outMin, outMax):
        return rt.binary("+", outMin, rt.binary("/", rt.binary("*", rt.binary("-", outMax, outMin, 1, "float"), rt.binary("-", value, inMin, 1, "float"), 1, "float"), rt.binary("-", inMax, inMin, 1, "float"), 1, "float"), 1, "float")
    def gaborNoise__vec2_float_float_float_float_int_float_int(st, freq, sigma, baseAngle, iso, impulses, t, seedO):
        st = rt.copy(st, "float")
        cell = rt.component_wise("floor", st, width=2)
        frac = rt.component_wise("fract", st, width=2)
        cellI = rt.construct(2, cell, base="int")
        sum = rt.f(0.0)
        dy = rt.unary("-", rt.i(1))
        _for0_first = True
        for _for0 in range(1048576):
            if not _for0_first:
                dy = rt.binary("+", dy, rt.i(1), 1, "int")
            _for0_first = False
            if not (rt.binary("<=", dy, rt.i(1))):
                break
            dx = rt.unary("-", rt.i(1))
            _for1_first = True
            for _for1 in range(1048576):
                if not _for1_first:
                    dx = rt.binary("+", dx, rt.i(1), 1, "int")
                _for1_first = False
                if not (rt.binary("<=", dx, rt.i(1))):
                    break
                neighbor = rt.construct(2, rt.construct(1, dx), rt.construct(1, dy))
                cellId = rt.binary("+", cellI, rt.construct(2, dx, dy, base="int"), 2, "int")
                k = rt.i(0)
                _for2_first = True
                for _for2 in range(1048576):
                    if not _for2_first:
                        k = rt.binary("+", k, rt.i(1), 1, "int")
                    _for2_first = False
                    if not (rt.binary("<", k, rt.i(8))):
                        break
                    if rt.binary(">=", k, impulses):
                        break
                    r1 = prng_i32__ivec3(rt.construct(3, cellId, rt.binary("+", seedO, rt.binary("*", k, rt.i(7), 1, "int"), 1, "int"), base="int"))
                    r2 = prng_i32__ivec3(rt.construct(3, rt.binary("+", seedO, rt.binary("*", k, rt.i(13), 1, "int"), 1, "int"), cellId, base="int"))
                    impulsePos = rt.swizzle(r1, "xy")
                    impulsePos[:] = rt.binary("+", impulsePos, rt.binary("*", rt.construct_raw(2, rt.component_wise("sin", rt.binary("+", t, rt.binary("*", rt.swizzle(r2, "x"), rt.f(6.28318530718), 1, "float"), 1, "float"), width=1), rt.component_wise("cos", rt.binary("+", t, rt.binary("*", rt.swizzle(r2, "y"), rt.f(6.28318530718), 1, "float"), 1, "float"), width=1)), rt.f(0.15), 2, 'float'), 2, "float")
                    delta = rt.construct(2, rt.binary("-", rt.binary("+", neighbor, impulsePos, 2, 'float'), frac, 2, 'float'))
                    angle = rt.component_wise("mix", baseAngle, rt.binary("*", rt.swizzle(r2, "z"), rt.f(6.28318530718), 1, "float"), iso, width=1)
                    dir = rt.construct(2, rt.component_wise("cos", angle, width=1), rt.component_wise("sin", angle, width=1))
                    weight = (rt.unary("-", rt.f(1.0)) if rt.binary("<", rt.swizzle(r1, "z"), rt.f(0.5)) else rt.f(1.0))
                    envelope = rt.component_wise("exp", rt.binary("/", rt.unary("-", rt.dot(delta, delta)), rt.binary("*", rt.binary("*", rt.f(2.0), sigma, 1, "float"), sigma, 1, "float"), 1, "float"), width=1)
                    phase = rt.binary("*", rt.binary("*", rt.f(6.28318530718), freq, 1, "float"), rt.dot(dir, delta), 1, "float")
                    sum = rt.binary("+", sum, rt.binary("*", rt.binary("*", weight, envelope, 1, "float"), rt.component_wise("cos", phase, width=1), 1, "float"), 1, "float")
        return sum
    def main__void():
        globalCoord = rt.construct(2, rt.binary("+", rt.swizzle(ctx.frag_coord, "xy"), _u_tileOffset, 2, 'float'))
        st = rt.construct(2, rt.fdiv(globalCoord, rt.swizzle(_u_fullResolution, "y"), 2))
        freq = map__float_float_float_float_float(_u_scale, rt.f(1.0), rt.f(100.0), rt.f(20.0), rt.f(1.0))
        sigma = map__float_float_float_float_float(_u_bandwidth, rt.f(1.0), rt.f(100.0), rt.f(0.05), rt.f(0.35))
        baseAngle = rt.binary("/", rt.binary("*", _u_orientation, rt.f(3.14159265359), 1, "float"), rt.f(180.0), 1, "float")
        iso = rt.binary("/", _u_isotropy, rt.f(100.0), 1, "float")
        impulses = rt.construct(1, _u_density, base="int")
        oct = rt.construct(1, _u_octaves, base="int")
        seedI = rt.construct(1, _u_seed, base="int")
        spd = rt.component_wise("floor", _u_speed, width=1)
        t = rt.binary("*", rt.binary("*", _u_time, rt.f(6.28318530718), 1, "float"), spd, 1, "float")
        p = rt.construct(2, rt.binary("*", st, freq, 2, 'float'))
        value = rt.f(0.0)
        weightNormAcc = rt.f(0.0)
        amplitude = rt.f(1.0)
        pOct = rt.copy_decl(p, "float")
        i = rt.i(0)
        _for3_first = True
        for _for3 in range(1048576):
            if not _for3_first:
                i = rt.binary("+", i, rt.i(1), 1, "int")
            _for3_first = False
            if not (rt.binary("<", i, rt.i(5))):
                break
            if rt.binary(">=", i, oct):
                break
            octFreq = rt.binary("+", rt.f(1.0), rt.binary("*", rt.construct(1, i), rt.f(0.5), 1, "float"), 1, "float")
            octSigma = rt.binary("/", sigma, rt.binary("+", rt.f(1.0), rt.binary("*", rt.construct(1, i), rt.f(0.5), 1, "float"), 1, "float"), 1, "float")
            fi = rt.construct(1, i)
            value = rt.binary("+", value, rt.binary("*", amplitude, gaborNoise__vec2_float_float_float_float_int_float_int(pOct, octFreq, octSigma, baseAngle, iso, impulses, rt.binary("+", t, rt.binary("*", fi, rt.f(3.7), 1, "float"), 1, "float"), rt.binary("+", seedI, rt.binary("*", i, rt.i(17), 1, "int"), 1, "int")), 1, "float"), 1, "float")
            weightNormAcc = rt.binary("+", weightNormAcc, rt.binary("*", amplitude, amplitude, 1, "float"), 1, "float")
            amplitude = rt.binary("*", amplitude, rt.f(0.5), 1, "float")
            pOct[:] = rt.binary("*", pOct, rt.f(2.0), 2, "float")
        value = rt.binary("/", value, rt.component_wise("sqrt", rt.component_wise("max", weightNormAcc, rt.f(1e-12), width=1), width=1), 1, "float")
        n = rt.binary("/", rt.f(1.0), rt.binary("+", rt.f(1.0), rt.component_wise("exp", rt.binary("*", rt.unary("-", value), rt.f(3.0), 1, "float"), width=1), 1, "float"), 1, "float")
        g.fragColor[:] = rt.construct(4, rt.construct(3, n), rt.f(1.0))
    main__void()
    _c = g.fragColor
    out[0] = rt.f32(_c[0]); out[1] = rt.f32(_c[1]); out[2] = rt.f32(_c[2]); out[3] = rt.f32(_c[3])
run_pixel.output_names = ('fragColor',)
