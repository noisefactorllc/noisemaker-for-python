def run_pixel(ctx, out):
    rt = ctx.rt
    U = ctx.uniforms
    T = ctx.textures
    class _G:
        pass
    g = _G()
    _u_inputTex = T["inputTex"]
    _u_tileOffset = U.get("tileOffset", rt.construct(2, 0.0))
    _u_fullResolution = U.get("fullResolution", rt.construct(2, 0.0))
    _u_time = U.get("time", rt.f(0.0))
    _u_seed = U.get("seed", rt.f(0.0))
    _u_intensity = U.get("intensity", rt.f(0.0))
    _u_sort = U.get("sort", rt.f(0.0))
    _u_shift = U.get("shift", rt.f(0.0))
    _u_bits = U.get("bits", rt.f(0.0))
    _u_channelShift = U.get("channelShift", rt.f(0.0))
    _u_speed = U.get("speed", rt.f(0.0))
    _u_melt = U.get("melt", rt.f(0.0))
    _u_scatter = U.get("scatter", rt.f(0.0))
    _u_bandHeight = U.get("bandHeight", rt.f(0.0))
    _u_renderScale = U.get("renderScale", rt.f(0.0))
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
        h = nm_pcg3d__uvec3(folded)
        return rt.construct(3, nm_hash_to_unorm__uint(rt.swizzle(h, "x")), nm_hash_to_unorm__uint(rt.swizzle(h, "y")), nm_hash_to_unorm__uint(rt.swizzle(h, "z")))
    def staggeredStep__float_float_int(loopT, phase, spdI):
        if rt.binary("<=", spdI, rt.i(0)):
            return rt.construct(1, rt.component_wise("floor", rt.binary("*", phase, rt.f(8.0), 1, "float"), width=1), base="int")
        totalSteps = rt.binary("*", spdI, rt.i(50), 1, "int")
        raw = rt.construct(1, rt.component_wise("floor", rt.binary("+", rt.binary("*", loopT, rt.construct(1, totalSteps), 1, "float"), rt.binary("*", phase, rt.f(8.0), 1, "float"), 1, "float"), width=1), base="int")
        return rt.binary("%", rt.binary("+", rt.binary("%", raw, totalSteps, 1, "int"), totalSteps, 1, "int"), totalSteps, 1, "int")
    def rowTime__int_int_float_int(row, seedI, loopT, spdI):
        phase = rt.swizzle(prng_i32__ivec3(rt.construct(3, row, rt.binary("+", seedI, rt.i(777), 1, "int"), rt.i(0), base="int")), "x")
        return staggeredStep__float_float_int(loopT, phase, spdI)
    def lineHash__int_int_int(line, seedI, _rt):
        return prng_i32__ivec3(rt.construct(3, line, seedI, _rt, base="int"))
    def pixelSort__vec2_int_float_int_int_float(uv, row, sortAmt, _rt, seedI, resX):
        uv = rt.copy(uv, "float")
        rh = lineHash__int_int_int(row, seedI, _rt)
        threshold = rt.component_wise("mix", rt.f(0.8), rt.f(0.2), sortAmt, width=1)
        regionSize = rt.binary("+", rt.f(3.0), rt.binary("*", rt.swizzle(rh, "y"), rt.f(20.0), 1, "float"), 1, "float")
        region = rt.construct(1, rt.component_wise("floor", rt.binary("/", rt.binary("*", rt.swizzle(uv, "x"), resX, 1, "float"), regionSize, 1, "float"), width=1), base="int")
        regionHash = prng_i32__ivec3(rt.construct(3, region, row, rt.binary("+", seedI, _rt, 1, "int"), base="int"))
        regionPos = rt.component_wise("fract", rt.binary("/", rt.binary("*", rt.swizzle(uv, "x"), resX, 1, "float"), regionSize, 1, "float"), width=1)
        sortShift = rt.binary("*", rt.binary("*", rt.binary("*", regionPos, rt.swizzle(regionHash, "x"), 1, "float"), sortAmt, 1, "float"), rt.f(0.15), 1, "float")
        if rt.binary(">", rt.swizzle(regionHash, "y"), threshold):
            uv = rt.assign_swizzle(uv, "x", rt.component_wise("fract", rt.binary("+", rt.swizzle(uv, "x"), sortShift, 1, "float"), width=1))
        return uv
    def byteShift__vec2_int_float_int_int_float(uv, row, shiftAmt, _rt, seedI, resX):
        uv = rt.copy(uv, "float")
        rh = lineHash__int_int_int(row, seedI, _rt)
        chunkWidth = rt.binary("+", rt.f(8.0), rt.binary("*", rt.swizzle(rh, "x"), rt.f(80.0), 1, "float"), 1, "float")
        chunk = rt.construct(1, rt.component_wise("floor", rt.binary("/", rt.binary("*", rt.swizzle(uv, "x"), resX, 1, "float"), chunkWidth, 1, "float"), width=1), base="int")
        ch = prng_i32__ivec3(rt.construct(3, chunk, rt.binary("+", row, rt.i(200), 1, "int"), rt.binary("+", seedI, _rt, 1, "int"), base="int"))
        shiftPx = rt.binary("*", rt.binary("*", rt.binary("*", rt.binary("*", rt.binary("-", rt.swizzle(ch, "x"), rt.f(0.5), 1, "float"), rt.f(2.0), 1, "float"), shiftAmt, 1, "float"), resX, 1, "float"), rt.f(0.15), 1, "float")
        sparsity = rt.component_wise("mix", rt.f(0.85), rt.f(0.3), shiftAmt, width=1)
        if rt.binary(">", rt.swizzle(ch, "y"), sparsity):
            uv = rt.assign_swizzle(uv, "x", rt.component_wise("fract", rt.binary("+", rt.swizzle(uv, "x"), rt.binary("/", shiftPx, resX, 1, "float"), 1, "float"), width=1))
        return uv
    def bitCorrupt__vec3_vec2_int_float_int_int_float(color, uv, row, bitAmt, _rt, seedI, resX):
        color = rt.copy(color, "float")
        uv = rt.copy(uv, "float")
        bh = lineHash__int_int_int(rt.binary("+", row, rt.i(400), 1, "int"), seedI, _rt)
        levels = rt.component_wise("mix", rt.f(256.0), rt.f(2.0), rt.binary("*", bitAmt, bitAmt, 1, "float"), width=1)
        ((_vector_write_0_0 := rt.binary("/", rt.swizzle(rt.component_wise("floor", rt.binary("+", rt.binary("*", color, levels, 3, 'float'), rt.f(0.5), 3, 'float'), width=3), "x"), levels, 1, "float")), (_vector_write_0_1 := rt.binary("/", rt.swizzle(rt.component_wise("floor", rt.binary("+", rt.binary("*", color, levels, 3, 'float'), rt.f(0.5), 3, 'float'), width=3), "y"), levels, 1, "float")), (_vector_write_0_2 := rt.binary("/", rt.swizzle(rt.component_wise("floor", rt.binary("+", rt.binary("*", color, levels, 3, 'float'), rt.f(0.5), 3, 'float'), width=3), "z"), levels, 1, "float")), color.__setitem__(0, _vector_write_0_0), color.__setitem__(1, _vector_write_0_1), color.__setitem__(2, _vector_write_0_2), color)[-1]
        xorStrength = rt.f(0.0)
        px = 0
        xorHash = rt.construct(3, 0.0)
        mask = rt.construct(3, 0.0)
        if rt.binary(">", bitAmt, rt.f(0.3)):
            xorStrength = rt.binary("/", rt.binary("-", bitAmt, rt.f(0.3), 1, "float"), rt.f(0.7), 1, "float")
            px = rt.construct(1, rt.component_wise("floor", rt.binary("*", rt.swizzle(uv, "x"), resX, 1, "float"), width=1), base="int")
            xorHash = prng_i32__ivec3(rt.construct(3, px, row, rt.binary("+", rt.binary("+", seedI, _rt, 1, "int"), rt.i(500), 1, "int"), base="int"))
            mask = rt.component_wise("step", rt.construct(3, rt.binary("-", rt.f(1.0), rt.binary("*", xorStrength, rt.f(0.5), 1, "float"), 1, "float")), xorHash, width=3)
            color[:] = rt.component_wise("mix", color, rt.binary("-", rt.f(1.0), color, 3, 'float'), mask, width=3)
        shiftStr = rt.f(0.0)
        bitShift = rt.f(0.0)
        scale = rt.f(0.0)
        if rt.binary(">", bitAmt, rt.f(0.6)):
            shiftStr = rt.binary("/", rt.binary("-", bitAmt, rt.f(0.6), 1, "float"), rt.f(0.4), 1, "float")
            bitShift = rt.binary("+", rt.component_wise("floor", rt.binary("*", rt.swizzle(bh, "x"), rt.f(4.0), 1, "float"), width=1), rt.f(1.0), 1, "float")
            scale = rt.component_wise("pow", rt.f(2.0), bitShift, width=1)
            color[:] = rt.component_wise("fract", rt.binary("*", color, rt.component_wise("mix", rt.f(1.0), scale, shiftStr, width=1), 3, 'float'), width=3)
        return color
    def meltDisplace__vec2_float_float_float_int_int_float(uv, meltAmt, loopT, angleT, spdI, seedI, resX):
        uv = rt.copy(uv, "float")
        col = rt.construct(1, rt.component_wise("floor", rt.binary("/", rt.binary("*", rt.swizzle(uv, "x"), resX, 1, "float"), rt.f(3.0), 1, "float"), width=1), base="int")
        colPhase = rt.swizzle(prng_i32__ivec3(rt.construct(3, col, rt.binary("+", seedI, rt.i(601), 1, "int"), rt.i(0), base="int")), "x")
        dripStep = staggeredStep__float_float_int(loopT, colPhase, spdI)
        dripHash = prng_i32__ivec3(rt.construct(3, col, rt.binary("+", seedI, rt.i(600), 1, "int"), dripStep, base="int"))
        gravity = rt.binary("*", rt.binary("-", rt.f(1.0), rt.swizzle(uv, "y"), 1, "float"), rt.binary("-", rt.f(1.0), rt.swizzle(uv, "y"), 1, "float"), 1, "float")
        dripAmt = rt.binary("*", rt.binary("*", rt.binary("*", rt.swizzle(dripHash, "x"), meltAmt, 1, "float"), gravity, 1, "float"), rt.f(0.4), 1, "float")
        dripProb = rt.component_wise("mix", rt.f(0.9), rt.f(0.2), meltAmt, width=1)
        wobble = rt.f(0.0)
        if rt.binary(">", rt.swizzle(dripHash, "y"), dripProb):
            wobble = rt.binary("*", rt.binary("*", rt.component_wise("sin", rt.binary("+", rt.binary("+", rt.binary("*", rt.swizzle(uv, "y"), rt.f(20.0), 1, "float"), rt.binary("*", rt.swizzle(dripHash, "z"), rt.f(6.28318530718), 1, "float"), 1, "float"), angleT, 1, "float"), width=1), meltAmt, 1, "float"), rt.f(0.02), 1, "float")
            uv = rt.assign_swizzle(uv, "y", rt.component_wise("clamp", rt.binary("+", rt.swizzle(uv, "y"), dripAmt, 1, "float"), rt.f(0.0), rt.f(1.0), width=1))
            uv = rt.assign_swizzle(uv, "x", rt.component_wise("fract", rt.binary("+", rt.swizzle(uv, "x"), wobble, 1, "float"), width=1))
        return uv
    def scatterDisplace__vec2_float_float_int_int_float_vec2(uv, scatterAmt, loopT, spdI, seedI, rs, tileOff):
        uv = rt.copy(uv, "float")
        tileOff = rt.copy(tileOff, "float")
        scaledCoord = rt.construct(2, rt.component_wise("floor", rt.binary("/", rt.binary("+", rt.swizzle(ctx.frag_coord, "xy"), tileOff, 2, 'float'), rs, 2, 'float'), width=2), base="int")
        phaseHash = prng_i32__ivec3(rt.construct(3, scaledCoord, rt.binary("+", seedI, rt.i(700), 1, "int"), base="int"))
        pixTime = staggeredStep__float_float_int(loopT, rt.swizzle(phaseHash, "x"), spdI)
        pixHash = prng_i32__ivec3(rt.construct(3, scaledCoord, rt.binary("+", pixTime, seedI, 1, "int"), base="int"))
        threshold = rt.component_wise("mix", rt.f(0.98), rt.f(0.1), rt.binary("*", scatterAmt, scatterAmt, 1, "float"), width=1)
        dirHash = rt.construct(3, 0.0)
        dist = rt.f(0.0)
        if rt.binary(">", rt.swizzle(pixHash, "x"), threshold):
            dirHash = prng_i32__ivec3(rt.construct(3, rt.binary("+", scaledCoord, rt.construct(2, rt.i(1000), base="int"), 2, "int"), rt.binary("+", pixTime, seedI, 1, "int"), base="int"))
            dist = rt.binary("*", rt.binary("*", scatterAmt, rt.f(0.15), 1, "float"), rt.binary("+", rt.f(0.5), rt.binary("*", rt.swizzle(pixHash, "y"), rt.f(0.5), 1, "float"), 1, "float"), 1, "float")
            uv = rt.assign_swizzle(uv, "x", rt.component_wise("fract", rt.binary("+", rt.swizzle(uv, "x"), rt.binary("*", rt.binary("-", rt.swizzle(dirHash, "x"), rt.f(0.5), 1, "float"), dist, 1, "float"), 1, "float"), width=1))
            uv = rt.assign_swizzle(uv, "y", rt.component_wise("clamp", rt.binary("+", rt.swizzle(uv, "y"), rt.binary("*", rt.binary("-", rt.swizzle(dirHash, "y"), rt.f(0.5), 1, "float"), dist, 1, "float"), 1, "float"), rt.f(0.0), rt.f(1.0), width=1))
        return uv
    def main__void():
        tileDims = rt.construct(2, rt.texture_size(_u_inputTex))
        resolution = rt.construct(2, (_u_fullResolution if rt.binary(">", rt.swizzle(_u_fullResolution, "x"), rt.f(0.0)) else tileDims))
        globalCoord = rt.construct(2, rt.binary("+", rt.swizzle(ctx.frag_coord, "xy"), _u_tileOffset, 2, 'float'))
        uv = rt.construct(2, rt.fdiv(globalCoord, resolution, 2))
        rs = rt.component_wise("max", _u_renderScale, rt.f(1.0), width=1)
        resX = rt.fdiv(rt.swizzle(resolution, "x"), rs, 1)
        seedI = rt.construct(1, rt.component_wise("round", _u_seed, width=1), base="int")
        spdI = rt.component_wise("max", rt.construct(1, rt.component_wise("round", _u_speed, width=1), base="int"), rt.i(0), width=1)
        loopT = rt.component_wise("fract", _u_time, width=1)
        angleT = rt.binary("*", rt.binary("*", loopT, rt.f(6.28318530718), 1, "float"), rt.construct(1, spdI), 1, "float")
        rawRow = rt.fdiv(rt.swizzle(globalCoord, "y"), rs, 1)
        bh = rt.component_wise("max", rt.f(1.0), rt.component_wise("floor", rt.binary("*", _u_bandHeight, rt.f(0.32), 1, "float"), width=1), width=1)
        row = rt.construct(1, rt.component_wise("floor", rt.fdiv(rawRow, bh, 1), width=1), base="int")
        _rt = rowTime__int_int_float_int(row, seedI, loopT, spdI)
        rowHash = lineHash__int_int_int(row, seedI, _rt)
        prob = rt.binary("/", _u_intensity, rt.f(100.0), 1, "float")
        isCorrupt = rt.binary("<", rt.swizzle(rowHash, "x"), prob)
        sampleUv = rt.copy_decl(uv, "float")
        meltAmt = rt.binary("/", _u_melt, rt.f(100.0), 1, "float")
        if rt.binary(">", meltAmt, rt.f(0.0)):
            sampleUv[:] = meltDisplace__vec2_float_float_float_int_int_float(sampleUv, meltAmt, loopT, angleT, spdI, seedI, resX)
        scatterAmt = rt.binary("/", _u_scatter, rt.f(100.0), 1, "float")
        if rt.binary(">", scatterAmt, rt.f(0.0)):
            sampleUv[:] = scatterDisplace__vec2_float_float_int_int_float_vec2(sampleUv, scatterAmt, loopT, spdI, seedI, rs, _u_tileOffset)
        sortAmt = rt.f(0.0)
        shiftAmt = rt.f(0.0)
        if isCorrupt:
            sortAmt = rt.binary("/", _u_sort, rt.f(100.0), 1, "float")
            shiftAmt = rt.binary("/", _u_shift, rt.f(100.0), 1, "float")
            if rt.binary(">", sortAmt, rt.f(0.0)):
                sampleUv[:] = pixelSort__vec2_int_float_int_int_float(sampleUv, row, sortAmt, _rt, seedI, resX)
            if rt.binary(">", shiftAmt, rt.f(0.0)):
                sampleUv[:] = byteShift__vec2_int_float_int_int_float(sampleUv, row, shiftAmt, _rt, seedI, resX)
        color = rt.swizzle(rt.texture(_u_inputTex, sampleUv), "rgb")
        chAmt = rt.f(0.0)
        chHash = rt.construct(3, 0.0)
        rShift = rt.f(0.0)
        bShift = rt.f(0.0)
        rUv = rt.construct(2, 0.0)
        bUv = rt.construct(2, 0.0)
        if (bool(rt.binary(">", _u_channelShift, rt.f(0.0))) and bool(isCorrupt)):
            chAmt = rt.binary("/", _u_channelShift, rt.f(100.0), 1, "float")
            chHash = lineHash__int_int_int(rt.binary("+", row, rt.i(300), 1, "int"), seedI, _rt)
            rShift = rt.binary("*", rt.binary("*", rt.binary("-", rt.swizzle(chHash, "x"), rt.f(0.5), 1, "float"), chAmt, 1, "float"), rt.f(0.08), 1, "float")
            bShift = rt.binary("*", rt.binary("*", rt.binary("-", rt.swizzle(chHash, "y"), rt.f(0.5), 1, "float"), chAmt, 1, "float"), rt.f(0.08), 1, "float")
            rUv = rt.construct(2, rt.component_wise("fract", rt.binary("+", rt.swizzle(sampleUv, "x"), rShift, 1, "float"), width=1), rt.swizzle(sampleUv, "y"))
            bUv = rt.construct(2, rt.component_wise("fract", rt.binary("+", rt.swizzle(sampleUv, "x"), bShift, 1, "float"), width=1), rt.swizzle(sampleUv, "y"))
            color = rt.assign_swizzle(color, "r", rt.swizzle(rt.texture(_u_inputTex, rUv), "r"))
            color = rt.assign_swizzle(color, "b", rt.swizzle(rt.texture(_u_inputTex, bUv), "b"))
        if (bool(rt.binary(">", _u_bits, rt.f(0.0))) and bool(isCorrupt)):
            color[:] = bitCorrupt__vec3_vec2_int_float_int_int_float(color, uv, row, rt.binary("/", _u_bits, rt.f(100.0), 1, "float"), _rt, seedI, resX)
        g.fragColor[:] = rt.construct(4, color, rt.f(1.0))
    main__void()
    _c = g.fragColor
    out[0] = rt.f32(_c[0]); out[1] = rt.f32(_c[1]); out[2] = rt.f32(_c[2]); out[3] = rt.f32(_c[3])
run_pixel.output_names = ('fragColor',)
