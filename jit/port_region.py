#!/usr/bin/env python3
# Regiões: uma função wasm por grupo de blocos quentes que se encadeiam, em vez de uma por bloco.
# Os blocos do PSP são minúsculos (~8,6 operações no God of War CoO, 20 milhões por segundo). Com uma função por bloco, cada
# troca custa uma chamada indireta, e todo registrador vai à memória e volta. Aqui a saída para um bloco da região é um desvio
# direto, e quem tem um só predecessor herda os registradores vivos.
import re, sys

P = sys.argv[1] if len(sys.argv) > 1 else "/work/ppsspp/"


def rep(s, a, b):
    assert s.count(a) == 1, (s.count(a), a[:90])
    return s.replace(a, b)


p = P + "Core/MIPS/IR/IRWasmJit.cpp"
cpp = open(p, encoding="utf8").read()

cpp = rep(cpp, "	OP_UNREACHABLE = 0x00, OP_BLOCK = 0x02, OP_IF = 0x04,", "	OP_UNREACHABLE = 0x00, OP_BLOCK = 0x02, OP_LOOP = 0x03, OP_BR = 0x0C, OP_BR_TABLE = 0x0E, OP_IF = 0x04,")
cpp = rep(cpp, "class BlockCompiler {\npublic:\n", """// A block of a region: [offset, end) in the arena, and its PSP address. The block shadow at addr holds offset while it's valid.
struct RegionBlock {
	u32 offset, end, addr;
};

inline bool IsConstExit(IROp op) {
	switch (op) {
	case IROp::ExitToConst:
	case IROp::ExitToConstIfEq: case IROp::ExitToConstIfNeq: case IROp::ExitToConstIfGtZ:
	case IROp::ExitToConstIfGeZ: case IROp::ExitToConstIfLtZ: case IROp::ExitToConstIfLeZ:
	case IROp::OptExitToConstIfEqElse: case IROp::OptExitToConstIfNeqElse: case IROp::OptExitToConstIfGtZElse:
	case IROp::OptExitToConstIfGeZElse: case IROp::OptExitToConstIfLtZElse: case IROp::OptExitToConstIfLeZElse:
		return true;
	default:
		return false;
	}
}

class BlockCompiler {
public:
""")

# ---- Compile: a região inteira ----
i = cpp.index("	// Emits one function body (locals + code). Returns false when the first op is not native.\n")
j = cpp.index("		// Locals: 5 x i32, 1 x i64, 4 x f32, then one i32 per cached slot.\n")
cpp = cpp[:i] + """	// Emits one function body (locals + code) for the region, entered at its first block. The blocks come in reverse postorder,
	// so most exits go forward: those are a br out of nested blocks. Exits back go around a loop, with a br_table if any of them
	// goes to another block than the first. Returns false when the first op is not native.
	bool Compile(const IRInst *arena, const std::vector<RegionBlock> &region, bool *pure) {
		region_ = &region;
		const int count = (int)region.size();
		edges_.assign(count, 0);
		snapshots_.assign(count, Snapshot());
		for (int b = 0; b < count; b++) {
			for (u32 k = region[b].offset; k < region[b].end; k++) {
				if (!IsConstExit(arena[k].op))
					continue;
				const int target = FindInRegion(arena[k].constant);
				if (target < 0)
					continue;
				edges_[target]++;
				if (target <= b) {
					loops_ = true;
					edges_[target]++;  // Never inherits registers.
					if (target > 0)
						table_ = true;
				}
			}
		}
		if (loops_) {
			e_.op(OP_LOOP); e_.u8(BT_VOID);
		}
		for (int b = table_ ? 0 : 1; b < count; b++) {
			e_.op(OP_BLOCK); e_.u8(BT_VOID);
		}
		if (table_) {
			state_ = L_C0 + numCached_++;
			localTypes_.push_back(T_I32);
			e_.get(state_);
			e_.op(OP_BR_TABLE); e_.uleb(count - 1);
			for (int b = 0; b < count; b++)
				e_.uleb(b);
		}

		bool isPure = true;
		uint32_t native = 0;
		uint32_t stores = 0;
		bool firstNative = false;
		for (current_ = 0; current_ < count; current_++) {
			if (current_ > 0 || table_)
				e_.op(OP_END);
			Restore(snapshots_[current_]);
			pcSet_ = false;
			endsWithExit_ = false;
			const uint32_t end = region[current_].end;
			uint32_t i = region[current_].offset;
			for (; i < end; i++) {
				const IRInst &inst = arena[i];
				if (IsStore(inst.op) && (!journal_ || ++stores > JOURNAL_MAX / 2))
					isPure = false;
				index_ = i;
				if (RunsThroughInterpreter(inst.op)) {
					RunOp();
					isPure = false;
				} else if (!Op(inst)) {
					break;
				}
				if (current_ == 0)
					firstNative = true;
				native++;
			}
			if (i < end || !endsWithExit_) {
				// Hand the rest of the block (or the fall-through) to the interpreter.
				Fallback(i);
				isPure = false;
				IRWasmJit::stats[1]++;
			}
			IRWasmJit::stats[6] += end - i;
		}
		IRWasmJit::stats[5] += native;
		if (loops_)
			e_.op(OP_END);
		e_.op(OP_UNREACHABLE);
		e_.op(OP_END);
		if (bad_)
			return false;

""" + cpp[j:]
cpp = rep(cpp, "		*pure = isPure;\n		return native > 0;\n", "		*pure = isPure;\n		return firstNative;\n")
cpp = rep(cpp, "	uint32_t index_ = 0;\n	bool ranOp_ = false;\n", """	uint32_t index_ = 0;

	// ---- Region ----
	// The register cache on the way into a block with a single way in, left by the block before it.
	struct Snapshot {
		bool valid = false;
		std::vector<std::pair<uint32_t, uint32_t>> locals;  // slot, local
		std::vector<bool> dirty;
	};
	const std::vector<RegionBlock> *region_ = nullptr;
	std::vector<int> edges_;  // ways into each block from inside the region
	std::vector<Snapshot> snapshots_;
	int current_ = 0;
	bool loops_ = false;
	bool table_ = false;
	uint32_t state_ = 0;
	bool pcSet_ = false;  // mips->pc is right for this block (exits inside the region don't store it)

	int FindInRegion(u32 addr) const {
		for (size_t i = 0; i < region_->size(); i++) {
			if ((*region_)[i].addr == addr)
				return (int)i;
		}
		return -1;
	}
	void Save(Snapshot &s) {
		s.valid = true;
		s.locals.clear();
		s.dirty.clear();
		for (uint32_t slot : cached_) {
			s.locals.push_back({ slot, local_[slot] });
			s.dirty.push_back(dirty_[slot]);
		}
	}
	void Restore(const Snapshot &s) {
		ClearCache();
		for (size_t i = 0; i < s.locals.size(); i++) {
			const uint32_t slot = s.locals[i].first;
			local_[slot] = s.locals[i].second;
			dirty_[slot] = s.dirty[i];
			cached_.push_back(slot);
		}
	}
	void ClearCache() {
		for (uint32_t slot : cached_) {
			local_[slot] = 0;
			dirty_[slot] = false;
		}
		cached_.clear();
	}
	// Before anything that may look at mips->pc: the block's address, unless the block has set it.
	void NeedPC() {
		if (pcSet_ || branchDepth_ > 0)
			return;
		pcSet_ = true;
		e_.i32c((*region_)[current_].addr);
		put(S_PC);
	}
	// Leave for a block of the region, if downcount lasts and it hasn't been invalidated.
	void exitInside(u32 target, int block) {
		const bool inherits = edges_[block] == 1;
		if (!inherits)
			Flush();
		get(S_DOWNCOUNT); e_.i32c(0); e_.op(OP_I32_GE_S);
		e_.i32c(0); e_.mem(OP_I32_LOAD, 2, (uint32_t)(uintptr_t)space_.GetBlockShadowEntry(target));
		e_.i32c((*region_)[block].offset); e_.op(OP_I32_EQ);
		e_.op(OP_I32_AND);
		if (journal_) {
			e_.i32c(journal_); e_.mem(OP_I32_LOAD, 2, 0); e_.i32c(JOURNAL_MAX / 2); e_.op(OP_I32_LT_U);
			e_.op(OP_I32_AND);
		}
		If();
		if (block > current_) {
			e_.op(OP_BR); e_.uleb(block - current_ - 1 + branchDepth_);
		} else {
			if (table_) {
				e_.i32c(block); e_.set(state_);
			}
			e_.op(OP_BR); e_.uleb((int)region_->size() - 1 - current_ + branchDepth_);
		}
		End();
		if (inherits) {
			Save(snapshots_[block]);
			Flush();
		}
		e_.i32c(target); e_.op(OP_RETURN);
	}

""")
cpp = rep(cpp, """	void exitTo(u32 target) {
		Flush();
""", """	void exitTo(u32 target) {
		const int block = FindInRegion(target);
		if (block >= 0) {
			exitInside(target, block);
			return;
		}
		Flush();
""")
cpp = rep(cpp, """		endsWithExit_ = false;
		Flush();
		for (uint32_t slot : cached_) {
			local_[slot] = 0;
			dirty_[slot] = false;
		}
		cached_.clear();
""", """		endsWithExit_ = false;
		NeedPC();
		Flush();
		ClearCache();
""")
cpp = rep(cpp, "	void Fallback(uint32_t index) {\n		Flush();\n", "	void Fallback(uint32_t index) {\n		NeedPC();\n		Flush();\n")
cpp = rep(cpp, "case IROp::SetPC: get(SR(inst.src1)); put(S_PC); return true;", "case IROp::SetPC: get(SR(inst.src1)); put(S_PC); pcSet_ = true; return true;")
cpp = rep(cpp, "case IROp::SetPCConst: e_.i32c(inst.constant); put(S_PC); return true;", "case IROp::SetPCConst: e_.i32c(inst.constant); put(S_PC); pcSet_ = true; return true;")

# ---- Escolha dos blocos ----
cpp = rep(cpp, "void IRWasmJit::ClearEntries() {\n", """int IRWasmJit::regionBlocks = 12;
int IRWasmJit::regionOps = 300;

// The hot blocks reachable from the one at offset by fixed exits, nearest first up to the limits, in reverse postorder.
static void BuildRegion(std::vector<RegionBlock> &region, JitBlockTable &blocks, const Memory::AddressSpace &space, const IRInst *arena, const int32_t *entries, u32 offset) {
	std::vector<RegionBlock> found;
	std::unordered_map<u32, int> byAddr;
	std::vector<std::vector<int>> next;
	int ops = 0;
	auto add = [&](u32 off) -> bool {
		const JitBlock *block = blocks.GetBlock(blocks.FindByEntry((int)off));
		if (!block || !block->IsValid())
			return false;
		const int size = (int)block->GetNumIRInstructions();
		const u32 addr = block->GetOriginalStart();
		if (!found.empty() && ((int)found.size() >= IRWasmJit::regionBlocks || ops + size > IRWasmJit::regionOps))
			return false;
		ops += size;
		byAddr[addr] = (int)found.size();
		found.push_back({ off, off + (u32)size, addr });
		return true;
	};
	region.clear();
	if (!add(offset))
		return;
	for (size_t b = 0; b < found.size(); b++) {
		next.emplace_back();
		for (u32 k = found[b].offset; k < found[b].end; k++) {
			if (!IsConstExit(arena[k].op) || !space.IsValid4AlignedAddress(arena[k].constant))
				continue;
			const u32 target = arena[k].constant;
			auto it = byAddr.find(target);
			if (it == byAddr.end()) {
				const u32 off = *space.GetBlockShadowEntry(target);
				if (off <= Memory::BLOCK_SHADOW_HOOK_NO_JIT || off >= IRWasmJit::ENTRIES)
					continue;
				const int32_t heat = entries[off];
				if (heat <= 0 && heat > -IRWasmJit::threshold / 4)
					continue;
				if (!add(off))
					continue;
				it = byAddr.find(target);
				if (it == byAddr.end())
					continue;
			}
			next[b].push_back(it->second);
		}
	}
	std::vector<int> order, state(found.size(), 0);
	std::function<void(int)> visit = [&](int b) {
		state[b] = 1;
		// The last exit is the fall-through: visited first, so it ends up right after what comes out of the others.
		for (size_t k = next[b].size(); k-- > 0;) {
			if (!state[next[b][k]])
				visit(next[b][k]);
		}
		order.push_back(b);
	};
	visit(0);
	for (size_t k = order.size(); k-- > 0;)
		region.push_back(found[order[k]]);
}

void IRWasmJit::ClearEntries() {
	inside_.clear();
""")
cpp = rep(cpp, "	struct Item { u32 offset, end; int slot; uint8_t pure; };\n", "	struct Item { u32 offset; std::vector<RegionBlock> region; int slot; uint8_t pure; };\n")
i = cpp.index("		int blockNum = blocks.FindByEntry((int)offset);\n		const JitBlock *block = blocks.GetBlock(blockNum);\n		if (!block || !block->IsValid())\n			continue;\n		items.push_back(")
j = cpp.index("	}\n	pending_.clear();\n\n	// Pass 1", i)
cpp = cpp[:i] + """		// Already part of a region: it only gets a function of its own if it keeps being entered from outside.
		if (inside_.erase(offset)) {
			entries_[offset] = 0;
			continue;
		}
		Item item{ offset, {}, 0, 0 };
		BuildRegion(item.region, blocks, space, arena, entries_, offset);
		if (item.region.empty())
			continue;
		for (size_t b = 1; b < item.region.size(); b++) {
			if (entries_[item.region[b].offset] <= 0)
				inside_.insert(item.region[b].offset);
		}
		items.push_back(std::move(item));
""" + cpp[j:]
cpp = rep(cpp, "	for (const Item &it : items) {\n", "	for (Item &it : items) {\n")
cpp = rep(cpp, """		if (bc.Compile(arena, it.offset, it.end, &isPure))
			ok.push_back(it);
""", """		if (bc.Compile(arena, it.region, &isPure)) {
			ok.push_back(it);
			continue;
		}
		// A block of it has an op nothing here can express: alone, then.
		it.region.resize(1);
		Emitter fn1;
		BlockCompiler bc1(fn1, space, memBase, interpIdx, journal, 0);
		if (bc1.Compile(arena, it.region, &isPure))
			ok.push_back(it);
""")
cpp = rep(cpp, "		bc.Compile(arena, it.offset, it.end, &isPure);\n", "		bc.Compile(arena, it.region, &isPure);\n		regionTotal += (int)it.region.size();\n")
cpp = rep(cpp, "int IRWasmJit::threshold = 50;\n", "int IRWasmJit::threshold = 50;\nint IRWasmJit::regionTotal = 0;\nint IRWasmJit::codeBytes = 0;\n")
cpp = rep(cpp, "	stats[0] += n;\n", "	stats[0] += n;\n	codeBytes += (int)code.b.size();\n")

# ---- Verificação: o interpretador roda bloco a bloco até o mesmo ponto ----
i = cpp.index("	// The interpreter path of the dispatcher: the block's first Downcount in C, then IRInterpret.\n")
j = cpp.index("	stats[3]++;\n", i)
cpp = cpp[:i] + """	// The interpreter's way through the same blocks, one at a time, until it's where the region stopped.
	const u32 S_DC = (u32)offsetof(MIPSState, downcount) / 4, S_PC4 = (u32)offsetof(MIPSState, pc) / 4;
	u32 pcInterp = 0;
	for (int step = 0; step < 100000; step++) {
		pcInterp = IRInterpret(mips, start);
		if (mips->downcount <= (int)((const u32 *)afterJit)[S_DC])
			break;
		const u32 off = mips->space->IsValid4AlignedAddress(pcInterp) ? *mips->space->GetBlockShadowEntry(pcInterp) : 0;
		if (off <= Memory::BLOCK_SHADOW_HOOK_NO_JIT)
			break;
		mips->pc = pcInterp;
		start = arena + off;
	}
	// Exits inside a region don't store the pc, and the dispatcher is about to.
	((u32 *)afterJit)[S_PC4] = mips->pc;
""" + cpp[j:]
cpp = rep(cpp, 'extern "C" EMSCRIPTEN_KEEPALIVE void emuflow_wasmjit_threshold(int t)', """extern "C" EMSCRIPTEN_KEEPALIVE void emuflow_wasmjit_region(int blocks, int ops) {
	MIPSComp::IRWasmJit::regionBlocks = blocks;
	MIPSComp::IRWasmJit::regionOps = ops;
}
extern "C" EMSCRIPTEN_KEEPALIVE int emuflow_wasmjit_region_stat(int i) { return i == 0 ? MIPSComp::IRWasmJit::regionTotal : MIPSComp::IRWasmJit::codeBytes; }
extern "C" EMSCRIPTEN_KEEPALIVE void emuflow_wasmjit_threshold(int t)""")
open(p, "w", encoding="utf8", newline="\n").write(cpp)

p = P + "Core/MIPS/IR/IRWasmJit.h"
h = open(p, encoding="utf8").read()
h = rep(h, "	static int threshold;\n", "	static int threshold;\n	static int regionBlocks, regionOps;  // limits of a region\n	static int regionTotal, codeBytes;   // blocks in the regions compiled, bytes of wasm\n")
h = rep(h, "#include <vector>\n", "#include <unordered_set>\n#include <vector>\n")
h = rep(h, "	std::vector<u32> pending_; ", "	std::unordered_set<u32> inside_;   // arena offsets compiled as part of another block's region, not on their own\n	std::vector<u32> pending_; ")
open(p, "w", encoding="utf8", newline="\n").write(h)
print("regioes ok")
