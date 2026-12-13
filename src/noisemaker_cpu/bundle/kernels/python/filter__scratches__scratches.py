def run_pixel(ctx, out):
    rt = ctx.rt
    U = ctx.uniforms
    T = ctx.textures
    class _G:
        pass
    g = _G()
    _u_inputTex = T["inputTex"]
    _u_density = U.get("density", rt.f(0.0))
    _u_alpha = U.get("alpha", rt.f(0.0))
    _u_seed = U.get("seed", 0)
    _u_tileOffset = U.get("tileOffset", rt.construct(2, 0.0))
    _u_fullResolution = U.get("fullResolution", rt.construct(2, 0.0))
    g.fragColor = rt.construct(4, 0.0)
    g.GRID_FREQ = rt.f(17.0)
    def nm_hash_u32__uint(x):
        h = rt.binary("*", rt.binary("^", x, rt.binary(">>", x, rt.i(15), 1, "uint"), 1, "uint"), rt.i(2246822507), 1, "uint")
        return rt.binary("^", h, rt.binary(">>", h, rt.i(13), 1, "uint"), 1, "uint")
    def nm_seed_u32__int(s):
        return rt.construct(1, s, base="uint")
    def nm_lattice_ivec2__vec2(p):
        p = rt.copy(p, "float")
        return rt.construct(2, rt.component_wise("floor", p, width=2), base="int")
    def main__void():
        base = rt.texel_fetch(_u_inputTex, rt.construct(2, rt.swizzle(ctx.frag_coord, "xy"), base="int"), rt.i(0))
        p = rt.construct(2, rt.binary("*", rt.binary("+", rt.swizzle(ctx.frag_coord, "xy"), _u_tileOffset, 2, 'float'), rt.fdiv(g.GRID_FREQ, rt.component_wise("max", rt.component_wise("min", rt.swizzle(_u_fullResolution, "x"), rt.swizzle(_u_fullResolution, "y"), width=1), rt.f(1.0), width=1), 1), 2, 'float'))
        gp = rt.construct(2, rt.binary("-", rt.binary("*", rt.f(0.8), rt.swizzle(p, "x"), 1, "float"), rt.binary("*", rt.f(0.6), rt.swizzle(p, "y"), 1, "float"), 1, "float"), rt.binary("+", rt.binary("*", rt.f(0.6), rt.swizzle(p, "x"), 1, "float"), rt.binary("*", rt.f(0.8), rt.swizzle(p, "y"), 1, "float"), 1, "float"))
        cell = nm_lattice_ivec2__vec2(gp)
        cellKey = rt.binary("|", rt.binary("&", rt.construct(1, rt.swizzle(cell, "x"), base="uint"), rt.i(65535), 1, "uint"), rt.binary("<<", rt.construct(1, rt.swizzle(cell, "y"), base="uint"), rt.i(16), 1, "uint"), 1, "uint")
        h0 = nm_hash_u32__uint(rt.binary("^", cellKey, rt.binary("*", nm_seed_u32__int(_u_seed), rt.i(1821285621), 1, "uint"), 1, "uint"))
        if rt.binary(">", rt.binary("&", h0, rt.i(255), 1, "uint"), rt.construct(1, rt.binary("+", rt.f(90.0), rt.binary("*", rt.component_wise("clamp", _u_density, rt.f(0.0), rt.f(1.0), width=1), rt.f(145.0), 1, "float"), 1, "float"), base="uint")):
            g.fragColor[:] = base
            return
        dp = rt.construct(2, rt.binary("-", rt.component_wise("fract", gp, width=2), rt.construct(2, rt.binary("+", rt.f(0.45), rt.binary("*", rt.construct(1, rt.binary("&", rt.binary(">>", h0, rt.i(19), 1, "uint"), rt.i(63), 1, "uint")), rt.f(0.0015873015873015873), 1, "float"), 1, "float"), rt.binary("+", rt.f(0.45), rt.binary("*", rt.construct(1, rt.binary(">>", h0, rt.i(25), 1, "uint")), rt.f(0.0007874015748031497), 1, "float"), 1, "float")), 2, 'float'))
        q = rt.construct(2, (rt.swizzle(dp, "yx") if rt.binary("!=", rt.binary("&", h0, rt.i(256), 1, "uint"), rt.i(0)) else dp))
        sgn = (rt.f(1.0) if rt.binary("!=", rt.binary("&", h0, rt.i(512), 1, "uint"), rt.i(0)) else rt.unary("-", rt.f(1.0)))
        u = (rt.binary("*", rt.binary("+", rt.swizzle(q, "x"), rt.binary("*", sgn, rt.swizzle(q, "y"), 1, "float"), 1, "float"), rt.f(0.707107), 1, "float") if rt.binary("!=", rt.binary("&", h0, rt.i(1024), 1, "uint"), rt.i(0)) else rt.swizzle(q, "x"))
        v = (rt.binary("*", rt.binary("-", rt.swizzle(q, "y"), rt.binary("*", sgn, rt.swizzle(q, "x"), 1, "float"), 1, "float"), rt.f(0.707107), 1, "float") if rt.binary("!=", rt.binary("&", h0, rt.i(1024), 1, "uint"), rt.i(0)) else rt.swizzle(q, "y"))
        halfLen = rt.binary("+", rt.f(0.24), rt.binary("*", rt.construct(1, rt.binary("&", rt.binary(">>", h0, rt.i(13), 1, "uint"), rt.i(7), 1, "uint")), rt.f(0.028), 1, "float"), 1, "float")
        bend = rt.binary("-", rt.binary("*", rt.construct(1, rt.binary("&", rt.binary(">>", h0, rt.i(16), 1, "uint"), rt.i(7), 1, "uint")), rt.f(0.06), 1, "float"), rt.f(0.21), 1, "float")
        tilt = rt.binary("-", rt.binary("*", rt.construct(1, rt.binary("&", rt.binary(">>", h0, rt.i(11), 1, "uint"), rt.i(7), 1, "uint")), rt.f(0.11), 1, "float"), rt.f(0.385), 1, "float")
        nd = rt.binary("*", rt.component_wise("abs", rt.binary("-", v, rt.binary("-", rt.binary("*", rt.binary("+", rt.binary("*", bend, u, 1, "float"), tilt, 1, "float"), u, 1, "float"), rt.binary("*", bend, rt.f(0.02), 1, "float"), 1, "float"), 1, "float"), width=1), rt.f(36.0), 1, "float")
        sc = rt.binary("*", rt.binary("*", rt.component_wise("clamp", rt.binary("*", rt.binary("-", rt.f(1.0), nd, 1, "float"), rt.f(1.15), 1, "float"), rt.f(0.0), rt.f(1.0), width=1), rt.component_wise("clamp", rt.binary("*", rt.binary("-", halfLen, rt.component_wise("abs", u, width=1), 1, "float"), rt.f(12.0), 1, "float"), rt.f(0.0), rt.f(1.0), width=1), 1, "float"), rt.component_wise("max", _u_alpha, rt.f(0.0), width=1), 1, "float")
        g.fragColor[:] = rt.construct(4, rt.component_wise("max", rt.swizzle(base, "rgb"), rt.construct(3, sc), width=3), rt.swizzle(base, "a"))
    main__void()
    _c = g.fragColor
    out[0] = rt.f32(_c[0]); out[1] = rt.f32(_c[1]); out[2] = rt.f32(_c[2]); out[3] = rt.f32(_c[3])
run_pixel.output_names = ('fragColor',)
