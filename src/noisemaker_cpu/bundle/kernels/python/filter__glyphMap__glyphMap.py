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
    _u_renderScale = U.get("renderScale", rt.f(0.0))
    _u_cellSize = U.get("cellSize", 0)
    _u_seed = U.get("seed", 0)
    _u_colorMode = U.get("colorMode", 0)
    g.fragColor = rt.construct(4, 0.0)
    g.GLYPH_COUNT = rt.i(16)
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
    def hash__ivec2_int(cell, seedValue):
        cell = rt.copy(cell, "int")
        folded = rt.construct(3, rt.construct(1, (rt.binary("*", rt.swizzle(cell, "x"), rt.i(2), 1, "int") if rt.binary(">=", rt.swizzle(cell, "x"), rt.i(0)) else rt.binary("+", rt.binary("*", rt.unary("-", rt.swizzle(cell, "x")), rt.i(2), 1, "int"), rt.i(1), 1, "int")), base="uint"), rt.construct(1, (rt.binary("*", rt.swizzle(cell, "y"), rt.i(2), 1, "int") if rt.binary(">=", rt.swizzle(cell, "y"), rt.i(0)) else rt.binary("+", rt.binary("*", rt.unary("-", rt.swizzle(cell, "y")), rt.i(2), 1, "int"), rt.i(1), 1, "int")), base="uint"), rt.construct(1, (rt.binary("*", seedValue, rt.i(2), 1, "int") if rt.binary(">=", seedValue, rt.i(0)) else rt.binary("+", rt.binary("*", rt.unary("-", seedValue), rt.i(2), 1, "int"), rt.i(1), 1, "int")), base="uint"), base="uint")
        return rt.binary("/", rt.construct(1, rt.swizzle(nm_pcg3d__uvec3(folded), "x")), rt.construct(1, rt.i(4294967295)), 1, "float")
    def glyphPixel__int_int_int(_g, x, y):
        row = rt.i(0)
        if rt.binary("==", _g, rt.i(0)):
            return rt.f(0.0)
        else:
            if rt.binary("==", _g, rt.i(1)):
                if rt.binary("==", y, rt.i(5)):
                    row = rt.i(4)
                else:
                    return rt.f(0.0)
            else:
                if rt.binary("==", _g, rt.i(2)):
                    if (bool(rt.binary("==", y, rt.i(1))) or bool(rt.binary("==", y, rt.i(5)))):
                        row = rt.i(4)
                    else:
                        return rt.f(0.0)
                else:
                    if rt.binary("==", _g, rt.i(3)):
                        if rt.binary("==", y, rt.i(3)):
                            row = rt.i(14)
                        else:
                            return rt.f(0.0)
                    else:
                        if rt.binary("==", _g, rt.i(4)):
                            if (bool((bool((bool(rt.binary("==", y, rt.i(1))) or bool(rt.binary("==", y, rt.i(2))))) or bool(rt.binary("==", y, rt.i(4))))) or bool(rt.binary("==", y, rt.i(5)))):
                                row = rt.i(4)
                            else:
                                if rt.binary("==", y, rt.i(3)):
                                    row = rt.i(14)
                                else:
                                    return rt.f(0.0)
                        else:
                            if rt.binary("==", _g, rt.i(5)):
                                if (bool(rt.binary("==", y, rt.i(2))) or bool(rt.binary("==", y, rt.i(4)))):
                                    row = rt.i(14)
                                else:
                                    return rt.f(0.0)
                            else:
                                if rt.binary("==", _g, rt.i(6)):
                                    if (bool(rt.binary("==", y, rt.i(1))) or bool(rt.binary("==", y, rt.i(5)))):
                                        row = rt.i(10)
                                    else:
                                        if (bool(rt.binary("==", y, rt.i(2))) or bool(rt.binary("==", y, rt.i(4)))):
                                            row = rt.i(4)
                                        else:
                                            if rt.binary("==", y, rt.i(3)):
                                                row = rt.i(14)
                                            else:
                                                return rt.f(0.0)
                                else:
                                    if rt.binary("==", _g, rt.i(7)):
                                        if (bool(rt.binary("==", y, rt.i(2))) or bool(rt.binary("==", y, rt.i(5)))):
                                            row = rt.i(14)
                                        else:
                                            if (bool(rt.binary("==", y, rt.i(3))) or bool(rt.binary("==", y, rt.i(4)))):
                                                row = rt.i(10)
                                            else:
                                                return rt.f(0.0)
                                    else:
                                        if rt.binary("==", _g, rt.i(8)):
                                            if (bool((bool((bool(rt.binary("==", y, rt.i(1))) or bool(rt.binary("==", y, rt.i(2))))) or bool(rt.binary("==", y, rt.i(4))))) or bool(rt.binary("==", y, rt.i(5)))):
                                                row = rt.i(10)
                                            else:
                                                if rt.binary("==", y, rt.i(3)):
                                                    row = rt.i(4)
                                                else:
                                                    return rt.f(0.0)
                                        else:
                                            if rt.binary("==", _g, rt.i(9)):
                                                if (bool((bool(rt.binary("==", y, rt.i(1))) or bool(rt.binary("==", y, rt.i(3))))) or bool(rt.binary("==", y, rt.i(5)))):
                                                    row = rt.i(10)
                                                else:
                                                    if (bool(rt.binary("==", y, rt.i(2))) or bool(rt.binary("==", y, rt.i(4)))):
                                                        row = rt.i(31)
                                                    else:
                                                        return rt.f(0.0)
                                            else:
                                                if rt.binary("==", _g, rt.i(10)):
                                                    if rt.binary("==", y, rt.i(0)):
                                                        row = rt.i(25)
                                                    else:
                                                        if rt.binary("==", y, rt.i(1)):
                                                            row = rt.i(26)
                                                        else:
                                                            if rt.binary("==", y, rt.i(2)):
                                                                row = rt.i(4)
                                                            else:
                                                                if rt.binary("==", y, rt.i(3)):
                                                                    row = rt.i(9)
                                                                else:
                                                                    if rt.binary("==", y, rt.i(4)):
                                                                        row = rt.i(11)
                                                                    else:
                                                                        if rt.binary("==", y, rt.i(5)):
                                                                            row = rt.i(19)
                                                                        else:
                                                                            return rt.f(0.0)
                                                else:
                                                    if rt.binary("==", _g, rt.i(11)):
                                                        if rt.binary("==", y, rt.i(0)):
                                                            row = rt.i(4)
                                                        else:
                                                            if rt.binary("==", y, rt.i(1)):
                                                                row = rt.i(10)
                                                            else:
                                                                if rt.binary("==", y, rt.i(2)):
                                                                    row = rt.i(17)
                                                                else:
                                                                    if rt.binary("==", y, rt.i(3)):
                                                                        row = rt.i(31)
                                                                    else:
                                                                        if (bool(rt.binary("==", y, rt.i(4))) or bool(rt.binary("==", y, rt.i(5)))):
                                                                            row = rt.i(17)
                                                                        else:
                                                                            return rt.f(0.0)
                                                    else:
                                                        if rt.binary("==", _g, rt.i(12)):
                                                            if (bool(rt.binary("==", y, rt.i(0))) or bool(rt.binary("==", y, rt.i(1)))):
                                                                row = rt.i(17)
                                                            else:
                                                                if (bool(rt.binary("==", y, rt.i(2))) or bool(rt.binary("==", y, rt.i(3)))):
                                                                    row = rt.i(21)
                                                                else:
                                                                    if rt.binary("==", y, rt.i(4)):
                                                                        row = rt.i(27)
                                                                    else:
                                                                        if rt.binary("==", y, rt.i(5)):
                                                                            row = rt.i(10)
                                                                        else:
                                                                            return rt.f(0.0)
                                                        else:
                                                            if rt.binary("==", _g, rt.i(13)):
                                                                if rt.binary("==", y, rt.i(0)):
                                                                    row = rt.i(17)
                                                                else:
                                                                    if rt.binary("==", y, rt.i(1)):
                                                                        row = rt.i(27)
                                                                    else:
                                                                        if (bool(rt.binary("==", y, rt.i(2))) or bool(rt.binary("==", y, rt.i(3)))):
                                                                            row = rt.i(21)
                                                                        else:
                                                                            if (bool(rt.binary("==", y, rt.i(4))) or bool(rt.binary("==", y, rt.i(5)))):
                                                                                row = rt.i(17)
                                                                            else:
                                                                                return rt.f(0.0)
                                                            else:
                                                                if rt.binary("==", _g, rt.i(14)):
                                                                    if (bool(rt.binary("==", y, rt.i(0))) or bool(rt.binary("==", y, rt.i(6)))):
                                                                        row = rt.i(14)
                                                                    else:
                                                                        if rt.binary("==", y, rt.i(1)):
                                                                            row = rt.i(17)
                                                                        else:
                                                                            if rt.binary("==", y, rt.i(2)):
                                                                                row = rt.i(23)
                                                                            else:
                                                                                if rt.binary("==", y, rt.i(3)):
                                                                                    row = rt.i(21)
                                                                                else:
                                                                                    if rt.binary("==", y, rt.i(4)):
                                                                                        row = rt.i(22)
                                                                                    else:
                                                                                        if rt.binary("==", y, rt.i(5)):
                                                                                            row = rt.i(16)
                                                                                        else:
                                                                                            return rt.f(0.0)
                                                                else:
                                                                    return rt.f(1.0)
        bit = rt.binary("&", rt.binary(">>", row, rt.binary("-", rt.i(4), x, 1, "int"), 1, "int"), rt.i(1), 1, "int")
        return rt.construct(1, bit)
    def sampleInputAt__vec2_ivec2(globalPx, texSize):
        globalPx = rt.copy(globalPx, "float")
        texSize = rt.copy(texSize, "int")
        maxCoord = rt.binary("-", texSize, rt.construct(2, rt.i(1), base="int"), 2, "int")
        coord = rt.component_wise("clamp", rt.binary("-", rt.construct(2, rt.component_wise("floor", globalPx, width=2), base="int"), rt.construct(2, _u_tileOffset, base="int"), 2, "int"), rt.construct(2, rt.i(0), base="int"), maxCoord, width=2)
        return rt.texel_fetch(_u_inputTex, coord, rt.i(0))
    def main__void():
        texSize = rt.texture_size(_u_inputTex)
        resolution = rt.construct(2, texSize)
        pixelCoord = rt.construct(2, rt.binary("+", rt.swizzle(ctx.frag_coord, "xy"), _u_tileOffset, 2, 'float'))
        cs = rt.component_wise("max", rt.construct(1, rt.binary("*", rt.construct(1, _u_cellSize), _u_renderScale, 1, "float"), base="int"), rt.i(1), width=1)
        isTileRendering = rt.component_wise("any", rt.component_wise("notEqual", _u_fullResolution, resolution, width=2), width=2)
        if isTileRendering:
            cs = rt.component_wise("min", cs, rt.i(512), width=1)
        csf = rt.construct(1, cs)
        cellIndex = rt.component_wise("floor", rt.fdiv(pixelCoord, csf, 2), width=2)
        localPos = rt.component_wise("fract", rt.fdiv(pixelCoord, csf, 2), width=2)
        gx = rt.construct(1, rt.component_wise("floor", rt.binary("*", rt.swizzle(localPos, "x"), rt.f(5.0), 1, "float"), width=1), base="int")
        gy = rt.binary("-", rt.i(6), rt.component_wise("clamp", rt.construct(1, rt.component_wise("floor", rt.binary("*", rt.swizzle(localPos, "y"), rt.f(7.0), 1, "float"), width=1), base="int"), rt.i(0), rt.i(6), width=1), 1, "int")
        gx = rt.component_wise("clamp", gx, rt.i(0), rt.i(4), width=1)
        cellCenter = rt.construct(2, rt.binary("*", rt.binary("+", cellIndex, rt.f(0.5), 2, 'float'), csf, 2, 'float'))
        srcColor = sampleInputAt__vec2_ivec2(cellCenter, texSize)
        luma = rt.dot(rt.swizzle(srcColor, "rgb"), rt.construct(3, rt.f(0.299), rt.f(0.587), rt.f(0.114)))
        glyphIdx = rt.construct(1, rt.component_wise("floor", rt.binary("*", luma, rt.construct(1, g.GLYPH_COUNT), 1, "float"), width=1), base="int")
        glyphIdx = rt.component_wise("clamp", glyphIdx, rt.i(0), rt.binary("-", g.GLYPH_COUNT, rt.i(1), 1, "int"), width=1)
        cellHash = hash__ivec2_int(rt.construct(2, cellIndex, base="int"), _u_seed)
        variant = rt.construct(1, rt.component_wise("floor", rt.binary("*", cellHash, rt.f(3.0), 1, "float"), width=1), base="int")
        if (bool((bool(rt.binary("==", variant, rt.i(1))) and bool(rt.binary(">", glyphIdx, rt.i(0))))) and bool(rt.binary("<", glyphIdx, rt.binary("-", g.GLYPH_COUNT, rt.i(1), 1, "int")))):
            glyphIdx = glyphIdx
        else:
            if (bool(rt.binary("==", variant, rt.i(2))) and bool(rt.binary(">", glyphIdx, rt.i(1)))):
                glyphIdx = rt.binary("-", glyphIdx, rt.i(1), 1, "int")
        glyphVal = glyphPixel__int_int_int(glyphIdx, gx, gy)
        if rt.binary(">", _u_colorMode, rt.i(0)):
            g.fragColor[:] = rt.construct(4, rt.binary("*", rt.swizzle(srcColor, "rgb"), glyphVal, 3, 'float'), rt.f(1.0))
        else:
            g.fragColor[:] = rt.construct(4, rt.construct(3, glyphVal), rt.f(1.0))
    main__void()
    _c = g.fragColor
    out[0] = rt.f32(_c[0]); out[1] = rt.f32(_c[1]); out[2] = rt.f32(_c[2]); out[3] = rt.f32(_c[3])
run_pixel.output_names = ('fragColor',)
