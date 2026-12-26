def run_pixel(ctx, out):
    rt = ctx.rt
    U = ctx.uniforms
    T = ctx.textures
    class _G:
        pass
    g = _G()
    _u_time = U.get("time", rt.f(0.0))
    _u_deltaTime = U.get("deltaTime", rt.f(0.0))
    _u_bufTex = T["bufTex"]
    _u_seedTex = T["seedTex"]
    _u_resolution = U.get("resolution", rt.construct(2, 0.0))
    _u_speed = U.get("speed", rt.f(0.0))
    _u_weight = U.get("weight", rt.f(0.0))
    _u_seed = U.get("seed", 0)
    _u_resetState = U.get("resetState", False)
    _u_n1v1 = U.get("n1v1", rt.f(0.0))
    _u_n1v2 = U.get("n1v2", rt.f(0.0))
    _u_n1v3 = U.get("n1v3", rt.f(0.0))
    _u_n1v4 = U.get("n1v4", rt.f(0.0))
    _u_n2v1 = U.get("n2v1", rt.f(0.0))
    _u_n2v2 = U.get("n2v2", rt.f(0.0))
    _u_n1r1 = U.get("n1r1", rt.f(0.0))
    _u_n1r2 = U.get("n1r2", rt.f(0.0))
    _u_n1r3 = U.get("n1r3", rt.f(0.0))
    _u_n1r4 = U.get("n1r4", rt.f(0.0))
    _u_n2r1 = U.get("n2r1", rt.f(0.0))
    _u_n2r2 = U.get("n2r2", rt.f(0.0))
    g.fragColor = rt.construct(4, 0.0)
    def map__float_float_float_float_float(value, inMin, inMax, outMin, outMax):
        return rt.binary("+", outMin, rt.binary("/", rt.binary("*", rt.binary("-", outMax, outMin, 1, "float"), rt.binary("-", value, inMin, 1, "float"), 1, "float"), rt.binary("-", inMax, inMin, 1, "float"), 1, "float"), 1, "float")
    def lum__vec3(color):
        color = rt.copy(color, "float")
        return rt.binary("+", rt.binary("+", rt.binary("*", rt.f(0.2126), rt.swizzle(color, "r"), 1, "float"), rt.binary("*", rt.f(0.7152), rt.swizzle(color, "g"), 1, "float"), 1, "float"), rt.binary("*", rt.f(0.0722), rt.swizzle(color, "b"), 1, "float"), 1, "float")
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
    def neighborsAvgCircle__vec2_vec2(uv, texelSize):
        uv = rt.copy(uv, "float")
        texelSize = rt.copy(texelSize, "float")
        avg = rt.f(0.0)
        total = rt.f(0.0)
        y = rt.unary("-", rt.i(3))
        _for0_first = True
        for _for0 in range(1048576):
            if not _for0_first:
                y = rt.binary("+", y, rt.i(1), 1, "int")
            _for0_first = False
            if not (rt.binary("<=", y, rt.i(3))):
                break
            x = rt.unary("-", rt.i(3))
            _for1_first = True
            for _for1 in range(1048576):
                if not _for1_first:
                    x = rt.binary("+", x, rt.i(1), 1, "int")
                _for1_first = False
                if not (rt.binary("<=", x, rt.i(3))):
                    break
                if (bool(rt.binary("==", x, rt.i(0))) and bool(rt.binary("==", y, rt.i(0)))):
                    continue
                if (bool(rt.binary("==", rt.component_wise("abs", x, width=1), rt.i(3))) and bool(rt.binary(">", rt.component_wise("abs", y, width=1), rt.i(1)))):
                    continue
                if (bool(rt.binary("==", rt.component_wise("abs", y, width=1), rt.i(3))) and bool(rt.binary(">", rt.component_wise("abs", x, width=1), rt.i(1)))):
                    continue
                offset = rt.construct(2, rt.binary("*", rt.construct_raw(2, rt.construct(1, x), rt.construct(1, y)), texelSize, 2, 'float'))
                n = rt.swizzle(rt.texture(_u_bufTex, rt.binary("+", uv, offset, 2, 'float')), "r")
                total = rt.binary("+", total, n, 1, "float")
        avg = rt.binary("/", total, rt.f(36.0), 1, "float")
        return avg
    def neighborsAvgRing__vec2_vec2(uv, texelSize):
        uv = rt.copy(uv, "float")
        texelSize = rt.copy(texelSize, "float")
        avg = rt.f(0.0)
        total = rt.f(0.0)
        y = rt.unary("-", rt.i(7))
        _for2_first = True
        for _for2 in range(1048576):
            if not _for2_first:
                y = rt.binary("+", y, rt.i(1), 1, "int")
            _for2_first = False
            if not (rt.binary("<=", y, rt.i(7))):
                break
            x = rt.unary("-", rt.i(7))
            _for3_first = True
            for _for3 in range(1048576):
                if not _for3_first:
                    x = rt.binary("+", x, rt.i(1), 1, "int")
                _for3_first = False
                if not (rt.binary("<=", x, rt.i(7))):
                    break
                if (bool(rt.binary("<=", rt.component_wise("abs", x, width=1), rt.i(3))) and bool(rt.binary("<=", rt.component_wise("abs", y, width=1), rt.i(3)))):
                    continue
                if (bool(rt.binary("==", rt.component_wise("abs", x, width=1), rt.i(4))) and bool(rt.binary("<=", rt.component_wise("abs", y, width=1), rt.i(2)))):
                    continue
                if (bool(rt.binary("==", rt.component_wise("abs", y, width=1), rt.i(4))) and bool(rt.binary("<=", rt.component_wise("abs", x, width=1), rt.i(2)))):
                    continue
                if (bool(rt.binary("==", rt.component_wise("abs", x, width=1), rt.i(7))) and bool(rt.binary(">", rt.component_wise("abs", y, width=1), rt.i(2)))):
                    continue
                if (bool(rt.binary("==", rt.component_wise("abs", x, width=1), rt.i(6))) and bool(rt.binary(">", rt.component_wise("abs", y, width=1), rt.i(4)))):
                    continue
                if (bool(rt.binary("==", rt.component_wise("abs", x, width=1), rt.i(5))) and bool(rt.binary(">", rt.component_wise("abs", y, width=1), rt.i(5)))):
                    continue
                if (bool(rt.binary(">", rt.component_wise("abs", x, width=1), rt.i(2))) and bool(rt.binary(">", rt.component_wise("abs", y, width=1), rt.i(6)))):
                    continue
                offset = rt.construct(2, rt.binary("*", rt.construct_raw(2, rt.construct(1, x), rt.construct(1, y)), texelSize, 2, 'float'))
                n = rt.swizzle(rt.texture(_u_bufTex, rt.binary("+", uv, offset, 2, 'float')), "r")
                total = rt.binary("+", total, n, 1, "float")
        avg = rt.binary("/", total, rt.f(108.0), 1, "float")
        return avg
    def getState__float_float_float(avg1, avg2, state):
        if (bool(rt.binary(">=", avg1, rt.binary("*", _u_n1v1, rt.f(0.01), 1, "float"))) and bool(rt.binary("<=", avg1, rt.binary("+", rt.binary("*", _u_n1v1, rt.f(0.01), 1, "float"), rt.binary("*", _u_n1r1, rt.f(0.01), 1, "float"), 1, "float")))):
            state = rt.f(1.0)
        if (bool(rt.binary(">=", avg1, rt.binary("*", _u_n1v2, rt.f(0.01), 1, "float"))) and bool(rt.binary("<=", avg1, rt.binary("+", rt.binary("*", _u_n1v2, rt.f(0.01), 1, "float"), rt.binary("*", _u_n1r2, rt.f(0.01), 1, "float"), 1, "float")))):
            state = rt.f(0.0)
        if (bool(rt.binary(">=", avg1, rt.binary("*", _u_n1v3, rt.f(0.01), 1, "float"))) and bool(rt.binary("<=", avg1, rt.binary("+", rt.binary("*", _u_n1v3, rt.f(0.01), 1, "float"), rt.binary("*", _u_n1r3, rt.f(0.01), 1, "float"), 1, "float")))):
            state = rt.f(0.0)
        if (bool(rt.binary(">=", avg2, rt.binary("*", _u_n2v1, rt.f(0.01), 1, "float"))) and bool(rt.binary("<=", avg2, rt.binary("+", rt.binary("*", _u_n2v1, rt.f(0.01), 1, "float"), rt.binary("*", _u_n2r1, rt.f(0.01), 1, "float"), 1, "float")))):
            state = rt.f(0.0)
        if (bool(rt.binary(">=", avg2, rt.binary("*", _u_n2v2, rt.f(0.01), 1, "float"))) and bool(rt.binary("<=", avg2, rt.binary("+", rt.binary("*", _u_n2v2, rt.f(0.01), 1, "float"), rt.binary("*", _u_n2r2, rt.f(0.01), 1, "float"), 1, "float")))):
            state = rt.f(1.0)
        if (bool(rt.binary(">=", avg1, rt.binary("*", _u_n1v4, rt.f(0.01), 1, "float"))) and bool(rt.binary("<=", avg1, rt.binary("+", rt.binary("*", _u_n1v4, rt.f(0.01), 1, "float"), rt.binary("*", _u_n1r4, rt.f(0.01), 1, "float"), 1, "float")))):
            state = rt.f(0.0)
        return state
    def main__void():
        texSize = rt.construct(2, rt.texture_size(_u_bufTex))
        uv = rt.construct(2, rt.fdiv(rt.swizzle(ctx.frag_coord, "xy"), texSize, 2))
        texelSize = rt.construct(2, rt.fdiv(rt.f(1.0), texSize, 2))
        state = rt.swizzle(rt.texture(_u_bufTex, uv), "r")
        bufState = rt.texture(_u_bufTex, uv)
        bufferIsEmpty = (bool((bool((bool(rt.binary("==", rt.swizzle(bufState, "r"), rt.f(0.0))) and bool(rt.binary("==", rt.swizzle(bufState, "g"), rt.f(0.0))))) and bool(rt.binary("==", rt.swizzle(bufState, "b"), rt.f(0.0))))) and bool(rt.binary("==", rt.swizzle(bufState, "a"), rt.f(0.0))))
        r = rt.f(0.0)
        alive = rt.f(0.0)
        if (bool(_u_resetState) or bool(bufferIsEmpty)):
            r = nm_hash_to_unorm__uint(nm_cell_hash2__ivec2_uint(rt.construct(2, rt.swizzle(ctx.frag_coord, "xy"), base="int"), nm_seed_u32__int(_u_seed)))
            alive = rt.component_wise("step", rt.f(0.5), r, width=1)
            g.fragColor[:] = rt.construct(4, alive, alive, alive, rt.f(1.0))
            return
        prevFrame = rt.swizzle(rt.texture(_u_seedTex, uv), "rgb")
        prevLum = lum__vec3(prevFrame)
        newState = state
        n1 = neighborsAvgCircle__vec2_vec2(uv, texelSize)
        n2 = neighborsAvgRing__vec2_vec2(uv, texelSize)
        newState = getState__float_float_float(n1, n2, state)
        if rt.binary(">", _u_weight, rt.f(0.0)):
            newState = rt.component_wise("mix", newState, prevLum, rt.binary("*", _u_weight, rt.f(0.01), 1, "float"), width=1)
        animSpeed = map__float_float_float_float_float(_u_speed, rt.f(1.0), rt.f(100.0), rt.f(0.1), rt.f(100.0))
        currentState = rt.construct(4, state, state, state, rt.f(1.0))
        nextState = rt.construct(4, newState, newState, newState, rt.f(1.0))
        g.fragColor[:] = rt.component_wise("mix", currentState, nextState, rt.component_wise("min", rt.f(1.0), rt.binary("*", _u_deltaTime, animSpeed, 1, "float"), width=1), width=4)
    main__void()
    _c = g.fragColor
    out[0] = rt.f32(_c[0]); out[1] = rt.f32(_c[1]); out[2] = rt.f32(_c[2]); out[3] = rt.f32(_c[3])
run_pixel.output_names = ('fragColor',)
