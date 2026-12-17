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
    _u_renderScale = U.get("renderScale", rt.f(0.0))
    _u_mode = U.get("mode", rt.f(0.0))
    _u_depth = U.get("depth", rt.f(0.0))
    _u_density = U.get("density", rt.f(0.0))
    _u_seed = U.get("seed", rt.f(0.0))
    _u_fill = U.get("fill", rt.f(0.0))
    _u_outline = U.get("outline", rt.f(0.0))
    _u_inputMix = U.get("inputMix", rt.f(0.0))
    _u_wrap = U.get("wrap", rt.f(0.0))
    _u_time = U.get("time", rt.f(0.0))
    _u_speed = U.get("speed", rt.f(0.0))
    g.fragColor = rt.construct(4, 0.0)
    g.PHI = rt.f(1.618033988749895)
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
    def cellHash__ivec2_int_int_int_int(cell, level, channel, animStep, seedI):
        cell = rt.copy(cell, "int")
        return nm_hash_uvec4__uvec4(rt.construct(4, rt.construct(1, rt.binary("+", rt.swizzle(cell, "x"), rt.binary("*", level, rt.i(7), 1, "int"), 1, "int"), base="uint"), rt.construct(1, rt.binary("+", rt.swizzle(cell, "y"), rt.binary("*", level, rt.i(13), 1, "int"), 1, "int"), base="uint"), rt.construct(1, rt.binary("+", seedI, channel, 1, "int"), base="uint"), rt.construct(1, animStep, base="uint"), base="uint"))
    def cellRand__ivec2_int_int_int_int(cell, level, channel, animStep, seedI):
        cell = rt.copy(cell, "int")
        return nm_hash_to_unorm__uint(cellHash__ivec2_int_int_int_int(cell, level, channel, animStep, seedI))
    def circleShape__vec2(centered):
        centered = rt.copy(centered, "float")
        return rt.component_wise("step", rt.length(centered), rt.f(0.32), width=1)
    def diamondShape__vec2(centered):
        centered = rt.copy(centered, "float")
        return rt.component_wise("step", rt.binary("+", rt.component_wise("abs", rt.swizzle(centered, "x"), width=1), rt.component_wise("abs", rt.swizzle(centered, "y"), width=1), 1, "float"), rt.f(0.32), width=1)
    def squareShape__vec2(centered):
        centered = rt.copy(centered, "float")
        return rt.component_wise("step", rt.component_wise("max", rt.component_wise("abs", rt.swizzle(centered, "x"), width=1), rt.component_wise("abs", rt.swizzle(centered, "y"), width=1), width=1), rt.f(0.28), width=1)
    def arcShape__vec2_float_float_uint(centered, halfW, halfH, h):
        centered = rt.copy(centered, "float")
        corner = rt.binary("%", h, rt.i(4), 1, "uint")
        origin = rt.construct(2, 0.0)
        if rt.binary("==", corner, rt.i(0)):
            (origin.__setitem__(0, rt.unary("-", halfW)), origin.__setitem__(1, rt.unary("-", halfH)), origin)[-1]
        else:
            if rt.binary("==", corner, rt.i(1)):
                (origin.__setitem__(0, halfW), origin.__setitem__(1, rt.unary("-", halfH)), origin)[-1]
            else:
                if rt.binary("==", corner, rt.i(2)):
                    (origin.__setitem__(0, rt.unary("-", halfW)), origin.__setitem__(1, halfH), origin)[-1]
                else:
                    (origin.__setitem__(0, halfW), origin.__setitem__(1, halfH), origin)[-1]
        dist = rt.length(rt.binary("-", centered, origin, 2, 'float'))
        return rt.binary("*", rt.component_wise("step", dist, rt.f(0.7), width=1), rt.binary("-", rt.f(1.0), rt.component_wise("step", dist, rt.f(0.5), width=1), 1, "float"), 1, "float")
    def drawShape__int_vec2_float_float_uint(shapeType, centered, halfW, halfH, h):
        centered = rt.copy(centered, "float")
        if rt.binary("==", shapeType, rt.i(0)):
            return rt.f(1.0)
        if rt.binary("==", shapeType, rt.i(1)):
            return circleShape__vec2(centered)
        if rt.binary("==", shapeType, rt.i(2)):
            return diamondShape__vec2(centered)
        if rt.binary("==", shapeType, rt.i(3)):
            return squareShape__vec2(centered)
        if rt.binary("==", shapeType, rt.i(4)):
            return arcShape__vec2_float_float_uint(centered, halfW, halfH, h)
        return rt.f(1.0)
    def shadeFromHash__uint(h):
        idx = rt.binary("%", h, rt.i(5), 1, "uint")
        if rt.binary("==", idx, rt.i(0)):
            return rt.f(0.15)
        if rt.binary("==", idx, rt.i(1)):
            return rt.f(0.35)
        if rt.binary("==", idx, rt.i(2)):
            return rt.f(0.55)
        if rt.binary("==", idx, rt.i(3)):
            return rt.f(0.75)
        return rt.f(1.0)
    def main__void():
        globalCoord = rt.construct(2, rt.binary("+", rt.swizzle(ctx.frag_coord, "xy"), _u_tileOffset, 2, 'float'))
        st = rt.construct(2, rt.fdiv(globalCoord, _u_fullResolution, 2))
        maxDepth = rt.construct(1, rt.component_wise("round", _u_depth, width=1), base="int")
        dens = rt.binary("/", _u_density, rt.f(100.0), 1, "float")
        fillType = rt.construct(1, rt.component_wise("round", _u_fill, width=1), base="int")
        modeType = rt.construct(1, rt.component_wise("round", _u_mode, width=1), base="int")
        seedI = rt.construct(1, rt.component_wise("round", _u_seed, width=1), base="int")
        spdI = rt.component_wise("max", rt.construct(1, rt.component_wise("round", _u_speed, width=1), base="int"), rt.i(0), width=1)
        period = rt.binary("*", spdI, rt.i(2), 1, "int")
        loopT = rt.component_wise("fract", _u_time, width=1)
        outlineWidthX = rt.fdiv(rt.binary("*", _u_outline, _u_renderScale, 1, "float"), rt.swizzle(_u_fullResolution, "x"), 1)
        outlineWidthY = rt.fdiv(rt.binary("*", _u_outline, _u_renderScale, 1, "float"), rt.swizzle(_u_fullResolution, "y"), 1)
        cellMin = rt.construct(2, rt.f(0.0))
        cellMax = rt.construct(2, rt.f(1.0))
        isOutline = False
        level = rt.i(0)
        _for0_first = True
        for _for0 in range(1048576):
            if not _for0_first:
                level = rt.binary("+", level, rt.i(1), 1, "int")
            _for0_first = False
            if not (rt.binary("<", level, rt.i(6))):
                break
            if rt.binary(">=", level, maxDepth):
                break
            baseLevelOffset = rt.binary("*", rt.construct(1, level), g.PHI, 1, "float")
            baseLevelInt = rt.construct(1, rt.component_wise("floor", baseLevelOffset, width=1), base="int")
            levelStep = baseLevelInt
            rawStep = 0
            if rt.binary(">", period, rt.i(0)):
                rawStep = rt.construct(1, rt.component_wise("floor", rt.binary("+", rt.binary("*", loopT, rt.construct(1, period), 1, "float"), rt.component_wise("fract", baseLevelOffset, width=1), 1, "float"), width=1), base="int")
                levelStep = rt.binary("+", baseLevelInt, rt.binary("%", rt.binary("+", rt.binary("%", rawStep, period, 1, "int"), period, 1, "int"), period, 1, "int"), 1, "int")
            levelCell = nm_lattice_ivec2__vec2(rt.construct(2, rt.binary("*", cellMin, rt.f(1000.0), 2, 'float')))
            h = cellRand__ivec2_int_int_int_int(levelCell, level, rt.i(0), levelStep, seedI)
            cellW = rt.f(0.0)
            cellH = rt.f(0.0)
            canSplitH = False
            canSplitV = False
            if rt.binary("<", h, dens):
                cellW = rt.binary("*", rt.binary("-", rt.swizzle(cellMax, "x"), rt.swizzle(cellMin, "x"), 1, "float"), rt.swizzle(_u_fullResolution, "x"), 1, "float")
                cellH = rt.binary("*", rt.binary("-", rt.swizzle(cellMax, "y"), rt.swizzle(cellMin, "y"), 1, "float"), rt.swizzle(_u_fullResolution, "y"), 1, "float")
                canSplitH = rt.binary(">=", rt.fdiv(rt.component_wise("min", cellW, rt.binary("*", cellH, rt.f(0.5), 1, "float"), width=1), rt.component_wise("max", cellW, rt.binary("*", cellH, rt.f(0.5), 1, "float"), width=1), 1), rt.f(0.2))
                canSplitV = rt.binary(">=", rt.fdiv(rt.component_wise("min", rt.binary("*", cellW, rt.f(0.5), 1, "float"), cellH, width=1), rt.component_wise("max", rt.binary("*", cellW, rt.f(0.5), 1, "float"), cellH, width=1), 1), rt.f(0.2))
                dir = rt.f(0.0)
                splitDir = 0
                if rt.binary("==", modeType, rt.i(0)):
                    dir = cellRand__ivec2_int_int_int_int(levelCell, level, rt.i(1), levelStep, seedI)
                    splitDir = rt.unary("-", rt.i(1))
                    if rt.binary("<", dir, rt.f(0.5)):
                        if canSplitH:
                            splitDir = rt.i(0)
                        else:
                            if canSplitV:
                                splitDir = rt.i(1)
                    else:
                        if canSplitV:
                            splitDir = rt.i(1)
                        else:
                            if canSplitH:
                                splitDir = rt.i(0)
                    mid = rt.f(0.0)
                    if rt.binary("==", splitDir, rt.i(0)):
                        mid = rt.binary("*", rt.binary("+", rt.swizzle(cellMin, "y"), rt.swizzle(cellMax, "y"), 1, "float"), rt.f(0.5), 1, "float")
                        if rt.binary("<", rt.component_wise("abs", rt.binary("-", rt.swizzle(st, "y"), mid, 1, "float"), width=1), outlineWidthY):
                            isOutline = True
                        if rt.binary("<", rt.swizzle(st, "y"), mid):
                            cellMax = rt.assign_swizzle(cellMax, "y", mid)
                        else:
                            cellMin = rt.assign_swizzle(cellMin, "y", mid)
                    else:
                        if rt.binary("==", splitDir, rt.i(1)):
                            mid = rt.binary("*", rt.binary("+", rt.swizzle(cellMin, "x"), rt.swizzle(cellMax, "x"), 1, "float"), rt.f(0.5), 1, "float")
                            if rt.binary("<", rt.component_wise("abs", rt.binary("-", rt.swizzle(st, "x"), mid, 1, "float"), width=1), outlineWidthX):
                                isOutline = True
                            if rt.binary("<", rt.swizzle(st, "x"), mid):
                                cellMax = rt.assign_swizzle(cellMax, "x", mid)
                            else:
                                cellMin = rt.assign_swizzle(cellMin, "x", mid)
                else:
                    mid = rt.construct(2, 0.0)
                    if (bool(canSplitH) and bool(canSplitV)):
                        mid = rt.construct(2, rt.binary("*", rt.binary("+", cellMin, cellMax, 2, 'float'), rt.f(0.5), 2, 'float'))
                        if (bool(rt.binary("<", rt.component_wise("abs", rt.binary("-", rt.swizzle(st, "x"), rt.swizzle(mid, "x"), 1, "float"), width=1), outlineWidthX)) or bool(rt.binary("<", rt.component_wise("abs", rt.binary("-", rt.swizzle(st, "y"), rt.swizzle(mid, "y"), 1, "float"), width=1), outlineWidthY))):
                            isOutline = True
                        if rt.binary("<", rt.swizzle(st, "x"), rt.swizzle(mid, "x")):
                            cellMax = rt.assign_swizzle(cellMax, "x", rt.swizzle(mid, "x"))
                        else:
                            cellMin = rt.assign_swizzle(cellMin, "x", rt.swizzle(mid, "x"))
                        if rt.binary("<", rt.swizzle(st, "y"), rt.swizzle(mid, "y")):
                            cellMax = rt.assign_swizzle(cellMax, "y", rt.swizzle(mid, "y"))
                        else:
                            cellMin = rt.assign_swizzle(cellMin, "y", rt.swizzle(mid, "y"))
        cellSize = rt.construct(2, rt.binary("-", cellMax, cellMin, 2, 'float'))
        cellUv = rt.construct(2, rt.binary("/", rt.binary("-", st, cellMin, 2, 'float'), cellSize, 2, 'float'))
        cellPixelW = rt.binary("*", rt.swizzle(cellSize, "x"), rt.swizzle(_u_fullResolution, "x"), 1, "float")
        cellPixelH = rt.binary("*", rt.swizzle(cellSize, "y"), rt.swizzle(_u_fullResolution, "y"), 1, "float")
        minDim = rt.component_wise("min", cellPixelW, cellPixelH, width=1)
        centered = rt.construct(2, rt.binary("-", cellUv, rt.f(0.5), 2, 'float'))
        centered = rt.assign_swizzle(centered, "x", rt.binary("*", rt.swizzle(centered, "x"), rt.fdiv(cellPixelW, minDim, 1), 1, "float"))
        centered = rt.assign_swizzle(centered, "y", rt.binary("*", rt.swizzle(centered, "y"), rt.fdiv(cellPixelH, minDim, 1), 1, "float"))
        halfW = rt.binary("*", rt.fdiv(cellPixelW, minDim, 1), rt.f(0.5), 1, "float")
        halfH = rt.binary("*", rt.fdiv(cellPixelH, minDim, 1), rt.f(0.5), 1, "float")
        baseVisualOffset = rt.binary("*", g.PHI, rt.f(7.0), 1, "float")
        baseVisualInt = rt.construct(1, rt.component_wise("floor", baseVisualOffset, width=1), base="int")
        baseVisualFrac = rt.component_wise("fract", baseVisualOffset, width=1)
        curVisualStep = baseVisualInt
        nextVisualStep = rt.binary("+", baseVisualInt, rt.i(1), 1, "int")
        visualBlend = rt.component_wise("smoothstep", rt.f(0.0), rt.f(1.0), baseVisualFrac, width=1)
        visualPhase = rt.f(0.0)
        rawVis = 0
        stepOff = 0
        nextOff = 0
        if rt.binary(">", period, rt.i(0)):
            visualPhase = rt.binary("+", rt.binary("*", loopT, rt.construct(1, period), 1, "float"), baseVisualFrac, 1, "float")
            rawVis = rt.construct(1, rt.component_wise("floor", visualPhase, width=1), base="int")
            stepOff = rt.binary("%", rt.binary("+", rt.binary("%", rawVis, period, 1, "int"), period, 1, "int"), period, 1, "int")
            nextOff = rt.binary("%", rt.binary("+", stepOff, rt.i(1), 1, "int"), period, 1, "int")
            curVisualStep = rt.binary("+", baseVisualInt, stepOff, 1, "int")
            nextVisualStep = rt.binary("+", baseVisualInt, nextOff, 1, "int")
            visualBlend = rt.component_wise("smoothstep", rt.f(0.0), rt.f(1.0), rt.component_wise("fract", visualPhase, width=1), width=1)
        finalCell = nm_lattice_ivec2__vec2(rt.construct(2, rt.binary("*", cellMin, rt.f(1000.0), 2, 'float')))
        shade = rt.component_wise("mix", shadeFromHash__uint(cellHash__ivec2_int_int_int_int(finalCell, rt.i(0), rt.i(2), curVisualStep, seedI)), shadeFromHash__uint(cellHash__ivec2_int_int_int_int(finalCell, rt.i(0), rt.i(2), nextVisualStep, seedI)), visualBlend, width=1)
        bgShade = rt.component_wise("mix", shadeFromHash__uint(cellHash__ivec2_int_int_int_int(finalCell, rt.i(0), rt.i(8), curVisualStep, seedI)), shadeFromHash__uint(cellHash__ivec2_int_int_int_int(finalCell, rt.i(0), rt.i(8), nextVisualStep, seedI)), visualBlend, width=1)
        curShapeType = fillType
        nextShapeType = fillType
        if rt.binary("==", modeType, rt.i(0)):
            curShapeType = rt.i(0)
            nextShapeType = rt.i(0)
        else:
            if rt.binary("==", fillType, rt.i(5)):
                curShapeType = rt.construct(1, rt.binary("%", cellHash__ivec2_int_int_int_int(finalCell, rt.i(0), rt.i(3), curVisualStep, seedI), rt.i(5), 1, "uint"), base="int")
                nextShapeType = rt.construct(1, rt.binary("%", cellHash__ivec2_int_int_int_int(finalCell, rt.i(0), rt.i(3), nextVisualStep, seedI), rt.i(5), 1, "uint"), base="int")
        curCorner = cellHash__ivec2_int_int_int_int(finalCell, rt.i(0), rt.i(4), curVisualStep, seedI)
        nextCorner = cellHash__ivec2_int_int_int_int(finalCell, rt.i(0), rt.i(4), nextVisualStep, seedI)
        curMask = drawShape__int_vec2_float_float_uint(curShapeType, centered, halfW, halfH, curCorner)
        nextMask = drawShape__int_vec2_float_float_uint(nextShapeType, centered, halfW, halfH, nextCorner)
        shapeMask = rt.component_wise("mix", curMask, nextMask, visualBlend, width=1)
        color = rt.component_wise("mix", bgShade, shade, shapeMask, width=1)
        result = rt.construct(3, color)
        blend = rt.binary("/", _u_inputMix, rt.f(100.0), 1, "float")
        curTexScale = rt.f(0.0)
        nextTexScale = rt.f(0.0)
        texScale = rt.f(0.0)
        texUv = rt.construct(2, 0.0)
        cellAspect = rt.f(0.0)
        texAspect = rt.f(0.0)
        ratio = rt.f(0.0)
        wrapMode = 0
        inputColor = rt.construct(3, 0.0)
        if rt.binary(">", blend, rt.f(0.0)):
            curTexScale = rt.binary("+", rt.f(0.3), rt.binary("*", cellRand__ivec2_int_int_int_int(finalCell, rt.i(0), rt.i(5), curVisualStep, seedI), rt.f(0.7), 1, "float"), 1, "float")
            nextTexScale = rt.binary("+", rt.f(0.3), rt.binary("*", cellRand__ivec2_int_int_int_int(finalCell, rt.i(0), rt.i(5), nextVisualStep, seedI), rt.f(0.7), 1, "float"), 1, "float")
            texScale = rt.component_wise("mix", curTexScale, nextTexScale, visualBlend, width=1)
            texUv = rt.copy_decl(cellUv, "float")
            cellAspect = rt.fdiv(rt.binary("*", rt.swizzle(cellSize, "x"), rt.swizzle(_u_fullResolution, "x"), 1, "float"), rt.binary("*", rt.swizzle(cellSize, "y"), rt.swizzle(_u_fullResolution, "y"), 1, "float"), 1)
            texAspect = rt.fdiv(rt.swizzle(_u_fullResolution, "x"), rt.swizzle(_u_fullResolution, "y"), 1)
            ratio = rt.fdiv(cellAspect, texAspect, 1)
            if rt.binary(">", ratio, rt.f(1.0)):
                texUv = rt.assign_swizzle(texUv, "x", rt.binary("+", rt.f(0.5), rt.binary("*", rt.binary("-", rt.swizzle(texUv, "x"), rt.f(0.5), 1, "float"), ratio, 1, "float"), 1, "float"))
            else:
                texUv = rt.assign_swizzle(texUv, "y", rt.binary("+", rt.f(0.5), rt.fdiv(rt.binary("-", rt.swizzle(texUv, "y"), rt.f(0.5), 1, "float"), ratio, 1), 1, "float"))
            (texUv.__setitem__(0, rt.binary("*", rt.swizzle(texUv, "x"), texScale, 1, "float")), texUv.__setitem__(1, rt.binary("*", rt.swizzle(texUv, "y"), texScale, 1, "float")), texUv)[-1]
            texUv = rt.assign_swizzle(texUv, "x", rt.binary("+", rt.swizzle(texUv, "x"), rt.binary("*", rt.component_wise("mix", cellRand__ivec2_int_int_int_int(finalCell, rt.i(0), rt.i(6), curVisualStep, seedI), cellRand__ivec2_int_int_int_int(finalCell, rt.i(0), rt.i(6), nextVisualStep, seedI), visualBlend, width=1), rt.binary("-", rt.f(1.0), texScale, 1, "float"), 1, "float"), 1, "float"))
            texUv = rt.assign_swizzle(texUv, "y", rt.binary("+", rt.swizzle(texUv, "y"), rt.binary("*", rt.component_wise("mix", cellRand__ivec2_int_int_int_int(finalCell, rt.i(0), rt.i(7), curVisualStep, seedI), cellRand__ivec2_int_int_int_int(finalCell, rt.i(0), rt.i(7), nextVisualStep, seedI), visualBlend, width=1), rt.binary("-", rt.f(1.0), texScale, 1, "float"), 1, "float"), 1, "float"))
            wrapMode = rt.construct(1, rt.component_wise("round", _u_wrap, width=1), base="int")
            if rt.binary("==", wrapMode, rt.i(0)):
                texUv[:] = rt.component_wise("abs", rt.construct(2, rt.binary("-", texUv, rt.construct(2, rt.binary("*", rt.f(2.0), rt.component_wise("floor", rt.binary("*", rt.binary("+", texUv, rt.f(1.0), 2, 'float'), rt.f(0.5), 2, 'float'), width=2), 2, 'float')), 2, 'float')), width=2)
            else:
                if rt.binary("==", wrapMode, rt.i(1)):
                    texUv[:] = rt.component_wise("mod", texUv, rt.f(1.0), width=2)
                else:
                    texUv[:] = rt.component_wise("clamp", texUv, rt.f(0.0), rt.f(1.0), width=2)
            inputColor = rt.swizzle(rt.texture(_u_inputTex, texUv), "rgb")
            result[:] = rt.component_wise("mix", result, inputColor, blend, width=3)
        if (bool(isOutline) and bool(rt.binary(">", _u_outline, rt.f(0.0)))):
            result[:] = rt.construct(3, rt.f(0.0))
        g.fragColor[:] = rt.construct(4, result, rt.f(1.0))
    main__void()
    _c = g.fragColor
    out[0] = rt.f32(_c[0]); out[1] = rt.f32(_c[1]); out[2] = rt.f32(_c[2]); out[3] = rt.f32(_c[3])
run_pixel.output_names = ('fragColor',)
