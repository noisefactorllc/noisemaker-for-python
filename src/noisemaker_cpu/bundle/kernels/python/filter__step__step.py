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
    _u_threshold = U.get("threshold", rt.f(0.0))
    _u_antialias = U.get("antialias", False)
    g.fragColor = rt.construct(4, 0.0)
    def main__void():
        globalCoord = rt.construct(2, rt.binary("+", rt.swizzle(ctx.frag_coord, "xy"), _u_tileOffset, 2, 'float'))
        texSize = rt.texture_size(_u_inputTex)
        uv = rt.construct(2, rt.fdiv(rt.swizzle(ctx.frag_coord, "xy"), rt.construct_raw(2, rt.construct(2, texSize)), 2))
        color = rt.texture(_u_inputTex, uv)
        fw = rt.construct(3, 0.0)
        hard = rt.construct(3, 0.0)
        soft = rt.construct(3, 0.0)
        if _u_antialias:
            fw = rt.fwidth(rt.swizzle(color, "rgb"))
            hard = rt.component_wise("step", rt.construct(3, _u_threshold), rt.swizzle(color, "rgb"), width=3)
            soft = rt.component_wise("smoothstep", rt.binary("-", _u_threshold, rt.binary("*", fw, rt.f(0.5), 3, 'float'), 3, 'float'), rt.binary("+", _u_threshold, rt.binary("*", fw, rt.f(0.5), 3, 'float'), 3, 'float'), rt.swizzle(color, "rgb"), width=3)
            color = rt.assign_swizzle(color, "rgb", rt.component_wise("mix", hard, soft, rt.component_wise("greaterThan", fw, rt.construct(3, rt.f(0.0)), width=3), width=3))
        else:
            color = rt.assign_swizzle(color, "rgb", rt.component_wise("step", _u_threshold, rt.swizzle(color, "rgb"), width=3))
        g.fragColor[:] = color
    main__void()
    _c = g.fragColor
    out[0] = rt.f32(_c[0]); out[1] = rt.f32(_c[1]); out[2] = rt.f32(_c[2]); out[3] = rt.f32(_c[3])
run_pixel.output_names = ('fragColor',)
run_pixel.uses_derivatives = True
