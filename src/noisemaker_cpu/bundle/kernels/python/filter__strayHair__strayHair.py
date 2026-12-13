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
    def nm_hash_u32__uint(x):
        h = rt.binary("*", rt.binary("^", x, rt.binary(">>", x, rt.i(15), 1, "uint"), 1, "uint"), rt.i(2246822507), 1, "uint")
        return rt.binary("^", h, rt.binary(">>", h, rt.i(13), 1, "uint"), 1, "uint")
    def nm_seed_u32__int(s):
        return rt.construct(1, s, base="uint")
    def main__void():
        base = rt.texel_fetch(_u_inputTex, rt.construct(2, rt.swizzle(ctx.frag_coord, "xy"), base="int"), rt.i(0))
        fullRes = rt.copy_decl(_u_fullResolution, "float")
        rPx = rt.binary("*", rt.f(0.114), rt.component_wise("max", rt.component_wise("min", rt.swizzle(fullRes, "x"), rt.swizzle(fullRes, "y"), width=1), rt.f(1.0), width=1), 1, "float")
        p = rt.construct(2, rt.binary("+", rt.swizzle(ctx.frag_coord, "xy"), _u_tileOffset, 2, 'float'))
        s = rt.binary("*", nm_seed_u32__int(_u_seed), rt.i(2654435761), 1, "uint")
        h = nm_hash_u32__uint(rt.binary("^", s, rt.i(608135816), 1, "uint"))
        dp = rt.construct(2, rt.binary("-", p, rt.binary("*", fullRes, rt.binary("+", rt.construct_raw(2, rt.f(0.13)), rt.binary("*", rt.construct_raw(2, rt.construct(1, rt.binary("&", h, rt.i(255), 1, "uint")), rt.construct(1, rt.binary("&", rt.binary(">>", h, rt.i(8), 1, "uint"), rt.i(255), 1, "uint"))), rt.f(0.0029019607843137254), 2, 'float'), 2, 'float'), 2, 'float'), 2, 'float'))
        m = rt.component_wise("max", rt.component_wise("abs", rt.swizzle(dp, "x"), width=1), rt.component_wise("abs", rt.swizzle(dp, "y"), width=1), width=1)
        h1 = 0
        t1 = rt.construct(2, 0.0)
        m1 = rt.f(0.0)
        k1 = False
        if rt.binary(">", _u_density, rt.f(0.55)):
            h1 = nm_hash_u32__uint(rt.binary("^", s, rt.i(2246822507), 1, "uint"))
            t1 = rt.construct(2, rt.binary("-", p, rt.binary("*", fullRes, rt.binary("+", rt.construct_raw(2, rt.f(0.13)), rt.binary("*", rt.construct_raw(2, rt.construct(1, rt.binary("&", h1, rt.i(255), 1, "uint")), rt.construct(1, rt.binary("&", rt.binary(">>", h1, rt.i(8), 1, "uint"), rt.i(255), 1, "uint"))), rt.f(0.0029019607843137254), 2, 'float'), 2, 'float'), 2, 'float'), 2, 'float'))
            m1 = rt.component_wise("max", rt.component_wise("abs", rt.swizzle(t1, "x"), width=1), rt.component_wise("abs", rt.swizzle(t1, "y"), width=1), width=1)
            k1 = rt.binary("<", m1, m)
            dp[:] = (t1 if k1 else dp)
            h = (h1 if k1 else h)
            m = rt.component_wise("min", m, m1, width=1)
        if rt.binary(">=", m, rPx):
            g.fragColor[:] = base
            return
        (dp.__setitem__(0, rt.binary("*", rt.swizzle(dp, "x"), rt.fdiv(rt.f(0.114), rPx, 1), 1, "float")), dp.__setitem__(1, rt.binary("*", rt.swizzle(dp, "y"), rt.fdiv(rt.f(0.114), rPx, 1), 1, "float")), dp)[-1]
        q = rt.construct(2, (rt.swizzle(dp, "yx") if rt.binary("!=", rt.binary("&", h, rt.i(65536), 1, "uint"), rt.i(0)) else dp))
        sgn = (rt.f(1.0) if rt.binary("!=", rt.binary("&", h, rt.i(131072), 1, "uint"), rt.i(0)) else rt.unary("-", rt.f(1.0)))
        u = (rt.binary("*", rt.binary("+", rt.swizzle(q, "x"), rt.binary("*", sgn, rt.swizzle(q, "y"), 1, "float"), 1, "float"), rt.f(0.707107), 1, "float") if rt.binary("!=", rt.binary("&", h, rt.i(262144), 1, "uint"), rt.i(0)) else rt.swizzle(q, "x"))
        v = (rt.binary("*", rt.binary("-", rt.swizzle(q, "y"), rt.binary("*", sgn, rt.swizzle(q, "x"), 1, "float"), 1, "float"), rt.f(0.707107), 1, "float") if rt.binary("!=", rt.binary("&", h, rt.i(262144), 1, "uint"), rt.i(0)) else rt.swizzle(q, "y"))
        b = rt.binary("-", rt.binary("*", rt.construct(1, rt.binary("&", rt.binary(">>", h, rt.i(19), 1, "uint"), rt.i(15), 1, "uint")), rt.f(0.55), 1, "float"), rt.f(4.125), 1, "float")
        t = rt.binary("-", rt.binary("*", rt.construct(1, rt.binary("&", rt.binary(">>", h, rt.i(23), 1, "uint"), rt.i(15), 1, "uint")), rt.f(0.056), 1, "float"), rt.f(0.42), 1, "float")
        halfLen = rt.binary("+", rt.f(0.068), rt.binary("*", rt.construct(1, rt.binary("&", rt.binary(">>", h, rt.i(27), 1, "uint"), rt.i(7), 1, "uint")), rt.f(0.005), 1, "float"), 1, "float")
        invR = rt.component_wise("min", rt.f(420.0), rt.binary("*", rt.f(6.31578947368421), rPx, 1, "float"), width=1)
        nd = rt.binary("*", rt.component_wise("abs", rt.binary("-", v, rt.binary("-", rt.binary("*", rt.binary("+", rt.binary("*", b, u, 1, "float"), t, 1, "float"), u, 1, "float"), rt.binary("*", b, rt.f(0.0022), 1, "float"), 1, "float"), 1, "float"), width=1), invR, 1, "float")
        outA = rt.binary("*", rt.binary("*", rt.binary("*", rt.component_wise("max", rt.binary("-", rt.f(1.0), nd, 1, "float"), rt.f(0.0), width=1), rt.component_wise("clamp", rt.binary("*", rt.binary("-", halfLen, rt.component_wise("abs", u, width=1), 1, "float"), rt.f(18.0), 1, "float"), rt.f(0.0), rt.f(1.0), width=1), 1, "float"), rt.f(0.85), 1, "float"), rt.component_wise("max", _u_alpha, rt.f(0.0), width=1), 1, "float")
        g.fragColor[:] = rt.construct(4, rt.component_wise("mix", rt.swizzle(base, "rgb"), rt.construct(3, rt.f(0.05)), outA, width=3), rt.swizzle(base, "a"))
    main__void()
    _c = g.fragColor
    out[0] = rt.f32(_c[0]); out[1] = rt.f32(_c[1]); out[2] = rt.f32(_c[2]); out[3] = rt.f32(_c[3])
run_pixel.output_names = ('fragColor',)
