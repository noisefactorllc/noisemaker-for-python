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
    _u_ditherType = U.get("ditherType", 0)
    _u_threshold = U.get("threshold", rt.f(0.0))
    _u_matrixScale = U.get("matrixScale", rt.f(0.0))
    _u_renderScale = U.get("renderScale", rt.f(0.0))
    _u_palette = U.get("palette", 0)
    _u_levels = U.get("levels", 0)
    _u_time = U.get("time", rt.f(0.0))
    _u_mixAmount = U.get("mixAmount", rt.f(0.0))
    g.fragColor = rt.construct(4, 0.0)
    g.DITHER_BAYER_2X2 = rt.i(0)
    g.DITHER_BAYER_4X4 = rt.i(1)
    g.DITHER_BAYER_8X8 = rt.i(2)
    g.DITHER_DOT = rt.i(3)
    g.DITHER_LINE = rt.i(4)
    g.DITHER_CROSSHATCH = rt.i(5)
    g.DITHER_NOISE = rt.i(6)
    g.DITHER_ERROR_DIFFUSION = rt.i(7)
    g.PALETTE_INPUT = rt.i(0)
    g.PALETTE_MONOCHROME = rt.i(1)
    g.PALETTE_DOT_MATRIX_GREEN = rt.i(2)
    g.PALETTE_AMBER = rt.i(3)
    g.PALETTE_PICO8 = rt.i(4)
    g.PALETTE_C64 = rt.i(5)
    g.PALETTE_CGA = rt.i(6)
    g.PALETTE_ZX_SPECTRUM = rt.i(7)
    g.PALETTE_APPLE_II = rt.i(8)
    g.PALETTE_EGA = rt.i(9)
    g.bayer2x2 = rt.construct(16, rt.f(0.0), rt.f(0.5), rt.f(0.0), rt.f(0.5), rt.f(0.75), rt.f(0.25), rt.f(0.75), rt.f(0.25), rt.f(0.0), rt.f(0.5), rt.f(0.0), rt.f(0.5), rt.f(0.75), rt.f(0.25), rt.f(0.75), rt.f(0.25))
    g.bayer4x4 = rt.construct(16, rt.f(0.0), rt.f(0.5), rt.f(0.125), rt.f(0.625), rt.f(0.75), rt.f(0.25), rt.f(0.875), rt.f(0.375), rt.f(0.1875), rt.f(0.6875), rt.f(0.0625), rt.f(0.5625), rt.f(0.9375), rt.f(0.4375), rt.f(0.8125), rt.f(0.3125))
    g.DOT_MATRIX = rt.array([rt.construct(3, rt.f(0.06), rt.f(0.22), rt.f(0.06)), rt.construct(3, rt.f(0.19), rt.f(0.38), rt.f(0.19)), rt.construct(3, rt.f(0.55), rt.f(0.67), rt.f(0.06)), rt.construct(3, rt.f(0.61), rt.f(0.74), rt.f(0.06))])
    g.AMBER = rt.array([rt.construct(3, rt.f(0.0), rt.f(0.0), rt.f(0.0)), rt.construct(3, rt.f(0.4), rt.f(0.2), rt.f(0.0)), rt.construct(3, rt.f(0.8), rt.f(0.4), rt.f(0.0)), rt.construct(3, rt.f(1.0), rt.f(0.6), rt.f(0.0))])
    g.PICO8 = rt.array([rt.construct(3, rt.f(0.0), rt.f(0.0), rt.f(0.0)), rt.construct(3, rt.f(0.114), rt.f(0.169), rt.f(0.325)), rt.construct(3, rt.f(0.494), rt.f(0.145), rt.f(0.325)), rt.construct(3, rt.f(0.0), rt.f(0.529), rt.f(0.318)), rt.construct(3, rt.f(0.671), rt.f(0.322), rt.f(0.212)), rt.construct(3, rt.f(0.373), rt.f(0.341), rt.f(0.31)), rt.construct(3, rt.f(0.761), rt.f(0.765), rt.f(0.78)), rt.construct(3, rt.f(1.0), rt.f(0.945), rt.f(0.91)), rt.construct(3, rt.f(1.0), rt.f(0.0), rt.f(0.302)), rt.construct(3, rt.f(1.0), rt.f(0.639), rt.f(0.0)), rt.construct(3, rt.f(1.0), rt.f(0.925), rt.f(0.153)), rt.construct(3, rt.f(0.0), rt.f(0.894), rt.f(0.212)), rt.construct(3, rt.f(0.161), rt.f(0.678), rt.f(1.0)), rt.construct(3, rt.f(0.514), rt.f(0.463), rt.f(0.612)), rt.construct(3, rt.f(1.0), rt.f(0.467), rt.f(0.659)), rt.construct(3, rt.f(1.0), rt.f(0.8), rt.f(0.667))])
    g.C64 = rt.array([rt.construct(3, rt.f(0.0), rt.f(0.0), rt.f(0.0)), rt.construct(3, rt.f(1.0), rt.f(1.0), rt.f(1.0)), rt.construct(3, rt.f(0.533), rt.f(0.0), rt.f(0.0)), rt.construct(3, rt.f(0.667), rt.f(1.0), rt.f(0.933)), rt.construct(3, rt.f(0.8), rt.f(0.267), rt.f(0.8)), rt.construct(3, rt.f(0.0), rt.f(0.8), rt.f(0.333)), rt.construct(3, rt.f(0.0), rt.f(0.0), rt.f(0.667)), rt.construct(3, rt.f(0.933), rt.f(0.933), rt.f(0.467)), rt.construct(3, rt.f(0.867), rt.f(0.533), rt.f(0.333)), rt.construct(3, rt.f(0.4), rt.f(0.267), rt.f(0.0)), rt.construct(3, rt.f(1.0), rt.f(0.467), rt.f(0.467)), rt.construct(3, rt.f(0.2), rt.f(0.2), rt.f(0.2)), rt.construct(3, rt.f(0.467), rt.f(0.467), rt.f(0.467)), rt.construct(3, rt.f(0.667), rt.f(1.0), rt.f(0.4)), rt.construct(3, rt.f(0.0), rt.f(0.533), rt.f(1.0)), rt.construct(3, rt.f(0.6), rt.f(0.6), rt.f(0.6))])
    g.CGA = rt.array([rt.construct(3, rt.f(0.0), rt.f(0.0), rt.f(0.0)), rt.construct(3, rt.f(0.0), rt.f(1.0), rt.f(1.0)), rt.construct(3, rt.f(1.0), rt.f(0.0), rt.f(1.0)), rt.construct(3, rt.f(1.0), rt.f(1.0), rt.f(1.0))])
    g.ZX_SPECTRUM = rt.array([rt.construct(3, rt.f(0.0), rt.f(0.0), rt.f(0.0)), rt.construct(3, rt.f(0.0), rt.f(0.0), rt.f(0.839)), rt.construct(3, rt.f(0.839), rt.f(0.0), rt.f(0.0)), rt.construct(3, rt.f(0.839), rt.f(0.0), rt.f(0.839)), rt.construct(3, rt.f(0.0), rt.f(0.839), rt.f(0.0)), rt.construct(3, rt.f(0.0), rt.f(0.839), rt.f(0.839)), rt.construct(3, rt.f(0.839), rt.f(0.839), rt.f(0.0)), rt.construct(3, rt.f(0.839), rt.f(0.839), rt.f(0.839)), rt.construct(3, rt.f(0.0), rt.f(0.0), rt.f(1.0)), rt.construct(3, rt.f(1.0), rt.f(0.0), rt.f(0.0)), rt.construct(3, rt.f(1.0), rt.f(0.0), rt.f(1.0)), rt.construct(3, rt.f(0.0), rt.f(1.0), rt.f(0.0)), rt.construct(3, rt.f(0.0), rt.f(1.0), rt.f(1.0)), rt.construct(3, rt.f(1.0), rt.f(1.0), rt.f(0.0)), rt.construct(3, rt.f(1.0), rt.f(1.0), rt.f(1.0))])
    g.APPLE_II = rt.array([rt.construct(3, rt.f(0.0), rt.f(0.0), rt.f(0.0)), rt.construct(3, rt.f(0.882), rt.f(0.0), rt.f(0.494)), rt.construct(3, rt.f(0.247), rt.f(0.0), rt.f(0.682)), rt.construct(3, rt.f(1.0), rt.f(0.0), rt.f(1.0)), rt.construct(3, rt.f(0.0), rt.f(0.494), rt.f(0.263)), rt.construct(3, rt.f(0.502), rt.f(0.502), rt.f(0.502)), rt.construct(3, rt.f(0.0), rt.f(0.325), rt.f(1.0)), rt.construct(3, rt.f(0.667), rt.f(0.671), rt.f(1.0)), rt.construct(3, rt.f(0.502), rt.f(0.302), rt.f(0.0)), rt.construct(3, rt.f(1.0), rt.f(0.467), rt.f(0.0)), rt.construct(3, rt.f(0.502), rt.f(0.502), rt.f(0.502)), rt.construct(3, rt.f(1.0), rt.f(0.616), rt.f(0.667)), rt.construct(3, rt.f(0.0), rt.f(0.831), rt.f(0.0)), rt.construct(3, rt.f(1.0), rt.f(1.0), rt.f(0.0)), rt.construct(3, rt.f(0.333), rt.f(1.0), rt.f(0.557)), rt.construct(3, rt.f(1.0), rt.f(1.0), rt.f(1.0))])
    g.EGA = rt.array([rt.construct(3, rt.f(0.0), rt.f(0.0), rt.f(0.0)), rt.construct(3, rt.f(0.0), rt.f(0.0), rt.f(0.667)), rt.construct(3, rt.f(0.0), rt.f(0.667), rt.f(0.0)), rt.construct(3, rt.f(0.0), rt.f(0.667), rt.f(0.667)), rt.construct(3, rt.f(0.667), rt.f(0.0), rt.f(0.0)), rt.construct(3, rt.f(0.667), rt.f(0.0), rt.f(0.667)), rt.construct(3, rt.f(0.667), rt.f(0.333), rt.f(0.0)), rt.construct(3, rt.f(0.667), rt.f(0.667), rt.f(0.667)), rt.construct(3, rt.f(0.333), rt.f(0.333), rt.f(0.333)), rt.construct(3, rt.f(0.333), rt.f(0.333), rt.f(1.0)), rt.construct(3, rt.f(0.333), rt.f(1.0), rt.f(0.333)), rt.construct(3, rt.f(0.333), rt.f(1.0), rt.f(1.0)), rt.construct(3, rt.f(1.0), rt.f(0.333), rt.f(0.333)), rt.construct(3, rt.f(1.0), rt.f(0.333), rt.f(1.0)), rt.construct(3, rt.f(1.0), rt.f(1.0), rt.f(0.333)), rt.construct(3, rt.f(1.0), rt.f(1.0), rt.f(1.0))])
    g.FS_BLOCK = rt.i(4)
    g.FS_APRON_MIN = rt.i(4)
    g.FS_APRON_MAX = rt.i(11)
    g.FS_RPAD = rt.i(2)
    g.FS_ERR_W = rt.binary("+", rt.binary("+", rt.binary("+", g.FS_BLOCK, g.FS_APRON_MAX, 1, "int"), g.FS_RPAD, 1, "int"), rt.i(1), 1, "int")
    def getBayer8x8__int_int(x, y):
        x = rt.binary("&", x, rt.i(7), 1, "int")
        y = rt.binary("&", y, rt.i(7), 1, "int")
        if rt.binary("==", y, rt.i(0)):
            if rt.binary("==", x, rt.i(0)):
                return rt.f(0.0)
            if rt.binary("==", x, rt.i(1)):
                return rt.f(0.5)
            if rt.binary("==", x, rt.i(2)):
                return rt.f(0.125)
            if rt.binary("==", x, rt.i(3)):
                return rt.f(0.625)
            if rt.binary("==", x, rt.i(4)):
                return rt.f(0.03125)
            if rt.binary("==", x, rt.i(5)):
                return rt.f(0.53125)
            if rt.binary("==", x, rt.i(6)):
                return rt.f(0.15625)
            return rt.f(0.65625)
        if rt.binary("==", y, rt.i(1)):
            if rt.binary("==", x, rt.i(0)):
                return rt.f(0.75)
            if rt.binary("==", x, rt.i(1)):
                return rt.f(0.25)
            if rt.binary("==", x, rt.i(2)):
                return rt.f(0.875)
            if rt.binary("==", x, rt.i(3)):
                return rt.f(0.375)
            if rt.binary("==", x, rt.i(4)):
                return rt.f(0.78125)
            if rt.binary("==", x, rt.i(5)):
                return rt.f(0.28125)
            if rt.binary("==", x, rt.i(6)):
                return rt.f(0.90625)
            return rt.f(0.40625)
        if rt.binary("==", y, rt.i(2)):
            if rt.binary("==", x, rt.i(0)):
                return rt.f(0.1875)
            if rt.binary("==", x, rt.i(1)):
                return rt.f(0.6875)
            if rt.binary("==", x, rt.i(2)):
                return rt.f(0.0625)
            if rt.binary("==", x, rt.i(3)):
                return rt.f(0.5625)
            if rt.binary("==", x, rt.i(4)):
                return rt.f(0.21875)
            if rt.binary("==", x, rt.i(5)):
                return rt.f(0.71875)
            if rt.binary("==", x, rt.i(6)):
                return rt.f(0.09375)
            return rt.f(0.59375)
        if rt.binary("==", y, rt.i(3)):
            if rt.binary("==", x, rt.i(0)):
                return rt.f(0.9375)
            if rt.binary("==", x, rt.i(1)):
                return rt.f(0.4375)
            if rt.binary("==", x, rt.i(2)):
                return rt.f(0.8125)
            if rt.binary("==", x, rt.i(3)):
                return rt.f(0.3125)
            if rt.binary("==", x, rt.i(4)):
                return rt.f(0.96875)
            if rt.binary("==", x, rt.i(5)):
                return rt.f(0.46875)
            if rt.binary("==", x, rt.i(6)):
                return rt.f(0.84375)
            return rt.f(0.34375)
        if rt.binary("==", y, rt.i(4)):
            if rt.binary("==", x, rt.i(0)):
                return rt.f(0.046875)
            if rt.binary("==", x, rt.i(1)):
                return rt.f(0.546875)
            if rt.binary("==", x, rt.i(2)):
                return rt.f(0.171875)
            if rt.binary("==", x, rt.i(3)):
                return rt.f(0.671875)
            if rt.binary("==", x, rt.i(4)):
                return rt.f(0.015625)
            if rt.binary("==", x, rt.i(5)):
                return rt.f(0.515625)
            if rt.binary("==", x, rt.i(6)):
                return rt.f(0.140625)
            return rt.f(0.640625)
        if rt.binary("==", y, rt.i(5)):
            if rt.binary("==", x, rt.i(0)):
                return rt.f(0.796875)
            if rt.binary("==", x, rt.i(1)):
                return rt.f(0.296875)
            if rt.binary("==", x, rt.i(2)):
                return rt.f(0.921875)
            if rt.binary("==", x, rt.i(3)):
                return rt.f(0.421875)
            if rt.binary("==", x, rt.i(4)):
                return rt.f(0.765625)
            if rt.binary("==", x, rt.i(5)):
                return rt.f(0.265625)
            if rt.binary("==", x, rt.i(6)):
                return rt.f(0.890625)
            return rt.f(0.390625)
        if rt.binary("==", y, rt.i(6)):
            if rt.binary("==", x, rt.i(0)):
                return rt.f(0.234375)
            if rt.binary("==", x, rt.i(1)):
                return rt.f(0.734375)
            if rt.binary("==", x, rt.i(2)):
                return rt.f(0.109375)
            if rt.binary("==", x, rt.i(3)):
                return rt.f(0.609375)
            if rt.binary("==", x, rt.i(4)):
                return rt.f(0.203125)
            if rt.binary("==", x, rt.i(5)):
                return rt.f(0.703125)
            if rt.binary("==", x, rt.i(6)):
                return rt.f(0.078125)
            return rt.f(0.578125)
        if rt.binary("==", x, rt.i(0)):
            return rt.f(0.984375)
        if rt.binary("==", x, rt.i(1)):
            return rt.f(0.484375)
        if rt.binary("==", x, rt.i(2)):
            return rt.f(0.859375)
        if rt.binary("==", x, rt.i(3)):
            return rt.f(0.359375)
        if rt.binary("==", x, rt.i(4)):
            return rt.f(0.953125)
        if rt.binary("==", x, rt.i(5)):
            return rt.f(0.453125)
        if rt.binary("==", x, rt.i(6)):
            return rt.f(0.828125)
        return rt.f(0.328125)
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
    def hash__ivec2_uint(cell, phaseBits):
        cell = rt.copy(cell, "int")
        folded = rt.construct(3, rt.construct(1, (rt.binary("*", rt.swizzle(cell, "x"), rt.i(2), 1, "int") if rt.binary(">=", rt.swizzle(cell, "x"), rt.i(0)) else rt.binary("+", rt.binary("*", rt.unary("-", rt.swizzle(cell, "x")), rt.i(2), 1, "int"), rt.i(1), 1, "int")), base="uint"), rt.construct(1, (rt.binary("*", rt.swizzle(cell, "y"), rt.i(2), 1, "int") if rt.binary(">=", rt.swizzle(cell, "y"), rt.i(0)) else rt.binary("+", rt.binary("*", rt.unary("-", rt.swizzle(cell, "y")), rt.i(2), 1, "int"), rt.i(1), 1, "int")), base="uint"), phaseBits, base="uint")
        return rt.binary("/", rt.construct(1, rt.swizzle(nm_pcg3d__uvec3(folded), "x")), rt.construct(1, rt.i(4294967295)), 1, "float")
    def dotPattern__vec2_float(uv, scale):
        uv = rt.copy(uv, "float")
        p = rt.construct(2, rt.binary("*", uv, scale, 2, 'float'))
        c = rt.construct(2, rt.binary("+", rt.component_wise("floor", p, width=2), rt.f(0.5), 2, 'float'))
        d = rt.length(rt.construct(2, rt.binary("-", rt.component_wise("fract", p, width=2), rt.f(0.5), 2, 'float')))
        return rt.component_wise("smoothstep", rt.f(0.5), rt.f(0.0), d, width=1)
    def linePattern__vec2_float(uv, scale):
        uv = rt.copy(uv, "float")
        p = rt.binary("*", rt.swizzle(uv, "y"), scale, 1, "float")
        return rt.binary("*", rt.component_wise("abs", rt.binary("-", rt.component_wise("fract", p, width=1), rt.f(0.5), 1, "float"), width=1), rt.f(2.0), 1, "float")
    def crosshatchPattern__vec2_float(uv, scale):
        uv = rt.copy(uv, "float")
        p = rt.construct(2, rt.binary("*", uv, scale, 2, 'float'))
        line1 = rt.binary("*", rt.component_wise("abs", rt.binary("-", rt.component_wise("fract", rt.binary("+", rt.swizzle(p, "x"), rt.swizzle(p, "y"), 1, "float"), width=1), rt.f(0.5), 1, "float"), width=1), rt.f(2.0), 1, "float")
        line2 = rt.binary("*", rt.component_wise("abs", rt.binary("-", rt.component_wise("fract", rt.binary("-", rt.swizzle(p, "x"), rt.swizzle(p, "y"), 1, "float"), width=1), rt.f(0.5), 1, "float"), width=1), rt.f(2.0), 1, "float")
        return rt.component_wise("min", line1, line2, width=1)
    def getDitherThreshold__vec2_int_float(pixelCoord, type, scale):
        pixelCoord = rt.copy(pixelCoord, "float")
        scaledCoord = rt.component_wise("floor", rt.binary("/", pixelCoord, scale, 2, 'float'), width=2)
        x = rt.construct(1, rt.swizzle(scaledCoord, "x"), base="int")
        y = rt.construct(1, rt.swizzle(scaledCoord, "y"), base="int")
        phase = rt.f(0.0)
        if rt.binary("==", type, g.DITHER_BAYER_2X2):
            return rt.mat_col(g.bayer2x2, rt.binary("&", y, rt.i(1), 1, "int"), 4)[int(rt.binary("&", x, rt.i(1), 1, "int"))]
        else:
            if rt.binary("==", type, g.DITHER_BAYER_4X4):
                return rt.mat_col(g.bayer4x4, rt.binary("&", y, rt.i(3), 1, "int"), 4)[int(rt.binary("&", x, rt.i(3), 1, "int"))]
            else:
                if rt.binary("==", type, g.DITHER_BAYER_8X8):
                    return getBayer8x8__int_int(x, y)
                else:
                    if rt.binary("==", type, g.DITHER_DOT):
                        return dotPattern__vec2_float(pixelCoord, rt.binary("/", rt.f(1.0), rt.binary("*", rt.f(8.0), scale, 1, "float"), 1, "float"))
                    else:
                        if rt.binary("==", type, g.DITHER_LINE):
                            return linePattern__vec2_float(pixelCoord, rt.binary("/", rt.f(1.0), rt.binary("*", rt.f(8.0), scale, 1, "float"), 1, "float"))
                        else:
                            if rt.binary("==", type, g.DITHER_CROSSHATCH):
                                return crosshatchPattern__vec2_float(pixelCoord, rt.binary("/", rt.f(1.0), rt.binary("*", rt.f(8.0), scale, 1, "float"), 1, "float"))
                            else:
                                if rt.binary("==", type, g.DITHER_NOISE):
                                    phase = rt.component_wise("fract", _u_time, width=1)
                                    return hash__ivec2_uint(rt.construct(2, scaledCoord, base="int"), rt.float_bits_to_uint(rt.binary("*", phase, rt.f(0.001), 1, "float")))
        return rt.f(0.5)
    def quantizeWithDither__vec3_float_float_float(color, levels, ditherValue, thresh):
        color = rt.copy(color, "float")
        adjustedDither = rt.binary("+", rt.binary("-", ditherValue, rt.f(0.5), 1, "float"), thresh, 1, "float")
        dithered = rt.construct(3, rt.binary("+", color, rt.binary("/", adjustedDither, levels, 1, "float"), 3, 'float'))
        return rt.construct(3, rt.binary("/", rt.component_wise("floor", rt.binary("*", dithered, levels, 3, 'float'), width=3), rt.binary("-", levels, rt.f(1.0), 1, "float"), 3, 'float'))
    def colorDistance__vec3_vec3(a, b):
        a = rt.copy(a, "float")
        b = rt.copy(b, "float")
        diff = rt.construct(3, rt.binary("-", a, b, 3, 'float'))
        return rt.dot(diff, diff)
    def findClosest4__vec3_vec3(color, pal):
        color = rt.copy(color, "float")
        pal = rt.copy(pal, "float")
        closest = pal[int(rt.i(0))]
        minDist = colorDistance__vec3_vec3(color, pal[int(rt.i(0))])
        i = rt.i(1)
        _for0_first = True
        for _for0 in range(1048576):
            if not _for0_first:
                i = rt.binary("+", i, rt.i(1), 1, "int")
            _for0_first = False
            if not (rt.binary("<", i, rt.i(4))):
                break
            dist = colorDistance__vec3_vec3(color, pal[int(i)])
            if rt.binary("<", dist, minDist):
                minDist = dist
                closest[:] = pal[int(i)]
        return closest
    def findClosest15__vec3_vec3(color, pal):
        color = rt.copy(color, "float")
        pal = rt.copy(pal, "float")
        closest = pal[int(rt.i(0))]
        minDist = colorDistance__vec3_vec3(color, pal[int(rt.i(0))])
        i = rt.i(1)
        _for1_first = True
        for _for1 in range(1048576):
            if not _for1_first:
                i = rt.binary("+", i, rt.i(1), 1, "int")
            _for1_first = False
            if not (rt.binary("<", i, rt.i(15))):
                break
            dist = colorDistance__vec3_vec3(color, pal[int(i)])
            if rt.binary("<", dist, minDist):
                minDist = dist
                closest[:] = pal[int(i)]
        return closest
    def findClosest16__vec3_vec3(color, pal):
        color = rt.copy(color, "float")
        pal = rt.copy(pal, "float")
        closest = pal[int(rt.i(0))]
        minDist = colorDistance__vec3_vec3(color, pal[int(rt.i(0))])
        i = rt.i(1)
        _for2_first = True
        for _for2 in range(1048576):
            if not _for2_first:
                i = rt.binary("+", i, rt.i(1), 1, "int")
            _for2_first = False
            if not (rt.binary("<", i, rt.i(16))):
                break
            dist = colorDistance__vec3_vec3(color, pal[int(i)])
            if rt.binary("<", dist, minDist):
                minDist = dist
                closest[:] = pal[int(i)]
        return closest
    def findClosestPaletteColor__vec3_int(color, paletteType):
        color = rt.copy(color, "float")
        luma = rt.f(0.0)
        if rt.binary("==", paletteType, g.PALETTE_MONOCHROME):
            luma = rt.dot(color, rt.construct(3, rt.f(0.299), rt.f(0.587), rt.f(0.114)))
            return rt.construct(3, (rt.f(1.0) if rt.binary(">", luma, rt.f(0.5)) else rt.f(0.0)))
        else:
            if rt.binary("==", paletteType, g.PALETTE_DOT_MATRIX_GREEN):
                return findClosest4__vec3_vec3(color, g.DOT_MATRIX)
            else:
                if rt.binary("==", paletteType, g.PALETTE_AMBER):
                    return findClosest4__vec3_vec3(color, g.AMBER)
                else:
                    if rt.binary("==", paletteType, g.PALETTE_PICO8):
                        return findClosest16__vec3_vec3(color, g.PICO8)
                    else:
                        if rt.binary("==", paletteType, g.PALETTE_C64):
                            return findClosest16__vec3_vec3(color, g.C64)
                        else:
                            if rt.binary("==", paletteType, g.PALETTE_CGA):
                                return findClosest4__vec3_vec3(color, g.CGA)
                            else:
                                if rt.binary("==", paletteType, g.PALETTE_ZX_SPECTRUM):
                                    return findClosest15__vec3_vec3(color, g.ZX_SPECTRUM)
                                else:
                                    if rt.binary("==", paletteType, g.PALETTE_APPLE_II):
                                        return findClosest16__vec3_vec3(color, g.APPLE_II)
                                    else:
                                        if rt.binary("==", paletteType, g.PALETTE_EGA):
                                            return findClosest16__vec3_vec3(color, g.EGA)
        return color
    def ditherWithPalette__vec3_float_float_int(color, ditherValue, thresh, paletteType):
        color = rt.copy(color, "float")
        dithered = rt.construct(3, rt.binary("+", color, rt.binary("*", rt.binary("+", rt.binary("-", ditherValue, rt.f(0.5), 1, "float"), thresh, 1, "float"), rt.f(0.25), 1, "float"), 3, 'float'))
        dithered[:] = rt.component_wise("clamp", dithered, rt.f(0.0), rt.f(1.0), width=3)
        return findClosestPaletteColor__vec3_int(dithered, paletteType)
    def fsQuantize__vec3(v):
        v = rt.copy(v, "float")
        maxLevel = rt.f(0.0)
        if rt.binary("==", _u_palette, g.PALETTE_INPUT):
            maxLevel = rt.binary("-", rt.construct(1, _u_levels), rt.f(1.0), 1, "float")
            return rt.construct(3, rt.binary("/", rt.component_wise("floor", rt.binary("+", rt.binary("*", v, maxLevel, 3, 'float'), rt.f(0.5), 3, 'float'), width=3), maxLevel, 3, 'float'))
        return findClosestPaletteColor__vec3_int(v, _u_palette)
    def fsScale__void():
        if rt.binary("==", _u_palette, g.PALETTE_INPUT):
            return rt.fdiv(rt.f(1.0), rt.construct(1, _u_levels), 1)
        return rt.f(0.25)
    def fsSeedNoise__ivec2_int(blockOrigin, lane):
        blockOrigin = rt.copy(blockOrigin, "int")
        v = nm_pcg3d__uvec3(rt.construct(3, rt.construct(1, rt.binary("+", rt.swizzle(blockOrigin, "x"), rt.i(1), 1, "int"), base="uint"), rt.construct(1, rt.binary("+", rt.swizzle(blockOrigin, "y"), rt.i(1), 1, "int"), base="uint"), rt.construct(1, rt.binary("+", lane, rt.i(1), 1, "int"), base="uint"), base="uint"))
        return rt.construct(3, rt.binary("-", rt.binary("/", rt.construct_raw(3, rt.construct(3, v)), rt.construct(1, rt.i(4294967295)), 3, 'float'), rt.f(0.5), 3, 'float'))
    def fsFetchCell__ivec2_float_ivec2(cell, cellSize, texSize):
        cell = rt.copy(cell, "int")
        texSize = rt.copy(texSize, "int")
        pGlobal = rt.construct(2, rt.binary("*", rt.binary("+", rt.construct_raw(2, rt.construct(2, cell)), rt.f(0.5), 2, 'float'), cellSize, 2, 'float'))
        pLocal = rt.binary("-", rt.construct(2, rt.component_wise("floor", pGlobal, width=2), base="int"), rt.construct(2, _u_tileOffset, base="int"), 2, "int")
        pLocal[:] = rt.component_wise("clamp", pLocal, rt.construct(2, rt.i(0), base="int"), rt.binary("-", texSize, rt.i(1), 2, "int"), width=2)
        return rt.swizzle(rt.texel_fetch(_u_inputTex, pLocal, rt.i(0)), "rgb")
    def errorDiffusion__vec2_float_ivec2(globalCoord, cellSize, texSize):
        globalCoord = rt.copy(globalCoord, "float")
        texSize = rt.copy(texSize, "int")
        cell = rt.construct(2, rt.component_wise("floor", rt.binary("/", globalCoord, cellSize, 2, 'float'), width=2), base="int")
        blockOrigin = rt.binary("*", rt.binary("/", cell, g.FS_BLOCK, 2, "int"), g.FS_BLOCK, 2, "int")
        lx = rt.binary("-", rt.swizzle(cell, "x"), rt.swizzle(blockOrigin, "x"), 1, "int")
        ly = rt.binary("-", rt.swizzle(cell, "y"), rt.swizzle(blockOrigin, "y"), 1, "int")
        jitterHash = nm_pcg3d__uvec3(rt.construct(3, rt.construct(1, rt.binary("+", rt.swizzle(blockOrigin, "x"), rt.i(1), 1, "int"), base="uint"), rt.construct(1, rt.binary("+", rt.swizzle(blockOrigin, "y"), rt.i(1), 1, "int"), base="uint"), rt.i(1367130551), base="uint"))
        apronX = rt.binary("+", g.FS_APRON_MIN, rt.construct(1, rt.binary("%", rt.swizzle(jitterHash, "x"), rt.construct(1, rt.binary("+", rt.binary("-", g.FS_APRON_MAX, g.FS_APRON_MIN, 1, "int"), rt.i(1), 1, "int"), base="uint"), 1, "uint"), base="int"), 1, "int")
        apronY = rt.binary("+", g.FS_APRON_MIN, rt.construct(1, rt.binary("%", rt.swizzle(jitterHash, "y"), rt.construct(1, rt.binary("+", rt.binary("-", g.FS_APRON_MAX, g.FS_APRON_MIN, 1, "int"), rt.i(1), 1, "int"), base="uint"), 1, "uint"), base="int"), 1, "int")
        stepScale = fsScale__void()
        bias = rt.construct(3, rt.binary("*", _u_threshold, stepScale, 1, "float"))
        errRow = rt.new_array(g.FS_ERR_W, 3)
        i = rt.i(0)
        _for3_first = True
        for _for3 in range(1048576):
            if not _for3_first:
                i = rt.binary("+", i, rt.i(1), 1, "int")
            _for3_first = False
            if not (rt.binary("<", i, g.FS_ERR_W)):
                break
            errRow[int(i)] = rt.construct(3, rt.construct(3, rt.binary("*", fsSeedNoise__ivec2_int(blockOrigin, i), stepScale, 3, 'float')))
        carried = rt.construct(3, rt.f(0.0))
        r = rt.unary("-", g.FS_APRON_MAX)
        _for4_first = True
        for _for4 in range(1048576):
            if not _for4_first:
                r = rt.binary("+", r, rt.i(1), 1, "int")
            _for4_first = False
            if not (rt.binary("<=", r, ly)):
                break
            if rt.binary("<", r, rt.unary("-", apronY)):
                continue
            lastRow = rt.binary("==", r, ly)
            rightErr = rt.construct(3, rt.binary("*", fsSeedNoise__ivec2_int(blockOrigin, rt.binary("+", rt.binary("+", g.FS_ERR_W, g.FS_APRON_MAX, 1, "int"), r, 1, "int")), stepScale, 3, 'float'))
            diag = rt.construct(3, rt.f(0.0))
            c = rt.unary("-", g.FS_APRON_MAX)
            _for5_first = True
            for _for5 in range(1048576):
                if not _for5_first:
                    c = rt.binary("+", c, rt.i(1), 1, "int")
                _for5_first = False
                if not (rt.binary("<", c, rt.binary("+", g.FS_BLOCK, g.FS_RPAD, 1, "int"))):
                    break
                src = rt.construct(3, 0.0)
                v = rt.construct(3, 0.0)
                err = rt.construct(3, 0.0)
                if (bool(rt.binary(">=", c, rt.unary("-", apronX))) and bool((not ((bool(lastRow) and bool(rt.binary(">=", c, lx))))))):
                    src = fsFetchCell__ivec2_float_ivec2(rt.binary("+", blockOrigin, rt.construct(2, c, r, base="int"), 2, "int"), cellSize, texSize)
                    v = rt.component_wise("clamp", rt.binary("+", rt.binary("+", rt.binary("+", src, errRow[int(rt.binary("+", rt.binary("+", c, g.FS_APRON_MAX, 1, "int"), rt.i(1), 1, "int"))], 3, 'float'), rightErr, 3, 'float'), bias, 3, 'float'), rt.f(0.0), rt.f(1.0), width=3)
                    err = rt.construct(3, rt.binary("-", v, fsQuantize__vec3(v), 3, 'float'))
                    rightErr[:] = rt.binary("*", err, rt.f(0.4375), 3, 'float')
                    errRow[int(rt.binary("+", c, g.FS_APRON_MAX, 1, "int"))] = rt.construct(3, rt.binary("+", errRow[int(rt.binary("+", c, g.FS_APRON_MAX, 1, "int"))], rt.binary("*", err, rt.f(0.1875), 3, 'float'), 3, "float"))
                    errRow[int(rt.binary("+", rt.binary("+", c, g.FS_APRON_MAX, 1, "int"), rt.i(1), 1, "int"))] = rt.construct(3, rt.binary("+", diag, rt.binary("*", err, rt.f(0.3125), 3, 'float'), 3, 'float'))
                    diag[:] = rt.binary("*", err, rt.f(0.0625), 3, 'float')
            incoming = rt.construct(3, 0.0)
            if lastRow:
                incoming = errRow[int(rt.binary("+", g.FS_APRON_MAX, rt.i(1), 1, "int"))]
                if rt.binary("==", lx, rt.i(1)):
                    incoming[:] = errRow[int(rt.binary("+", g.FS_APRON_MAX, rt.i(2), 1, "int"))]
                if rt.binary("==", lx, rt.i(2)):
                    incoming[:] = errRow[int(rt.binary("+", g.FS_APRON_MAX, rt.i(3), 1, "int"))]
                if rt.binary("==", lx, rt.i(3)):
                    incoming[:] = errRow[int(rt.binary("+", g.FS_APRON_MAX, rt.i(4), 1, "int"))]
                carried[:] = rt.binary("+", incoming, rightErr, 3, 'float')
        src = rt.swizzle(rt.texel_fetch(_u_inputTex, rt.construct(2, rt.swizzle(ctx.frag_coord, "xy"), base="int"), rt.i(0)), "rgb")
        v = rt.component_wise("clamp", rt.binary("+", rt.binary("+", src, carried, 3, 'float'), bias, 3, 'float'), rt.f(0.0), rt.f(1.0), width=3)
        return fsQuantize__vec3(v)
    def main__void():
        texSize = rt.texture_size(_u_inputTex)
        uv = rt.construct(2, rt.fdiv(rt.swizzle(ctx.frag_coord, "xy"), rt.construct_raw(2, rt.construct(2, texSize)), 2))
        color = rt.texture(_u_inputTex, uv)
        globalCoord = rt.construct(2, rt.binary("+", rt.swizzle(ctx.frag_coord, "xy"), _u_tileOffset, 2, 'float'))
        result = rt.construct(3, 0.0)
        ditherValue = rt.f(0.0)
        if rt.binary("==", _u_ditherType, g.DITHER_ERROR_DIFFUSION):
            result[:] = errorDiffusion__vec2_float_ivec2(globalCoord, rt.binary("*", _u_matrixScale, _u_renderScale, 1, "float"), texSize)
        else:
            ditherValue = getDitherThreshold__vec2_int_float(globalCoord, _u_ditherType, rt.binary("*", _u_matrixScale, _u_renderScale, 1, "float"))
            if rt.binary("==", _u_palette, g.PALETTE_INPUT):
                result[:] = quantizeWithDither__vec3_float_float_float(rt.swizzle(color, "rgb"), rt.construct(1, _u_levels), ditherValue, _u_threshold)
            else:
                result[:] = ditherWithPalette__vec3_float_float_int(rt.swizzle(color, "rgb"), ditherValue, _u_threshold, _u_palette)
        result[:] = rt.component_wise("mix", rt.swizzle(color, "rgb"), result, _u_mixAmount, width=3)
        g.fragColor[:] = rt.construct(4, result, rt.swizzle(color, "a"))
    main__void()
    _c = g.fragColor
    out[0] = rt.f32(_c[0]); out[1] = rt.f32(_c[1]); out[2] = rt.f32(_c[2]); out[3] = rt.f32(_c[3])
run_pixel.output_names = ('fragColor',)
