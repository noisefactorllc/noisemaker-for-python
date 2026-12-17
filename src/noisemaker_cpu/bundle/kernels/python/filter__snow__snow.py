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
    _u_time = U.get("time", rt.f(0.0))
    _u_pause = U.get("pause", rt.f(0.0))
    _u_density = U.get("density", rt.f(0.0))
    g.CHANNEL_COUNT = rt.i(4)
    g.TAU = rt.f(6.283185307179586)
    g.TIME_SEED_OFFSETS = rt.construct(3, rt.f(97.0), rt.f(57.0), rt.f(131.0))
    g.STATIC_SEED = rt.construct(3, rt.f(37.0), rt.f(17.0), rt.f(53.0))
    g.LIMITER_SEED = rt.construct(3, rt.f(113.0), rt.f(71.0), rt.f(193.0))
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
        v[:] = rt.binary("+", rt.binary("*", v, rt.i(1664525), 3, "uint"), rt.i(1013904223), 3, "uint")
        v = rt.assign_swizzle(v, "x", rt.binary("+", rt.swizzle(v, "x"), rt.binary("*", rt.swizzle(v, "y"), rt.swizzle(v, "z"), 1, "uint"), 1, "uint"))
        v = rt.assign_swizzle(v, "y", rt.binary("+", rt.swizzle(v, "y"), rt.binary("*", rt.swizzle(v, "z"), rt.swizzle(v, "x"), 1, "uint"), 1, "uint"))
        v = rt.assign_swizzle(v, "z", rt.binary("+", rt.swizzle(v, "z"), rt.binary("*", rt.swizzle(v, "x"), rt.swizzle(v, "y"), 1, "uint"), 1, "uint"))
        v[:] = rt.binary("^", v, rt.binary(">>", v, rt.i(16), 3, "uint"), 3, "uint")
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
    def as_u32__float(value):
        return rt.construct(1, rt.component_wise("max", rt.component_wise("round", value, width=1), rt.f(0.0), width=1), base="uint")
    def clamp_01__float(value):
        return rt.component_wise("clamp", value, rt.f(0.0), rt.f(1.0), width=1)
    def normalized_sine__float(value):
        return rt.binary("*", rt.binary("+", rt.component_wise("sin", value, width=1), rt.f(1.0), 1, "float"), rt.f(0.5), 1, "float")
    def periodic_value__float_float(time, value):
        return normalized_sine__float(rt.binary("*", rt.binary("-", time, value, 1, "float"), g.TAU, 1, "float"))
    def snow_hash__ivec2_uint(cell, phase_bits):
        cell = rt.copy(cell, "int")
        folded = rt.construct(3, rt.construct(1, (rt.binary("*", rt.swizzle(cell, "x"), rt.i(2), 1, "int") if rt.binary(">=", rt.swizzle(cell, "x"), rt.i(0)) else rt.binary("+", rt.binary("*", rt.unary("-", rt.swizzle(cell, "x")), rt.i(2), 1, "int"), rt.i(1), 1, "int")), base="uint"), rt.construct(1, (rt.binary("*", rt.swizzle(cell, "y"), rt.i(2), 1, "int") if rt.binary(">=", rt.swizzle(cell, "y"), rt.i(0)) else rt.binary("+", rt.binary("*", rt.unary("-", rt.swizzle(cell, "y")), rt.i(2), 1, "int"), rt.i(1), 1, "int")), base="uint"), phase_bits, base="uint")
        return nm_hash_to_unorm__uint(rt.swizzle(nm_pcg3d__uvec3(folded), "x"))
    def snow_noise__vec2_float_float_vec3(coord, time, speed, seed):
        coord = rt.copy(coord, "float")
        seed = rt.copy(seed, "float")
        phase = rt.component_wise("fract", time, width=1)
        angle = rt.binary("*", phase, g.TAU, 1, "float")
        z_base = rt.binary("*", rt.component_wise("cos", angle, width=1), speed, 1, "float")
        base_cell = rt.construct(2, rt.binary("+", coord, rt.swizzle(seed, "xy"), 2, 'float'), base="int")
        base_value = snow_hash__ivec2_uint(base_cell, rt.float_bits_to_uint(rt.binary("+", z_base, rt.swizzle(seed, "z"), 1, "float")))
        if (bool(rt.binary("==", speed, rt.f(0.0))) or bool(rt.binary("==", phase, rt.f(0.0)))):
            return base_value
        time_seed = rt.construct(3, rt.binary("+", seed, g.TIME_SEED_OFFSETS, 3, 'float'))
        time_cell = rt.construct(2, rt.binary("+", coord, rt.swizzle(time_seed, "xy"), 2, 'float'), base="int")
        time_value = snow_hash__ivec2_uint(time_cell, rt.float_bits_to_uint(rt.binary("+", rt.f(1.0), rt.swizzle(time_seed, "z"), 1, "float")))
        scaled_time = rt.binary("*", periodic_value__float_float(phase, time_value), speed, 1, "float")
        periodic = periodic_value__float_float(scaled_time, base_value)
        return rt.component_wise("clamp", periodic, rt.f(0.0), rt.f(1.0), width=1)
    def main__void():
        globalCoord = rt.construct(2, rt.binary("+", rt.swizzle(ctx.frag_coord, "xy"), _u_tileOffset, 2, 'float'))
        coords = rt.construct(2, rt.construct(1, rt.swizzle(ctx.frag_coord, "x"), base="int"), rt.construct(1, rt.swizzle(ctx.frag_coord, "y"), base="int"), base="int")
        texel = rt.texel_fetch(_u_inputTex, coords, rt.i(0))
        alphaVal = rt.component_wise("clamp", _u_alpha, rt.f(0.0), rt.f(1.0), width=1)
        if rt.binary("==", alphaVal, rt.f(0.0)):
            g.fragColor[:] = texel
            return
        pixelCoord = rt.construct(2, rt.binary("+", rt.swizzle(ctx.frag_coord, "x"), rt.swizzle(_u_tileOffset, "x"), 1, "float"), rt.binary("+", rt.swizzle(ctx.frag_coord, "y"), rt.swizzle(_u_tileOffset, "y"), 1, "float"))
        timeVal = (rt.f(0.0) if rt.binary(">", _u_pause, rt.f(0.5)) else _u_time)
        speedVal = rt.f(100.0)
        static_value = snow_noise__vec2_float_float_vec3(pixelCoord, timeVal, speedVal, g.STATIC_SEED)
        limiter_value = snow_noise__vec2_float_float_vec3(pixelCoord, timeVal, speedVal, g.LIMITER_SEED)
        d = rt.component_wise("max", rt.binary("*", _u_density, rt.f(0.01), 1, "float"), rt.f(0.0001), width=1)
        exponent = rt.fdiv(rt.binary("-", rt.f(1.0), d, 1, "float"), d, 1)
        limiter_mask = rt.binary("*", rt.component_wise("pow", rt.component_wise("min", limiter_value, rt.f(0.99), width=1), exponent, width=1), alphaVal, 1, "float")
        static_color = rt.construct(3, static_value)
        mixed_rgb = rt.component_wise("mix", rt.swizzle(texel, "xyz"), static_color, rt.construct(3, limiter_mask), width=3)
        g.fragColor[:] = rt.construct(4, mixed_rgb, rt.swizzle(texel, "w"))
    main__void()
    _c = g.fragColor
    out[0] = rt.f32(_c[0]); out[1] = rt.f32(_c[1]); out[2] = rt.f32(_c[2]); out[3] = rt.f32(_c[3])
run_pixel.output_names = ('fragColor',)
