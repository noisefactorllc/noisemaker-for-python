"""A `_id:` written inside a reused `let` value is reported at its declaration."""

import unittest

from noisemaker_cpu.dsl import DslError, compile_dsl
from noisemaker_cpu.renderer import _meta

HEADER = "search synth, render\nseed 7\n"
DIRECT = (
    HEADER
    + 'let a = noise(_id: "k")\n'
    + "a().write(o1)\n"
    + "a().write(o0)\n"
    + "render(o0)\n"
)
ALIASED = (
    HEADER
    + 'let a = noise(_id: "k")\n'
    + "let b = a\n"
    + "a().write(o1)\n"
    + "b().write(o0)\n"
    + "render(o0)\n"
)


class SeedAliasLocationTest(unittest.TestCase):
    def compiled_error(self, source):
        with self.assertRaises(DslError) as caught:
            compile_dsl(source, _meta()["effects"])
        return caught.exception

    def test_direct_reuse_reports_declaration(self):
        error = self.compiled_error(DIRECT)
        self.assertEqual((error.line, error.column), (3, 20))
        self.assertIn('_id: "k" is in a \'let\' value used more than once', str(error))

    def test_alias_reuse_reports_declaration(self):
        error = self.compiled_error(ALIASED)
        self.assertEqual((error.line, error.column), (3, 20))
        self.assertIn('_id: "k" is in a \'let\' value used more than once', str(error))

    def test_alias_single_use_keeps_element_id(self):
        source = (
            HEADER
            + 'let a = noise(_id: "k")\n'
            + "let b = a\n"
            + "b().write(o0)\n"
            + "render(o0)\n"
        )
        plan = compile_dsl(source, _meta()["effects"])
        steps = plan["chains"][0]["steps"]
        noise = [step for step in steps if step.get("effect_id") == "synth/noise"]
        self.assertEqual([step["element_id"] for step in noise], ["k"])


if __name__ == "__main__":
    unittest.main()
