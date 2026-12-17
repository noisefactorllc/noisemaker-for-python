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
    _u_gradientType = U.get("gradientType", 0)
    _u_rotation = U.get("rotation", rt.f(0.0))
    _u_repeat = U.get("repeat", 0)
    _u_colorCount = U.get("colorCount", 0)
    _u_color1 = U.get("color1", rt.construct(3, 0.0))
    _u_color2 = U.get("color2", rt.construct(3, 0.0))
    _u_color3 = U.get("color3", rt.construct(3, 0.0))
    _u_color4 = U.get("color4", rt.construct(3, 0.0))
    _u_seed = U.get("seed", 0)
    _u_time = U.get("time", rt.f(0.0))
    _u_speed = U.get("speed", rt.f(0.0))
    g.fragColor = rt.construct(4, 0.0)
    def rotate2D__vec2_float(st, angle):
        st = rt.copy(st, "float")
        aspectRatio = rt.fdiv(rt.swizzle(_u_fullResolution, "x"), rt.swizzle(_u_fullResolution, "y"), 1)
        st = rt.assign_swizzle(st, "x", rt.binary("*", rt.swizzle(st, "x"), aspectRatio, 1, "float"))
        st[:] = rt.binary("-", st, rt.construct(2, rt.binary("*", aspectRatio, rt.f(0.5), 1, "float"), rt.f(0.5)), 2, "float")
        c = rt.component_wise("cos", angle, width=1)
        s = rt.component_wise("sin", angle, width=1)
        cpu_matrix_assignment_0 = rt.construct(2, rt.matrix_mult(rt.construct(4, c, rt.unary("-", s), s, c), st, 2))
        st[:] = cpu_matrix_assignment_0
        st[:] = rt.binary("+", st, rt.construct(2, rt.binary("*", aspectRatio, rt.f(0.5), 1, "float"), rt.f(0.5)), 2, "float")
        st = rt.assign_swizzle(st, "x", rt.binary("/", rt.swizzle(st, "x"), aspectRatio, 1, "float"))
        return st
    def getColor__int(idx):
        if rt.binary("==", idx, rt.i(0)):
            return _u_color1
        if rt.binary("==", idx, rt.i(1)):
            return _u_color2
        if rt.binary("==", idx, rt.i(2)):
            return _u_color3
        return _u_color4
    def blendColors__float(t):
        t = rt.component_wise("fract", t, width=1)
        segment = rt.binary("*", t, rt.construct(1, _u_colorCount), 1, "float")
        idx = rt.construct(1, rt.component_wise("floor", segment, width=1), base="int")
        localT = rt.component_wise("fract", segment, width=1)
        next = rt.binary("+", idx, rt.i(1), 1, "int")
        if rt.binary(">=", next, _u_colorCount):
            next = rt.i(0)
        return rt.component_wise("mix", getColor__int(idx), getColor__int(next), localT, width=3)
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
    def hash2D__ivec2(p):
        p = rt.copy(p, "int")
        return rt.swizzle(prng_i32__ivec3(rt.construct(3, p, _u_seed, base="int")), "x")
    def valueNoise__vec2(p):
        p = rt.copy(p, "float")
        i = rt.component_wise("floor", p, width=2)
        f = rt.component_wise("fract", p, width=2)
        u = rt.construct(2, rt.binary("*", rt.binary("*", f, f, 2, 'float'), rt.binary("-", rt.f(3.0), rt.binary("*", rt.f(2.0), f, 2, 'float'), 2, 'float'), 2, 'float'))
        a = hash2D__ivec2(rt.construct(2, i, base="int"))
        b = hash2D__ivec2(rt.binary("+", rt.construct(2, i, base="int"), rt.construct(2, rt.i(1), rt.i(0), base="int"), 2, "int"))
        c = hash2D__ivec2(rt.binary("+", rt.construct(2, i, base="int"), rt.construct(2, rt.i(0), rt.i(1), base="int"), 2, "int"))
        d = hash2D__ivec2(rt.binary("+", rt.construct(2, i, base="int"), rt.construct(2, rt.i(1), rt.i(1), base="int"), 2, "int"))
        return rt.component_wise("mix", rt.component_wise("mix", a, b, rt.swizzle(u, "x"), width=1), rt.component_wise("mix", c, d, rt.swizzle(u, "x"), width=1), rt.swizzle(u, "y"), width=1)
    def fbmNoise__vec2(p):
        p = rt.copy(p, "float")
        sum = rt.f(0.0)
        amp = rt.f(0.5)
        freq = rt.f(1.0)
        maxVal = rt.f(0.0)
        i = rt.i(0)
        _for0_first = True
        for _for0 in range(1048576):
            if not _for0_first:
                i = rt.binary("+", i, rt.i(1), 1, "int")
            _for0_first = False
            if not (rt.binary("<", i, rt.i(4))):
                break
            sum = rt.binary("+", sum, rt.binary("*", valueNoise__vec2(rt.construct(2, rt.binary("*", p, freq, 2, 'float'))), amp, 1, "float"), 1, "float")
            maxVal = rt.binary("+", maxVal, amp, 1, "float")
            freq = rt.binary("*", freq, rt.f(2.0), 1, "float")
            amp = rt.binary("*", amp, rt.f(0.5), 1, "float")
        return rt.binary("/", sum, maxVal, 1, "float")
    def main__void():
        globalCoord = rt.construct(2, rt.binary("+", rt.swizzle(ctx.frag_coord, "xy"), _u_tileOffset, 2, 'float'))
        st = rt.construct(2, rt.fdiv(globalCoord, _u_fullResolution, 2))
        aspectRatio = rt.fdiv(rt.swizzle(_u_fullResolution, "x"), rt.swizzle(_u_fullResolution, "y"), 1)
        angle = rt.binary("/", rt.binary("*", rt.unary("-", _u_rotation), rt.f(3.14159265359), 1, "float"), rt.f(180.0), 1, "float")
        rotatedSt = rotate2D__vec2_float(st, angle)
        centered = rt.construct(2, rt.binary("-", st, rt.f(0.5), 2, 'float'))
        centered = rt.assign_swizzle(centered, "x", rt.binary("*", rt.swizzle(centered, "x"), aspectRatio, 1, "float"))
        rotatedCentered = rt.copy_decl(centered, "float")
        c = rt.component_wise("cos", angle, width=1)
        s = rt.component_wise("sin", angle, width=1)
        rotatedCentered[:] = rt.matrix_mult(rt.construct(4, c, rt.unary("-", s), s, c), centered, 2)
        color = rt.construct(3, 0.0)
        t = rt.f(0.0)
        timeOffset = rt.binary("*", _u_time, _u_speed, 1, "float")
        a = rt.f(0.0)
        cornerSt = rt.construct(2, 0.0)
        cTL = rt.construct(3, 0.0)
        cTR = rt.construct(3, 0.0)
        cBL = rt.construct(3, 0.0)
        cBR = rt.construct(3, 0.0)
        top = rt.construct(3, 0.0)
        bottom = rt.construct(3, 0.0)
        noiseSt = rt.construct(2, 0.0)
        rotatedPoint = rt.construct(2, 0.0)
        dist = rt.f(0.0)
        if rt.binary("==", _u_gradientType, rt.i(0)):
            a = rt.component_wise("atan", rt.swizzle(rotatedCentered, "y"), rt.swizzle(rotatedCentered, "x"), width=1)
            t = rt.binary("/", rt.binary("+", a, rt.f(3.14159265359), 1, "float"), rt.f(6.28318530718), 1, "float")
            t = rt.component_wise("fract", rt.binary("+", rt.binary("*", t, rt.construct(1, _u_repeat), 1, "float"), timeOffset, 1, "float"), width=1)
            color[:] = blendColors__float(t)
        else:
            if rt.binary("==", _u_gradientType, rt.i(1)):
                t = rt.binary("+", rt.component_wise("abs", rt.swizzle(rotatedCentered, "x"), width=1), rt.component_wise("abs", rt.swizzle(rotatedCentered, "y"), width=1), 1, "float")
                t = rt.component_wise("fract", rt.binary("+", rt.binary("*", t, rt.construct(1, _u_repeat), 1, "float"), timeOffset, 1, "float"), width=1)
                color[:] = blendColors__float(t)
            else:
                if rt.binary("==", _u_gradientType, rt.i(2)):
                    cornerSt = rotate2D__vec2_float(st, angle)
                    cTL = rt.copy_decl(_u_color1, "float")
                    cTR = rt.construct(3, (_u_color2 if rt.binary(">=", _u_colorCount, rt.i(3)) else _u_color1))
                    cBL = rt.construct(3, (_u_color3 if rt.binary(">=", _u_colorCount, rt.i(3)) else _u_color2))
                    cBR = rt.construct(3, (_u_color4 if rt.binary(">=", _u_colorCount, rt.i(4)) else cBL))
                    top = rt.component_wise("mix", cTL, cTR, rt.swizzle(cornerSt, "x"), width=3)
                    bottom = rt.component_wise("mix", cBL, cBR, rt.swizzle(cornerSt, "x"), width=3)
                    color[:] = rt.component_wise("mix", bottom, top, rt.swizzle(cornerSt, "y"), width=3)
                else:
                    if rt.binary("==", _u_gradientType, rt.i(3)):
                        t = rt.swizzle(rotatedSt, "y")
                        t = rt.component_wise("fract", rt.binary("+", rt.binary("*", t, rt.construct(1, _u_repeat), 1, "float"), timeOffset, 1, "float"), width=1)
                        color[:] = blendColors__float(t)
                    else:
                        if rt.binary("==", _u_gradientType, rt.i(4)):
                            noiseSt = rt.construct(2, rt.binary("*", rotatedCentered, rt.f(4.0), 2, 'float'))
                            t = fbmNoise__vec2(noiseSt)
                            t = rt.component_wise("fract", rt.binary("+", rt.binary("*", t, rt.construct(1, _u_repeat), 1, "float"), timeOffset, 1, "float"), width=1)
                            color[:] = blendColors__float(t)
                        else:
                            if rt.binary("==", _u_gradientType, rt.i(5)):
                                rotatedPoint = rt.construct(2, rt.matrix_mult(rt.construct(4, c, rt.unary("-", s), s, c), centered, 2))
                                dist = rt.binary("*", rt.length(rotatedPoint), rt.f(2.0), 1, "float")
                                t = dist
                                t = rt.component_wise("fract", rt.binary("+", rt.binary("*", t, rt.construct(1, _u_repeat), 1, "float"), timeOffset, 1, "float"), width=1)
                                color[:] = blendColors__float(t)
                            else:
                                if rt.binary("==", _u_gradientType, rt.i(6)):
                                    a = rt.component_wise("atan", rt.swizzle(rotatedCentered, "y"), rt.swizzle(rotatedCentered, "x"), width=1)
                                    dist = rt.length(centered)
                                    t = rt.component_wise("fract", rt.binary("+", rt.binary("/", a, rt.f(6.28318530718), 1, "float"), rt.binary("*", dist, rt.f(2.0), 1, "float"), 1, "float"), width=1)
                                    t = rt.component_wise("fract", rt.binary("+", rt.binary("*", t, rt.construct(1, _u_repeat), 1, "float"), timeOffset, 1, "float"), width=1)
                                    color[:] = blendColors__float(t)
        g.fragColor[:] = rt.construct(4, color, rt.f(1.0))
    main__void()
    _c = g.fragColor
    out[0] = rt.f32(_c[0]); out[1] = rt.f32(_c[1]); out[2] = rt.f32(_c[2]); out[3] = rt.f32(_c[3])
run_pixel.output_names = ('fragColor',)
