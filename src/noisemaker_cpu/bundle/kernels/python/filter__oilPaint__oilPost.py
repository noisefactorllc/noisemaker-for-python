def run_pixel(ctx, out):
    rt = ctx.rt
    U = ctx.uniforms
    T = ctx.textures
    class _G:
        pass
    g = _G()
    _u_MODE = U.get("MODE", 0)
    _u_inputTex = T["inputTex"]
    _u_flatTex = T["flatTex"]
    _u_resolution = U.get("resolution", rt.construct(2, 0.0))
    _u_tileOffset = U.get("tileOffset", rt.construct(2, 0.0))
    _u_size = U.get("size", rt.f(0.0))
    _u_detail = U.get("detail", rt.f(0.0))
    _u_textureAmount = U.get("textureAmount", rt.f(0.0))
    _u_seed = U.get("seed", 0)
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
    def hash12__ivec2(cell):
        cell = rt.copy(cell, "int")
        folded = rt.construct(3, rt.construct(1, (rt.binary("*", rt.swizzle(cell, "x"), rt.i(2), 1, "int") if rt.binary(">=", rt.swizzle(cell, "x"), rt.i(0)) else rt.binary("+", rt.binary("*", rt.unary("-", rt.swizzle(cell, "x")), rt.i(2), 1, "int"), rt.i(1), 1, "int")), base="uint"), rt.construct(1, (rt.binary("*", rt.swizzle(cell, "y"), rt.i(2), 1, "int") if rt.binary(">=", rt.swizzle(cell, "y"), rt.i(0)) else rt.binary("+", rt.binary("*", rt.unary("-", rt.swizzle(cell, "y")), rt.i(2), 1, "int"), rt.i(1), 1, "int")), base="uint"), rt.i(0), base="uint")
        return rt.binary("/", rt.construct(1, rt.swizzle(nm_pcg3d__uvec3(folded), "x")), rt.construct(1, rt.i(4294967295)), 1, "float")
    def vnoise__vec2(p):
        p = rt.copy(p, "float")
        i = rt.component_wise("floor", p, width=2)
        f = rt.component_wise("fract", p, width=2)
        u = rt.construct(2, rt.binary("*", rt.binary("*", f, f, 2, 'float'), rt.binary("-", rt.f(3.0), rt.binary("*", rt.f(2.0), f, 2, 'float'), 2, 'float'), 2, 'float'))
        return rt.component_wise("mix", rt.component_wise("mix", hash12__ivec2(rt.construct(2, i, base="int")), hash12__ivec2(rt.binary("+", rt.construct(2, i, base="int"), rt.construct(2, rt.i(1), rt.i(0), base="int"), 2, "int")), rt.swizzle(u, "x"), width=1), rt.component_wise("mix", hash12__ivec2(rt.binary("+", rt.construct(2, i, base="int"), rt.construct(2, rt.i(0), rt.i(1), base="int"), 2, "int")), hash12__ivec2(rt.binary("+", rt.construct(2, i, base="int"), rt.construct(2, rt.i(1), rt.i(1), base="int"), 2, "int")), rt.swizzle(u, "x"), width=1), rt.swizzle(u, "y"), width=1)
    def fbm__vec2(p):
        p = rt.copy(p, "float")
        v = rt.f(0.0)
        a = rt.f(0.5)
        i = rt.i(0)
        _for0_first = True
        for _for0 in range(1048576):
            if not _for0_first:
                i = rt.binary("+", i, rt.i(1), 1, "int")
            _for0_first = False
            if not (rt.binary("<", i, rt.i(5))):
                break
            v = rt.binary("+", v, rt.binary("*", a, vnoise__vec2(p), 1, "float"), 1, "float")
            p[:] = rt.binary("*", p, rt.f(2.03), 2, "float")
            a = rt.binary("*", a, rt.f(0.5), 1, "float")
        return v
    def lum__vec3(c):
        c = rt.copy(c, "float")
        return rt.dot(c, rt.construct(3, rt.f(0.2126), rt.f(0.7152), rt.f(0.0722)))
    def lumGradientFlat__vec2(uv):
        uv = rt.copy(uv, "float")
        px = rt.construct(2, rt.fdiv(rt.f(1.0), _u_resolution, 2))
        tl = lum__vec3(rt.swizzle(rt.texture(_u_flatTex, rt.binary("+", uv, rt.binary("*", px, rt.construct_raw(2, rt.unary("-", rt.f(1.0)), rt.f(1.0)), 2, 'float'), 2, 'float')), "rgb"))
        l = lum__vec3(rt.swizzle(rt.texture(_u_flatTex, rt.binary("+", uv, rt.binary("*", px, rt.construct_raw(2, rt.unary("-", rt.f(1.0)), rt.f(0.0)), 2, 'float'), 2, 'float')), "rgb"))
        bl = lum__vec3(rt.swizzle(rt.texture(_u_flatTex, rt.binary("+", uv, rt.binary("*", px, rt.construct_raw(2, rt.unary("-", rt.f(1.0)), rt.unary("-", rt.f(1.0))), 2, 'float'), 2, 'float')), "rgb"))
        tr = lum__vec3(rt.swizzle(rt.texture(_u_flatTex, rt.binary("+", uv, rt.binary("*", px, rt.construct_raw(2, rt.f(1.0), rt.f(1.0)), 2, 'float'), 2, 'float')), "rgb"))
        r = lum__vec3(rt.swizzle(rt.texture(_u_flatTex, rt.binary("+", uv, rt.binary("*", px, rt.construct_raw(2, rt.f(1.0), rt.f(0.0)), 2, 'float'), 2, 'float')), "rgb"))
        br = lum__vec3(rt.swizzle(rt.texture(_u_flatTex, rt.binary("+", uv, rt.binary("*", px, rt.construct_raw(2, rt.f(1.0), rt.unary("-", rt.f(1.0))), 2, 'float'), 2, 'float')), "rgb"))
        t = lum__vec3(rt.swizzle(rt.texture(_u_flatTex, rt.binary("+", uv, rt.binary("*", px, rt.construct_raw(2, rt.f(0.0), rt.f(1.0)), 2, 'float'), 2, 'float')), "rgb"))
        b = lum__vec3(rt.swizzle(rt.texture(_u_flatTex, rt.binary("+", uv, rt.binary("*", px, rt.construct_raw(2, rt.f(0.0), rt.unary("-", rt.f(1.0))), 2, 'float'), 2, 'float')), "rgb"))
        return rt.construct(2, rt.binary("-", rt.binary("-", rt.binary("-", rt.binary("+", rt.binary("+", tr, rt.binary("*", rt.f(2.0), r, 1, "float"), 1, "float"), br, 1, "float"), tl, 1, "float"), rt.binary("*", rt.f(2.0), l, 1, "float"), 1, "float"), bl, 1, "float"), rt.binary("-", rt.binary("-", rt.binary("-", rt.binary("+", rt.binary("+", tl, rt.binary("*", rt.f(2.0), t, 1, "float"), 1, "float"), tr, 1, "float"), bl, 1, "float"), rt.binary("*", rt.f(2.0), b, 1, "float"), 1, "float"), br, 1, "float"))
    def tent3x3__vec2(uv):
        uv = rt.copy(uv, "float")
        px = rt.construct(2, rt.fdiv(rt.f(1.0), _u_resolution, 2))
        sum = rt.construct(3, rt.f(0.0))
        wsum = rt.f(0.0)
        dy = rt.unary("-", rt.i(1))
        _for1_first = True
        for _for1 in range(1048576):
            if not _for1_first:
                dy = rt.binary("+", dy, rt.i(1), 1, "int")
            _for1_first = False
            if not (rt.binary("<=", dy, rt.i(1))):
                break
            dx = rt.unary("-", rt.i(1))
            _for2_first = True
            for _for2 in range(1048576):
                if not _for2_first:
                    dx = rt.binary("+", dx, rt.i(1), 1, "int")
                _for2_first = False
                if not (rt.binary("<=", dx, rt.i(1))):
                    break
                w = rt.binary("*", (rt.f(2.0) if rt.binary("==", dx, rt.i(0)) else rt.f(1.0)), (rt.f(2.0) if rt.binary("==", dy, rt.i(0)) else rt.f(1.0)), 1, "float")
                sum[:] = rt.binary("+", sum, rt.construct(3, rt.binary("*", rt.swizzle(rt.texture(_u_flatTex, rt.binary("+", uv, rt.binary("*", rt.construct_raw(2, rt.construct(1, dx), rt.construct(1, dy)), px, 2, 'float'), 2, 'float')), "rgb"), w, 3, 'float')), 3, "float")
                wsum = rt.binary("+", wsum, w, 1, "float")
        return rt.construct(3, rt.binary("/", sum, wsum, 3, 'float'))
    def sCurve__float(x):
        t = rt.component_wise("clamp", x, rt.f(0.0), rt.f(1.0), width=1)
        return rt.binary("*", rt.binary("*", t, t, 1, "float"), rt.binary("-", rt.f(3.0), rt.binary("*", rt.f(2.0), t, 1, "float"), 1, "float"), 1, "float")
    def modeColor__vec2_vec3_vec2(uv, c, globalCoord):
        uv = rt.copy(uv, "float")
        c = rt.copy(c, "float")
        globalCoord = rt.copy(globalCoord, "float")
        blurred = rt.construct(3, 0.0)
        levels = rt.f(0.0)
        poster = rt.construct(3, 0.0)
        gradMag = rt.f(0.0)
        edgeDarken = rt.f(0.0)
        darkened = rt.construct(3, 0.0)
        band = rt.f(0.0)
        shift = rt.f(0.0)
        if rt.binary("==", _u_MODE, rt.i(0)):
            return c
        else:
            if rt.binary("==", _u_MODE, rt.i(1)):
                blurred = tent3x3__vec2(uv)
                return rt.construct(3, rt.binary("+", c, rt.binary("*", rt.binary("-", c, blurred, 3, 'float'), rt.binary("/", _u_detail, rt.f(25.0), 1, "float"), 3, 'float'), 3, 'float'))
            else:
                if rt.binary("==", _u_MODE, rt.i(2)):
                    levels = rt.component_wise("floor", rt.binary("+", rt.component_wise("mix", rt.f(8.0), rt.f(3.0), rt.binary("/", _u_detail, rt.f(100.0), 1, "float"), width=1), rt.f(0.5), 1, "float"), width=1)
                    poster = rt.construct(3, rt.binary("/", rt.component_wise("floor", rt.binary("*", c, levels, 3, 'float'), width=3), levels, 3, 'float'))
                    gradMag = rt.length(lumGradientFlat__vec2(uv))
                    edgeDarken = rt.binary("*", rt.component_wise("clamp", rt.binary("*", gradMag, rt.f(1.5), 1, "float"), rt.f(0.0), rt.f(1.0), width=1), rt.f(0.15), 1, "float")
                    return rt.construct(3, rt.binary("*", poster, rt.binary("-", rt.f(1.0), edgeDarken, 1, "float"), 3, 'float'))
                else:
                    if rt.binary("==", _u_MODE, rt.i(3)):
                        gradMag = rt.length(lumGradientFlat__vec2(uv))
                        darkened = rt.construct(3, rt.binary("*", c, rt.binary("-", rt.f(1.0), rt.binary("*", rt.binary("*", rt.f(0.6), rt.binary("/", _u_detail, rt.f(100.0), 1, "float"), 1, "float"), gradMag, 1, "float"), 1, "float"), 3, 'float'))
                        return rt.construct(3, sCurve__float(rt.swizzle(darkened, "r")), sCurve__float(rt.swizzle(darkened, "g")), sCurve__float(rt.swizzle(darkened, "b")))
                    else:
                        if rt.binary("==", _u_MODE, rt.i(4)):
                            blurred = tent3x3__vec2(uv)
                            return rt.component_wise("mix", c, blurred, rt.binary("/", _u_detail, rt.f(100.0), 1, "float"), width=3)
                        else:
                            band = fbm__vec2(rt.construct(2, rt.fdiv(rt.binary("+", globalCoord, rt.binary("*", rt.construct(1, _u_seed), rt.f(37.0), 1, "float"), 2, 'float'), rt.binary("+", rt.f(4.0), _u_size, 1, "float"), 2)))
                            shift = rt.binary("*", rt.binary("*", rt.binary("-", rt.binary("*", band, rt.f(2.0), 1, "float"), rt.f(1.0), 1, "float"), rt.binary("/", _u_detail, rt.f(100.0), 1, "float"), 1, "float"), rt.f(0.25), 1, "float")
                            return rt.component_wise("clamp", rt.binary("+", c, rt.construct_raw(3, shift), 3, 'float'), rt.f(0.0), rt.f(1.0), width=3)
    def main__void():
        uv = rt.construct(2, rt.fdiv(rt.swizzle(ctx.frag_coord, "xy"), _u_resolution, 2))
        src = rt.texture(_u_inputTex, uv)
        c = rt.swizzle(rt.texture(_u_flatTex, uv), "rgb")
        globalCoord = rt.construct(2, rt.binary("+", rt.component_wise("floor", rt.swizzle(ctx.frag_coord, "xy"), width=2), _u_tileOffset, 2, 'float'))
        outc = modeColor__vec2_vec3_vec2(uv, c, globalCoord)
        grained = rt.construct(3, rt.binary("*", outc, rt.binary("+", rt.f(0.85), rt.binary("*", rt.f(0.3), vnoise__vec2(rt.construct(2, rt.binary("/", globalCoord, rt.f(2.0), 2, 'float'))), 1, "float"), 1, "float"), 3, 'float'))
        outc[:] = rt.component_wise("mix", outc, grained, rt.binary("*", rt.binary("/", _u_textureAmount, rt.f(100.0), 1, "float"), rt.f(0.5), 1, "float"), width=3)
        g.fragColor[:] = rt.construct(4, rt.component_wise("clamp", outc, rt.f(0.0), rt.f(1.0), width=3), rt.swizzle(src, "a"))
    main__void()
    _c = g.fragColor
    out[0] = rt.f32(_c[0]); out[1] = rt.f32(_c[1]); out[2] = rt.f32(_c[2]); out[3] = rt.f32(_c[3])
run_pixel.output_names = ('fragColor',)
