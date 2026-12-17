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
    _u_amount = U.get("amount", rt.f(0.0))
    _u_centerX = U.get("centerX", rt.f(0.0))
    _u_centerY = U.get("centerY", rt.f(0.0))
    g.fragColor = rt.construct(4, 0.0)
    g.N = rt.i(32)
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
        return nm_hash_to_unorm__uint(rt.swizzle(nm_pcg3d__uvec3(folded), "x"))
    def rotateAround__vec2_vec2_float_float(uv, center, angle, aspectRatio):
        uv = rt.copy(uv, "float")
        center = rt.copy(center, "float")
        p = rt.copy_decl(uv, "float")
        p = rt.assign_swizzle(p, "x", rt.binary("*", rt.swizzle(p, "x"), aspectRatio, 1, "float"))
        c = rt.copy_decl(center, "float")
        c = rt.assign_swizzle(c, "x", rt.binary("*", rt.swizzle(c, "x"), aspectRatio, 1, "float"))
        p[:] = rt.binary("-", p, c, 2, "float")
        s = rt.component_wise("sin", angle, width=1)
        co = rt.component_wise("cos", angle, width=1)
        cpu_matrix_assignment_0 = rt.construct(2, rt.matrix_mult(rt.construct(4, co, rt.unary("-", s), s, co), p, 2))
        p[:] = cpu_matrix_assignment_0
        p[:] = rt.binary("+", p, c, 2, "float")
        p = rt.assign_swizzle(p, "x", rt.binary("/", rt.swizzle(p, "x"), aspectRatio, 1, "float"))
        return p
    def main__void():
        aspectRatio = rt.fdiv(rt.swizzle(_u_fullResolution, "x"), rt.swizzle(_u_fullResolution, "y"), 1)
        globalCoord = rt.construct(2, rt.binary("+", rt.swizzle(ctx.frag_coord, "xy"), _u_tileOffset, 2, 'float'))
        uv = rt.construct(2, rt.fdiv(globalCoord, _u_fullResolution, 2))
        center = rt.construct(2, _u_centerX, _u_centerY)
        arc = rt.component_wise("radians", _u_amount, width=1)
        angularStep = rt.binary("/", arc, rt.construct(1, rt.binary("-", g.N, rt.i(1), 1, "int")), 1, "float")
        jitterCoord = rt.construct(2, rt.swizzle(globalCoord, "x"), rt.component_wise("abs", rt.binary("-", rt.swizzle(globalCoord, "y"), rt.binary("*", rt.swizzle(_u_fullResolution, "y"), rt.f(0.5), 1, "float"), 1, "float"), width=1))
        jitter = rt.binary("*", rt.binary("-", hash12__ivec2(rt.construct(2, rt.component_wise("floor", jitterCoord, width=2), base="int")), rt.f(0.5), 1, "float"), angularStep, 1, "float")
        sum = rt.construct(4, rt.f(0.0))
        i = rt.i(0)
        _for0_first = True
        for _for0 in range(1048576):
            if not _for0_first:
                i = rt.binary("+", i, rt.i(1), 1, "int")
            _for0_first = False
            if not (rt.binary("<", i, g.N)):
                break
            theta = rt.binary("+", rt.binary("*", rt.binary("-", rt.binary("/", rt.construct(1, i), rt.construct(1, rt.binary("-", g.N, rt.i(1), 1, "int")), 1, "float"), rt.f(0.5), 1, "float"), arc, 1, "float"), jitter, 1, "float")
            distorted = rt.component_wise("clamp", rotateAround__vec2_vec2_float_float(uv, center, theta, aspectRatio), rt.f(0.0), rt.f(1.0), width=2)
            sampleUV = rt.component_wise("clamp", rt.fdiv(rt.binary("-", rt.binary("*", distorted, _u_fullResolution, 2, 'float'), _u_tileOffset, 2, 'float'), _u_resolution, 2), rt.f(0.0), rt.f(1.0), width=2)
            sum[:] = rt.binary("+", sum, rt.texture(_u_inputTex, sampleUV), 4, "float")
        g.fragColor[:] = rt.binary("/", sum, rt.construct(1, g.N), 4, 'float')
    main__void()
    _c = g.fragColor
    out[0] = rt.f32(_c[0]); out[1] = rt.f32(_c[1]); out[2] = rt.f32(_c[2]); out[3] = rt.f32(_c[3])
run_pixel.output_names = ('fragColor',)
