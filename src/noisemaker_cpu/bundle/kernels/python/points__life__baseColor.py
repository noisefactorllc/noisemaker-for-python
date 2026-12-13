def run_pixel(ctx, out):
    rt = ctx.rt
    U = ctx.uniforms
    T = ctx.textures
    class _G:
        pass
    g = _G()
    _u_xyzTex = T["xyzTex"]
    _u_rgbaTex = T["rgbaTex"]
    _u_baseColorTex = T["baseColorTex"]
    g.fragColor = rt.construct(4, 0.0)
    def baseColor__ivec2_vec4_float(coord, rgba, alive):
        coord = rt.copy(coord, "int")
        rgba = rt.copy(rgba, "float")
        if rt.binary(">", alive, rt.f(1.5)):
            return rgba
        kept = rt.texel_fetch(_u_baseColorTex, coord, rt.i(0))
        return rt.construct(4, (rgba if rt.binary("==", rt.swizzle(kept, "a"), rt.f(0.0)) else kept))
    def main__void():
        coord = rt.construct(2, rt.swizzle(ctx.frag_coord, "xy"), base="int")
        xyz = rt.texel_fetch(_u_xyzTex, coord, rt.i(0))
        if rt.binary("<", rt.swizzle(xyz, "w"), rt.f(0.5)):
            g.fragColor[:] = rt.construct(4, rt.f(0.0))
            return
        rgba = rt.texel_fetch(_u_rgbaTex, coord, rt.i(0))
        base = baseColor__ivec2_vec4_float(coord, rgba, rt.swizzle(xyz, "w"))
        g.fragColor[:] = rt.construct(4, rt.swizzle(base, "rgb"), rt.component_wise("max", rt.swizzle(base, "a"), rt.f(0.00392156862745098), width=1))
    main__void()
    _c = g.fragColor
    out[0] = rt.f32(_c[0]); out[1] = rt.f32(_c[1]); out[2] = rt.f32(_c[2]); out[3] = rt.f32(_c[3])
run_pixel.output_names = ('fragColor',)
