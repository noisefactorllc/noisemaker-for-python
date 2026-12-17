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
    _u_amount = U.get("amount", rt.f(0.0))
    _u_renderScale = U.get("renderScale", rt.f(0.0))
    g.fragColor = rt.construct(4, 0.0)
    def desaturate__vec3(color):
        color = rt.copy(color, "float")
        avg = rt.binary("+", rt.binary("+", rt.binary("*", rt.f(0.2126), rt.swizzle(color, "r"), 1, "float"), rt.binary("*", rt.f(0.7152), rt.swizzle(color, "g"), 1, "float"), 1, "float"), rt.binary("*", rt.f(0.0722), rt.swizzle(color, "b"), 1, "float"), 1, "float")
        return rt.construct(3, avg)
    def main__void():
        texSize = rt.texture_size(_u_inputTex)
        texelSize = rt.construct(2, rt.fdiv(rt.f(1.0), rt.construct_raw(2, rt.construct(2, texSize)), 2))
        localUV = rt.construct(2, rt.binary("*", rt.swizzle(ctx.frag_coord, "xy"), texelSize, 2, 'float'))
        radiusPixels = rt.binary("*", _u_amount, _u_renderScale, 1, "float")
        radiusPixels = rt.component_wise("min", radiusPixels, rt.f(256.0), width=1)
        color = rt.texture(_u_inputTex, localUV)
        center = desaturate__vec3(rt.swizzle(color, "rgb"))
        right = desaturate__vec3(rt.swizzle(rt.texture(_u_inputTex, rt.binary("+", localUV, rt.binary("*", rt.construct_raw(2, radiusPixels, rt.f(0.0)), texelSize, 2, 'float'), 2, 'float')), "rgb"))
        bottom = desaturate__vec3(rt.swizzle(rt.texture(_u_inputTex, rt.binary("+", localUV, rt.binary("*", rt.construct_raw(2, rt.f(0.0), radiusPixels), texelSize, 2, 'float'), 2, 'float')), "rgb"))
        dx = rt.construct(3, rt.binary("-", center, right, 3, 'float'))
        dy = rt.construct(3, rt.binary("-", center, bottom, 3, 'float'))
        dist = rt.construct(3, rt.binary("*", rt.component_wise("sqrt", rt.binary("+", rt.binary("*", dx, dx, 3, 'float'), rt.binary("*", dy, dy, 3, 'float'), 3, 'float'), width=3), rt.f(2.5), 3, 'float'))
        g.fragColor[:] = rt.construct(4, rt.component_wise("clamp", rt.binary("*", rt.swizzle(color, "rgb"), dist, 3, 'float'), rt.f(0.0), rt.f(1.0), width=3), rt.swizzle(color, "a"))
    main__void()
    _c = g.fragColor
    out[0] = rt.f32(_c[0]); out[1] = rt.f32(_c[1]); out[2] = rt.f32(_c[2]); out[3] = rt.f32(_c[3])
run_pixel.output_names = ('fragColor',)
