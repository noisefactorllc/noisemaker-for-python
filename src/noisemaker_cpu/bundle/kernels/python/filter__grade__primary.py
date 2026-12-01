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
    _u_temperature = U.get("temperature", rt.f(0.0))
    _u_tint = U.get("tint", rt.f(0.0))
    _u_exposure = U.get("exposure", rt.f(0.0))
    _u_contrast = U.get("contrast", rt.f(0.0))
    _u_highlights = U.get("highlights", rt.f(0.0))
    _u_shadows = U.get("shadows", rt.f(0.0))
    _u_whites = U.get("whites", rt.f(0.0))
    _u_blacks = U.get("blacks", rt.f(0.0))
    _u_saturation = U.get("saturation", rt.f(0.0))
    _u_curveShadows = U.get("curveShadows", rt.f(0.0))
    _u_curveMidtones = U.get("curveMidtones", rt.f(0.0))
    _u_curveHighlights = U.get("curveHighlights", rt.f(0.0))
    g.fragColor = rt.construct(4, 0.0)
    g.LUMA_WEIGHTS = rt.construct(3, rt.f(0.2126), rt.f(0.7152), rt.f(0.0722))
    def srgbToLinear__vec3(srgb):
        srgb = rt.copy(srgb, "float")
        linear = rt.construct(3, 0.0)
        i = rt.i(0)
        _for0_first = True
        for _for0 in range(1048576):
            if not _for0_first:
                i = rt.binary("+", i, rt.i(1), 1, "int")
            _for0_first = False
            if not (rt.binary("<", i, rt.i(3))):
                break
            if rt.binary("<=", srgb[rt.int32_index(i)], rt.f(0.04045)):
                linear[rt.int32_index(i)] = rt.f32(rt.binary("/", srgb[rt.int32_index(i)], rt.f(12.92), 1, "float"))
            else:
                linear[rt.int32_index(i)] = rt.f32(rt.component_wise("pow", rt.binary("/", rt.binary("+", srgb[rt.int32_index(i)], rt.f(0.055), 1, "float"), rt.f(1.055), 1, "float"), rt.f(2.4), width=1))
        return linear
    def linearToSrgb__vec3(linear):
        linear = rt.copy(linear, "float")
        srgb = rt.construct(3, 0.0)
        i = rt.i(0)
        _for1_first = True
        for _for1 in range(1048576):
            if not _for1_first:
                i = rt.binary("+", i, rt.i(1), 1, "int")
            _for1_first = False
            if not (rt.binary("<", i, rt.i(3))):
                break
            if rt.binary("<=", linear[rt.int32_index(i)], rt.f(0.0031308)):
                srgb[rt.int32_index(i)] = rt.f32(rt.binary("*", linear[rt.int32_index(i)], rt.f(12.92), 1, "float"))
            else:
                srgb[rt.int32_index(i)] = rt.f32(rt.binary("-", rt.binary("*", rt.f(1.055), rt.component_wise("pow", linear[rt.int32_index(i)], rt.f(0.4166666666666667), width=1), 1, "float"), rt.f(0.055), 1, "float"))
        return srgb
    def applyWhiteBalance__vec3_float_float(rgb, temp, tint):
        rgb = rt.copy(rgb, "float")
        shift = rt.construct(3, rt.binary("+", rt.f(1.0), rt.binary("*", temp, rt.f(0.5), 1, "float"), 1, "float"), rt.binary("-", rt.f(1.0), rt.binary("*", tint, rt.f(0.5), 1, "float"), 1, "float"), rt.binary("-", rt.f(1.0), rt.binary("*", temp, rt.f(0.5), 1, "float"), 1, "float"))
        return rt.construct(3, rt.binary("*", rgb, shift, 3, 'float'))
    def shadowWeight__float(luma):
        return rt.binary("-", rt.f(1.0), rt.component_wise("smoothstep", rt.f(0.0), rt.f(0.5), luma, width=1), 1, "float")
    def highlightWeight__float(luma):
        return rt.component_wise("smoothstep", rt.f(0.5), rt.f(1.0), luma, width=1)
    def midtoneWeight__float(luma):
        return rt.binary("-", rt.f(1.0), rt.binary("*", rt.component_wise("abs", rt.binary("-", luma, rt.f(0.5), 1, "float"), width=1), rt.f(2.0), 1, "float"), 1, "float")
    def whitesWeight__float(luma):
        return rt.component_wise("smoothstep", rt.f(0.7), rt.f(1.0), luma, width=1)
    def blacksWeight__float(luma):
        return rt.binary("-", rt.f(1.0), rt.component_wise("smoothstep", rt.f(0.0), rt.f(0.3), luma, width=1), 1, "float")
    def applyTonalRanges__vec3_float_float_float_float(rgb, highlights, shadows, whites, blacks):
        rgb = rt.copy(rgb, "float")
        luma = rt.dot(rgb, g.LUMA_WEIGHTS)
        chroma = rt.construct(3, rt.binary("-", rgb, luma, 3, 'float'))
        hWeight = highlightWeight__float(luma)
        sWeight = shadowWeight__float(luma)
        wWeight = whitesWeight__float(luma)
        bWeight = blacksWeight__float(luma)
        lumaAdjust = rt.f(0.0)
        lumaAdjust = rt.binary("+", lumaAdjust, rt.binary("*", rt.binary("*", highlights, hWeight, 1, "float"), rt.f(0.5), 1, "float"), 1, "float")
        lumaAdjust = rt.binary("+", lumaAdjust, rt.binary("*", rt.binary("*", shadows, sWeight, 1, "float"), rt.f(0.5), 1, "float"), 1, "float")
        lumaAdjust = rt.binary("+", lumaAdjust, rt.binary("*", rt.binary("*", whites, wWeight, 1, "float"), rt.f(0.3), 1, "float"), 1, "float")
        lumaAdjust = rt.binary("+", lumaAdjust, rt.binary("*", rt.binary("*", blacks, bWeight, 1, "float"), rt.f(0.3), 1, "float"), 1, "float")
        newLuma = rt.binary("+", luma, lumaAdjust, 1, "float")
        newLuma = rt.component_wise("max", newLuma, rt.f(0.0), width=1)
        return rt.construct(3, rt.binary("+", newLuma, chroma, 3, 'float'))
    def applyContrast__vec3_float(rgb, contrast):
        rgb = rt.copy(rgb, "float")
        if rt.binary("<", rt.component_wise("abs", contrast, width=1), rt.f(0.001)):
            return rgb
        luma = rt.dot(rgb, g.LUMA_WEIGHTS)
        chroma = rt.construct(3, rt.binary("-", rgb, luma, 3, 'float'))
        pivot = rt.f(0.5)
        factor = rt.binary("+", rt.f(1.0), contrast, 1, "float")
        newLuma = rt.binary("+", rt.binary("*", rt.binary("-", luma, pivot, 1, "float"), factor, 1, "float"), pivot, 1, "float")
        newLuma = rt.component_wise("clamp", newLuma, rt.f(0.0), rt.f(1.5), width=1)
        return rt.construct(3, rt.binary("+", newLuma, chroma, 3, 'float'))
    def applyCurve__vec3_float_float_float(rgb, shadowLift, midGamma, highGain):
        rgb = rt.copy(rgb, "float")
        luma = rt.dot(rgb, g.LUMA_WEIGHTS)
        chroma = rt.construct(3, rt.binary("-", rgb, luma, 3, 'float'))
        sW = shadowWeight__float(luma)
        mW = midtoneWeight__float(luma)
        hW = highlightWeight__float(luma)
        lift = rt.binary("*", rt.binary("*", shadowLift, sW, 1, "float"), rt.f(0.2), 1, "float")
        gamma = rt.binary("-", rt.f(1.0), rt.binary("*", rt.binary("*", midGamma, mW, 1, "float"), rt.f(0.3), 1, "float"), 1, "float")
        gain = rt.binary("+", rt.f(1.0), rt.binary("*", rt.binary("*", highGain, hW, 1, "float"), rt.f(0.5), 1, "float"), 1, "float")
        newLuma = rt.binary("+", luma, lift, 1, "float")
        newLuma = rt.component_wise("pow", rt.component_wise("max", newLuma, rt.f(0.001), width=1), gamma, width=1)
        newLuma = rt.binary("*", newLuma, gain, 1, "float")
        return rt.component_wise("max", rt.binary("+", newLuma, chroma, 3, 'float'), rt.construct(3, rt.f(0.0)), width=3)
    def applySaturation__vec3_float(rgb, satAmount):
        rgb = rt.copy(rgb, "float")
        luma = rt.dot(rgb, g.LUMA_WEIGHTS)
        chroma = rt.construct(3, rt.binary("-", rgb, luma, 3, 'float'))
        return rt.construct(3, rt.binary("+", luma, rt.binary("*", chroma, satAmount, 3, 'float'), 3, 'float'))
    def main__void():
        globalCoord = rt.construct(2, rt.binary("+", rt.swizzle(ctx.frag_coord, "xy"), _u_tileOffset, 2, 'float'))
        coord = rt.construct(2, rt.swizzle(ctx.frag_coord, "xy"), base="int")
        color = rt.texel_fetch(_u_inputTex, coord, rt.i(0))
        straight = rt.construct(3, (rt.fdiv(rt.swizzle(color, "rgb"), rt.swizzle(color, "a"), 3) if rt.binary(">", rt.swizzle(color, "a"), rt.f(0.0)) else rt.construct(3, rt.f(0.0))))
        rgb = srgbToLinear__vec3(straight)
        rgb[:] = applyWhiteBalance__vec3_float_float(rgb, _u_temperature, _u_tint)
        (rgb.__setitem__(0, rt.binary("*", rt.swizzle(rgb, "x"), rt.component_wise("pow", rt.f(2.0), _u_exposure, width=1), 1, "float")), rgb.__setitem__(1, rt.binary("*", rt.swizzle(rgb, "y"), rt.component_wise("pow", rt.f(2.0), _u_exposure, width=1), 1, "float")), rgb.__setitem__(2, rt.binary("*", rt.swizzle(rgb, "z"), rt.component_wise("pow", rt.f(2.0), _u_exposure, width=1), 1, "float")), rgb)[-1]
        rgb[:] = applyContrast__vec3_float(rgb, _u_contrast)
        rgb[:] = applyTonalRanges__vec3_float_float_float_float(rgb, _u_highlights, _u_shadows, _u_whites, _u_blacks)
        rgb[:] = applyCurve__vec3_float_float_float(rgb, _u_curveShadows, _u_curveMidtones, _u_curveHighlights)
        rgb[:] = applySaturation__vec3_float(rgb, _u_saturation)
        rgb[:] = linearToSrgb__vec3(rt.component_wise("max", rgb, rt.construct(3, rt.f(0.0)), width=3))
        g.fragColor[:] = rt.construct(4, rgb, rt.swizzle(color, "a"))
    main__void()
    _c = g.fragColor
    out[0] = rt.f32(_c[0]); out[1] = rt.f32(_c[1]); out[2] = rt.f32(_c[2]); out[3] = rt.f32(_c[3])
run_pixel.output_names = ('fragColor',)
