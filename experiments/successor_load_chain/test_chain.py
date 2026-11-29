from pathlib import Path
import subprocess
import tempfile
import unittest

from chain import load_base, scan, witness
from replay import confusion, forecast


def loop(rows, site=0):
    return witness([(4*i, op, args) for i, (op, args) in enumerate(rows)], site, 96, 24)


class Chain(unittest.TestCase):
    def test_self_indexed_recurrence(self):
        rows = [("movsxd", "rax,DWORD PTR [rbx+rax*4]"), ("sub", "rdi,0x1"), ("jne", "0 <loop>")]
        self.assertEqual(loop(rows), {"load": 0, "dest": "rax", "loop": [0, 8]})
        self.assertIsNotNone(loop([("mov", "eax,DWORD PTR [rbx+rax*4]"), *rows[1:]]))

    def test_linked_branch_uses_the_same_coordinate_system_as_its_load(self):
        instructions = [(0x3100, "movsxd", "rax,DWORD PTR [rbx+rax*4]"),
                        (0x3104, "dec", "rcx"), (0x3107, "jne", "403100 <loop>")]
        self.assertIsNone(witness(instructions, 0, 96, 24))
        for operand in ("403100 <loop>", "0x403100"):
            instructions[-1] = (0x3107, "jne", operand)
            self.assertEqual(witness(instructions, 0, 96, 24, 0x400000)["loop"], [0x3100, 0x3107])
        instructions[-1] = (0x3107, "jne", "0x3100")
        self.assertIsNotNone(witness(instructions, 0, 96, 24, 0))

    def test_stripped_static_and_pie_disassemblies(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            source = folder/"walk.s"
            source.write_text(".text\n.global _start\n_start:\n"
                              "movslq (%rbx,%rsi,4), %rsi\nsub $1, %rdx\njne _start\nret\n")
            obj = folder/"walk.o"
            subprocess.run(["as", source, "-o", obj], check=True)
            for flags in (["-static"], ["-pie", "--no-dynamic-linker"]):
                elf = folder/"fixture"
                subprocess.run(["ld", *flags, obj, "-o", elf], check=True)
                symbols = subprocess.check_output(["nm", "-n", elf], text=True).splitlines()
                address = int(next(row.split()[0] for row in symbols if row.endswith(" _start")), 16)
                subprocess.run(["strip", "--strip-all", elf], check=True)
                offset = address - load_base(elf.read_bytes())
                actual = scan(elf, {offset}, {"loop_instructions": 24, "loop_bytes": 96})
                self.assertEqual(actual[offset]["loop"], [offset, offset+8])

    def test_incoming_value_replaced_or_alias_overwritten(self):
        read = ("movsxd", "rax,DWORD PTR [rbx+rax*4]")
        self.assertIsNone(loop([read, ("inc", "al"), ("jne", "0")]))
        self.assertIsNone(loop([("mov", "eax,DWORD PTR [rdi]"), read, ("jne", "0")], 1))

    def test_unsupported_control_or_implicit_write_does_not_prove_carry(self):
        read = ("movsxd", "rax,DWORD PTR [rbx+rax*4]")
        for insn in (("call", "10"), ("mul", "rcx"), ("jbe", "20"), ("pop", "rcx")):
            self.assertIsNone(loop([read, insn, ("jne", "0")]))
        self.assertIsNone(loop([("mov", "al,BYTE PTR [rax]"), ("jne", "0")]))

    def test_four_independent_lanes_remain_four_witnesses(self):
        rows = [("movsxd", f"{r},DWORD PTR [rbx+{r}*4]") for r in ("rax", "rsi", "rdi", "rdx")]
        rows.extend([("dec", "r10d"), ("jne", "0")])
        self.assertEqual([loop(rows, i)["dest"] for i in range(4)], ["rax", "rsi", "rdi", "rdx"])

    def test_stability_and_mixed_timing_labels(self):
        self.assertIsNone(forecast([[1], []], {1: {"dest": "rax"}}))
        self.assertFalse(forecast([[7], []], {7: None}))
        self.assertTrue(forecast([[1], [1, 7]], {1: {}, 7: None}))
        cells = [{"flag": True, "native_over_limit": [False, True]}, {"flag": None, "native_over_limit": [False]}]
        self.assertEqual(confusion(cells), dict(flagged_slow=1, flagged_fast=1, clear_slow=0, clear_fast=0, unstable=1))


if __name__ == "__main__":
    unittest.main()
