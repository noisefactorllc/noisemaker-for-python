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
    _u_alpha = U.get("alpha", rt.f(0.0))
    _u_color = U.get("color", rt.construct(3, 0.0))
    _u_speed = U.get("speed", rt.f(0.0))
    _u_seed = U.get("seed", 0)
    _u_time = U.get("time", rt.f(0.0))
    g.TAU = rt.f(6.283185307179586)
    g.POINT_COUNT = rt.i(6)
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
    def hash_uvec3_unorm__uvec3(v):
        v = rt.copy(v, "uint")
        h = nm_pcg3d__uvec3(v)
        return rt.construct(3, nm_hash_to_unorm__uint(rt.swizzle(h, "x")), nm_hash_to_unorm__uint(rt.swizzle(h, "y")), nm_hash_to_unorm__uint(rt.swizzle(h, "z")))
    def luminance__vec3(c):
        c = rt.copy(c, "float")
        return rt.dot(c, rt.construct(3, rt.f(0.299), rt.f(0.587), rt.f(0.114)))
    def voronoiCell__vec2_uint_float_float_vec3_float(uv, seedU, loopPhase, spd, cell_color, cell_dist):
        uv = rt.copy(uv, "float")
        cell_color = rt.copy(cell_color, "float")
        best_dist = rt.f(1000000000.0)
        best_index = rt.i(0)
        drift = rt.f(0.05)
        pX = rt.binary("*", rt.binary("*", rt.component_wise("sin", loopPhase, width=1), spd, 1, "float"), rt.f(0.7), 1, "float")
        pY = rt.binary("*", rt.binary("*", rt.binary("-", rt.f(1.0), rt.component_wise("cos", loopPhase, width=1), 1, "float"), spd, 1, "float"), rt.f(0.5), 1, "float")
        i = rt.i(0)
        _for0_first = True
        for _for0 in range(1048576):
            if not _for0_first:
                i = rt.binary("+", i, rt.i(1), 1, "int")
            _for0_first = False
            if not (rt.binary("<", i, g.POINT_COUNT)):
                break
            base = rt.swizzle(hash_uvec3_unorm__uvec3(rt.construct(3, seedU, rt.construct(1, i, base="uint"), rt.i(0), base="uint")), "xy")
            osc = rt.construct(2, rt.binary("*", rt.construct_raw(2, rt.component_wise("sin", rt.binary("+", pX, rt.binary("*", rt.construct(1, i), rt.f(1.618), 1, "float"), 1, "float"), width=1), rt.component_wise("cos", rt.binary("+", pY, rt.binary("*", rt.construct(1, i), rt.f(2.236), 1, "float"), 1, "float"), width=1)), drift, 2, 'float'))
            pt = rt.component_wise("fract", rt.binary("+", base, osc, 2, 'float'), width=2)
            delta = rt.component_wise("abs", rt.binary("-", uv, pt, 2, 'float'), width=2)
            wd = rt.component_wise("min", delta, rt.binary("-", rt.f(1.0), delta, 2, 'float'), width=2)
            dist = rt.dot(wd, wd)
            if rt.binary("<", dist, best_dist):
                best_dist = dist
                best_index = i
        rand_color = hash_uvec3_unorm__uvec3(rt.construct(3, rt.binary("+", seedU, rt.i(100), 1, "uint"), rt.construct(1, best_index, base="uint"), rt.i(5), base="uint"))
        cell_color[:] = rt.component_wise("mix", rand_color, _u_color, rt.f(0.6), width=3)
        cell_dist = best_dist
        return (None, cell_color, cell_dist)
    def centerMask__vec2(uv):
        uv = rt.copy(uv, "float")
        centered = rt.component_wise("abs", rt.binary("-", uv, rt.f(0.5), 2, 'float'), width=2)
        dist = rt.component_wise("max", rt.swizzle(centered, "x"), rt.swizzle(centered, "y"), width=1)
        return rt.component_wise("clamp", rt.binary("*", dist, rt.f(2.0), 1, "float"), rt.f(0.0), rt.f(1.0), width=1)
    def main__void():
        globalCoord = rt.construct(2, rt.binary("+", rt.swizzle(ctx.frag_coord, "xy"), _u_tileOffset, 2, 'float'))
        coords = rt.construct(2, rt.swizzle(ctx.frag_coord, "xy"), base="int")
        tileDims = rt.texture_size(_u_inputTex)
        fullRes = rt.construct(2, (_u_fullResolution if rt.binary(">", rt.swizzle(_u_fullResolution, "x"), rt.f(0.0)) else rt.construct(2, tileDims)))
        uv = rt.construct(2, rt.fdiv(rt.binary("+", rt.swizzle(ctx.frag_coord, "xy"), _u_tileOffset, 2, 'float'), fullRes, 2))
        base = rt.texel_fetch(_u_inputTex, coords, rt.i(0))
        blend_alpha = rt.component_wise("clamp", _u_alpha, rt.f(0.0), rt.f(1.0), width=1)
        if rt.binary("<=", blend_alpha, rt.f(0.0)):
            g.fragColor[:] = base
            return
        seedU = nm_seed_u32__int(_u_seed)
        loopPhase = rt.binary("*", rt.component_wise("fract", _u_time, width=1), g.TAU, 1, "float")
        spd = rt.component_wise("max", _u_speed, rt.f(0.0), width=1)
        base_cell = rt.construct(3, 0.0)
        base_dist = rt.f(0.0)
        (((_retc0 := voronoiCell__vec2_uint_float_float_vec3_float(uv, seedU, loopPhase, spd, base_cell, base_dist)), base_cell.__setitem__(slice(None), _retc0[1]), (base_dist := _retc0[2]), _retc0[0])[-1])
        luma = luminance__vec3(base_cell)
        angle = rt.binary("+", rt.binary("*", luma, g.TAU, 1, "float"), rt.binary("*", rt.binary("*", rt.binary("*", rt.component_wise("sin", loopPhase, width=1), spd, 1, "float"), spd, 1, "float"), rt.f(0.5), 1, "float"), 1, "float")
        warp = rt.construct(2, rt.binary("*", rt.construct_raw(2, rt.component_wise("cos", angle, width=1), rt.component_wise("sin", angle, width=1)), rt.f(0.25), 2, 'float'))
        warped_uv = rt.component_wise("fract", rt.binary("+", uv, warp, 2, 'float'), width=2)
        warp_cell = rt.construct(3, 0.0)
        warp_dist = rt.f(0.0)
        (((_retc1 := voronoiCell__vec2_uint_float_float_vec3_float(warped_uv, seedU, loopPhase, spd, warp_cell, warp_dist)), warp_cell.__setitem__(slice(None), _retc1[1]), (warp_dist := _retc1[2]), _retc1[0])[-1])
        glow = rt.component_wise("exp", rt.binary("*", rt.unary("-", warp_dist), rt.f(12.0), 1, "float"), width=1)
        bloom_color = rt.component_wise("mix", warp_cell, rt.binary("*", warp_cell, rt.f(1.3), 3, 'float'), glow, width=3)
        leak = rt.component_wise("clamp", rt.component_wise("mix", rt.component_wise("sqrt", rt.component_wise("clamp", warp_cell, rt.construct(3, rt.f(0.0)), rt.construct(3, rt.f(1.0)), width=3), width=3), bloom_color, rt.f(0.55), width=3), rt.construct(3, rt.f(0.0)), rt.construct(3, rt.f(1.0)), width=3)
        screened = rt.construct(3, rt.binary("-", rt.construct_raw(3, rt.f(1.0)), rt.binary("*", rt.binary("-", rt.construct_raw(3, rt.f(1.0)), rt.swizzle(base, "rgb"), 3, 'float'), rt.binary("-", rt.construct_raw(3, rt.f(1.0)), leak, 3, 'float'), 3, 'float'), 3, 'float'))
        mask = rt.component_wise("pow", centerMask__vec2(uv), rt.f(4.0), width=1)
        masked = rt.component_wise("mix", rt.swizzle(base, "rgb"), screened, mask, width=3)
        soft_accum = rt.construct(3, rt.binary("*", masked, rt.f(4.0), 3, 'float'))
        soft_w = rt.f(4.0)
        nb0 = rt.component_wise("clamp", rt.binary("+", coords, rt.construct(2, rt.i(2), rt.i(0), base="int"), 2, "int"), rt.construct(2, rt.i(0), base="int"), rt.binary("-", tileDims, rt.i(1), 2, "int"), width=2)
        nb1 = rt.component_wise("clamp", rt.binary("+", coords, rt.construct(2, rt.unary("-", rt.i(2)), rt.i(0), base="int"), 2, "int"), rt.construct(2, rt.i(0), base="int"), rt.binary("-", tileDims, rt.i(1), 2, "int"), width=2)
        nb2 = rt.component_wise("clamp", rt.binary("+", coords, rt.construct(2, rt.i(0), rt.i(2), base="int"), 2, "int"), rt.construct(2, rt.i(0), base="int"), rt.binary("-", tileDims, rt.i(1), 2, "int"), width=2)
        nb3 = rt.component_wise("clamp", rt.binary("+", coords, rt.construct(2, rt.i(0), rt.unary("-", rt.i(2)), base="int"), 2, "int"), rt.construct(2, rt.i(0), base="int"), rt.binary("-", tileDims, rt.i(1), 2, "int"), width=2)
        soft_accum[:] = rt.binary("+", soft_accum, rt.swizzle(rt.texel_fetch(_u_inputTex, nb0, rt.i(0)), "rgb"), 3, "float")
        soft_accum[:] = rt.binary("+", soft_accum, rt.swizzle(rt.texel_fetch(_u_inputTex, nb1, rt.i(0)), "rgb"), 3, "float")
        soft_accum[:] = rt.binary("+", soft_accum, rt.swizzle(rt.texel_fetch(_u_inputTex, nb2, rt.i(0)), "rgb"), 3, "float")
        soft_accum[:] = rt.binary("+", soft_accum, rt.swizzle(rt.texel_fetch(_u_inputTex, nb3, rt.i(0)), "rgb"), 3, "float")
        soft_w = rt.binary("+", soft_w, rt.f(4.0), 1, "float")
        vaseline = rt.construct(3, rt.binary("/", soft_accum, soft_w, 3, 'float'))
        final_color = rt.component_wise("mix", rt.swizzle(base, "rgb"), rt.component_wise("mix", masked, vaseline, blend_alpha, width=3), blend_alpha, width=3)
        g.fragColor[:] = rt.construct(4, rt.component_wise("clamp", final_color, rt.construct(3, rt.f(0.0)), rt.construct(3, rt.f(1.0)), width=3), rt.swizzle(base, "a"))
    main__void()
    _c = g.fragColor
    out[0] = rt.f32(_c[0]); out[1] = rt.f32(_c[1]); out[2] = rt.f32(_c[2]); out[3] = rt.f32(_c[3])
run_pixel.output_names = ('fragColor',)
