"""Reserved/dunder identifier isolation for the 2.x DSL compiler.

Programs may spell any identifier: JS-prototype and Python-dunder names such as
``__proto__``, ``constructor``, ``toString``, ``__class__`` and ``__dict__``.
Compiling them must never raise an uncaught AttributeError/KeyError/TypeError --
either the program is accepted with the name stored as an ordinary binding, or
it is rejected with a DslError diagnostic. A name must never resolve to an
attribute of the compiler's own scope object (``__class__``, ``__dict__``,
``keys``, ``items`` ...).
"""

import unittest

from noisemaker_cpu.dsl import DslError, compile_dsl
from noisemaker_cpu.renderer import _meta, render_dsl

EFFECTS = _meta()["effects"]

RESERVED = (
    "__proto__",
    "constructor",
    "toString",
    "__class__",
    "__dict__",
    "hasOwnProperty",
    "valueOf",
    "__init__",
    "__repr__",
    "__eq__",
    "__getitem__",
    "__setattr__",
    "__module__",
    "keys",
    "items",
    "values",
    "get",
    "pop",
    "update",
    "clear",
    "copy",
    "setdefault",
)

# Programs that name the identifier in every position the DSL exposes: effect
# name, let binding, effect alias, partial, surface name, part name, part let,
# named argument, enum root, method name, search namespace and chain value.
POSITIONS = (
    "search synth\nlet {n} = 5\nnoise(scaleX: {n}).write(o0)\nrender(o0)\n",
    "search synth\nlet {n} = #112233\nsolid(color: {n}).write(o0)\nrender(o0)\n",
    "search synth\nlet {n} = noise\n{n}().write(o0)\nrender(o0)\n",
    "search synth\nlet {n} = noise(scaleX: 3)\n{n}().write(o0)\nrender(o0)\n",
    "search synth\nlet {n} = noise(scaleX: 3).invert()\n",
    "search synth\nlet a = 1\nlet {n} = a\nnoise(scaleX: {n}).write(o0)\nrender(o0)\n",
    "search synth\nlet {n} = {n}\nnoise(scaleX: {n}).write(o0)\nrender(o0)\n",
    "search synth\nlet {n} = noise\nlet b = {n}\nb().write(o0)\nrender(o0)\n",
    "search synth\n{n}(scaleX: 2).write(o0)\nrender(o0)\n",
    "search synth\nnoise(scaleX: {n}).write(o0)\nrender(o0)\n",
    "search synth\nlet {n} = o0\nnoise().write({n})\nrender(o0)\n",
    "search synth\nnoise().write({n})\nrender(o0)\n",
    "search synth\nnoise().write(o0)\nrender({n})\n",
    "search synth\npart {n} {{\n  noise(scaleX: 1).write(o0)\n}}\nuse({n})\nrender(o0)\n",
    "search synth\npart p {{\n  let {n} = 2\n  noise(scaleX: {n}).write(o0)\n}}\nuse(p)\nrender(o0)\n",
    "search synth\npart p {{ let k = 1 }}\nuse(p, k: {n})\nnoise(scaleX: 1).write(o0)\nrender(o0)\n",
    "search synth\nnoise({n}: 2).write(o0)\nrender(o0)\n",
    "search synth, filter\nsolid(color: #3366aa).palette(index: {n}.rainbow).write(o0)\nrender(o0)\n",
    "search synth, filter\nnoise().{n}().write(o0)\nrender(o0)\n",
    "search {n}\nnoise(scaleX: 1).write(o0)\nrender(o0)\n",
    "search synth\nlet {n} = {{1, 2}}\nnoise(scaleX: {n}[0]).write(o0)\nrender(o0)\n",
    "search synth\nnoise().write(o0)\nrender(o0)\nlet v = noise(_id: {n})\nv().write(o1)\n",
)


class ReservedIdentifierIsolationTests(unittest.TestCase):
    def test_every_position_raises_only_dsl_diagnostics(self):
        for name in RESERVED:
            for template in POSITIONS:
                source = template.format(n=name)
                with self.subTest(name=name, source=source):
                    try:
                        compile_dsl(source, EFFECTS)
                    except DslError:
                        continue
                    # An accepted program is allowed; nothing else is.
                    # Any other exception fails the subTest with its traceback.

    def test_reserved_names_do_not_expose_scope_attributes(self):
        # ``__class__``/``__dict__``/``keys`` must behave exactly like an
        # ordinary unbound name: a bare reference reports the normal
        # "used before assignment"/diagnostic path instead of yielding the
        # compiler scope's class, namespace dict or dict methods.
        for name in ("__class__", "__dict__", "keys", "items", "copy", "clear"):
            with self.subTest(name=name):
                with self.assertRaises(DslError):
                    compile_dsl(
                        "search synth\nlet a = {n}\nnoise(scaleX: a).write(o0)\nrender(o0)\n".format(n=name),
                        EFFECTS,
                    )

    def test_dunder_let_values_are_isolated_dict_storage(self):
        for name in ("__proto__", "constructor", "toString", "__class__", "__dict__"):
            with self.subTest(name=name):
                plan = compile_dsl(
                    "search synth\nlet {n} = 7\nnoise(scaleX: {n}).write(o0)\nrender(o0)\n".format(n=name),
                    EFFECTS,
                )
                step = plan["chains"][0]["steps"][0]
                self.assertEqual(step["params"]["scaleX"], 7)
                self.assertEqual(step["effect_id"], "synth/noise")

    def test_dunder_effect_names_are_unknown_effects_not_lookups(self):
        for name in RESERVED:
            with self.subTest(name=name):
                with self.assertRaises(DslError) as caught:
                    compile_dsl(
                        "search synth\n{n}(scaleX: 2).write(o0)\nrender(o0)\n".format(n=name),
                        EFFECTS,
                    )
                self.assertIn("Unknown effect", str(caught.exception))

    def test_dunder_part_names_compile_and_render(self):
        for name in ("__proto__", "constructor", "toString", "__class__", "__dict__"):
            with self.subTest(name=name):
                source = (
                    "search synth\npart {n} {{\n  noise(scaleX: 1).write(o0)\n}}\n"
                    "use({n})\nrender(o0)\n".format(n=name)
                )
                compile_dsl(source, EFFECTS)
                image = render_dsl(source, width=4, height=4, time=0.25)
                self.assertEqual(len(image.to_rgba8()), 4 * 4 * 4)

    def test_dunder_names_stay_strings_in_plan(self):
        # An unresolved bare token is carried as its own string, never as a
        # Python object attribute.
        for name in ("__proto__", "constructor", "toString", "__class__"):
            with self.subTest(name=name):
                plan = compile_dsl(
                    "search synth\nnoise(scaleX: {n}).write(o0)\nrender(o0)\n".format(n=name),
                    EFFECTS,
                )
                value = plan["chains"][0]["steps"][0]["params"]["scaleX"]
                self.assertIsInstance(value, str)
                self.assertEqual(value, name)


if __name__ == "__main__":
    unittest.main()
