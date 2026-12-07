"""GLSL AST -> Python kernel source.

Emits a `run_pixel(ctx, out)` function that calls the noisemaker_cpu.runtime
Runtime (ctx.rt), matching the runtime contract. Does its own GLSL type
inference (widths, int/uint/float base, matrices, arrays) to drive emission.
"""

from __future__ import annotations

import json
import re

TYPE = {
    "void": {"base": "void", "width": 0},
    "bool": {"base": "bool", "width": 1},
    "int": {"base": "int", "width": 1},
    "uint": {"base": "uint", "width": 1},
    "float": {"base": "float", "width": 1},
    "vec2": {"base": "float", "width": 2},
    "vec3": {"base": "float", "width": 3},
    "vec4": {"base": "float", "width": 4},
    "ivec2": {"base": "int", "width": 2},
    "ivec3": {"base": "int", "width": 3},
    "ivec4": {"base": "int", "width": 4},
    "uvec2": {"base": "uint", "width": 2},
    "uvec3": {"base": "uint", "width": 3},
    "uvec4": {"base": "uint", "width": 4},
    "bvec2": {"base": "bool", "width": 2},
    "bvec3": {"base": "bool", "width": 3},
    "bvec4": {"base": "bool", "width": 4},
    "mat2": {"base": "float", "width": 4, "mat": 2},
    "mat3": {"base": "float", "width": 9, "mat": 3},
    "mat4": {"base": "float", "width": 16, "mat": 4},
    "sampler2D": {"base": "sampler", "width": 0},
    "sampler3D": {"base": "sampler", "width": 0},
    "samplerCube": {"base": "sampler", "width": 0},
    "sampler2DArray": {"base": "sampler", "width": 0},
}
FLOAT = TYPE["float"]
BOOL = TYPE["bool"]
VEC4 = TYPE["vec4"]

_SWZ = set("xyzwrgbastpq")


def base_of(t):
    return t["base"] if t and t.get("base") else "float"


def width_of(t):
    return t["width"] if t and t.get("width") else 1


def q(s):
    return json.dumps(str(s))


def _contains_target_read(node, name):
    """True when the expression reads the assignment target: a bare
    identifier, a swizzle/member read, or an indexed read of it. Only
    self-reading compound assignments need the oracle's component-wise
    in-place expansion; independent right sides keep the materialized
    reduce form, whose float32 rounding points differ."""
    if isinstance(node, dict):
        if node.get("k") == "id" and node.get("name") == name:
            return True
        if node.get("k") == "member" and node.get("obj", {}).get("k") == "id" and node["obj"].get("name") == name:
            return True
        if node.get("k") == "index" and node.get("base", {}).get("k") == "id" and node["base"].get("name") == name:
            return True
        return any(_contains_target_read(value, name) for value in node.values())
    if isinstance(node, list):
        return any(_contains_target_read(value, name) for value in node)
    return False


def _contains_member_read(node, name):
    if isinstance(node, dict):
        if node.get("k") == "member" and node.get("obj", {}).get("k") == "id" and node["obj"].get("name") == name:
            return True
        return any(_contains_member_read(value, name) for value in node.values())
    if isinstance(node, list):
        return any(_contains_member_read(value, name) for value in node)
    return False


def _reads_written_component(node, name, written):
    if not written:
        return False
    if isinstance(node, dict):
        if node.get("k") == "member" and node.get("obj", {}).get("k") == "id" and node["obj"]["name"] == name:
            return any(any(alphabet[index] in node["field"] for alphabet in ("xyzw", "rgba", "stpq")) for index in written)
        if node.get("k") == "index" and node.get("obj", {}).get("k") == "id" and node["obj"]["name"] == name:
            index = node["idx"]
            if index.get("k") != "num":
                return True
            try:
                return int(str(index["value"]).rstrip("uU"), 0) in written
            except ValueError:
                return True
        if node.get("k") == "id" and node.get("name") == name:
            return True
        return any(_reads_written_component(value, name, written) for value in node.values())
    if isinstance(node, list):
        return any(_reads_written_component(value, name, written) for value in node)
    return False


_RESERVED = {
    "and",
    "or",
    "not",
    "in",
    "is",
    "lambda",
    "class",
    "def",
    "return",
    "if",
    "else",
    "for",
    "while",
    "None",
    "True",
    "False",
    "global",
    "nonlocal",
    "import",
    "from",
    "as",
    "with",
    # emitted-kernel infrastructure names — a shader local named any of these
    # would shadow the runtime/globals holder and break the closure.
    "rt",
    "g",
    "U",
    "T",
    "ctx",
    "out",
    "run_pixel",
}


def py_ident(name):
    return f"_{name}" if name in _RESERVED else name


# Calls routed to the runtime instead of treated as user functions / component-wise.
def _construct_base(t):
    return f", base={q(t['base'])}" if t and t.get("base") in ("int", "uint") else ""


class Scope:
    def __init__(self, parent=None):
        self.parent = parent
        self.vars = {}

    def child(self):
        return Scope(self)

    def define(self, name, typ, pyname=None):
        entry = {"py": pyname or py_ident(name), "type": typ}
        self.vars[name] = entry
        return entry

    def resolve(self, name):
        s = self
        while s:
            if name in s.vars:
                return s.vars[name]
            s = s.parent
        return None


class CodeGen:
    def __init__(
        self,
        program,
        outputs,
        varyings,
        js_vector_storage=False,
        effect_id="",
        atomic_compound=False,
        constant_divisors=(),
    ):
        self.program = program
        self.atomic_compound = atomic_compound
        self.outputs = outputs or ["fragColor"]
        self.varyings = set(varyings or [])
        self.root = Scope()
        self.overloads = {}  # base name -> [ {mangled, ptypes, ret, node} ]
        self.funcs = []
        self.uniforms = []  # {name, type}
        self.globals = []  # {name, type, init}
        self.structs = {}  # name -> [ (fieldtype, fieldname) ]
        self.loop_id = 0
        self.call_id = 0
        self.uses_deriv = False
        self.cur_out = []  # out/inout param pynames of the function being emitted
        self.js_vector_storage = js_vector_storage
        self.effect_id = effect_id
        self.constant_divisors = set(constant_divisors)
        self.current_function = None

    # ---- collect ----
    def collect(self):
        for d in self.program["decls"]:
            if d["k"] == "struct":
                self.structs[d["name"]] = [(f[0], f[1]) for f in d["fields"]]
            elif d["k"] == "func":
                self._collect_func(d)
            elif d["k"] == "proto":
                pass
            elif d["k"] == "decl":
                self._collect_decl(d)
            elif d["k"] == "ubo":
                # Anonymous std140 block members are addressed like bare uniforms
                # (e.g. `data[i]`); each is bound as a uniform value.
                for m in d["members"]:
                    self.uniforms.append({"name": m["name"], "type": self.type_of_name(m["type"], m.get("array"))})
        self.int_names = self._collect_int_names()

    def _collect_int_names(self):
        """The sibling lowering's ``intNames`` set: file-global names collected
        by scanning the ORIGINAL GLSL for ``uniform int X``, ``int X =`` /
        ``int X;`` (scalar declarations only — an array declarator does not
        match the sibling's regex), ``ivecN X`` (no terminator
        requirement, arrays included), and — since b68fdb8d1013 — ``int X``
        function parameters (the ``(?:,|\\))`` terminator regex matches every
        ``int X,`` / ``int X)`` parameter list, prototypes included). Mirrored
        as an AST walk over the parsed program so the set matches the regex
        semantics exactly: struct fields, for-init declarations, and globals
        stay included. ``self.int_base_names`` keeps the pre-b68fdb8 set (the
        regexes before the parameter rule could not match a parameter) so the
        division restores can pick the guard each site's operands actually
        need; ``self.int_param_names`` holds the parameter rule's additions."""
        names = set()

        def walk(node):
            if isinstance(node, dict):
                if node.get("k") == "decl":
                    t = TYPE.get(node["type"])
                    if t and t["base"] == "int":
                        for dc in node["declarators"]:
                            if "uniform" in (node.get("quals") or []):
                                if t["width"] == 1 and dc.get("array") is None:
                                    names.add(dc["name"])
                            elif t["width"] == 1:
                                if dc.get("array") is None:
                                    names.add(dc["name"])
                            else:  # ivecN X — the sibling regex has no terminator requirement
                                names.add(dc["name"])
                for value in node.values():
                    walk(value)
            elif isinstance(node, list):
                for item in node:
                    walk(item)

        walk(self.program["decls"])
        base = set(names)
        for fields in self.structs.values():
            for ftype, fname in fields:
                t = TYPE.get(ftype)
                if t and t["base"] == "int":
                    names.add(fname)
                    base.add(fname)
        # `int X,` / `int X)` parameter lists (b68fdb8d1013): every scalar int
        # parameter of every declared or prototyped function is an int-typed
        # GLSL identifier for the division restores. Qualifiers and vector
        # parameters stay out (the regex needs `int` immediately before the
        # name, and `ivecN` never matches `\bint\s+`).
        for d in self.program["decls"]:
            if d.get("k") not in ("func", "proto"):
                continue
            for p in d.get("params") or []:
                t = TYPE.get(p[0])
                if t and t["base"] == "int" and t["width"] == 1:
                    names.add(p[1])
        self.int_names = names
        self.int_base_names = base
        self.int_param_names = names - base
        return names

    def type_of_name(self, tname, array=None):
        t = dict(TYPE.get(tname, {"base": "float", "width": 1}))
        if tname in self.structs:
            t = {"base": "struct", "width": 0, "struct": tname}
        if array is not None:
            t = dict(t)
            t["array"] = True
        return t

    def _collect_func(self, d):
        ret = self.type_of_name(d["ret"])
        ptypes = [self.type_of_name(p[0]) for p in d["params"]]
        out_idxs = [
            i for i, p in enumerate(d["params"]) if len(p) > 2 and any(qu in ("out", "inout") for qu in (p[2] or []))
        ]
        mangled = py_ident(d["name"]) + "__" + ("_".join(_type_name(t) for t in ptypes) if ptypes else "void")
        entry = {"mangled": mangled, "ptypes": ptypes, "ret": ret, "node": d, "out_idxs": out_idxs}
        self.funcs.append(entry)
        self.overloads.setdefault(d["name"], []).append(entry)

    def _collect_decl(self, d):
        quals = d.get("quals", [])
        base_t = d["type"]
        if "uniform" in quals:
            for dc in d["declarators"]:
                self.uniforms.append({"name": dc["name"], "type": self.type_of_name(base_t)})
        else:
            for dc in d["declarators"]:
                self.globals.append(
                    {
                        "name": dc["name"],
                        "type": self.type_of_name(base_t, dc.get("array")),
                        "init": dc.get("init"),
                        "array": dc.get("array"),
                        "const": "const" in quals,
                    }
                )

    # ---- emit ----
    def emit(self):
        self.collect()
        for u in self.uniforms:
            entry = self.root.define(u["name"], u["type"], f"_u_{py_ident(u['name'])}")
            entry["division_kind"] = "constant" if u["name"] in self.constant_divisors else "runtime"
        for g in self.globals:
            py = "ctx.uv" if g["name"] in self.varyings else f"g.{py_ident(g['name'])}"
            entry = self.root.define(g["name"], g["type"], py)
            entry["division_kind"] = "constant" if g["const"] else None
            entry["initializer"] = g["init"]

        L = [
            "def run_pixel(ctx, out):",
            "    rt = ctx.rt",
            "    U = ctx.uniforms",
            "    T = ctx.textures",
            "    class _G:",
            "        pass",
            "    g = _G()",
        ]
        for u in self.uniforms:
            if base_of(u["type"]) == "sampler":
                L.append(f"    _u_{py_ident(u['name'])} = T[{q(u['name'])}]")
            else:
                # WebGL zero-initializes unbound uniforms; a vestigial uniform not
                # in the effect's params is simply absent from U. Default it rather
                # than KeyError-ing (samplers fall back via _DefaultTex.__missing__).
                L.append(f"    _u_{py_ident(u['name'])} = U.get({q(u['name'])}, {self._default(u['type'])})")
        for g in self.globals:
            if g["name"] in self.varyings:
                continue
            # Uninitialized globals still need their attribute created on `g`
            # (e.g. `float emboss[9];` filled later inside a helper). Mirror the
            # local-decl defaulting: array -> new_array, else type default.
            if g["init"] is not None:
                code, _ = self.expr(g["init"], self.root)
            elif g.get("array") is not None:
                n_code = self.expr(g["array"], self.root)[0] if g["array"] not in (None, True) else "0"
                code = f"rt.new_array({n_code}, {g['type']['width']})"
            else:
                code = self._default(g["type"])
            L.append(f"    g.{py_ident(g['name'])} = {code}")

        main = None
        for fn in self.funcs:
            if fn["node"]["name"] == "main":
                main = fn
                continue
            self._emit_func(L, fn)
        if main is None:
            raise SyntaxError("shader has no main()")
        self._emit_func(L, main)
        L.append(f"    {main['mangled']}()")
        for index, output in enumerate(self.outputs):
            out_name = "ctx.uv" if output in self.varyings else f"g.{py_ident(output)}"
            target = "out" if len(self.outputs) == 1 else f"out[{index}]"
            L.append(f"    _c = {out_name}")
            L.append(
                f"    {target}[0] = rt.f32(_c[0]); {target}[1] = rt.f32(_c[1]); "
                f"{target}[2] = rt.f32(_c[2]); {target}[3] = rt.f32(_c[3])"
            )
        L.append(f"run_pixel.output_names = {tuple(self.outputs)!r}")
        if self.uses_deriv:
            L.append("run_pixel.uses_derivatives = True")
        return "\n".join(L) + "\n"

    def _emit_func(self, L, fn, indent=1):
        self.current_function = fn["node"]["name"]
        pad = "    " * indent
        scope = self.root.child()
        pynames = []
        for p, t in zip(fn["node"]["params"], fn["ptypes"], strict=True):
            if p[1] is None:
                pynames.append("_unused")
                continue
            entry = scope.define(p[1], t)
            entry["division_kind"] = "unknown"
            pynames.append(entry["py"])
        L.append(f"{pad}def {fn['mangled']}({', '.join(pynames)}):")
        for p, t in zip(fn["node"]["params"], fn["ptypes"], strict=True):
            if p[1] and width_of(t) > 1:
                L.append(f"{pad}    {py_ident(p[1])} = rt.copy({py_ident(p[1])}, {q(base_of(t))})")
        out_pynames = [pynames[i] for i in fn.get("out_idxs", [])]
        prev = self.cur_out
        self.cur_out = out_pynames
        body = self.block(fn["node"]["body"], scope, indent + 1)
        if out_pynames:  # out/inout params: every exit returns (retval, *outs)
            body.append(f"{'    ' * (indent + 1)}return (None, {', '.join(out_pynames)})")
        self.cur_out = prev
        if not body:
            body = [f"{'    ' * (indent + 1)}pass"]
        L.extend(body)

    def block(self, stmts, scope, indent):
        out = []
        for s in stmts:
            self.stmt(s, scope, indent, out)
        return out

    def _is_aliased_initializer(self, node, name, scope):
        """True when a declaration's initializer is a live reference the copy pass
        must copy: a bare identifier (other than a self-reference) or a dotted
        struct-field chain. Anything else (literals, calls, swizzle reads) is
        already a fresh value, mirroring the JS copyAliasedVectorDeclarations
        regex, which only rewrites `var x = ident.chain;` initializers."""
        if node is None:
            return False
        k = node["k"]
        if k == "id":
            return node["name"] != name
        if k == "member":
            obj_t = self.expr(node["obj"], scope)[1]
            if base_of(obj_t) != "struct":
                return False  # swizzle-style member read: fresh value
            return self._is_aliased_initializer(node["obj"], name, scope)
        return False

    def stmt(self, s, scope, indent, out):
        pad = "    " * indent
        k = s["k"]
        if k == "block":
            out.extend(self.block(s["body"], scope.child(), indent) or [f"{pad}pass"])
        elif k == "decl":
            for dc in s["declarators"]:
                t = self.type_of_name(s["type"], dc.get("array"))
                # Resolve the initializer in the ENCLOSING scope, before the new
                # name is defined (GLSL `float time = time;` reads the outer time).
                # A float vector initializer is stored the way the oracle stores
                # it: an inline value as a pooled Float32Array (see
                # _materialized_operand); typed and plain values pass through.
                init_node = dc.get("init")
                init_code = self.expr(init_node, scope)[0] if init_node is not None else None
                if init_code is not None:
                    init_code = self._restore_integer_division(init_node, init_code, scope, t)
                    init_code = self._materialized_operand(init_node, scope, code=init_code)
                if (
                    self.js_vector_storage
                    and init_code is not None
                    and width_of(t) > 1
                    and base_of(t) in ("int", "uint")
                    and dc["init"].get("k") == "binary"
                ):
                    # Float vectors already materialize above (the full oracle
                    # model); int/uint vector declarations keep their own
                    # materialized store before later hash conversions.
                    init_code = f"rt.construct({t['width']}, {init_code}{_construct_base(t)})"
                e = scope.define(dc["name"], t)
                e["division_kind"] = (
                    "constant"
                    if "const" in s.get("quals", [])
                    else self._divisor_kind(init_node, scope)
                    if self.current_function == "main" and init_node is not None
                    else "unknown"
                )
                if init_code is not None:
                    # GLSL value semantics: `vecN v = u;` copies. The canonical JS
                    # kernels copy aliased vector declarations at codegen time
                    # (scripts/upstream/compile-glsl.js copyAliasedVectorDeclarations):
                    # a bare alias plus a later component write destroys the source
                    # (mandelbulb's z[0] recurrence rendered NaN volumes in
                    # synth3d/fractal3d). Mirrors the JS rule exactly: the initializer
                    # must be a bare identifier or a dotted struct-field chain
                    # (`data.repeatSpacing`, `hit.dist`) and the copy applies only to
                    # float vectors — the JS check is `instanceof Float32Array`, so
                    # scalar and int/uint/bool storage stays a live reference there
                    # and passes through here; call results and swizzle reads are
                    # already fresh values, and the self-reference (`vec2 v = v;`)
                    # reads the outer binding.
                    aliased = self._is_aliased_initializer(init_node, dc["name"], scope)
                    if width_of(t) > 1 and base_of(t) == "float" and aliased:
                        out.append(f"{pad}{e['py']} = rt.copy_decl({init_code}, {q(base_of(t))})")
                    else:
                        out.append(f"{pad}{e['py']} = {init_code}")
                elif dc.get("array") is not None:
                    n_code = self.expr(dc["array"], scope)[0] if dc["array"] not in (None, True) else "0"
                    out.append(f"{pad}{e['py']} = rt.new_array({n_code}, {t['width']})")
                else:
                    out.append(f"{pad}{e['py']} = {self._default(t)}")
        elif k == "expr":
            code, _ = self.expr(s["expr"], scope)
            out.append(f"{pad}{code}")
        elif k == "if":
            code, _ = self.expr(s["cond"], scope)
            # A runtime #if lowered to a real if/else keeps GLSL block scope, but
            # a preprocessor #if leaves its declarations at the ENCLOSING scope —
            # they may be read after #endif or in a sibling lowered-#if block.
            # Real GLSL never declares in a branch and reads it after (won't
            # compile), so hoisting every branch decl to the enclosing scope
            # (with a default init, since a single-arm #if may not run) is safe
            # and only affects lowered #if.
            hoist = dict(self._branch_decls(s["then"]))
            if s.get("els") is not None:
                hoist.update(self._branch_decls(s["els"]))
            for name, typ in hoist.items():
                if scope.resolve(name) is None:
                    e = scope.define(name, typ)
                    out.append(f"{pad}{e['py']} = {self._default(typ)}")
            out.append(f"{pad}if {code}:")
            out.extend(self._branch(s["then"], scope, indent + 1))
            if s.get("els") is not None:
                out.append(f"{pad}else:")
                out.extend(self._branch(s["els"], scope, indent + 1))
        elif k == "for":
            self._for(s, scope, indent, out)
        elif k in ("while", "dowhile"):
            lid = self.loop_id
            self.loop_id += 1
            out.append(f"{pad}for _wh{lid} in range(1048576):")
            code, _ = self.expr(s["cond"], scope)
            out.append(f"{pad}    if not ({code}):")
            out.append(f"{pad}        break")
            out.extend(self._branch(s["body"], scope.child(), indent + 1))
        elif k == "return":
            val_node = s.get("value")
            # GLSL permits `return x = expr;` / `return x *= expr;` — assignment
            # is an expression yielding the assigned value. Python assignment is a
            # statement, so hoist it: emit the assignment, then return the target.
            if val_node is not None and val_node.get("k") == "assign":
                stmt_code, _ = self._e_assign(val_node, scope)
                out.append(f"{pad}{stmt_code}")
                val_node = val_node["target"]
            # A vector-valued function returns a pooled Float32Array in the
            # oracle's JS, so an inline return value rounds there (see
            # _materialized_operand); typed and plain values pass through.
            if self.cur_out:
                val = self._materialized_operand(val_node, scope) if val_node is not None else "None"
                out.append(f"{pad}return ({val}, {', '.join(self.cur_out)})")
            elif val_node is None:
                out.append(f"{pad}return")
            else:
                code = self._materialized_operand(val_node, scope)
                out.append(f"{pad}return {code}")
        elif k == "break":
            out.append(f"{pad}break")
        elif k == "continue":
            out.append(f"{pad}continue")
        elif k == "discard":
            out.append(f"{pad}return")
        else:
            raise SyntaxError(f"codegen: unhandled statement {k}")

    def _branch(self, s, scope, indent):
        out = []
        if s["k"] == "block":
            out.extend(self.block(s["body"], scope.child(), indent))
        else:
            self.stmt(s, scope.child(), indent, out)
        return out or [f"{'    ' * indent}pass"]

    def _branch_decls(self, s):
        """Names (mapped to type) a branch may declare at its top level — the
        UNION over if/elif/else arms. Used to hoist lowered-#if declarations to
        the enclosing scope (each hoisted name gets a default init at the hoist
        site, so an arm that doesn't run still leaves the name bound)."""
        if s is None:
            return {}
        k = s.get("k")
        if k == "block":
            decls = {}
            for st in s["body"]:
                if st.get("k") == "decl":
                    for dc in st["declarators"]:
                        decls[dc["name"]] = self.type_of_name(st["type"], dc.get("array"))
            return decls
        if k == "decl":
            return {dc["name"]: self.type_of_name(s["type"], dc.get("array")) for dc in s["declarators"]}
        if k == "if":
            d = dict(self._branch_decls(s["then"]))
            d.update(self._branch_decls(s.get("els")))
            return d
        return {}

    def _for(self, s, scope, indent, out):
        pad = "    " * indent
        lid = self.loop_id
        self.loop_id += 1
        ls = scope.child()
        if s.get("init"):
            self.stmt(s["init"], ls, indent, out)
        out.append(f"{pad}_for{lid}_first = True")
        out.append(f"{pad}for _for{lid} in range(1048576):")
        upd = []
        if s.get("update"):
            code, _ = self.expr(s["update"], ls)
            upd.append(f"{pad}        {code}")
        out.append(f"{pad}    if not _for{lid}_first:")
        out.extend(upd or [f"{pad}        pass"])
        out.append(f"{pad}    _for{lid}_first = False")
        if s.get("cond"):
            code, _ = self.expr(s["cond"], ls)
            out.append(f"{pad}    if not ({code}):")
            out.append(f"{pad}        break")
        out.extend(self._branch(s["body"], ls, indent + 1))

    def _default(self, t):
        if base_of(t) == "struct":
            fields = self.structs.get(t.get("struct"), [])
            return "[" + ", ".join(self._default(self.type_of_name(f[0])) for f in fields) + "]"
        if width_of(t) == 1:
            return "False" if base_of(t) == "bool" else ("0" if base_of(t) in ("int", "uint") else "rt.f(0.0)")
        return f"rt.construct({t['width']}, 0.0{_construct_base(t)})"

    # ---- expressions -> (code, type) ----
    def expr(self, node, scope):
        k = node["k"]
        return getattr(self, f"_e_{k}")(node, scope)

    def _e_num(self, node, scope):
        raw = node["value"]
        low = raw.lower()
        if low.endswith("u"):
            return (f"rt.i({int(raw[:-1], 0)})", TYPE["uint"])
        if raw.lower().startswith("0x"):
            return (f"rt.i({int(raw, 16)})", TYPE["int"])
        if "." in raw or "e" in low or low.endswith("f"):
            return (f"rt.f({float(raw.rstrip('fF'))})", FLOAT)
        return (f"rt.i({int(raw)})", TYPE["int"])

    def _e_bool(self, node, scope):
        return ("True" if node["value"] else "False", BOOL)

    def _e_id(self, node, scope):
        name = node["name"]
        if name == "gl_FragCoord":
            return ("ctx.frag_coord", VEC4)
        e = scope.resolve(name)
        if not e:
            if name in ("v_texCoord", "vTexCoord", "texCoord"):  # undeclared fragment varying
                return ("ctx.uv", TYPE["vec2"])
            raise SyntaxError(f"codegen: unresolved identifier {name!r}")
        return (e["py"], e["type"])

    def _e_member(self, node, scope):
        obj_code, obj_t = self.expr(node["obj"], scope)
        field = node["field"]
        if base_of(obj_t) == "struct":
            fields = self.structs.get(obj_t.get("struct"), [])
            idx = next((i for i, f in enumerate(fields) if f[1] == field), 0)
            ftype = self.type_of_name(fields[idx][0]) if fields else FLOAT
            return (f"{obj_code}[{idx}]", ftype)
        w = len(field)
        t = {"base": base_of(obj_t), "width": w}
        return (f"rt.swizzle({obj_code}, {q(field)})", t)

    def _e_index(self, node, scope):
        obj_code, obj_t = self.expr(node["obj"], scope)
        idx_code, _ = self.expr(node["idx"], scope)
        if obj_t.get("mat"):
            n = obj_t["mat"]
            return (f"rt.mat_col({obj_code}, {idx_code}, {n})", {"base": "float", "width": n})
        # JS emits `[index | 0]`: ToInt32, so a non-finite runtime index
        # coerces to 0 where a bare int() conversion raises. A constant
        # integer literal keeps the bare int() emission its published
        # guard tests assert; the coercion is the identity there.
        read = (
            f"int({idx_code})"
            if re.fullmatch(r"rt\.i\(-?\d+\)|-?\d+", idx_code)
            else f"rt.int32_index({idx_code})"
        )
        if obj_t.get("array"):
            if self.effect_id == "filter/spookyTicker":
                # GLYPHS[digit * 8 + gy]: the compiled oracle keeps the raw
                # (possibly fractional or negative) JS array index — a
                # fractional or out-of-range index reads undefined, which the
                # following bitwise shift coerces to 0.
                return (
                    f"rt.array_read({obj_code}, {idx_code})",
                    {"base": base_of(obj_t), "width": obj_t["width"]},
                )
            return (f"{obj_code}[{read}]", {"base": base_of(obj_t), "width": obj_t["width"]})
        return (f"{obj_code}[{read}]", {"base": base_of(obj_t), "width": 1})

    def _e_unary(self, node, scope):
        if node["op"] in ("++", "--"):  # prefix
            return self._incdec(node["x"], node["op"], scope)
        code, t = self.expr(node["x"], scope)
        if node["op"] == "!":
            return (f"(not ({code}))", BOOL)
        if node["op"] == "~":
            return (f"rt.bit_not({code})", t)
        return (f"rt.unary({q(node['op'])}, {code})", t)

    def _e_post(self, node, scope):
        return self._incdec(node["x"], node["op"], scope)

    def _incdec(self, target, op, scope):
        code, t = self.expr(target, scope)
        base = "+" if op == "++" else "-"
        b = "uint" if base_of(t) == "uint" else ("int" if base_of(t) == "int" else "float")
        return (f"{code} = rt.binary({q(base)}, {code}, rt.i(1), {width_of(t)}, {q(b)})", t)

    def _e_cond(self, node, scope):
        c_code, _ = self.expr(node["c"], scope)
        a_code, a_t = self.expr(node["a"], scope)
        b_code, b_t = self.expr(node["b"], scope)
        w = max(width_of(a_t), width_of(b_t))
        return (f"({a_code} if {c_code} else {b_code})", {"base": base_of(a_t), "width": w})

    def _restore_integer_division(self, node, code, scope, declared_type=None):
        """Mirror noisemaker-for-cpu compile-glsl.js ``restoreIntegerDivision``
        (first present in a146f22839dc): GLSL int/int division truncates toward
        zero, but the transpiler loses int typing on component-indexed
        operands (``int z = pixelCoord.y / volSize;``) and emits a float64
        division. The -cpu lowering rewrites scalar declarations whose
        initializer is exactly ``VEC[<decimal>] / IDENT;`` (a single-component
        member access transpiles to the same form) where IDENT is a provably
        int-typed scalar (int uniform, int variable, or ivec), and — since
        ddf8b1931b3 — the scalar/scalar form ``IDENT / IDENT;`` where BOTH
        operands are provably int-typed scalars and distinct (synth3d/shape3d's
        ``int z = yAtlas / volumeSize;``), EXEMPT for filter/spookyTicker whose
        pinned authority capture matches the untruncated lowering. Since
        b68fdb8d1013 the intNames set also collects ``int X,`` / ``int X)``
        function parameters, so sample_glyph's ``int gx = localX / iScale;``
        (filter/osd) truncates too; sites whose operands only the parameter
        rule recognizes take the parameter-rule guards (``rt.trunc_param64`` /
        ``rt.trunc_param_div``), so version-mismatched comparisons against a
        pre-b68fdb8 mounted oracle keep the pre-rule fractional lowering.
        Larger expressions, non-literal indices, multi-component swizzles, and
        assignment statements do not match the -cpu rewrite and stay
        fractional. ``rt.trunc64``/``rt.trunc_scalar_div`` apply the
        truncation only when the mounted oracle carries the respective
        rewrite (see runtime)."""
        if node.get("k") == "cond" and base_of(declared_type) == "int":
            # Preserve grouping: the CPU statement rewrite excludes nested
            # parentheses and calls, but includes parenthesized unary operands.
            text = " ".join(node.get("source_tokens", []))
            name = r"[A-Za-z_]\w*"
            dividend = rf"({name}|\([^()]*\))"
            match = re.fullmatch(rf"[^;?:]+\?\s*{dividend}\s*/\s*({name})\s*:\s*{dividend}\s*/\s*({name})", text)
            if match and all(
                divisor in self.int_names and (left.startswith("(") or left in self.int_names)
                for left, divisor in (match.groups()[:2], match.groups()[2:])
            ):
                return (
                    f"(rt.trunc64({self.expr(node['a'], scope)[0]}) if {self.expr(node['c'], scope)[0]}"
                    f" else rt.trunc64({self.expr(node['b'], scope)[0]}))"
                )
        if not (node.get("k") == "binary" and node.get("op") == "/"):
            return code
        l, r = node["l"], node["r"]
        if r.get("k") != "id":
            return code
        if l.get("k") in ("index", "member"):
            if l.get("k") == "index":
                if l["obj"].get("k") != "id" or l["idx"].get("k") != "num" or not str(l["idx"]["value"]).isdigit():
                    return code
            else:
                if l["obj"].get("k") != "id" or len(l["field"]) != 1:
                    return code
            entry = scope.resolve(r["name"])
            if entry is None or base_of(entry["type"]) != "int" or width_of(entry["type"]) != 1:
                return code
            if r["name"] in self.int_param_names:
                return f"rt.trunc_param64({code})"
            return f"rt.trunc64({code})"
        if l.get("k") == "id":
            # Statement-level scalar/scalar form (ddf8b1931b3): both operands
            # must be in the sibling's file-global intNames set (int uniform,
            # int scalar declaration, ivec — and, since b68fdb8d1013, scalar
            # int function parameters), so GLSL truncates toward zero.
            # filter/spookyTicker stays EXEMPT exactly like the sibling's
            # lowering. Operands the pre-b68fdb8 intNames regexes could not
            # match (int function parameters only) take the parameter rule's
            # guard so pre-rule mounted oracles keep their fractional result.
            if l["name"] == r["name"]:
                return code
            if l["name"] not in self.int_names or r["name"] not in self.int_names:
                return code
            if l["name"] in self.int_param_names or r["name"] in self.int_param_names:
                return f"rt.trunc_param_div({code})"
            return f"rt.trunc_scalar_div({code})"
        return code

    def _const_scalar(self, node):
        """Evaluate a pure-constant scalar arithmetic subtree to a float64
        value. The oracle's kernel generator folds constant expressions and
        emits them as float32 literals (scripts/upstream/compile-glsl.js
        lowerFloatLiterals frounds every literal it prints): the GLSL
        ``pow(x, 1.0 / 2.4)`` compiles to ``pow(x, 0.4166666567325592)``,
        not a runtime division by f32(2.4). Fold the same subtrees here —
        literals parsed as float64, arithmetic in float64, the caller emits
        one rt.f literal so the runtime rounds the result to f32 once.
        Returns None for anything non-foldable: identifiers, calls, or
        integer-only subtrees (GLSL int arithmetic keeps its runtime path).

        Returns (value, saw_float) or None.
        """
        k = node["k"]
        if k == "num":
            raw = node["value"]
            low = raw.lower()
            if low.endswith("u"):
                return None
            if ". " in raw:  # defensive; never produced by the parser
                return None
            try:
                if "." in raw or "e" in low or low.endswith("f"):
                    return (float(raw.rstrip("fF")), True)
                if low.startswith("0x"):
                    return None
                return (float(int(raw)), False)
            except ValueError:
                return None
        if k == "unary" and node["op"] in ("+", "-"):
            v = self._const_scalar(node["x"])
            if v is None:
                return None
            return ((-v[0] if node["op"] == "-" else v[0]), v[1])
        if k == "binary" and node["op"] in ("+", "-", "*", "/"):
            lv = self._const_scalar(node["l"])
            if lv is None:
                return None
            rv = self._const_scalar(node["r"])
            if rv is None:
                return None
            if not (lv[1] or rv[1]):
                return None  # integer-only subtree keeps GLSL int semantics
            a, b = lv[0], rv[0]
            if node["op"] == "+":
                r = a + b
            elif node["op"] == "-":
                r = a - b
            elif node["op"] == "*":
                r = a * b
            else:
                r = a / b
            if r != r or r in (float("inf"), float("-inf")):
                return None  # keep the runtime NaN/Inf semantics
            return (r, True)
        return None

    def _e_binary(self, node, scope):
        op = node["op"]
        if op in ("+", "-", "*", "/"):
            folded = self._const_scalar(node)
            if folded is not None:
                # One f32 rounding at emission, matching the oracle's folded
                # float32 literal (fround of the float64 fold result).
                return (f"rt.f({folded[0]!r})", FLOAT)
        l_code, l_t = self.expr(node["l"], scope)
        r_code, r_t = self.expr(node["r"], scope)
        if op in ("==", "!=", "<", ">", "<=", ">=", "&&", "||"):
            pyop = {"&&": "and", "||": "or"}.get(op)
            if pyop:
                return (f"(bool({l_code}) {pyop} bool({r_code}))", BOOL)
            return (f"rt.binary({q(op)}, {l_code}, {r_code})", BOOL)
        if op == "*" and (l_t.get("mat") or r_t.get("mat")) and width_of(l_t) > 1 and width_of(r_t) > 1:
            dim = l_t.get("mat") or r_t.get("mat")
            both = l_t.get("mat") and r_t.get("mat")
            t = {"base": "float", "width": dim * dim, "mat": dim} if both else {"base": "float", "width": dim}
            return (f"rt.matrix_mult({l_code}, {r_code}, {dim})", t)
        width = max(width_of(l_t), width_of(r_t))
        lb, rb = base_of(l_t), base_of(r_t)
        if lb == "uint" or rb == "uint":
            base = "uint"
        elif (lb == "int" and rb == "int") or op in ("&", "|", "^", "<<", ">>", "%"):
            base = "int"
        else:
            base = "float"
        if (
            self.effect_id == "filter/spookyTicker"
            and width == 1
            and base in ("int", "uint")
            and not (base == "uint" and op == "*")
        ):
            # The sibling's normalizeUnsigned strips this kernel's scalar
            # uint types to int and only rewrites scalar ``uint X * <int
            # literal>`` sites into wrapping umul; no restore pass touches
            # scalar chains, so the compiled oracle keeps raw JS number
            # semantics for every other scalar int/uint op: float64
            # ``+ - * /``, JS remainder (sign of the dividend) for ``%``, and
            # ToInt32 coercion with an arithmetic ``>>`` at each bitwise op.
            # The pinned authority capture matches that lowering (the same
            # measured exemption as restoreIntegerDivision's), so mirror it.
            # The uint multiply keeps the wrapping rt.binary — Math.imul>>>0
            # is bit-identical to the port's uint wrap, and the raw f64
            # product of two uint32s is not exact.
            return (f"rt.js_scalar_binary({q(op)}, {l_code}, {r_code})", {"base": base, "width": width})
        metal = (
            op == "/"
            and base == "float"
            and width <= 4
            and not l_t.get("mat")
            and not r_t.get("mat")
            and not (
                self._integer_division_operand(node["l"], scope) and self._integer_division_operand(node["r"], scope)
            )
            and self._divisor_kind(node["r"], scope) == "runtime"
        )
        code = (
            f"rt.fdiv({l_code}, {r_code}, {width})"
            if metal
            else f"rt.binary({q(op)}, {l_code}, {r_code}, {width}, {q(base)})"
        )
        # Round where the oracle's compiled JS rounds (see _vec_kind); otherwise
        # the result stays raw until its next consumption boundary.
        if base == "float" and width > 1 and op in ("+", "-", "*", "/"):
            if self._vec_binary_rounds(node, scope):
                # vecN.op: inline operands materialize into pooled Float32Arrays
                # first (which rounds each); typed and plain pass through. The
                # op fills a plain [] with f32 components (rt.construct).
                left = self._materialized_operand(node["l"], scope)
                right = self._materialized_operand(node["r"], scope)
                operation = (
                    f"rt.fdiv({left}, {right}, {width})"
                    if metal
                    else f"rt.binary({q(op)}, {left}, {right}, {width}, 'float')"
                )
                code = f"rt.construct({width}, {operation})"
            else:
                # Fused inline per-component arithmetic: the components stay raw
                # float64 until the next store (construct keeps them raw).
                left = self._fused_operand(node["l"], scope)
                right = self._fused_operand(node["r"], scope)
                code = (
                    f"rt.fdiv({left}, {right}, {width})"
                    if metal
                    else f"rt.binary({q(op)}, {left}, {right}, {width}, 'float')"
                )
        return (code, {"base": base, "width": width})

    def _integer_division_operand(self, node, scope):
        _, typ = self.expr(node, scope)
        if base_of(typ) in ("int", "uint"):
            return True
        return (
            node.get("k") == "construct"
            and node.get("type") in ("vec2", "vec3", "vec4")
            and len(node["args"]) == 1
            and width_of(self.expr(node["args"][0], scope)[1]) > 1
            and self._integer_division_operand(node["args"][0], scope)
        )

    def _divisor_kind(self, node, scope, seen=frozenset()):
        if node is None:
            return "unknown"
        if isinstance(node, dict):
            if node.get("k") == "id":
                name = node["name"]
                if name == "gl_FragCoord":
                    return "runtime"
                entry = scope.resolve(name)
                if entry is None:
                    return "constant"
                kind = entry.get("division_kind", "unknown")
                if kind is not None:
                    return kind
                if name in seen:
                    return "unknown"
                return self._divisor_kind(entry.get("initializer"), scope, seen | {name})
            kinds = [
                self._divisor_kind(value, scope, seen) for value in node.values() if isinstance(value, (dict, list))
            ]
        elif isinstance(node, list):
            kinds = [self._divisor_kind(value, scope, seen) for value in node]
        else:
            return "constant"
        return "unknown" if "unknown" in kinds else "runtime" if "runtime" in kinds else "constant"

    def _vec_kind(self, node, scope):
        """The oracle's compiled JS holds a float vector in one of three forms,
        which decides where its arithmetic rounds to f32:

        ``inline`` — per-component slot expressions (ids, swizzles of them,
        literals, inline constructors and fused arithmetic on them): raw f64,
        rounded once where the value is stored;

        ``typed`` — a pooled Float32Array: a vector-valued call (builtin,
        user function or sampler read) or a scalar operation on a typed value,
        which compiles to Float32Array#map and rounds each component;

        ``plain`` — the [] filled by vecN.add/subtract/multiply/divide, which
        round each component; a scalar .map over a plain Array stays raw.

        Vector-vector arithmetic compiles to vecN.op as soon as either operand
        is not inline. The kinds follow the GLSL operand types, before any
        splat: `call * vec2(64.0)` is vec2.multiply, not a map. A swizzle of a
        non-inline vector (`texture(t, uv).rgb`) and a constructor that has to
        spread one (`vec4(call(), 1.0)`) compile to new Float32Arrays, so they
        are typed; a single-vector constructor (`vec3(call())`) passes its
        argument through."""
        k = node.get("k")
        if k == "call":
            _, t = self.expr(node, scope)
            return "typed" if (base_of(t) == "float" and width_of(t) > 1 and not t.get("mat")) else "inline"
        if k in ("member", "index"):
            _, t = self.expr(node, scope)
            if not (width_of(t) > 1 and not t.get("mat")):
                return "inline"
            return "typed" if self._spreads(node["obj"], scope) else "inline"
        if k == "unary" and node["op"] == "-":
            return self._vec_kind(node["x"], scope)
        if k == "construct" and node.get("array") is None:
            args = node.get("args") or []
            if len(args) == 1:
                _, a_t = self.expr(args[0], scope)
                if width_of(a_t) > 1 and not a_t.get("mat"):
                    if args[0].get("k") == "call":
                        return "typed"
                    return self._vec_kind(args[0], scope) if base_of(a_t) == "float" else "inline"
            for arg in args:
                if self._spreads(arg, scope):
                    return "typed"
                arg_k = arg.get("k")
                if arg_k in ("member", "index") and self._spreads(arg.get("obj"), scope):
                    return "typed"
            return "inline"
        if k == "binary" and node["op"] in ("+", "-", "*", "/"):
            _, l_t = self.expr(node["l"], scope)
            _, r_t = self.expr(node["r"], scope)
            if l_t.get("mat") or r_t.get("mat") or base_of(l_t) != "float" or base_of(r_t) != "float":
                return "inline"
            lk, rk = self._vec_kind(node["l"], scope), self._vec_kind(node["r"], scope)
            if width_of(l_t) > 1 and width_of(r_t) > 1:
                return "inline" if (lk == "inline" and rk == "inline") else "plain"
            return lk if width_of(l_t) > 1 else rk
        return "inline"

    def _spreads(self, node, scope):
        """A vector the oracle cannot expand per component: a vector-valued
        call of any base, or a float vector that is typed or plain."""
        _, t = self.expr(node, scope)
        if not (width_of(t) > 1 and not t.get("mat")):
            return False
        if node.get("k") == "call":
            return True
        return base_of(t) == "float" and self._vec_kind(node, scope) != "inline"

    def _vec_binary_rounds(self, node, scope):
        """Whether this component-wise binary's result rounds to f32 right
        here: vecN.op (either vector operand not inline) or Float32Array#map
        (the single vector operand is typed)."""
        _, l_t = self.expr(node["l"], scope)
        _, r_t = self.expr(node["r"], scope)
        if l_t.get("mat") or r_t.get("mat"):
            return False
        lk, rk = self._vec_kind(node["l"], scope), self._vec_kind(node["r"], scope)
        if width_of(l_t) > 1 and width_of(r_t) > 1:
            return not (lk == "inline" and rk == "inline")
        return (lk if width_of(l_t) > 1 else rk) == "typed"

    def _materialized_operand(self, node, scope, code=None):
        """An operand of vecN.op, a user-function call, a vector declaration or
        a vector return. The oracle materializes an inline operand as a pooled
        Float32Array, which rounds each component before the consumer reads it;
        typed and plain operands reach the consumer as they are."""
        if code is None:
            code, t = self.expr(node, scope)
        else:
            t = self.expr(node, scope)[1]
        if base_of(t) != "float" or width_of(t) <= 1 or t.get("mat"):
            return code
        k = node.get("k")
        kind = self._vec_kind(node, scope)
        if kind == "plain":
            # A single-vector constructor passes the Array through raw.
            if k != "construct":
                return code
            return f"rt.construct_raw({t['width']}, {self.expr(node['args'][0], scope)[0]})"
        if kind == "typed" or k in ("id", "construct"):
            return code
        if k in ("member", "index") and node["obj"].get("k") == "id":
            return code
        return f"rt.construct({t['width']}, {code})"

    def _fused_operand(self, node, scope):
        """An inline operand of fused arithmetic. Its constructors keep float
        components raw (see Runtime.construct_raw), including under a negation;
        an int or uint component still rounds, as the oracle's cpu_float
        conversion does."""
        code, t = self.expr(node, scope)
        if base_of(t) != "float" or width_of(t) <= 1 or t.get("mat"):
            return code
        k = node.get("k")
        if k == "construct" and node.get("array") is None:
            if self._vec_kind(node, scope) == "typed":
                return code  # a new Float32Array
            arg_codes = []
            for arg in node["args"]:
                arg_code, arg_t = self.expr(arg, scope)
                if base_of(arg_t) == "float":
                    arg_codes.append(self._fused_operand(arg, scope))
                else:
                    arg_codes.append(f"rt.construct({width_of(arg_t)}, {arg_code})")
            return f"rt.construct_raw({t['width']}, {', '.join(arg_codes)})"
        if k == "unary" and node["op"] == "-":
            return f"rt.unary('-', {self._fused_operand(node['x'], scope)})"
        return code

    def _select_node(self, node, scope, index):
        """AST for component `index` of a vector-valued expression.

        Lowers selection into arithmetic trees so scalar chains stay float64.
        Leaves that materialize stored values (identifiers, calls, swizzled
        reads) become single-component member reads, which round through
        float32 exactly like the oracle's pooled element reads.
        """
        k = node["k"]
        if k == "construct":
            comps = []
            for arg in node["args"]:
                _code, arg_t = self.expr(arg, scope)
                width = width_of(arg_t)
                if width == 1:
                    comps.append(arg)
                else:
                    for part in range(width):
                        comps.append({"k": "member", "obj": arg, "field": "xyzw"[part]})
            return comps[index if index < len(comps) else -1]
        if k == "member":
            field = node["field"]
            return {**node, "field": field[index % len(field)]}
        if k == "binary":
            _lc, lt = self.expr(node["l"], scope)
            _rc, rt_ = self.expr(node["r"], scope)
            if lt.get("mat") or rt_.get("mat"):
                return {"k": "member", "obj": node, "field": "xyzw"[index]}
            left_vec = width_of(lt) > 1
            right_vec = width_of(rt_) > 1
            if left_vec and right_vec:
                # vec-op-vec compiles to a materializing vecN.op call in the
                # oracle: the operands store through Float32Arrays before the
                # outer op reads them (noise3d's `1 - abs(x) - abs(y)` chain).
                return {"k": "member", "obj": node, "field": "xyzw"[index]}
            left = node["l"] if not left_vec else self._select_node(node["l"], scope, index)
            right = node["r"] if not right_vec else self._select_node(node["r"], scope, index)
            return {"k": "binary", "op": node["op"], "l": left, "r": right}
        if k == "unary":
            _xc, xt = self.expr(node["x"], scope)
            operand = node["x"] if width_of(xt) == 1 else self._select_node(node["x"], scope, index)
            return {"k": "unary", "op": node["op"], "x": operand}
        return {"k": "member", "obj": node, "field": "xyzw"[index]}

    def _e_assign(self, node, scope):
        op = node["op"]
        target = node["target"]
        base_op = None if op == "=" else op[:-1]
        tcode, tt = self.expr(target, scope)
        value = node["value"]
        # glsl-transpiler lowers a whole-vector assignment with a ternary
        # right-hand side as `cond ? a : b.reduce((res,el,i)=>(res[i] = el, res),
        # target)` without parenthesizing the ternary: member-access precedence
        # binds `.reduce` to the false branch only, so the true branch evaluates
        # without writing the target. The oracle parenthesizes any ternary
        # right-hand side before `.reduce(...)` (compile-glsl.js
        # transforms.assign) so both branches copy into the target; select the
        # arm first, then store it through the slot in place.
        if op == "=" and target["k"] == "index" and width_of(tt) > 1 and value["k"] == "cond":
            condition, _condition_type = self.expr(value["c"], scope)
            true_value, _true_type = self.expr(value["a"], scope)
            false_value, _false_type = self.expr(value["b"], scope)
            return (f"{tcode}[:] = ({true_value} if {condition} else {false_value})", tt)
        # The oracle stages hazardous whole-vector writes before assigning
        # components. Scalar temporaries preserve each expression's float64
        # precision until the final Float32Array store.
        if (
            op == "="
            and target["k"] == "id"
            and "." not in tcode
            and width_of(tt) > 1
            and value["k"] == "construct"
        ):
            components = [self.expr(arg, scope) for arg in value["args"]]
            if len(components) == width_of(tt) and all(width_of(arg_type) == 1 for _, arg_type in components):
                return (
                    self._component_assignment(tcode, value["args"], [c for c, _ in components], target["name"]),
                    tt,
                )
        v_code, _v_t = self.expr(value, scope)
        # The oracle expands vector compound assignments component by component
        # when the right side is not a plain call: `p -= 2*max(dot(k1,p),0)*k1`
        # emits `(p[0] -= ..., p[1] -= ..., p)` where each component re-evaluates
        # the shared subexpression against the already-stored earlier ones
        # (shapeMask's star SDF). Component selection lowers into the expression
        # tree so scalar chains keep float64 precision; only stored-array reads
        # and call results round through float32, matching the oracle's pooled
        # element reads. Call-shaped right sides keep the reduce form: the whole
        # right side evaluates once before any store.
        if (
            target["k"] == "id"
            and "." not in tcode
            and width_of(tt) > 1
            and width_of(_v_t) > 1
            and not _v_t.get("mat")
            and value["k"] not in ("call", "cond")
            and not self.atomic_compound
            and _contains_target_read(value, target["name"])
        ):
            b = "uint" if base_of(tt) == "uint" else ("int" if base_of(tt) == "int" else "float")
            component_nodes = []
            component_codes = []
            for index in range(width_of(tt)):
                component = self._select_node(value, scope, index)
                comp_code, _comp_t = self.expr(component, scope)
                if base_op:
                    comp_code = (
                        f"rt.fdiv(rt.swizzle({tcode}, {q('xyzw'[index])}), {comp_code}, 1)"
                        if base_op == "/" and b == "float" and self._divisor_kind(value, scope) == "runtime"
                        else f"rt.binary({q(base_op)}, rt.swizzle({tcode}, {q('xyzw'[index])}), {comp_code}, 1, {q(b)})"
                    )
                component_nodes.append(component)
                component_codes.append(comp_code)
            return (
                self._component_assignment(tcode, component_nodes, component_codes, target["name"], stage=op == "="),
                tt,
            )
        if target["k"] == "id" or target["k"] == "index":
            if base_op:
                b = "uint" if base_of(tt) == "uint" else ("int" if base_of(tt) == "int" else "float")
                rhs = (
                    f"rt.fdiv({tcode}, {v_code}, {width_of(tt)})"
                    if base_op == "/" and b == "float" and width_of(tt) > 1 and self._divisor_kind(value, scope) == "runtime"
                    else f"rt.binary({q(base_op)}, {tcode}, {v_code}, {width_of(tt)}, {q(b)})"
                )
            else:
                rhs = v_code
            # JS's glsl-transpiler reuses a pooled Float32Array for a vector variable:
            # reassignment mutates it in place, so a prior alias (`vec2 prev = cur;`,
            # which both engines emit as a reference, not a copy) tracks the update.
            # Rebinding to a fresh array instead breaks that alias and diverges from
            # the oracle — e.g. parallax's ray-march refinement, where prevUV aliases
            # rayUV and `mix(rayUV, prevUV, w)` collapses to a no-op. Mutate vectors in
            # place to match; scalars are immutable and index targets already do.
            if target["k"] == "id" and width_of(tt) > 1:
                return (f"{tcode}[:] = {rhs}", tt)
            # An element of a float vector, or of an array of float vectors, is
            # a Float32Array slot in the oracle's JS, so the store rounds; a
            # float array is a plain Array and keeps the value.
            if target["k"] == "index" and base_of(tt) == "float" and not tt.get("mat"):
                _obj_code, obj_t = self.expr(target["obj"], scope)
                if width_of(tt) > 1 and not obj_t.get("mat"):
                    return (f"{tcode} = rt.construct({width_of(tt)}, {rhs})", tt)
                if width_of(tt) == 1 and width_of(obj_t) > 1 and not obj_t.get("array") and not obj_t.get("mat"):
                    return (f"{tcode} = rt.f32({rhs})", tt)
            return (f"{tcode} = {rhs}", tt)
        if target["k"] == "member":
            obj_code, obj_t = self.expr(target["obj"], scope)
            if base_of(obj_t) == "struct":
                fields = self.structs.get(obj_t.get("struct"), [])
                idx = next((i for i, f in enumerate(fields) if f[1] == target["field"]), 0)
                return (f"{obj_code}[{idx}] = {v_code}", tt)
            sw = target["field"]
            if base_op:
                cur = f"rt.swizzle({obj_code}, {q(sw)})"
                ob = base_of(obj_t)
                b = "uint" if ob == "uint" else ("int" if ob == "int" else "float")
                rhs = f"rt.binary({q(base_op)}, {cur}, {v_code}, {len(sw)}, {q(b)})"
            else:
                rhs = v_code
            return (
                f"{obj_code} = rt.assign_swizzle({obj_code}, {q(sw)}, {rhs})",
                {"base": base_of(obj_t), "width": len(sw)},
            )
        raise SyntaxError(f"codegen: bad assignment target {target['k']}")

    def _component_assignment(self, target, nodes, codes, name, stage=True):
        prefix = []
        if stage and any(_reads_written_component(node, name, set(range(index))) for index, node in enumerate(nodes)):
            temporaries = [f"_vector_write_{self.call_id}_{index}" for index in range(len(codes))]
            self.call_id += 1
            prefix = [f"({temporary} := {code})" for temporary, code in zip(temporaries, codes, strict=True)]
            codes = temporaries
        assignments = [f"{target}.__setitem__({index}, {code})" for index, code in enumerate(codes)]
        return f"({', '.join([*prefix, *assignments, target])})[-1]"

    def _e_construct(self, node, scope):
        tname = node["type"]
        args = [self.expr(a, scope) for a in node["args"]]
        if node.get("array") is not None:  # array constructor TYPE[N](...)
            elems = ", ".join(a[0] for a in args)
            elt = TYPE.get(tname, FLOAT)
            return (f"rt.array([{elems}])", {"base": elt["base"], "width": elt["width"], "array": True})
        if tname in self.structs:
            elems = ", ".join(a[0] for a in args)
            return (f"[{elems}]", {"base": "struct", "width": 0, "struct": tname})
        t = TYPE.get(tname, {"base": "float", "width": max((width_of(a[1]) for a in args), default=1)})
        arg_codes = []
        for arg_node, (code, arg_type) in zip(node["args"], args, strict=True):
            if (
                self.js_vector_storage
                and base_of(t) in {"int", "uint"}
                and base_of(arg_type) == "float"
                and width_of(arg_type) > 1
                and arg_node.get("k") == "binary"
            ):
                code = f"rt.construct({width_of(arg_type)}, {code})"
            arg_codes.append(code)
        elems = ", ".join(arg_codes)
        return (f"rt.construct({t['width']}, {elems}{_construct_base(t)})", t)

    def _e_call(self, node, scope):
        name = node["name"]
        args = [self.expr(a, scope) for a in node["args"]]
        codes = [a[0] for a in args]
        if name in ("dFdx", "dFdy", "fwidth"):
            self.uses_deriv = True
            return (f"rt.{name}({codes[0]})", args[0][1])
        if self._is_murmur_finalizer(name):
            return (f"rt.hash_uint({codes[0]})", TYPE["uint"])
        if name == "hash_uint" and name in self.overloads:
            kind = self._hash_uint_kind()
            if kind == "lcg":
                return (f"rt.hash_uint_lcg({codes[0]})", TYPE["uint"])
        elif r := _ROUTED.get(name):
            return r(self, codes, args)
        if name in self.overloads:
            fn = self._resolve_overload(name, [a[1] for a in args])
            # A vector argument reaches the function as the oracle passes it: an
            # inline value materialized as a pooled Float32Array (which rounds),
            # typed and plain as is.
            codes = [
                self._materialized_operand(node["args"][i], scope, code=codes[i])
                for i in range(len(codes))
            ]
            if fn.get("out_idxs"):  # out/inout: unpack outputs back to caller lvalues
                temp = f"_retc{self.call_id}"
                self.call_id += 1
                updates = []
                for result_index, arg_index in enumerate(fn["out_idxs"], start=1):
                    target, target_type = self.expr(node["args"][arg_index], scope)
                    if width_of(target_type) > 1:
                        updates.append(f"{target}.__setitem__(slice(None), {temp}[{result_index}])")
                    else:
                        updates.append(f"({target} := {temp}[{result_index}])")
                call = f"{fn['mangled']}({', '.join(codes)})"
                return (f"((({temp} := {call}), {', '.join(updates)}, {temp}[0])[-1])", fn["ret"])
            return (f"{fn['mangled']}({', '.join(codes)})", fn["ret"])
        if name in TYPE:  # scalar cast: int(x), float(x), uint(x)
            t = TYPE[name]
            return (f"rt.construct({t['width']}, {', '.join(codes)}{_construct_base(t)})", t)
        # component-wise builtin
        width = max((width_of(a[1]) for a in args), default=1)
        base = "int" if all(base_of(a[1]) in ("int", "uint") for a in args) and args else "float"
        return (f"rt.component_wise({q(name)}, {', '.join(codes)}, width={width})", {"base": base, "width": width})

    def _is_murmur_finalizer(self, name):
        for fn in self.overloads.get(name, []):
            if fn["node"]["ret"] != "uint" or len(fn["node"]["params"]) != 1 or fn["node"]["params"][0][0] != "uint":
                continue
            argument = {"k": "id", "name": fn["node"]["params"][0][1]}
            body = fn["node"]["body"]
            if len(body) != 6 or body[-1] != {"k": "return", "value": argument}:
                continue
            steps = []
            for statement in body[:-1]:
                assignment = statement.get("expr", {})
                if assignment.get("k") != "assign" or assignment["target"] != argument:
                    break
                value = assignment["value"]
                op = assignment["op"][:-1]
                if assignment["op"] == "=" and value.get("k") == "binary" and value["l"] == argument:
                    op, value = value["op"], value["r"]
                if op == "^" and value.get("k") == "binary" and value["op"] == ">>" and value["l"] == argument:
                    steps.append(("shift", value["r"].get("value")))
                elif op == "*" and value.get("k") == "num":
                    steps.append(("multiply", value["value"].lower()))
                else:
                    break
            if steps == [
                ("shift", "16u"),
                ("multiply", "0x7feb352du"),
                ("shift", "15u"),
                ("multiply", "0x846ca68bu"),
                ("shift", "16u"),
            ]:
                return True
        return False

    def _hash_uint_kind(self):
        """Which pinned ``uint hash_uint(uint)`` body this shader declares.

        Two different authority bodies share the name: the murmur-style
        finalizer (filter/texture, filter/spookyTicker) and the LCG-seeded mix
        (render/pointsEmit init, the points/* agents, filter3d/flow3d). The
        sibling routes by body, not name: murmur to ``hashUint``, LCG to
        ``hashUintLcg``. Any other body runs as the shader's own function."""
        literals = set()

        def walk(node):
            if isinstance(node, dict):
                if node.get("k") == "num":
                    text = str(node["value"]).rstrip("uU")
                    try:
                        literals.add(int(text, 0))
                    except ValueError:
                        pass
                for value in node.values():
                    walk(value)
            elif isinstance(node, list):
                for item in node:
                    walk(item)

        for fn in self.overloads["hash_uint"]:
            if [base_of(t) for t in fn["ptypes"]] == ["uint"]:
                walk(fn["node"])
        if 747796405 in literals:
            return "lcg"
        return None

    def _resolve_overload(self, name, argtypes):
        cands = self.overloads[name]
        if len(cands) == 1:
            return cands[0]
        same = [c for c in cands if len(c["ptypes"]) == len(argtypes)]
        exact = next(
            (
                c
                for c in same
                if all(
                    base_of(p) == base_of(a) and width_of(p) == width_of(a)
                    for p, a in zip(c["ptypes"], argtypes, strict=True)
                )
            ),
            None,
        )
        return exact or (same[0] if same else cands[0])


def _type_name(t):
    for k, v in TYPE.items():
        if v.get("base") == t.get("base") and v.get("width") == t.get("width") and v.get("mat") == t.get("mat"):
            return k
    return f"{base_of(t)}{width_of(t)}"


# name -> (codegen, arg_codes, args) -> (code, type)
_ROUTED = {
    "texture": lambda g, c, a: (f"rt.texture({c[0]}, {c[1]})", VEC4),
    "textureLod": lambda g, c, a: (f"rt.texture({c[0]}, {c[1]})", VEC4),
    "texelFetch": lambda g, c, a: (f"rt.texel_fetch({c[0]}, {c[1]}, {c[2] if len(c) > 2 else '0'})", VEC4),
    "textureSize": lambda g, c, a: (f"rt.texture_size({c[0]})", TYPE["ivec2"]),
    "length": lambda g, c, a: (f"rt.length({c[0]})", FLOAT),
    "__array_length": lambda g, c, a: (f"len({c[0]})", TYPE["int"]),
    "distance": lambda g, c, a: (f"rt.distance({c[0]}, {c[1]})", FLOAT),
    "dot": lambda g, c, a: (f"rt.dot({c[0]}, {c[1]})", FLOAT),
    "normalize": lambda g, c, a: (f"rt.normalize({c[0]})", a[0][1]),
    "cross": lambda g, c, a: (f"rt.cross({c[0]}, {c[1]})", a[0][1]),
    "reflect": lambda g, c, a: (f"rt.reflect({c[0]}, {c[1]})", a[0][1]),
    "refract": lambda g, c, a: (f"rt.refract({c[0]}, {c[1]}, {c[2]})", a[0][1]),
    "pcg3d": lambda g, c, a: (f"rt.pcg3d({c[0]})", TYPE["uvec3"]),
    "cpu_umul": lambda g, c, a: (f"rt.binary('*', {c[0]}, {c[1]}, 1, 'uint')", TYPE["uint"]),
    "hashUint": lambda g, c, a: (f"rt.hash_uint({c[0]})", TYPE["uint"]),
    "hash_uint": lambda g, c, a: (f"rt.hash_uint({c[0]})", TYPE["uint"]),
    "floatBitsToUint": lambda g, c, a: (f"rt.float_bits_to_uint({c[0]})", TYPE["uint"]),
    "uintBitsToFloat": lambda g, c, a: (f"rt.uint_bits_to_float({c[0]})", FLOAT),
    "packHalf2x16": lambda g, c, a: (f"rt.pack_half_2x16({c[0]})", TYPE["uint"]),
    "unpackHalf2x16": lambda g, c, a: (f"rt.unpack_half_2x16({c[0]})", TYPE["vec2"]),
    "cpu_float": lambda g, c, a: (f"rt.construct(1, {c[0]})", FLOAT),
    "cpu_ivec2": lambda g, c, a: (f"rt.construct(2, {', '.join(c)}, base='int')", TYPE["ivec2"]),
    "cpu_ivec3": lambda g, c, a: (f"rt.construct(3, {', '.join(c)}, base='int')", TYPE["ivec3"]),
    "cpu_uvec2": lambda g, c, a: (f"rt.construct(2, {', '.join(c)}, base='uint')", TYPE["uvec2"]),
    "cpu_uvec3": lambda g, c, a: (f"rt.construct(3, {', '.join(c)}, base='uint')", TYPE["uvec3"]),
}

# functions whose GLSL definitions (emitted by normalize) are overridden by the
# runtime routing above, so we must NOT emit them as user functions.
_SKIP_FUNCS = {"cpu_umul", "cpu_ivec2", "cpu_ivec3", "cpu_ivec4", "cpu_uvec2", "cpu_uvec3", "cpu_uvec4", "cpu_float"}


def emit_python(
    program,
    outputs=None,
    varyings=None,
    js_vector_storage=False,
    effect_id="",
    atomic_compound=False,
    constant_divisors=(),
):
    gen = CodeGen(
        program,
        outputs,
        varyings,
        js_vector_storage=js_vector_storage,
        effect_id=effect_id,
        atomic_compound=atomic_compound,
        constant_divisors=constant_divisors,
    )
    gen.funcs_filter = _SKIP_FUNCS
    # drop overridden helper functions before emit
    program["decls"] = [d for d in program["decls"] if not (d.get("k") == "func" and d.get("name") in _SKIP_FUNCS)]
    return gen.emit()
