#!/usr/bin/env python3
# Operações do IR que entraram no PPSSPP oficial depois de 2026-11 (v2.0.1-156): comparação de Vec4, produto vetorial, vf2h.
import sys

P = sys.argv[1] if len(sys.argv) > 1 else "/work/ppsspp/"


def rep(s, a, b):
    assert s.count(a) == 1, (s.count(a), a[:90])
    return s.replace(a, b)


if "Vec4CmpVfpu" not in open(P + "Core/MIPS/IR/IRInst.h", encoding="utf8").read():
    print("sem operações novas")
    sys.exit()
p = P + "Core/MIPS/IR/IRWasmJit.cpp"
s = open(p, encoding="utf8").read()
s = rep(s, "	case IROp::ReverseBits:\n	case IROp::LoadKernel8:", "	case IROp::Vec4VfpuCross: case IROp::FFloatToHalf2:\n	case IROp::ReverseBits:\n	case IROp::LoadKernel8:")
s = rep(s, "		case IROp::Vec4VfpuMultiDot:\n			Flush();\n", """		case IROp::Vec4CmpVfpu:
		{
			uint8_t cmp;
			switch (inst.dest) {
			case VC_EQ: cmp = OP_F32_EQ; break;
			case VC_NE: cmp = OP_F32_NE; break;
			case VC_LT: cmp = OP_F32_LT; break;
			case VC_LE: cmp = OP_F32_LE; break;
			case VC_GT: cmp = OP_F32_GT; break;
			default: cmp = OP_F32_GE; break;
			}
			for (uint32_t i = 0; i < 4; i++) {
				getF(SF(inst.src1 + i)); getF(SF(inst.src2 + i)); e_.op(cmp);
				if (i) { e_.i32c(i); e_.op(OP_I32_SHL); e_.op(OP_I32_OR); }
			}
			e_.set(L_I0);
			// Bit 4: any lane. Bit 5: all of them.
			get(SV(VFPU_CTRL_CC)); e_.i32c(~0x3Fu); e_.op(OP_I32_AND);
			e_.get(L_I0); e_.op(OP_I32_OR);
			e_.get(L_I0); e_.i32c(0); e_.op(OP_I32_NE); e_.i32c(4); e_.op(OP_I32_SHL); e_.op(OP_I32_OR);
			e_.get(L_I0); e_.i32c(0xF); e_.op(OP_I32_EQ); e_.i32c(5); e_.op(OP_I32_SHL); e_.op(OP_I32_OR);
			put(SV(VFPU_CTRL_CC));
			return true;
		}
		case IROp::Vec4VfpuMultiDot:
			Flush();
""")
# Linhas que ninguém usa ficam em zero.
s = rep(s, "			e_.op(OP_CALL_INDIRECT); e_.uleb(TYPE_MULTI_DOT); e_.uleb(0);\n			return true;\n",
        "			e_.op(OP_CALL_INDIRECT); e_.uleb(TYPE_MULTI_DOT); e_.uleb(0);\n			for (uint32_t i = 0; i < 4; i++) {\n				if (IRMULTIDOT_SKIP(inst.constant) & (1 << i)) {\n					F32Const(0.0f); putF(SF(inst.dest + i));\n				}\n			}\n			return true;\n")
open(p, "w", encoding="utf8", newline="\n").write(s)
print("operações novas ok")
