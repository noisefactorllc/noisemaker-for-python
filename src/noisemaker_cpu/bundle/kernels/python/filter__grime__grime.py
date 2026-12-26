def run_pixel(ctx, out):
    rt = ctx.rt
    U = ctx.uniforms
    T = ctx.textures
    class _G:
        pass
    g = _G()
    _u_inputTex = T["inputTex"]
    _u_resolution = U.get("resolution", rt.construct(2, 0.0))
    _u_fullResolution = U.get("fullResolution", rt.construct(2, 0.0))
    _u_tileOffset = U.get("tileOffset", rt.construct(2, 0.0))
    _u_strength = U.get("strength", rt.f(0.0))
    _u_seed = U.get("seed", rt.f(0.0))
    g.fragColor = rt.construct(4, 0.0)
    def clamp01__float(v):
        return rt.component_wise("clamp", v, rt.f(0.0), rt.f(1.0), width=1)
    def freq_for_shape__float_float_float(freq, w, h):
        if (bool(rt.binary("<=", w, rt.f(0.0))) or bool(rt.binary("<=", h, rt.f(0.0)))):
            return rt.construct(2, freq)
        if rt.binary("<", rt.component_wise("abs", rt.binary("-", w, h, 1, "float"), width=1), rt.f(0.5)):
            return rt.construct(2, freq)
        if rt.binary("<", h, w):
            return rt.construct(2, freq, rt.binary("/", rt.binary("*", freq, w, 1, "float"), h, 1, "float"))
        return rt.construct(2, rt.binary("/", rt.binary("*", freq, h, 1, "float"), w, 1, "float"), freq)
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
    def lattice_fold__int(v):
        return (rt.binary("*", v, rt.i(2), 1, "int") if rt.binary(">=", v, rt.i(0)) else rt.binary("+", rt.binary("*", rt.unary("-", v), rt.i(2), 1, "int"), rt.i(1), 1, "int"))
    def hash21__ivec2(cell):
        cell = rt.copy(cell, "int")
        folded = rt.construct(3, rt.construct(1, lattice_fold__int(rt.swizzle(cell, "x")), base="uint"), rt.construct(1, lattice_fold__int(rt.swizzle(cell, "y")), base="uint"), rt.i(0), base="uint")
        return rt.binary("/", rt.construct(1, rt.swizzle(nm_pcg3d__uvec3(folded), "x")), rt.construct(1, rt.i(4294967295)), 1, "float")
    def hash31__ivec2_uint(cell, seedBits):
        cell = rt.copy(cell, "int")
        folded = rt.construct(3, rt.construct(1, lattice_fold__int(rt.swizzle(cell, "x")), base="uint"), rt.construct(1, lattice_fold__int(rt.swizzle(cell, "y")), base="uint"), seedBits, base="uint")
        return rt.binary("/", rt.construct(1, rt.swizzle(nm_pcg3d__uvec3(folded), "x")), rt.construct(1, rt.i(4294967295)), 1, "float")
    def fade__float(t):
        return rt.binary("*", rt.binary("*", t, t, 1, "float"), rt.binary("-", rt.f(3.0), rt.binary("*", rt.f(2.0), t, 1, "float"), 1, "float"), 1, "float")
    def value_noise__vec2_float(coord, s):
        coord = rt.copy(coord, "float")
        cellf = rt.component_wise("floor", coord, width=2)
        f = rt.component_wise("fract", coord, width=2)
        cell = rt.construct(2, cellf, base="int")
        seedBits = rt.float_bits_to_uint(s)
        tl = hash31__ivec2_uint(cell, seedBits)
        tr = hash31__ivec2_uint(rt.binary("+", cell, rt.construct(2, rt.i(1), rt.i(0), base="int"), 2, "int"), seedBits)
        bl = hash31__ivec2_uint(rt.binary("+", cell, rt.construct(2, rt.i(0), rt.i(1), base="int"), 2, "int"), seedBits)
        br = hash31__ivec2_uint(rt.binary("+", cell, rt.construct(2, rt.i(1), rt.i(1), base="int"), 2, "int"), seedBits)
        st = rt.construct(2, fade__float(rt.swizzle(f, "x")), fade__float(rt.swizzle(f, "y")))
        return rt.component_wise("mix", rt.component_wise("mix", tl, tr, rt.swizzle(st, "x"), width=1), rt.component_wise("mix", bl, br, rt.swizzle(st, "x"), width=1), rt.swizzle(st, "y"), width=1)
    def seed_offset__float(s):
        angle = rt.binary("*", s, rt.f(0.1375), 1, "float")
        radius = rt.binary("*", rt.f(0.35), rt.binary("+", rt.f(0.25), rt.binary("*", rt.f(0.75), rt.component_wise("sin", rt.binary("*", s, rt.f(1.37), 1, "float"), width=1), 1, "float"), 1, "float"), 1, "float")
        return rt.construct(2, rt.binary("*", rt.construct_raw(2, rt.component_wise("cos", angle, width=1), rt.component_wise("sin", angle, width=1)), radius, 2, 'float'))
    def simple_multires__vec2_vec2_float(uv, base_freq, s):
        uv = rt.copy(uv, "float")
        base_freq = rt.copy(base_freq, "float")
        freq = rt.copy_decl(base_freq, "float")
        amp = rt.f(0.5)
        total = rt.f(0.0)
        accum = rt.f(0.0)
        i = rt.i(0)
        _for0_first = True
        for _for0 in range(1048576):
            if not _for0_first:
                i = rt.binary("+", i, rt.i(1), 1, "int")
            _for0_first = False
            if not (rt.binary("<", i, rt.i(8))):
                break
            os = rt.binary("+", s, rt.binary("*", rt.construct(1, i), rt.f(37.11), 1, "float"), 1, "float")
            off = rt.construct(2, rt.binary("/", seed_offset__float(os), freq, 2, 'float'))
            accum = rt.binary("+", accum, rt.binary("*", value_noise__vec2_float(rt.construct(2, rt.binary("+", rt.binary("*", uv, freq, 2, 'float'), off, 2, 'float')), os), amp, 1, "float"), 1, "float")
            total = rt.binary("+", total, amp, 1, "float")
            freq[:] = rt.binary("*", freq, rt.f(2.0), 2, "float")
            amp = rt.binary("*", amp, rt.f(0.5), 1, "float")
        return clamp01__float(rt.binary("/", accum, rt.component_wise("max", total, rt.f(0.001), width=1), 1, "float"))
    def refracted_field__vec2_vec2_vec2_float_float(uv, base_freq, px, disp, s):
        uv = rt.copy(uv, "float")
        base_freq = rt.copy(base_freq, "float")
        px = rt.copy(px, "float")
        base_mask = simple_multires__vec2_vec2_float(uv, base_freq, s)
        off_mask = simple_multires__vec2_vec2_float(rt.component_wise("fract", rt.binary("+", uv, rt.f(0.5), 2, 'float'), width=2), base_freq, rt.binary("+", s, rt.f(19.0), 1, "float"))
        off_vec = rt.construct(2, rt.binary("*", rt.binary("*", rt.binary("-", rt.binary("*", base_mask, rt.f(2.0), 1, "float"), rt.f(1.0), 1, "float"), disp, 1, "float"), rt.swizzle(px, "x"), 1, "float"), rt.binary("*", rt.binary("*", rt.binary("-", rt.binary("*", off_mask, rt.f(2.0), 1, "float"), rt.f(1.0), 1, "float"), disp, 1, "float"), rt.swizzle(px, "y"), 1, "float"))
        return simple_multires__vec2_vec2_float(rt.component_wise("fract", rt.binary("+", uv, off_vec, 2, 'float'), width=2), base_freq, rt.binary("+", s, rt.f(41.0), 1, "float"))
    def chebyshev_gradient__vec2_vec2_vec2_float_float(uv, base_freq, px, disp, s):
        uv = rt.copy(uv, "float")
        base_freq = rt.copy(base_freq, "float")
        px = rt.copy(px, "float")
        ox = rt.construct(2, rt.swizzle(px, "x"), rt.f(0.0))
        oy = rt.construct(2, rt.f(0.0), rt.swizzle(px, "y"))
        r = refracted_field__vec2_vec2_vec2_float_float(rt.component_wise("fract", rt.binary("+", uv, ox, 2, 'float'), width=2), base_freq, px, disp, s)
        l = refracted_field__vec2_vec2_vec2_float_float(rt.component_wise("fract", rt.binary("-", uv, ox, 2, 'float'), width=2), base_freq, px, disp, s)
        u = refracted_field__vec2_vec2_vec2_float_float(rt.component_wise("fract", rt.binary("+", uv, oy, 2, 'float'), width=2), base_freq, px, disp, s)
        d = refracted_field__vec2_vec2_vec2_float_float(rt.component_wise("fract", rt.binary("-", uv, oy, 2, 'float'), width=2), base_freq, px, disp, s)
        dx = rt.binary("*", rt.binary("-", r, l, 1, "float"), rt.f(0.5), 1, "float")
        dy = rt.binary("*", rt.binary("-", u, d, 1, "float"), rt.f(0.5), 1, "float")
        return clamp01__float(rt.binary("*", rt.component_wise("max", rt.component_wise("abs", dx, width=1), rt.component_wise("abs", dy, width=1), width=1), rt.f(4.0), 1, "float"))
    def exponential_noise__vec2_vec2_float(uv, freq, s):
        uv = rt.copy(uv, "float")
        freq = rt.copy(freq, "float")
        off = seed_offset__float(rt.binary("+", s, rt.f(7.0), 1, "float"))
        return rt.component_wise("pow", clamp01__float(value_noise__vec2_float(rt.construct(2, rt.binary("+", rt.binary("*", uv, freq, 2, 'float'), off, 2, 'float')), rt.binary("+", s, rt.f(13.0), 1, "float"))), rt.f(4.0), width=1)
    def refracted_exponential__vec2_vec2_vec2_float_float(uv, freq, px, disp, s):
        uv = rt.copy(uv, "float")
        freq = rt.copy(freq, "float")
        px = rt.copy(px, "float")
        base = exponential_noise__vec2_vec2_float(uv, freq, s)
        ox = exponential_noise__vec2_vec2_float(uv, freq, rt.binary("+", s, rt.f(23.0), 1, "float"))
        oy = exponential_noise__vec2_vec2_float(rt.component_wise("fract", rt.binary("+", uv, rt.f(0.5), 2, 'float'), width=2), freq, rt.binary("+", s, rt.f(47.0), 1, "float"))
        off_vec = rt.construct(2, rt.binary("*", rt.binary("*", rt.binary("-", rt.binary("*", ox, rt.f(2.0), 1, "float"), rt.f(1.0), 1, "float"), disp, 1, "float"), rt.swizzle(px, "x"), 1, "float"), rt.binary("*", rt.binary("*", rt.binary("-", rt.binary("*", oy, rt.f(2.0), 1, "float"), rt.f(1.0), 1, "float"), disp, 1, "float"), rt.swizzle(px, "y"), 1, "float"))
        warped = exponential_noise__vec2_vec2_float(rt.component_wise("fract", rt.binary("+", uv, off_vec, 2, 'float'), width=2), freq, rt.binary("+", s, rt.f(59.0), 1, "float"))
        return clamp01__float(rt.binary("*", rt.binary("+", base, warped, 1, "float"), rt.f(0.5), 1, "float"))
    def main__void():
        tileSize = rt.construct(2, rt.texture_size(_u_inputTex))
        globalCoord = rt.construct(2, rt.binary("+", rt.binary("*", ctx.uv, tileSize, 2, 'float'), _u_tileOffset, 2, 'float'))
        globalUV = rt.construct(2, rt.fdiv(globalCoord, _u_fullResolution, 2))
        px = rt.construct(2, rt.fdiv(rt.f(1.0), _u_fullResolution, 2))
        base_color = rt.texture(_u_inputTex, ctx.uv)
        str = rt.component_wise("max", _u_strength, rt.f(0.0), width=1)
        s = _u_seed
        freq_mask = freq_for_shape__float_float_float(rt.f(5.0), rt.swizzle(_u_fullResolution, "x"), rt.swizzle(_u_fullResolution, "y"))
        mask_refracted = refracted_field__vec2_vec2_vec2_float_float(globalUV, freq_mask, px, rt.f(1.0), rt.binary("+", s, rt.f(11.0), 1, "float"))
        mask_gradient = chebyshev_gradient__vec2_vec2_vec2_float_float(globalUV, freq_mask, px, rt.f(1.0), rt.binary("+", s, rt.f(11.0), 1, "float"))
        mask_value = clamp01__float(rt.component_wise("mix", mask_refracted, mask_gradient, rt.f(0.125), width=1))
        mask_power = clamp01__float(rt.binary("*", rt.binary("*", mask_value, mask_value, 1, "float"), rt.f(0.4), 1, "float"))
        dusty = rt.component_wise("mix", rt.swizzle(base_color, "rgb"), rt.construct(3, rt.f(0.15)), mask_power, width=3)
        freq_specks = rt.construct(2, rt.binary("*", _u_fullResolution, rt.f(0.1), 2, 'float'))
        dropout = (rt.f(1.0) if rt.binary("<", hash21__ivec2(rt.construct(2, rt.component_wise("floor", rt.binary("+", rt.binary("*", globalUV, _u_fullResolution, 2, 'float'), rt.construct_raw(2, rt.binary("+", s, rt.f(37.0), 1, "float"), rt.binary("*", s, rt.f(1.37), 1, "float")), 2, 'float'), width=2), base="int")), rt.f(0.4)) else rt.f(0.0))
        specks_field = rt.binary("*", refracted_exponential__vec2_vec2_vec2_float_float(globalUV, freq_specks, px, rt.f(0.25), rt.binary("+", s, rt.f(71.0), 1, "float")), dropout, 1, "float")
        trimmed = clamp01__float(rt.binary("/", rt.binary("-", specks_field, rt.f(0.3), 1, "float"), rt.f(0.7), 1, "float"))
        specks = rt.binary("-", rt.f(1.0), rt.component_wise("sqrt", trimmed, width=1), 1, "float")
        sparse_mask = (rt.f(1.0) if rt.binary("<", hash21__ivec2(rt.construct(2, rt.component_wise("floor", rt.binary("+", rt.binary("*", globalUV, _u_fullResolution, 2, 'float'), rt.construct_raw(2, rt.binary("+", s, rt.f(113.0), 1, "float"), rt.binary("+", s, rt.f(171.0), 1, "float")), 2, 'float'), width=2), base="int")), rt.f(0.25)) else rt.f(0.0))
        sparse_noise = rt.binary("*", exponential_noise__vec2_vec2_float(globalUV, _u_fullResolution, rt.binary("+", s, rt.f(131.0), 1, "float")), sparse_mask, 1, "float")
        dusty[:] = rt.component_wise("mix", dusty, rt.construct(3, sparse_noise), rt.f(0.15), width=3)
        dusty[:] = rt.binary("*", dusty, specks, 3, "float")
        blend_mask = clamp01__float(rt.binary("*", mask_value, str, 1, "float"))
        final_rgb = rt.component_wise("mix", rt.swizzle(base_color, "rgb"), dusty, blend_mask, width=3)
        g.fragColor[:] = rt.construct(4, rt.component_wise("clamp", final_rgb, rt.f(0.0), rt.f(1.0), width=3), rt.swizzle(base_color, "a"))
    main__void()
    _c = g.fragColor
    out[0] = rt.f32(_c[0]); out[1] = rt.f32(_c[1]); out[2] = rt.f32(_c[2]); out[3] = rt.f32(_c[3])
run_pixel.output_names = ('fragColor',)
