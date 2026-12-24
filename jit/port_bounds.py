#!/usr/bin/env python3
# Menos checagem de limites. No Android o Chrome compara cada acesso à memória com o tamanho dela (no PC quem faz isso é a
# proteção de páginas): medido no Mi 9, 0,90 ns por escrita com endereço variável contra 0,28 ns com endereço fixo.
# O V8 dispensa a comparação quando o endereço é constante e cabe no mínimo declarado da memória. Então o módulo gerado declara
# como mínimo o tamanho que ela já tem (nunca encolhe), e o MIPSState, que é fixo, é acessado por endereço absoluto.
import sys

P = sys.argv[1] if len(sys.argv) > 1 else "/work/ppsspp/"


def rep(s, a, b, n=1):
    assert s.count(a) == n, (s.count(a), a[:90])
    return s.replace(a, b)


p = P + "Core/MIPS/IR/IRWasmJit.cpp"
s = open(p, encoding="utf8").read()
s = rep(s, 's.str("e"); s.str("m"); s.u8(0x02); s.u8(0x03); s.uleb(0); s.uleb(65536);',
        's.str("e"); s.str("m"); s.u8(0x02); s.u8(0x03); s.uleb((uint32_t)__builtin_wasm_memory_size(0)); s.uleb(65536);')
# Leitura e escrita de slots.
s = rep(s, """		e_.get(L_MIPS);
		e_.mem(IsFloatSlot(slot) ? OP_F32_LOAD : OP_I32_LOAD, 2, slot * 4);
""", """		e_.i32c(0);
		e_.mem(IsFloatSlot(slot) ? OP_F32_LOAD : OP_I32_LOAD, 2, mips_ + slot * 4);
""")
s = rep(s, "e_.get(L_MIPS); e_.get(local_[slot]); e_.mem(IsFloatSlot(slot) ? OP_F32_STORE : OP_I32_STORE, 2, slot * 4);",
        "e_.i32c(0); e_.get(local_[slot]); e_.mem(IsFloatSlot(slot) ? OP_F32_STORE : OP_I32_STORE, 2, mips_ + slot * 4);")
s = rep(s, "e_.get(L_MIPS); e_.get(L_I0); e_.mem(OP_I32_STORE, 2, S_PC * 4);", "e_.i32c(0); e_.get(L_I0); e_.mem(OP_I32_STORE, 2, mips_ + S_PC * 4);")
s = rep(s, "	uint32_t index_ = 0;\n\n	// ---- Region ----\n", "	uint32_t index_ = 0;\n	uint32_t mips_ = 0;  // address of the MIPSState\n\n	// ---- Region ----\n")
s = rep(s, "uint32_t journal, uint32_t entries)\n		: out_(e), space_(space),", "uint32_t journal, uint32_t entries, uint32_t mips)\n		: out_(e), mips_(mips), space_(space),")
s = rep(s, "interpIdx, journal, 0);", "interpIdx, journal, 0, mipsAddr);", 2)
s = rep(s, "interpIdx, journal, chainEntries);", "interpIdx, journal, chainEntries, mipsAddr);")
s = rep(s, "	const uint32_t interpIdx = (uint32_t)(uintptr_t)&IRInterpret;\n", "	const uint32_t interpIdx = (uint32_t)(uintptr_t)&IRInterpret;\n	const uint32_t mipsAddr = (uint32_t)(uintptr_t)mips;\n")
rest = [l.strip() for l in s.split("\n") if "e_.get(L_MIPS)" in l]
print("L_MIPS restantes:", *rest, sep="\n  ")
open(p, "w", encoding="utf8", newline="\n").write(s)
print("limites ok")
