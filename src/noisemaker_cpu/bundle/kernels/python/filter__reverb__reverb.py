def run_pixel(ctx, out):
    rt = ctx.rt
    U = ctx.uniforms
    T = ctx.textures
    class _G:
        pass
    g = _G()
    _u_tileOffset = U.get("tileOffset", rt.construct(2, 0.0))
    _u_fullResolution = U.get("fullResolution", rt.construct(2, 0.0))
    _u_inputTex = T["inputTex"]
    _u_iterations = U.get("iterations", 0)
    _u_ridges = U.get("ridges", False)
    _u_alpha = U.get("alpha", rt.f(0.0))
    _u_wrap = U.get("wrap", rt.f(0.0))
    g.fragColor = rt.construct(4, 0.0)
    def applyWrap__vec2(uv):
        uv = rt.copy(uv, "float")
        mode = rt.construct(1, _u_wrap, base="int")
        if rt.binary("==", mode, rt.i(0)):
            return rt.component_wise("abs", rt.construct(2, rt.binary("-", uv, rt.construct(2, rt.binary("*", rt.f(2.0), rt.component_wise("floor", rt.binary("*", rt.binary("+", uv, rt.f(1.0), 2, 'float'), rt.f(0.5), 2, 'float'), width=2), 2, 'float')), 2, 'float')), width=2)
        else:
            if rt.binary("==", mode, rt.i(1)):
                return rt.component_wise("fract", uv, width=2)
        return rt.component_wise("clamp", uv, rt.f(0.0), rt.f(1.0), width=2)
    def main__void():
        dims = rt.texture_size(_u_inputTex)
        globalCoord = rt.construct(2, rt.binary("+", rt.swizzle(ctx.frag_coord, "xy"), _u_tileOffset, 2, 'float'))
        globalUV = rt.construct(2, rt.fdiv(globalCoord, _u_fullResolution, 2))
        localUV = rt.construct(2, rt.fdiv(rt.swizzle(ctx.frag_coord, "xy"), rt.construct_raw(2, rt.construct(2, dims)), 2))
        original = rt.texture(_u_inputTex, localUV)
        baseUV = rt.copy_decl(localUV, "float")
        if _u_ridges:
            ((_vector_write_0_0 := rt.binary("-", rt.f(1.0), rt.swizzle(rt.component_wise("abs", rt.binary("-", rt.binary("*", rt.f(2.0), baseUV, 2, 'float'), rt.f(1.0), 2, 'float'), width=2), "x"), 1, "float")), (_vector_write_0_1 := rt.binary("-", rt.f(1.0), rt.swizzle(rt.component_wise("abs", rt.binary("-", rt.binary("*", rt.f(2.0), baseUV, 2, 'float'), rt.f(1.0), 2, 'float'), width=2), "y"), 1, "float")), baseUV.__setitem__(0, _vector_write_0_0), baseUV.__setitem__(1, _vector_write_0_1), baseUV)[-1]
        current = rt.texture(_u_inputTex, baseUV)
        accum = rt.construct(4, rt.binary("-", current, rt.construct_raw(4, rt.f(0.5)), 4, 'float'))
        weightNormAcc = rt.f(1.0)
        weight = rt.f(0.5)
        scale = rt.f(2.0)
        iters = rt.component_wise("clamp", _u_iterations, rt.i(1), rt.i(8), width=1)
        i = rt.i(0)
        _for0_first = True
        for _for0 in range(1048576):
            if not _for0_first:
                i = rt.binary("+", i, rt.i(1), 1, "int")
            _for0_first = False
            if not (rt.binary("<", i, iters)):
                break
            warpedGlobalUV = rt.construct(2, rt.binary("*", globalUV, scale, 2, 'float'))
            wrappedGlobalUV = applyWrap__vec2(warpedGlobalUV)
            sampledLocalUV = rt.component_wise("fract", rt.fdiv(rt.binary("-", rt.binary("*", wrappedGlobalUV, _u_fullResolution, 2, 'float'), _u_tileOffset, 2, 'float'), rt.construct_raw(2, rt.construct(2, dims)), 2), width=2)
            scaledUVv = rt.copy_decl(sampledLocalUV, "float")
            if _u_ridges:
                ((_vector_write_1_0 := rt.binary("-", rt.f(1.0), rt.swizzle(rt.component_wise("abs", rt.binary("-", rt.binary("*", rt.f(2.0), scaledUVv, 2, 'float'), rt.f(1.0), 2, 'float'), width=2), "x"), 1, "float")), (_vector_write_1_1 := rt.binary("-", rt.f(1.0), rt.swizzle(rt.component_wise("abs", rt.binary("-", rt.binary("*", rt.f(2.0), scaledUVv, 2, 'float'), rt.f(1.0), 2, 'float'), width=2), "y"), 1, "float")), scaledUVv.__setitem__(0, _vector_write_1_0), scaledUVv.__setitem__(1, _vector_write_1_1), scaledUVv)[-1]
            scaled = rt.texture(_u_inputTex, scaledUVv)
            accum[:] = rt.binary("+", accum, rt.binary("*", rt.binary("-", scaled, rt.construct_raw(4, rt.f(0.5)), 4, 'float'), weight, 4, 'float'), 4, "float")
            weightNormAcc = rt.binary("+", weightNormAcc, rt.binary("*", weight, weight, 1, "float"), 1, "float")
            scale = rt.binary("*", scale, rt.f(2.0), 1, "float")
            weight = rt.binary("*", weight, rt.f(0.5), 1, "float")
        result = rt.component_wise("clamp", rt.binary("+", rt.construct_raw(4, rt.f(0.5)), rt.binary("/", accum, rt.component_wise("sqrt", rt.component_wise("max", weightNormAcc, rt.f(1e-12), width=1), width=1), 4, 'float'), 4, 'float'), rt.f(0.0), rt.f(1.0), width=4)
        g.fragColor[:] = rt.construct(4, rt.component_wise("mix", rt.swizzle(original, "rgb"), rt.swizzle(result, "rgb"), _u_alpha, width=3), rt.f(1.0))
    main__void()
    _c = g.fragColor
    out[0] = rt.f32(_c[0]); out[1] = rt.f32(_c[1]); out[2] = rt.f32(_c[2]); out[3] = rt.f32(_c[3])
run_pixel.output_names = ('fragColor',)
