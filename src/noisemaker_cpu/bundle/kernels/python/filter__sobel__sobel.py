def run_pixel(ctx, out):
    rt = ctx.rt
    U = ctx.uniforms
    T = ctx.textures
    class _G:
        pass
    g = _G()
    _u_inputTex = T["inputTex"]
    _u_amount = U.get("amount", rt.f(0.0))
    _u_renderScale = U.get("renderScale", rt.f(0.0))
    _u_alpha = U.get("alpha", rt.f(0.0))
    g.fragColor = rt.construct(4, 0.0)
    def main__void():
        texSize = rt.construct(2, rt.texture_size(_u_inputTex))
        stepPx = rt.binary("*", _u_amount, _u_renderScale, 1, "float")
        origColor = rt.texture(_u_inputTex, rt.fdiv(rt.swizzle(ctx.frag_coord, "xy"), texSize, 2))
        sobel_x = rt.new_array(rt.i(9), 1)
        sobel_x[int(rt.i(0))] = rt.f(1.0)
        sobel_x[int(rt.i(1))] = rt.f(0.0)
        sobel_x[int(rt.i(2))] = rt.unary("-", rt.f(1.0))
        sobel_x[int(rt.i(3))] = rt.f(2.0)
        sobel_x[int(rt.i(4))] = rt.f(0.0)
        sobel_x[int(rt.i(5))] = rt.unary("-", rt.f(2.0))
        sobel_x[int(rt.i(6))] = rt.f(1.0)
        sobel_x[int(rt.i(7))] = rt.f(0.0)
        sobel_x[int(rt.i(8))] = rt.unary("-", rt.f(1.0))
        sobel_y = rt.new_array(rt.i(9), 1)
        sobel_y[int(rt.i(0))] = rt.f(1.0)
        sobel_y[int(rt.i(1))] = rt.f(2.0)
        sobel_y[int(rt.i(2))] = rt.f(1.0)
        sobel_y[int(rt.i(3))] = rt.f(0.0)
        sobel_y[int(rt.i(4))] = rt.f(0.0)
        sobel_y[int(rt.i(5))] = rt.f(0.0)
        sobel_y[int(rt.i(6))] = rt.unary("-", rt.f(1.0))
        sobel_y[int(rt.i(7))] = rt.unary("-", rt.f(2.0))
        sobel_y[int(rt.i(8))] = rt.unary("-", rt.f(1.0))
        offsets = rt.new_array(rt.i(9), 2)
        offsets[int(rt.i(0))] = rt.construct(2, rt.construct(2, rt.unary("-", stepPx), rt.unary("-", stepPx)))
        offsets[int(rt.i(1))] = rt.construct(2, rt.construct(2, rt.f(0.0), rt.unary("-", stepPx)))
        offsets[int(rt.i(2))] = rt.construct(2, rt.construct(2, stepPx, rt.unary("-", stepPx)))
        offsets[int(rt.i(3))] = rt.construct(2, rt.construct(2, rt.unary("-", stepPx), rt.f(0.0)))
        offsets[int(rt.i(4))] = rt.construct(2, rt.construct(2, rt.f(0.0), rt.f(0.0)))
        offsets[int(rt.i(5))] = rt.construct(2, rt.construct(2, stepPx, rt.f(0.0)))
        offsets[int(rt.i(6))] = rt.construct(2, rt.construct(2, rt.unary("-", stepPx), stepPx))
        offsets[int(rt.i(7))] = rt.construct(2, rt.construct(2, rt.f(0.0), stepPx))
        offsets[int(rt.i(8))] = rt.construct(2, rt.construct(2, stepPx, stepPx))
        convX = rt.construct(3, rt.f(0.0))
        convY = rt.construct(3, rt.f(0.0))
        i = rt.i(0)
        _for0_first = True
        for _for0 in range(1048576):
            if not _for0_first:
                i = rt.binary("+", i, rt.i(1), 1, "int")
            _for0_first = False
            if not (rt.binary("<", i, rt.i(9))):
                break
            texSample = rt.swizzle(rt.texture(_u_inputTex, rt.fdiv(rt.binary("+", rt.swizzle(ctx.frag_coord, "xy"), offsets[int(i)], 2, 'float'), texSize, 2)), "rgb")
            convX[:] = rt.binary("+", convX, rt.binary("*", texSample, sobel_x[int(i)], 3, 'float'), 3, "float")
            convY[:] = rt.binary("+", convY, rt.binary("*", texSample, sobel_y[int(i)], 3, 'float'), 3, "float")
        dist = rt.component_wise("sqrt", rt.binary("+", rt.binary("*", convX, convX, 3, 'float'), rt.binary("*", convY, convY, 3, 'float'), 3, 'float'), width=3)
        result = rt.construct(3, rt.binary("*", rt.swizzle(origColor, "rgb"), dist, 3, 'float'))
        blended = rt.component_wise("mix", rt.swizzle(origColor, "rgb"), result, _u_alpha, width=3)
        g.fragColor[:] = rt.construct(4, blended, rt.swizzle(origColor, "a"))
    main__void()
    _c = g.fragColor
    out[0] = rt.f32(_c[0]); out[1] = rt.f32(_c[1]); out[2] = rt.f32(_c[2]); out[3] = rt.f32(_c[3])
run_pixel.output_names = ('fragColor',)
