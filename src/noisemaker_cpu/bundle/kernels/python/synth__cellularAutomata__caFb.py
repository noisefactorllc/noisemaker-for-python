def run_pixel(ctx, out):
    rt = ctx.rt
    U = ctx.uniforms
    T = ctx.textures
    class _G:
        pass
    g = _G()
    _u_time = U.get("time", rt.f(0.0))
    _u_deltaTime = U.get("deltaTime", rt.f(0.0))
    _u_frame = U.get("frame", 0)
    _u_bufTex = T["bufTex"]
    _u_tex = T["tex"]
    _u_resolution = U.get("resolution", rt.construct(2, 0.0))
    _u_ruleIndex = U.get("ruleIndex", 0)
    _u_speed = U.get("speed", rt.f(0.0))
    _u_weight = U.get("weight", rt.f(0.0))
    _u_seed = U.get("seed", 0)
    _u_resetState = U.get("resetState", False)
    _u_useCustom = U.get("useCustom", False)
    _u_source = U.get("source", 0)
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
    def map__float_float_float_float_float(value, inMin, inMax, outMin, outMax):
        return rt.binary("+", outMin, rt.binary("/", rt.binary("*", rt.binary("-", outMax, outMin, 1, "float"), rt.binary("-", value, inMin, 1, "float"), 1, "float"), rt.binary("-", inMax, inMin, 1, "float"), 1, "float"), 1, "float")
    def lum__vec3(color):
        color = rt.copy(color, "float")
        return rt.binary("+", rt.binary("+", rt.binary("*", rt.f(0.2126), rt.swizzle(color, "r"), 1, "float"), rt.binary("*", rt.f(0.7152), rt.swizzle(color, "g"), 1, "float"), 1, "float"), rt.binary("*", rt.f(0.0722), rt.swizzle(color, "b"), 1, "float"), 1, "float")
    def shouldBeBorn__int(n):
        should = False
        if (bool((bool(rt.binary("==", _u_ruleIndex, rt.i(0))) or bool(rt.binary("==", _u_ruleIndex, rt.i(5))))) or bool(rt.binary("==", _u_ruleIndex, rt.i(8)))):
            should = rt.binary("==", n, rt.i(3))
        else:
            if (bool((bool(rt.binary("==", _u_ruleIndex, rt.i(1))) or bool(rt.binary("==", _u_ruleIndex, rt.i(11))))) or bool(rt.binary("==", _u_ruleIndex, rt.i(16)))):
                should = (bool(rt.binary("==", n, rt.i(3))) or bool(rt.binary("==", n, rt.i(6))))
            else:
                if rt.binary("==", _u_ruleIndex, rt.i(2)):
                    should = rt.binary("==", n, rt.i(2))
                else:
                    if rt.binary("==", _u_ruleIndex, rt.i(3)):
                        should = (bool(rt.binary("==", n, rt.i(3))) or bool(rt.binary("==", n, rt.i(8))))
                    else:
                        if rt.binary("==", _u_ruleIndex, rt.i(4)):
                            should = (bool((bool((bool(rt.binary("==", n, rt.i(3))) or bool(rt.binary("==", n, rt.i(6))))) or bool(rt.binary("==", n, rt.i(7))))) or bool(rt.binary("==", n, rt.i(8))))
                        else:
                            if rt.binary("==", _u_ruleIndex, rt.i(6)):
                                should = (bool((bool((bool(rt.binary("==", n, rt.i(1))) or bool(rt.binary("==", n, rt.i(3))))) or bool(rt.binary("==", n, rt.i(5))))) or bool(rt.binary("==", n, rt.i(7))))
                            else:
                                if rt.binary("==", _u_ruleIndex, rt.i(7)):
                                    should = (bool((bool(rt.binary("==", n, rt.i(3))) or bool(rt.binary("==", n, rt.i(5))))) or bool(rt.binary("==", n, rt.i(7))))
                                else:
                                    if rt.binary("==", _u_ruleIndex, rt.i(9)):
                                        should = (bool(rt.binary("==", n, rt.i(2))) or bool(rt.binary("==", n, rt.i(5))))
                                    else:
                                        if rt.binary("==", _u_ruleIndex, rt.i(10)):
                                            should = (bool(rt.binary("==", n, rt.i(3))) or bool(rt.binary(">=", n, rt.i(5))))
                                        else:
                                            if rt.binary("==", _u_ruleIndex, rt.i(12)):
                                                should = (bool((bool(rt.binary("==", n, rt.i(3))) or bool(rt.binary("==", n, rt.i(6))))) or bool(rt.binary("==", n, rt.i(8))))
                                            else:
                                                if rt.binary("==", _u_ruleIndex, rt.i(13)):
                                                    should = (bool((bool((bool(rt.binary("==", n, rt.i(4))) or bool(rt.binary("==", n, rt.i(6))))) or bool(rt.binary("==", n, rt.i(7))))) or bool(rt.binary("==", n, rt.i(8))))
                                                else:
                                                    if rt.binary("==", _u_ruleIndex, rt.i(14)):
                                                        should = (bool(rt.binary("==", n, rt.i(3))) or bool(rt.binary("==", n, rt.i(4))))
                                                    else:
                                                        if rt.binary("==", _u_ruleIndex, rt.i(15)):
                                                            should = (bool((bool(rt.binary("==", n, rt.i(3))) or bool(rt.binary("==", n, rt.i(6))))) or bool(rt.binary("==", n, rt.i(8))))
                                                        else:
                                                            if rt.binary("==", _u_ruleIndex, rt.i(17)):
                                                                should = (bool(rt.binary("==", n, rt.i(3))) or bool(rt.binary("==", n, rt.i(7))))
        return should
    def shouldSurvive__int_float(n, current):
        should = False
        if (bool((bool((bool(rt.binary("==", _u_ruleIndex, rt.i(0))) or bool(rt.binary("==", _u_ruleIndex, rt.i(1))))) or bool(rt.binary("==", _u_ruleIndex, rt.i(3))))) or bool(rt.binary("==", _u_ruleIndex, rt.i(17)))):
            should = (bool(rt.binary("==", n, rt.i(2))) or bool(rt.binary("==", n, rt.i(3))))
        else:
            if rt.binary("==", _u_ruleIndex, rt.i(2)):
                should = False
            else:
                if rt.binary("==", _u_ruleIndex, rt.i(4)):
                    should = (bool((bool((bool((bool(rt.binary("==", n, rt.i(3))) or bool(rt.binary("==", n, rt.i(4))))) or bool(rt.binary("==", n, rt.i(6))))) or bool(rt.binary("==", n, rt.i(7))))) or bool(rt.binary("==", n, rt.i(8))))
                else:
                    if rt.binary("==", _u_ruleIndex, rt.i(5)):
                        should = True
                    else:
                        if rt.binary("==", _u_ruleIndex, rt.i(6)):
                            should = (bool((bool((bool(rt.binary("==", n, rt.i(1))) or bool(rt.binary("==", n, rt.i(3))))) or bool(rt.binary("==", n, rt.i(5))))) or bool(rt.binary("==", n, rt.i(7))))
                        else:
                            if rt.binary("==", _u_ruleIndex, rt.i(7)):
                                should = (bool((bool((bool(rt.binary("==", n, rt.i(1))) or bool(rt.binary("==", n, rt.i(3))))) or bool(rt.binary("==", n, rt.i(5))))) or bool(rt.binary("==", n, rt.i(8))))
                            else:
                                if rt.binary("==", _u_ruleIndex, rt.i(8)):
                                    should = (bool(rt.binary(">=", n, rt.i(1))) and bool(rt.binary("<=", n, rt.i(5))))
                                else:
                                    if rt.binary("==", _u_ruleIndex, rt.i(9)):
                                        should = rt.binary("==", n, rt.i(4))
                                    else:
                                        if rt.binary("==", _u_ruleIndex, rt.i(10)):
                                            should = rt.binary(">=", n, rt.i(5))
                                        else:
                                            if rt.binary("==", _u_ruleIndex, rt.i(11)):
                                                should = (bool((bool(rt.binary("==", n, rt.i(1))) or bool(rt.binary("==", n, rt.i(2))))) or bool(rt.binary("==", n, rt.i(5))))
                                            else:
                                                if (bool(rt.binary("==", _u_ruleIndex, rt.i(12))) or bool(rt.binary("==", _u_ruleIndex, rt.i(16)))):
                                                    should = (bool((bool(rt.binary("==", n, rt.i(2))) or bool(rt.binary("==", n, rt.i(4))))) or bool(rt.binary("==", n, rt.i(5))))
                                                else:
                                                    if rt.binary("==", _u_ruleIndex, rt.i(13)):
                                                        should = (bool(rt.binary("==", n, rt.i(3))) or bool(rt.binary(">=", n, rt.i(5))))
                                                    else:
                                                        if rt.binary("==", _u_ruleIndex, rt.i(14)):
                                                            should = (bool(rt.binary("==", n, rt.i(3))) or bool(rt.binary("==", n, rt.i(4))))
                                                        else:
                                                            if rt.binary("==", _u_ruleIndex, rt.i(15)):
                                                                should = (bool((bool((bool(rt.binary("==", n, rt.i(1))) or bool(rt.binary("==", n, rt.i(2))))) or bool(rt.binary("==", n, rt.i(5))))) or bool(rt.binary(">=", n, rt.i(7))))
        if rt.binary("<", current, rt.f(0.5)):
            should = False
        return should
    def countNeighbors__vec2_vec2(uv, texelSize):
        uv = rt.copy(uv, "float")
        texelSize = rt.copy(texelSize, "float")
        count = rt.i(0)
        y = rt.unary("-", rt.i(1))
        _for0_first = True
        for _for0 in range(1048576):
            if not _for0_first:
                y = rt.binary("+", y, rt.i(1), 1, "int")
            _for0_first = False
            if not (rt.binary("<=", y, rt.i(1))):
                break
            x = rt.unary("-", rt.i(1))
            _for1_first = True
            for _for1 in range(1048576):
                if not _for1_first:
                    x = rt.binary("+", x, rt.i(1), 1, "int")
                _for1_first = False
                if not (rt.binary("<=", x, rt.i(1))):
                    break
                if (bool(rt.binary("==", x, rt.i(0))) and bool(rt.binary("==", y, rt.i(0)))):
                    continue
                offset = rt.construct(2, rt.binary("*", rt.construct_raw(2, rt.construct(1, x), rt.construct(1, y)), texelSize, 2, 'float'))
                n = rt.swizzle(rt.texture(_u_bufTex, rt.binary("+", uv, offset, 2, 'float')), "r")
                count = rt.binary("+", count, rt.construct(1, rt.binary(">", n, rt.f(0.5)), base="int"), 1, "int")
        return count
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
        prevFrame = rt.swizzle(rt.texture(_u_tex, uv), "rgb")
        prevLum = lum__vec3(prevFrame)
        neighbors = countNeighbors__vec2_vec2(uv, texelSize)
        newState = state
        if shouldBeBorn__int(neighbors):
            newState = rt.f(1.0)
        else:
            if shouldSurvive__int_float(neighbors, state):
                newState = rt.f(1.0)
            else:
                newState = rt.f(0.0)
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
