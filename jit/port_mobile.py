#!/usr/bin/env python3
# Celular: as operações que mais voltavam ao interpretador (seno, raiz, truncamento, mín/máx) viram WebAssembly,
# e sai a instrumentação do D100 que media o relógio a cada fatia e a cada chamada de sistema.
# Medido no Mi 9 (God of War CoO): ~150 mil RunOneOp/s, cada um esvaziando o cache de registradores.
import sys

P = sys.argv[1] if len(sys.argv) > 1 else "/work/ppsspp/"


def rep(s, a, b):
    assert s.count(a) == 1, (s.count(a), a[:90])
    return s.replace(a, b)


p = P + "Core/MIPS/IR/IRWasmJit.cpp"
cpp = open(p, encoding="utf8").read()

# Tipo 6 do módulo gerado: (f32) -> f32, as funções vfpu_* de um argumento.
cpp = rep(cpp, "	TYPE_MULTI_DOT = 5, // vfpu_multi_dot(out, block, v, terms, transposed)\n",
          "	TYPE_MULTI_DOT = 5, // vfpu_multi_dot(out, block, v, terms, transposed)\n	TYPE_F1 = 6,        // vfpu_sin(x) and the like -> float\n")
cpp = rep(cpp, "		s.uleb(6);\n		s.u8(0x60); s.uleb(2); s.u8(T_I32); s.u8(T_I32); s.uleb(1); s.u8(T_I32);\n",
          "		s.uleb(7);\n		s.u8(0x60); s.uleb(2); s.u8(T_I32); s.u8(T_I32); s.uleb(1); s.u8(T_I32);\n")
cpp = rep(cpp, "		s.u8(0x60); s.uleb(5); s.u8(T_I32); s.u8(T_I32); s.u8(T_I32); s.u8(T_I32); s.u8(T_I32); s.uleb(0);\n",
          "		s.u8(0x60); s.uleb(5); s.u8(T_I32); s.u8(T_I32); s.u8(T_I32); s.u8(T_I32); s.u8(T_I32); s.uleb(0);\n"
          "		s.u8(0x60); s.uleb(1); s.u8(T_F32); s.uleb(1); s.u8(T_F32);\n")

# Essas deixam de passar pelo interpretador.
cpp = rep(cpp, "bool RunsThroughInterpreter(IROp op) {\n	switch (op) {\n",
          """}  // namespace
int g_wasmNativeMask = 0xF;  // 1 rounding, 2 vfpu functions, 4 FMin/FMax, 8 Vec4Min/Max (emuflow_wasmjit_native)
namespace {
bool CompiledOnMobile(IROp op) {
	switch (op) {
	case IROp::FTrunc: case IROp::FRound: case IROp::FCeil: case IROp::FFloor: return (g_wasmNativeMask & 1) != 0;
	case IROp::FSin: case IROp::FCos: case IROp::FRSqrt: case IROp::FRecip: case IROp::FAsin: return (g_wasmNativeMask & 2) != 0;
	case IROp::FMin: case IROp::FMax: return (g_wasmNativeMask & 4) != 0;
	case IROp::Vec4Min: case IROp::Vec4Max: return (g_wasmNativeMask & 8) != 0;
	default:
		return false;
	}
}

bool RunsThroughInterpreter(IROp op) {
	if (CompiledOnMobile(op))
		return false;
	switch (op) {
""")

cpp = rep(cpp, "		case IROp::Vec4VfpuDot:\n			// The arguments are read from MIPSState",
          """		// SaturatedFloatToInt(roundf(x)): trunc_sat already saturates, only NaN differs (0x7FFFFFFF, not 0).
		// FlushForConversion does nothing outside ARM.
		case IROp::FTrunc: roundToInt(inst, 0x8F); return true;
		case IROp::FRound: roundToInt(inst, 0x90); return true;
		case IROp::FCeil: roundToInt(inst, 0x8D); return true;
		case IROp::FFloor: roundToInt(inst, 0x8E); return true;
		// Pure C functions of one float: the register cache stays.
		case IROp::FSin: callF1(inst, &vfpu_sin); return true;
		case IROp::FCos: callF1(inst, &vfpu_cos); return true;
		case IROp::FRSqrt: callF1(inst, &vfpu_rsqrt); return true;
		case IROp::FRecip: callF1(inst, &vfpu_rcp); return true;
		case IROp::FAsin: callF1(inst, &vfpu_asin); return true;
		case IROp::FMin: minMax(inst.dest, inst.src1, inst.src2, 1, false); return true;
		case IROp::FMax: minMax(inst.dest, inst.src1, inst.src2, 1, true); return true;
		case IROp::Vec4Min: minMax(inst.dest, inst.src1, inst.src2, 4, false); return true;
		case IROp::Vec4Max: minMax(inst.dest, inst.src1, inst.src2, 4, true); return true;
		case IROp::Vec4VfpuDot:
			// The arguments are read from MIPSState""")

cpp = rep(cpp, "	// vfpu_clamp(v, min, 1.0f): NaN stays, and -0.0 becomes +0.0 when min is +0.0.\n",
          """	void roundToInt(const IRInst &inst, uint8_t roundOp) {
		getF(SF(inst.src1)); e_.op(roundOp); e_.set(L_F0);
		e_.get(L_F0); e_.op(0xFC); e_.uleb(0);  // i32.trunc_sat_f32_s
		e_.i32c(0x7FFFFFFF);
		e_.get(L_F0); e_.get(L_F0); e_.op(OP_F32_EQ);  // not NaN: the conversion, else 0x7FFFFFFF
		e_.op(OP_SELECT);
		put(SF(inst.dest));
	}
	void callF1(const IRInst &inst, float (*fn)(float)) {
		getF(SF(inst.src1));
		e_.i32c((uint32_t)(uintptr_t)fn);
		e_.op(OP_CALL_INDIRECT); e_.uleb(TYPE_F1); e_.uleb(0);
		putF(SF(inst.dest));
	}
	// vfpu_minmax_key of the i32 in the local.
	void minMaxKey(uint32_t l) {
		e_.get(l); e_.get(l); e_.i32c(31); e_.op(OP_I32_SHR_S); e_.i32c(1); e_.op(OP_I32_SHR_U); e_.op(OP_I32_XOR);
		e_.i32c(0);
		e_.get(l); e_.i32c(0x7F800000); e_.op(OP_I32_AND);
		e_.op(OP_SELECT);
	}
	// vmin/vmax by key, like the interpreter. All lanes are computed before any is written (dest may be a source).
	void minMax(uint32_t dest, uint32_t src1, uint32_t src2, uint32_t lanes, bool isMax) {
		for (uint32_t i = 0; i < lanes; i++) {
			get(SF(src1 + i)); e_.set(L_I3);
			get(SF(src2 + i)); e_.set(L_I4);
			e_.get(L_I3); e_.get(L_I4);
			minMaxKey(L_I3); minMaxKey(L_I4);
			e_.op(isMax ? OP_I32_GT_S : OP_I32_LT_S);
			e_.op(OP_SELECT);
		}
		for (uint32_t i = lanes; i-- > 0;)
			put(SF(dest + i));
	}
	// vfpu_clamp(v, min, 1.0f): NaN stays, and -0.0 becomes +0.0 when min is +0.0.
""")

# Sem relógio por chamada de sistema.
cpp = rep(cpp, """	if (inst->op == IROp::Syscall || inst->op == IROp::CallReplacement) {
		const double start = emscripten_get_now();
		IRInterpret(mips, prog);
		const double elapsed = emscripten_get_now() - start;
		IRWasmJit::syscallMs += elapsed;
		SysStat &stat = g_sysStats[inst->op == IROp::Syscall ? inst->constant : (0x80000000 | inst->constant)];
		stat.count++;
		stat.ms += elapsed;
		return;
	}
""", "")
cpp = rep(cpp, "extern \"C\" EMSCRIPTEN_KEEPALIVE void emuflow_wasmjit_threshold(int t)",
          "extern \"C\" EMSCRIPTEN_KEEPALIVE void emuflow_wasmjit_native(int m) { MIPSComp::g_wasmNativeMask = m; }\n"
          "extern \"C\" EMSCRIPTEN_KEEPALIVE void emuflow_wasmjit_threshold(int t)")
open(p, "w", encoding="utf8", newline="\n").write(cpp)

# Sem relógio por fatia do despacho.
p = P + "Core/MIPS/IR/IRJit.cpp"
s = open(p, encoding="utf8").read()
s = rep(s, "	const IRWasmCpuTimer cpuTimer;\n", "")
open(p, "w", encoding="utf8", newline="\n").write(s)
print("mobile ok")

# ---- Cache de registradores com tipo ----
# Registradores de ponto flutuante (f[], v[], vt[]) ficam em locais f32: no ARM cada passagem entre registrador inteiro
# e de ponto flutuante custa ciclos, e o VFPU faz isso a cada operação quando tudo vive em i32.
# A declaração de locais aceita grupos intercalados de tipos, então o índice sai na hora, sem segunda passada.
p = P + "Core/MIPS/IR/IRWasmJit.cpp"
cpp = open(p, encoding="utf8").read()
cpp = rep(cpp, """	uint32_t NewLocal(uint32_t slot) {
		local_[slot] = L_C0 + numCached_++;
		cached_.push_back(slot);
		return local_[slot];
	}""", """	static bool IsFloatSlot(uint32_t slot) {
		return (slot >= SF(0) && slot < SF(160)) || (slot >= (uint32_t)offsetof(MIPSState, vt) / 4 && slot < (uint32_t)offsetof(MIPSState, vt) / 4 + 16);
	}
	uint32_t NewLocal(uint32_t slot) {
		local_[slot] = L_C0 + numCached_++;
		localTypes_.push_back(IsFloatSlot(slot) ? T_F32 : T_I32);
		cached_.push_back(slot);
		return local_[slot];
	}
	// Load the slot from MIPSState in its cache type.
	void LoadSlot(uint32_t slot) {
		e_.get(L_MIPS);
		e_.mem(IsFloatSlot(slot) ? OP_F32_LOAD : OP_I32_LOAD, 2, slot * 4);
	}""")
cpp = rep(cpp, """	void get(uint32_t slot) {
		if (slot >= NUM_SLOTS) { bad_ = true; e_.i32c(0); return; }
		if (local_[slot]) {
			e_.get(local_[slot]);
		} else if (branchDepth_ > 0) {
			// Not cached, so MIPSState is current. Don't start caching in only one path of a branch.
			e_.get(L_MIPS); e_.mem(OP_I32_LOAD, 2, slot * 4);
		} else {
			e_.get(L_MIPS); e_.mem(OP_I32_LOAD, 2, slot * 4); e_.tee(NewLocal(slot));
		}
	}
	void getF(uint32_t slot) { get(slot); e_.op(OP_F32_REINTERPRET_I32); }""", """	// Push the slot in its cache type (f32 for float slots).
	void getRaw(uint32_t slot) {
		if (local_[slot]) {
			e_.get(local_[slot]);
		} else if (branchDepth_ > 0) {
			// Not cached, so MIPSState is current. Don't start caching in only one path of a branch.
			LoadSlot(slot);
		} else {
			LoadSlot(slot); e_.tee(NewLocal(slot));
		}
	}
	void get(uint32_t slot) {
		if (slot >= NUM_SLOTS) { bad_ = true; e_.i32c(0); return; }
		getRaw(slot);
		if (IsFloatSlot(slot)) e_.op(OP_I32_REINTERPRET_F32);
	}
	void getF(uint32_t slot) {
		if (slot >= NUM_SLOTS) { bad_ = true; F32Const(0.0f); return; }
		getRaw(slot);
		if (!IsFloatSlot(slot)) e_.op(OP_F32_REINTERPRET_I32);
	}""")
cpp = rep(cpp, """	void put(uint32_t slot) {
		if (slot >= NUM_SLOTS) { bad_ = true; e_.op(OP_DROP); return; }
		if (!local_[slot]) {
			_dbg_assert_(branchDepth_ == 0);
			NewLocal(slot);
		}
		e_.set(local_[slot]);
		dirty_[slot] = true;
	}
	void putF(uint32_t slot) { e_.op(OP_I32_REINTERPRET_F32); put(slot); }""", """	// Pop a value of the slot's cache type into it.
	void putRaw(uint32_t slot) {
		if (!local_[slot]) {
			_dbg_assert_(branchDepth_ == 0);
			NewLocal(slot);
		}
		e_.set(local_[slot]);
		dirty_[slot] = true;
	}
	void put(uint32_t slot) {
		if (slot >= NUM_SLOTS) { bad_ = true; e_.op(OP_DROP); return; }
		if (IsFloatSlot(slot)) e_.op(OP_F32_REINTERPRET_I32);
		putRaw(slot);
	}
	void putF(uint32_t slot) {
		if (slot >= NUM_SLOTS) { bad_ = true; e_.op(OP_DROP); return; }
		if (!IsFloatSlot(slot)) e_.op(OP_I32_REINTERPRET_F32);
		putRaw(slot);
	}""")
cpp = rep(cpp, """			if (slot < NUM_SLOTS && !local_[slot]) {
				e_.get(L_MIPS); e_.mem(OP_I32_LOAD, 2, slot * 4); e_.set(NewLocal(slot));
			}""", """			if (slot < NUM_SLOTS && !local_[slot]) {
				LoadSlot(slot); e_.set(NewLocal(slot));
			}""")
cpp = rep(cpp, """			if (dirty_[slot]) {
				e_.get(L_MIPS); e_.get(local_[slot]); e_.mem(OP_I32_STORE, 2, slot * 4);
			}""", """			if (dirty_[slot]) {
				e_.get(L_MIPS); e_.get(local_[slot]); e_.mem(IsFloatSlot(slot) ? OP_F32_STORE : OP_I32_STORE, 2, slot * 4);
			}""")
cpp = rep(cpp, """		body.uleb(numCached_ ? 4 : 3);
		body.uleb(5); body.u8(T_I32);
		body.uleb(1); body.u8(T_I64);
		body.uleb(4); body.u8(T_F32);
		if (numCached_) { body.uleb(numCached_); body.u8(T_I32); }""", """		// The cache's locals in runs of one type, in index order.
		std::vector<std::pair<uint32_t, uint8_t>> runs;
		for (uint8_t t : localTypes_) {
			if (!runs.empty() && runs.back().second == t) runs.back().first++;
			else runs.push_back({ 1, t });
		}
		body.uleb(3 + (uint32_t)runs.size());
		body.uleb(5); body.u8(T_I32);
		body.uleb(1); body.u8(T_I64);
		body.uleb(4); body.u8(T_F32);
		for (auto &run : runs) { body.uleb(run.first); body.u8(run.second); }""")
cpp = rep(cpp, "	std::vector<uint32_t> cached_;\n	uint32_t numCached_ = 0;\n",
          "	std::vector<uint32_t> cached_;\n	uint32_t numCached_ = 0;\n	std::vector<uint8_t> localTypes_;  // by cache local, in index order\n")
open(p, "w", encoding="utf8", newline="\n").write(cpp)
print("cache f32 ok")
