def run_pixel(ctx, out):
    rt = ctx.rt
    U = ctx.uniforms
    T = ctx.textures
    class _G:
        pass
    g = _G()
    _u_VIEW_MODE = U.get("VIEW_MODE", 0)
    _u_FILTERING = U.get("FILTERING", 0)
    _u_volumeCache = T["volumeCache"]
    _u_analyticalGeo = T["analyticalGeo"]
    _u_resolution = U.get("resolution", rt.construct(2, 0.0))
    _u_tileOffset = U.get("tileOffset", rt.construct(2, 0.0))
    _u_fullResolution = U.get("fullResolution", rt.construct(2, 0.0))
    _u_volumeSize = U.get("volumeSize", 0)
    _u_threshold = U.get("threshold", rt.f(0.0))
    _u_zoom = U.get("zoom", rt.f(0.0))
    _u_panX = U.get("panX", rt.f(0.0))
    _u_panY = U.get("panY", rt.f(0.0))
    _u_lightDirection = U.get("lightDirection", rt.construct(3, 0.0))
    _u_ambient = U.get("ambient", rt.f(0.0))
    _u_diffuseIntensity = U.get("diffuseIntensity", rt.f(0.0))
    _u_specularIntensity = U.get("specularIntensity", rt.f(0.0))
    _u_bgColor = U.get("bgColor", rt.construct(3, 0.0))
    _u_bgAlpha = U.get("bgAlpha", rt.f(0.0))
    _u_rotation = U.get("rotation", rt.construct(3, 0.0))
    _u_translation = U.get("translation", rt.construct(3, 0.0))
    _u_viewMatrix = U.get("viewMatrix", rt.construct(16, 0.0))
    _u_viewPosition = U.get("viewPosition", rt.construct(3, 0.0))
    _u_viewTanHalfFov = U.get("viewTanHalfFov", rt.f(0.0))
    _u_viewOrthoHeight = U.get("viewOrthoHeight", rt.f(0.0))
    g.fragColor = rt.construct(4, 0.0)
    g.geoOut = rt.construct(4, 0.0)
    g.RAY_START = rt.f(0.1)
    def pin__float(x):
        bound = rt.binary("*", rt.f(1e+30), rt.swizzle(_u_resolution, "x"), 1, "float")
        return rt.component_wise("min", rt.component_wise("max", x, rt.unary("-", bound), width=1), bound, width=1)
    def pin3__vec3(v):
        v = rt.copy(v, "float")
        bound = rt.construct(3, rt.binary("*", rt.f(1e+30), rt.swizzle(_u_resolution, "x"), 1, "float"))
        return rt.component_wise("min", rt.component_wise("max", v, rt.unary("-", bound), width=3), bound, width=3)
    def pin4__vec4(v):
        v = rt.copy(v, "float")
        bound = rt.construct(4, rt.binary("*", rt.f(1e+30), rt.swizzle(_u_resolution, "x"), 1, "float"))
        return rt.component_wise("min", rt.component_wise("max", v, rt.unary("-", bound), width=4), bound, width=4)
    def productError__float_float_float(a, b, p):
        sa = pin__float(rt.binary("*", rt.f(4097.0), a, 1, "float"))
        ah = pin__float(rt.binary("-", sa, pin__float(rt.binary("-", sa, a, 1, "float")), 1, "float"))
        al = rt.binary("-", a, ah, 1, "float")
        sb = pin__float(rt.binary("*", rt.f(4097.0), b, 1, "float"))
        bh = pin__float(rt.binary("-", sb, pin__float(rt.binary("-", sb, b, 1, "float")), 1, "float"))
        bl = rt.binary("-", b, bh, 1, "float")
        return rt.binary("+", pin__float(rt.binary("+", pin__float(rt.binary("+", pin__float(rt.binary("-", pin__float(rt.binary("*", ah, bh, 1, "float")), p, 1, "float")), pin__float(rt.binary("*", ah, bl, 1, "float")), 1, "float")), pin__float(rt.binary("*", al, bh, 1, "float")), 1, "float")), pin__float(rt.binary("*", al, bl, 1, "float")), 1, "float")
    def divRound__float_float(a, b):
        q = pin__float(rt.binary("/", a, b, 1, "float"))
        p = pin__float(rt.binary("*", q, b, 1, "float"))
        r = pin__float(rt.binary("-", pin__float(rt.binary("-", a, p, 1, "float")), productError__float_float_float(q, b, p), 1, "float"))
        return pin__float(rt.binary("+", q, pin__float(rt.binary("/", r, b, 1, "float")), 1, "float"))
    def lighting__vec3_vec3_vec3(color, normal, viewDirection):
        color = rt.copy(color, "float")
        normal = rt.copy(normal, "float")
        viewDirection = rt.copy(viewDirection, "float")
        light = rt.construct(3, rt.f(0.0), rt.f(1.0), rt.f(0.0))
        if rt.binary(">", rt.dot(_u_lightDirection, _u_lightDirection), rt.f(1e-06)):
            light[:] = rt.normalize(_u_lightDirection)
        halfVector = rt.construct(3, rt.binary("+", light, viewDirection, 3, 'float'))
        specular = rt.f(0.0)
        if rt.binary(">", rt.dot(halfVector, halfVector), rt.f(1e-06)):
            specular = rt.binary("*", rt.component_wise("pow", rt.component_wise("max", rt.dot(normal, rt.normalize(halfVector)), rt.f(0.0), width=1), rt.f(32.0), width=1), _u_specularIntensity, 1, "float")
        return rt.construct(3, rt.binary("+", rt.binary("*", color, rt.binary("+", _u_ambient, rt.binary("*", rt.component_wise("max", rt.dot(normal, light), rt.f(0.0), width=1), _u_diffuseIntensity, 1, "float"), 1, "float"), 3, 'float'), specular, 3, 'float'))
    def sampleAtlasTexel__sampler2D_ivec3_bool(atlas, p, material):
        p = rt.copy(p, "int")
        coord = rt.construct(2, rt.swizzle(p, "x"), rt.binary("+", rt.swizzle(p, "y"), rt.binary("*", rt.swizzle(p, "z"), _u_volumeSize, 1, "int"), 1, "int"), base="int")
        value = rt.texel_fetch(atlas, coord, rt.i(0))
        present = rt.f(0.0)
        if material:
            present = (rt.f(1.0) if rt.binary(">", rt.swizzle(rt.texel_fetch(_u_analyticalGeo, coord, rt.i(0)), "a"), rt.f(0.0)) else rt.f(0.0))
            return rt.construct(4, rt.binary("*", rt.swizzle(value, "rgb"), present, 3, 'float'), present)
        return value
    def interpolateAtlas__vec4_vec4_float(a, b, weight):
        a = rt.copy(a, "float")
        b = rt.copy(b, "float")
        return pin4__vec4(rt.construct(4, rt.binary("+", a, pin4__vec4(rt.construct(4, rt.binary("*", pin4__vec4(rt.construct(4, rt.binary("-", b, a, 4, 'float'))), weight, 4, 'float'))), 4, 'float')))
    def atlasCoords__vec3(p):
        p = rt.copy(p, "float")
        texel = rt.component_wise("clamp", rt.binary("-", p, rt.f(0.5), 3, 'float'), rt.construct(3, rt.f(0.0)), rt.construct(3, rt.construct(1, rt.binary("-", _u_volumeSize, rt.i(1), 1, "int"))), width=3)
        return [rt.construct(3, rt.component_wise("floor", texel, width=3), base="int"), rt.component_wise("fract", texel, width=3)]
    def sampleAtlasCoords__sampler2D_struct1_bool(atlas, coords, material):
        lo = coords[0]
        hi = rt.component_wise("min", rt.binary("+", lo, rt.i(1), 3, "int"), rt.construct(3, rt.binary("-", _u_volumeSize, rt.i(1), 1, "int"), base="int"), width=3)
        f = rt.copy_decl(coords[1], "float")
        c00 = interpolateAtlas__vec4_vec4_float(sampleAtlasTexel__sampler2D_ivec3_bool(atlas, rt.construct(3, rt.swizzle(lo, "x"), rt.swizzle(lo, "y"), rt.swizzle(lo, "z"), base="int"), material), sampleAtlasTexel__sampler2D_ivec3_bool(atlas, rt.construct(3, rt.swizzle(hi, "x"), rt.swizzle(lo, "y"), rt.swizzle(lo, "z"), base="int"), material), rt.swizzle(f, "x"))
        c10 = interpolateAtlas__vec4_vec4_float(sampleAtlasTexel__sampler2D_ivec3_bool(atlas, rt.construct(3, rt.swizzle(lo, "x"), rt.swizzle(hi, "y"), rt.swizzle(lo, "z"), base="int"), material), sampleAtlasTexel__sampler2D_ivec3_bool(atlas, rt.construct(3, rt.swizzle(hi, "x"), rt.swizzle(hi, "y"), rt.swizzle(lo, "z"), base="int"), material), rt.swizzle(f, "x"))
        c01 = interpolateAtlas__vec4_vec4_float(sampleAtlasTexel__sampler2D_ivec3_bool(atlas, rt.construct(3, rt.swizzle(lo, "x"), rt.swizzle(lo, "y"), rt.swizzle(hi, "z"), base="int"), material), sampleAtlasTexel__sampler2D_ivec3_bool(atlas, rt.construct(3, rt.swizzle(hi, "x"), rt.swizzle(lo, "y"), rt.swizzle(hi, "z"), base="int"), material), rt.swizzle(f, "x"))
        c11 = interpolateAtlas__vec4_vec4_float(sampleAtlasTexel__sampler2D_ivec3_bool(atlas, rt.construct(3, rt.swizzle(lo, "x"), rt.swizzle(hi, "y"), rt.swizzle(hi, "z"), base="int"), material), sampleAtlasTexel__sampler2D_ivec3_bool(atlas, rt.construct(3, rt.swizzle(hi, "x"), rt.swizzle(hi, "y"), rt.swizzle(hi, "z"), base="int"), material), rt.swizzle(f, "x"))
        value = interpolateAtlas__vec4_vec4_float(interpolateAtlas__vec4_vec4_float(c00, c10, rt.swizzle(f, "y")), interpolateAtlas__vec4_vec4_float(c01, c11, rt.swizzle(f, "y")), rt.swizzle(f, "z"))
        if (bool(material) and bool(rt.binary(">", rt.swizzle(value, "a"), rt.f(0.0)))):
            value = rt.assign_swizzle(value, "rgb", rt.binary("/", rt.swizzle(value, "rgb"), rt.swizzle(value, "a"), 3, "float"))
        return value
    def sampleAtlas__sampler2D_vec3_bool(atlas, p, material):
        p = rt.copy(p, "float")
        return sampleAtlasCoords__sampler2D_struct1_bool(atlas, atlasCoords__vec3(p), material)
    def isSolid__struct1(coords):
        density = rt.swizzle(sampleAtlasCoords__sampler2D_struct1_bool(_u_analyticalGeo, coords, False), "a")
        return (bool(rt.binary(">", density, rt.f(0.0))) and bool(rt.binary(">=", density, _u_threshold)))
    def traceIsosurface__vec3_vec3_float_float(origin, direction, start, leave):
        origin = rt.copy(origin, "float")
        direction = rt.copy(direction, "float")
        position = pin3__vec3(rt.construct(3, rt.binary("+", origin, pin3__vec3(rt.construct(3, rt.binary("*", direction, start, 3, 'float'))), 3, 'float')))
        coords = atlasCoords__vec3(position)
        if isSolid__struct1(coords):
            return [start, position, coords]
        stepSize = divRound__float_float(rt.f(0.5), rt.length(direction))
        previous = start
        step = rt.i(0)
        _for0_first = True
        for _for0 in range(1048576):
            if not _for0_first:
                step = rt.binary("+", step, rt.i(1), 1, "int")
            _for0_first = False
            if not (rt.binary("<", step, rt.binary("*", _u_volumeSize, rt.i(4), 1, "int"))):
                break
            distance = rt.component_wise("min", pin__float(rt.binary("+", previous, stepSize, 1, "float")), leave, width=1)
            position[:] = pin3__vec3(rt.construct(3, rt.binary("+", origin, pin3__vec3(rt.construct(3, rt.binary("*", direction, distance, 3, 'float'))), 3, 'float')))
            coords = atlasCoords__vec3(position)
            lo = rt.f(0.0)
            hi = rt.f(0.0)
            if isSolid__struct1(coords):
                lo = previous
                hi = distance
                refine = rt.i(0)
                _for1_first = True
                for _for1 in range(1048576):
                    if not _for1_first:
                        refine = rt.binary("+", refine, rt.i(1), 1, "int")
                    _for1_first = False
                    if not (rt.binary("<", refine, rt.i(8))):
                        break
                    mid = pin__float(rt.binary("*", pin__float(rt.binary("+", lo, hi, 1, "float")), rt.f(0.5), 1, "float"))
                    candidate = pin3__vec3(rt.construct(3, rt.binary("+", origin, pin3__vec3(rt.construct(3, rt.binary("*", direction, mid, 3, 'float'))), 3, 'float')))
                    candidateCoords = atlasCoords__vec3(candidate)
                    if isSolid__struct1(candidateCoords):
                        hi = mid
                        position[:] = candidate
                        coords = candidateCoords
                    else:
                        lo = mid
                return [hi, position, coords]
            if rt.binary(">=", distance, leave):
                break
            previous = distance
        return [rt.unary("-", rt.f(1.0)), rt.construct(3, rt.f(0.0)), [rt.construct(3, rt.i(0), base="int"), rt.construct(3, rt.f(0.0))]]
    def isosurfaceNormal__vec3_vec3(p, fallback):
        p = rt.copy(p, "float")
        fallback = rt.copy(fallback, "float")
        gradient = rt.construct(3, rt.binary("-", rt.swizzle(sampleAtlas__sampler2D_vec3_bool(_u_analyticalGeo, rt.construct(3, rt.binary("-", p, rt.construct_raw(3, rt.f(0.5), rt.f(0.0), rt.f(0.0)), 3, 'float')), False), "a"), rt.swizzle(sampleAtlas__sampler2D_vec3_bool(_u_analyticalGeo, rt.construct(3, rt.binary("+", p, rt.construct_raw(3, rt.f(0.5), rt.f(0.0), rt.f(0.0)), 3, 'float')), False), "a"), 1, "float"), rt.binary("-", rt.swizzle(sampleAtlas__sampler2D_vec3_bool(_u_analyticalGeo, rt.construct(3, rt.binary("-", p, rt.construct_raw(3, rt.f(0.0), rt.f(0.5), rt.f(0.0)), 3, 'float')), False), "a"), rt.swizzle(sampleAtlas__sampler2D_vec3_bool(_u_analyticalGeo, rt.construct(3, rt.binary("+", p, rt.construct_raw(3, rt.f(0.0), rt.f(0.5), rt.f(0.0)), 3, 'float')), False), "a"), 1, "float"), rt.binary("-", rt.swizzle(sampleAtlas__sampler2D_vec3_bool(_u_analyticalGeo, rt.construct(3, rt.binary("-", p, rt.construct_raw(3, rt.f(0.0), rt.f(0.0), rt.f(0.5)), 3, 'float')), False), "a"), rt.swizzle(sampleAtlas__sampler2D_vec3_bool(_u_analyticalGeo, rt.construct(3, rt.binary("+", p, rt.construct_raw(3, rt.f(0.0), rt.f(0.0), rt.f(0.5)), 3, 'float')), False), "a"), 1, "float"))
        if rt.binary(">", rt.dot(gradient, gradient), rt.f(1e-12)):
            return rt.normalize(gradient)
        return fallback
    def voxelOccupied__ivec3(cell):
        cell = rt.copy(cell, "int")
        if (bool(rt.component_wise("any", rt.component_wise("lessThan", cell, rt.construct(3, rt.i(0), base="int"), width=3), width=3)) or bool(rt.component_wise("any", rt.component_wise("greaterThanEqual", cell, rt.construct(3, _u_volumeSize, base="int"), width=3), width=3))):
            return False
        density = rt.swizzle(rt.texel_fetch(_u_analyticalGeo, rt.construct(2, rt.swizzle(cell, "x"), rt.binary("+", rt.swizzle(cell, "y"), rt.binary("*", rt.swizzle(cell, "z"), _u_volumeSize, 1, "int"), 1, "int"), base="int"), rt.i(0)), "a")
        return (bool(rt.binary(">", density, rt.f(0.0))) and bool(rt.binary(">=", density, _u_threshold)))
    def exposedFace__ivec3_bvec3_ivec3_vec3(cell, crossed, toward, normal):
        cell = rt.copy(cell, "int")
        crossed = rt.copy(crossed, "bool")
        toward = rt.copy(toward, "int")
        normal = rt.copy(normal, "float")
        if rt.binary("<", rt.binary("+", rt.binary("+", rt.construct(1, rt.swizzle(crossed, "x"), base="int"), rt.construct(1, rt.swizzle(crossed, "y"), base="int"), 1, "int"), rt.construct(1, rt.swizzle(crossed, "z"), base="int"), 1, "int"), rt.i(2)):
            return normal
        if (bool(rt.swizzle(crossed, "y")) and bool((not (voxelOccupied__ivec3(rt.binary("-", cell, rt.construct(3, rt.i(0), rt.swizzle(toward, "y"), rt.i(0), base="int"), 3, "int")))))):
            return rt.construct(3, rt.f(0.0), rt.unary("-", rt.construct(1, rt.swizzle(toward, "y"))), rt.f(0.0))
        if (bool(rt.swizzle(crossed, "x")) and bool((not (voxelOccupied__ivec3(rt.binary("-", cell, rt.construct(3, rt.swizzle(toward, "x"), rt.i(0), rt.i(0), base="int"), 3, "int")))))):
            return rt.construct(3, rt.unary("-", rt.construct(1, rt.swizzle(toward, "x"))), rt.f(0.0), rt.f(0.0))
        if (bool(rt.swizzle(crossed, "z")) and bool((not (voxelOccupied__ivec3(rt.binary("-", cell, rt.construct(3, rt.i(0), rt.i(0), rt.swizzle(toward, "z"), base="int"), 3, "int")))))):
            return rt.construct(3, rt.f(0.0), rt.f(0.0), rt.unary("-", rt.construct(1, rt.swizzle(toward, "z"))))
        return normal
    def sinCosDegrees__float(degrees):
        q = rt.component_wise("floor", rt.binary("+", pin__float(rt.binary("*", degrees, rt.f(0.011111111111111112), 1, "float")), rt.f(0.5), 1, "float"), width=1)
        x = pin__float(rt.binary("*", pin__float(rt.binary("-", degrees, pin__float(rt.binary("*", q, rt.f(90.0), 1, "float")), 1, "float")), rt.f(0.017453292519943295), 1, "float"))
        z = pin__float(rt.binary("*", x, x, 1, "float"))
        p = pin__float(rt.binary("+", pin__float(rt.binary("*", rt.unary("-", rt.f(0.00019515295891)), z, 1, "float")), rt.f(0.0083321608736), 1, "float"))
        p = pin__float(rt.binary("-", pin__float(rt.binary("*", p, z, 1, "float")), rt.f(0.16666654611), 1, "float"))
        s = pin__float(rt.binary("+", pin__float(rt.binary("*", p, pin__float(rt.binary("*", z, x, 1, "float")), 1, "float")), x, 1, "float"))
        p = pin__float(rt.binary("-", pin__float(rt.binary("*", rt.f(2.443315711809948e-05), z, 1, "float")), rt.f(0.001388731625493765), 1, "float"))
        p = pin__float(rt.binary("+", pin__float(rt.binary("*", p, z, 1, "float")), rt.f(0.04166664568298827), 1, "float"))
        c = pin__float(rt.binary("+", pin__float(rt.binary("-", pin__float(rt.binary("*", p, pin__float(rt.binary("*", z, z, 1, "float")), 1, "float")), pin__float(rt.binary("*", rt.f(0.5), z, 1, "float")), 1, "float")), rt.f(1.0), 1, "float"))
        quarter = rt.binary("-", rt.construct(1, q, base="int"), rt.binary("*", rt.i(4), rt.construct(1, rt.component_wise("floor", rt.binary("*", q, rt.f(0.25), 1, "float"), width=1), base="int"), 1, "int"), 1, "int")
        if rt.binary("==", quarter, rt.i(1)):
            return rt.construct(2, c, rt.unary("-", s))
        if rt.binary("==", quarter, rt.i(2)):
            return rt.construct(2, rt.unary("-", s), rt.unary("-", c))
        if rt.binary("==", quarter, rt.i(3)):
            return rt.construct(2, rt.unary("-", c), s)
        return rt.construct(2, s, c)
    def forwardRotation__vec3(p):
        p = rt.copy(p, "float")
        ax = sinCosDegrees__float(pin__float(rt.binary("*", rt.swizzle(_u_rotation, "x"), rt.f(57.29577951308232), 1, "float")))
        ay = sinCosDegrees__float(pin__float(rt.binary("*", rt.swizzle(_u_rotation, "y"), rt.f(57.29577951308232), 1, "float")))
        az = sinCosDegrees__float(pin__float(rt.binary("*", rt.swizzle(_u_rotation, "z"), rt.f(57.29577951308232), 1, "float")))
        s = rt.construct(3, rt.swizzle(ax, "x"), rt.swizzle(ay, "x"), rt.swizzle(az, "x"))
        c = rt.construct(3, rt.swizzle(ax, "y"), rt.swizzle(ay, "y"), rt.swizzle(az, "y"))
        p[:] = pin3__vec3(rt.construct(3, rt.swizzle(p, "x"), rt.binary("-", pin__float(rt.binary("*", rt.swizzle(p, "y"), rt.swizzle(c, "x"), 1, "float")), pin__float(rt.binary("*", rt.swizzle(p, "z"), rt.swizzle(s, "x"), 1, "float")), 1, "float"), rt.binary("+", pin__float(rt.binary("*", rt.swizzle(p, "y"), rt.swizzle(s, "x"), 1, "float")), pin__float(rt.binary("*", rt.swizzle(p, "z"), rt.swizzle(c, "x"), 1, "float")), 1, "float")))
        p[:] = pin3__vec3(rt.construct(3, rt.binary("+", pin__float(rt.binary("*", rt.swizzle(p, "x"), rt.swizzle(c, "y"), 1, "float")), pin__float(rt.binary("*", rt.swizzle(p, "z"), rt.swizzle(s, "y"), 1, "float")), 1, "float"), rt.swizzle(p, "y"), rt.binary("-", pin__float(rt.binary("*", rt.swizzle(p, "z"), rt.swizzle(c, "y"), 1, "float")), pin__float(rt.binary("*", rt.swizzle(p, "x"), rt.swizzle(s, "y"), 1, "float")), 1, "float")))
        return pin3__vec3(rt.construct(3, rt.binary("-", pin__float(rt.binary("*", rt.swizzle(p, "x"), rt.swizzle(c, "z"), 1, "float")), pin__float(rt.binary("*", rt.swizzle(p, "y"), rt.swizzle(s, "z"), 1, "float")), 1, "float"), rt.binary("+", pin__float(rt.binary("*", rt.swizzle(p, "x"), rt.swizzle(s, "z"), 1, "float")), pin__float(rt.binary("*", rt.swizzle(p, "y"), rt.swizzle(c, "z"), 1, "float")), 1, "float"), rt.swizzle(p, "z")))
    def inverseRotation__vec3(p):
        p = rt.copy(p, "float")
        ax = sinCosDegrees__float(pin__float(rt.binary("*", rt.swizzle(_u_rotation, "x"), rt.f(57.29577951308232), 1, "float")))
        ay = sinCosDegrees__float(pin__float(rt.binary("*", rt.swizzle(_u_rotation, "y"), rt.f(57.29577951308232), 1, "float")))
        az = sinCosDegrees__float(pin__float(rt.binary("*", rt.swizzle(_u_rotation, "z"), rt.f(57.29577951308232), 1, "float")))
        s = rt.construct(3, rt.swizzle(ax, "x"), rt.swizzle(ay, "x"), rt.swizzle(az, "x"))
        c = rt.construct(3, rt.swizzle(ax, "y"), rt.swizzle(ay, "y"), rt.swizzle(az, "y"))
        p[:] = pin3__vec3(rt.construct(3, rt.binary("+", pin__float(rt.binary("*", rt.swizzle(p, "x"), rt.swizzle(c, "z"), 1, "float")), pin__float(rt.binary("*", rt.swizzle(p, "y"), rt.swizzle(s, "z"), 1, "float")), 1, "float"), rt.binary("-", pin__float(rt.binary("*", rt.swizzle(p, "y"), rt.swizzle(c, "z"), 1, "float")), pin__float(rt.binary("*", rt.swizzle(p, "x"), rt.swizzle(s, "z"), 1, "float")), 1, "float"), rt.swizzle(p, "z")))
        p[:] = pin3__vec3(rt.construct(3, rt.binary("-", pin__float(rt.binary("*", rt.swizzle(p, "x"), rt.swizzle(c, "y"), 1, "float")), pin__float(rt.binary("*", rt.swizzle(p, "z"), rt.swizzle(s, "y"), 1, "float")), 1, "float"), rt.swizzle(p, "y"), rt.binary("+", pin__float(rt.binary("*", rt.swizzle(p, "x"), rt.swizzle(s, "y"), 1, "float")), pin__float(rt.binary("*", rt.swizzle(p, "z"), rt.swizzle(c, "y"), 1, "float")), 1, "float")))
        return pin3__vec3(rt.construct(3, rt.swizzle(p, "x"), rt.binary("+", pin__float(rt.binary("*", rt.swizzle(p, "y"), rt.swizzle(c, "x"), 1, "float")), pin__float(rt.binary("*", rt.swizzle(p, "z"), rt.swizzle(s, "x"), 1, "float")), 1, "float"), rt.binary("-", pin__float(rt.binary("*", rt.swizzle(p, "z"), rt.swizzle(c, "x"), 1, "float")), pin__float(rt.binary("*", rt.swizzle(p, "y"), rt.swizzle(s, "x"), 1, "float")), 1, "float")))
    def viewToWorld__vec3(v):
        v = rt.copy(v, "float")
        return pin3__vec3(rt.construct(3, rt.binary("+", pin__float(rt.binary("+", pin__float(rt.binary("*", rt.mat_col(_u_viewMatrix, rt.i(0), 4)[int(rt.i(0))], rt.swizzle(v, "x"), 1, "float")), pin__float(rt.binary("*", rt.mat_col(_u_viewMatrix, rt.i(0), 4)[int(rt.i(1))], rt.swizzle(v, "y"), 1, "float")), 1, "float")), pin__float(rt.binary("*", rt.mat_col(_u_viewMatrix, rt.i(0), 4)[int(rt.i(2))], rt.swizzle(v, "z"), 1, "float")), 1, "float"), rt.binary("+", pin__float(rt.binary("+", pin__float(rt.binary("*", rt.mat_col(_u_viewMatrix, rt.i(1), 4)[int(rt.i(0))], rt.swizzle(v, "x"), 1, "float")), pin__float(rt.binary("*", rt.mat_col(_u_viewMatrix, rt.i(1), 4)[int(rt.i(1))], rt.swizzle(v, "y"), 1, "float")), 1, "float")), pin__float(rt.binary("*", rt.mat_col(_u_viewMatrix, rt.i(1), 4)[int(rt.i(2))], rt.swizzle(v, "z"), 1, "float")), 1, "float"), rt.binary("+", pin__float(rt.binary("+", pin__float(rt.binary("*", rt.mat_col(_u_viewMatrix, rt.i(2), 4)[int(rt.i(0))], rt.swizzle(v, "x"), 1, "float")), pin__float(rt.binary("*", rt.mat_col(_u_viewMatrix, rt.i(2), 4)[int(rt.i(1))], rt.swizzle(v, "y"), 1, "float")), 1, "float")), pin__float(rt.binary("*", rt.mat_col(_u_viewMatrix, rt.i(2), 4)[int(rt.i(2))], rt.swizzle(v, "z"), 1, "float")), 1, "float")))
    def renderView__vec2(uv):
        uv = rt.copy(uv, "float")
        size = rt.construct(1, _u_volumeSize)
        scale = rt.component_wise("max", _u_zoom, rt.f(0.0001), width=1)
        framed = rt.construct(2, divRound__float_float(pin__float(rt.binary("+", rt.swizzle(uv, "x"), _u_panX, 1, "float")), scale), divRound__float_float(pin__float(rt.binary("+", rt.swizzle(uv, "y"), _u_panY, 1, "float")), scale))
        viewRay = rt.construct(3, 0.0)
        worldOrigin = rt.construct(3, 0.0)
        if rt.binary("==", _u_VIEW_MODE, rt.i(2)):
            viewRay = rt.construct(3, pin__float(rt.binary("*", rt.swizzle(framed, "x"), pin__float(rt.binary("*", rt.f(2.0), _u_viewTanHalfFov, 1, "float")), 1, "float")), pin__float(rt.binary("*", rt.swizzle(framed, "y"), pin__float(rt.binary("*", rt.f(2.0), _u_viewTanHalfFov, 1, "float")), 1, "float")), rt.unary("-", rt.f(1.0)))
            worldOrigin = rt.copy_decl(_u_viewPosition, "float")
        else:
            viewRay = rt.construct(3, rt.f(0.0), rt.f(0.0), rt.unary("-", rt.f(1.0)))
            worldOrigin = pin3__vec3(rt.construct(3, rt.binary("+", _u_viewPosition, viewToWorld__vec3(rt.construct(3, pin__float(rt.binary("*", rt.swizzle(framed, "x"), _u_viewOrthoHeight, 1, "float")), pin__float(rt.binary("*", rt.swizzle(framed, "y"), _u_viewOrthoHeight, 1, "float")), rt.f(0.0))), 3, 'float')))
        worldRay = viewToWorld__vec3(viewRay)
        origin = pin3__vec3(rt.construct(3, rt.binary("*", pin3__vec3(rt.construct(3, rt.binary("+", pin3__vec3(rt.construct(3, rt.binary("*", inverseRotation__vec3(pin3__vec3(rt.construct(3, rt.binary("-", worldOrigin, _u_translation, 3, 'float')))), rt.f(0.5), 3, 'float'))), rt.f(0.5), 3, 'float'))), size, 3, 'float')))
        objectRay = inverseRotation__vec3(worldRay)
        direction = pin3__vec3(rt.construct(3, rt.binary("*", objectRay, rt.binary("/", size, rt.f(80.0), 1, "float"), 3, 'float')))
        worldDirection = pin3__vec3(rt.construct(3, rt.binary("*", objectRay, rt.binary("*", rt.f(0.5), size, 1, "float"), 3, 'float')))
        nearT = rt.construct(3, rt.unary("-", rt.f(1e+30)))
        farT = rt.construct(3, rt.f(1e+30))
        delta = rt.construct(3, rt.f(1e+30))
        stepDir = rt.construct(3, rt.i(0), base="int")
        axis = rt.i(0)
        _for2_first = True
        for _for2 in range(1048576):
            if not _for2_first:
                axis = rt.binary("+", axis, rt.i(1), 1, "int")
            _for2_first = False
            if not (rt.binary("<", axis, rt.i(3))):
                break
            a = rt.f(0.0)
            b = rt.f(0.0)
            if rt.binary("<", rt.component_wise("abs", worldDirection[int(axis)], width=1), rt.f(1e-08)):
                if (bool(rt.binary("<", origin[int(axis)], rt.f(0.0))) or bool(rt.binary(">=", origin[int(axis)], size))):
                    return
            else:
                a = divRound__float_float(rt.unary("-", origin[int(axis)]), direction[int(axis)])
                b = divRound__float_float(pin__float(rt.binary("-", size, origin[int(axis)], 1, "float")), direction[int(axis)])
                nearT[int(axis)] = rt.f32(rt.component_wise("min", a, b, width=1))
                farT[int(axis)] = rt.f32(rt.component_wise("max", a, b, width=1))
                delta[int(axis)] = rt.f32(divRound__float_float(rt.f(1.0), rt.component_wise("abs", direction[int(axis)], width=1)))
                stepDir[int(axis)] = (rt.i(1) if rt.binary(">", direction[int(axis)], rt.f(0.0)) else rt.unary("-", rt.i(1)))
        enter = rt.component_wise("max", rt.component_wise("max", rt.swizzle(nearT, "x"), rt.swizzle(nearT, "y"), width=1), rt.swizzle(nearT, "z"), width=1)
        leave = rt.component_wise("min", rt.component_wise("min", rt.swizzle(farT, "x"), rt.swizzle(farT, "y"), width=1), rt.swizzle(farT, "z"), width=1)
        distance = rt.component_wise("max", enter, g.RAY_START, width=1)
        if rt.binary(">=", distance, leave):
            return
        cell = rt.component_wise("clamp", rt.construct(3, rt.component_wise("floor", pin3__vec3(rt.construct(3, rt.binary("+", pin3__vec3(rt.construct(3, rt.binary("+", origin, pin3__vec3(rt.construct(3, rt.binary("*", direction, distance, 3, 'float'))), 3, 'float'))), rt.construct(3, rt.binary("*", rt.construct_raw(3, rt.construct(3, stepDir)), rt.f(0.0001), 3, 'float')), 3, 'float'))), width=3), base="int"), rt.construct(3, rt.i(0), base="int"), rt.construct(3, rt.binary("-", _u_volumeSize, rt.i(1), 1, "int"), base="int"), width=3)
        nextT = rt.construct(3, rt.f(1e+30))
        axis = rt.i(0)
        _for3_first = True
        for _for3 in range(1048576):
            if not _for3_first:
                axis = rt.binary("+", axis, rt.i(1), 1, "int")
            _for3_first = False
            if not (rt.binary("<", axis, rt.i(3))):
                break
            boundary = rt.f(0.0)
            if rt.binary("!=", stepDir[int(axis)], rt.i(0)):
                boundary = rt.binary("+", rt.construct(1, cell[int(axis)]), (rt.f(1.0) if rt.binary(">", stepDir[int(axis)], rt.i(0)) else rt.f(0.0)), 1, "float")
                nextT[int(axis)] = rt.f32(divRound__float_float(pin__float(rt.binary("-", boundary, origin[int(axis)], 1, "float")), direction[int(axis)]))
        viewDirection = rt.normalize(rt.unary("-", worldRay))
        normal = rt.normalize(rt.unary("-", direction))
        if rt.binary(">=", enter, g.RAY_START):
            normal[:] = rt.construct(3, rt.f(0.0))
            if (bool(rt.binary(">=", rt.swizzle(nearT, "y"), rt.swizzle(nearT, "x"))) and bool(rt.binary(">=", rt.swizzle(nearT, "y"), rt.swizzle(nearT, "z")))):
                normal = rt.assign_swizzle(normal, "y", rt.unary("-", rt.construct(1, rt.swizzle(stepDir, "y"))))
            else:
                if rt.binary(">=", rt.swizzle(nearT, "x"), rt.swizzle(nearT, "z")):
                    normal = rt.assign_swizzle(normal, "x", rt.unary("-", rt.construct(1, rt.swizzle(stepDir, "x"))))
                else:
                    normal = rt.assign_swizzle(normal, "z", rt.unary("-", rt.construct(1, rt.swizzle(stepDir, "z"))))
        hit = [rt.f(0.0), rt.construct(3, 0.0), [rt.construct(3, 0.0, base="int"), rt.construct(3, 0.0)]]
        p = rt.construct(3, 0.0)
        worldNormal = rt.construct(3, 0.0)
        if rt.binary("==", _u_FILTERING, rt.i(0)):
            hit = traceIsosurface__vec3_vec3_float_float(origin, direction, distance, leave)
            if rt.binary("<", hit[0], rt.f(0.0)):
                return
            p = rt.copy_decl(hit[1], "float")
            if rt.binary(">", hit[0], distance):
                normal[:] = isosurfaceNormal__vec3_vec3(p, normal)
            worldNormal = forwardRotation__vec3(normal)
            g.fragColor[:] = rt.construct(4, lighting__vec3_vec3_vec3(rt.swizzle(sampleAtlasCoords__sampler2D_struct1_bool(_u_volumeCache, hit[2], True), "rgb"), worldNormal, viewDirection), rt.f(1.0))
            g.geoOut[:] = rt.construct(4, rt.binary("+", rt.binary("*", worldNormal, rt.f(0.5), 3, 'float'), rt.f(0.5), 3, 'float'), rt.component_wise("clamp", rt.binary("/", hit[0], rt.f(320.0), 1, "float"), rt.f(0.0), rt.f(1.0), width=1))
            return
        crossed = rt.construct(3, False)
        step = rt.i(0)
        _for4_first = True
        for _for4 in range(1048576):
            if not _for4_first:
                step = rt.binary("+", step, rt.i(1), 1, "int")
            _for4_first = False
            if not (rt.binary("<", step, rt.binary("*", _u_volumeSize, rt.i(3), 1, "int"))):
                break
            if (bool((bool(rt.component_wise("any", rt.component_wise("lessThan", cell, rt.construct(3, rt.i(0), base="int"), width=3), width=3)) or bool(rt.component_wise("any", rt.component_wise("greaterThanEqual", cell, rt.construct(3, _u_volumeSize, base="int"), width=3), width=3)))) or bool(rt.binary(">=", distance, leave))):
                break
            atlas = rt.construct(2, rt.swizzle(cell, "x"), rt.binary("+", rt.swizzle(cell, "y"), rt.binary("*", rt.swizzle(cell, "z"), _u_volumeSize, 1, "int"), 1, "int"), base="int")
            density = rt.swizzle(rt.texel_fetch(_u_analyticalGeo, atlas, rt.i(0)), "a")
            if (bool(rt.binary(">", density, rt.f(0.0))) and bool(rt.binary(">=", density, _u_threshold))):
                worldNormal = forwardRotation__vec3(exposedFace__ivec3_bvec3_ivec3_vec3(cell, crossed, stepDir, normal))
                g.fragColor[:] = rt.construct(4, lighting__vec3_vec3_vec3(rt.swizzle(rt.texel_fetch(_u_volumeCache, atlas, rt.i(0)), "rgb"), worldNormal, viewDirection), rt.f(1.0))
                g.geoOut[:] = rt.construct(4, rt.binary("+", rt.binary("*", worldNormal, rt.f(0.5), 3, 'float'), rt.f(0.5), 3, 'float'), rt.component_wise("clamp", rt.binary("/", distance, rt.f(320.0), 1, "float"), rt.f(0.0), rt.f(1.0), width=1))
                return
            distance = rt.component_wise("min", rt.component_wise("min", rt.swizzle(nextT, "x"), rt.swizzle(nextT, "y"), width=1), rt.swizzle(nextT, "z"), width=1)
            crossed[:] = rt.component_wise("lessThanEqual", nextT, rt.construct(3, distance), width=3)
            normal[:] = rt.construct(3, rt.f(0.0))
            if rt.swizzle(crossed, "y"):
                normal = rt.assign_swizzle(normal, "y", rt.unary("-", rt.construct(1, rt.swizzle(stepDir, "y"))))
            else:
                if rt.swizzle(crossed, "x"):
                    normal = rt.assign_swizzle(normal, "x", rt.unary("-", rt.construct(1, rt.swizzle(stepDir, "x"))))
                else:
                    normal = rt.assign_swizzle(normal, "z", rt.unary("-", rt.construct(1, rt.swizzle(stepDir, "z"))))
            cell[:] = rt.binary("+", cell, rt.binary("*", rt.construct(3, crossed, base="int"), stepDir, 3, "int"), 3, "int")
            nextT[:] = pin3__vec3(rt.construct(3, rt.binary("+", nextT, rt.binary("*", rt.construct_raw(3, rt.construct(3, crossed)), delta, 3, 'float'), 3, 'float')))
    def main__void():
        g.fragColor[:] = rt.construct(4, rt.binary("*", _u_bgColor, _u_bgAlpha, 3, 'float'), _u_bgAlpha)
        g.geoOut[:] = rt.construct(4, rt.f(0.5), rt.f(0.5), rt.f(1.0), rt.f(1.0))
        fullRes = rt.construct(2, (_u_fullResolution if rt.binary(">", rt.swizzle(_u_fullResolution, "x"), rt.f(0.0)) else _u_resolution))
        uv = rt.construct(2, divRound__float_float(pin__float(rt.binary("-", pin__float(rt.binary("+", rt.swizzle(ctx.frag_coord, "x"), rt.swizzle(_u_tileOffset, "x"), 1, "float")), pin__float(rt.binary("*", rt.swizzle(fullRes, "x"), rt.f(0.5), 1, "float")), 1, "float")), rt.swizzle(fullRes, "y")), divRound__float_float(pin__float(rt.binary("-", pin__float(rt.binary("+", rt.swizzle(ctx.frag_coord, "y"), rt.swizzle(_u_tileOffset, "y"), 1, "float")), pin__float(rt.binary("*", rt.swizzle(fullRes, "y"), rt.f(0.5), 1, "float")), 1, "float")), rt.swizzle(fullRes, "y")))
        renderView__vec2(uv)
    main__void()
    _c = g.fragColor
    out[0][0] = rt.f32(_c[0]); out[0][1] = rt.f32(_c[1]); out[0][2] = rt.f32(_c[2]); out[0][3] = rt.f32(_c[3])
    _c = g.geoOut
    out[1][0] = rt.f32(_c[0]); out[1][1] = rt.f32(_c[1]); out[1][2] = rt.f32(_c[2]); out[1][3] = rt.f32(_c[3])
run_pixel.output_names = ('fragColor', 'geoOut')
