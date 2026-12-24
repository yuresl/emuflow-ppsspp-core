#!/bin/bash
# Baixa os fontes nos commits de versions.env e aplica o patch do EmuFlow, dentro do volume /work.
set -euo pipefail
tr -d '\r' < /src/versions.env > /tmp/v.env; . /tmp/v.env
cd /work
[ -d ppsspp/.git ] || git clone --filter=blob:none "$PPSSPP_REPO" ppsspp
git -C ppsspp fetch -q origin
git -C ppsspp checkout -q -f "$PPSSPP_COMMIT"
# Sobras de um build anterior (arquivos novos dos patches) fariam os patches falharem.
git -C ppsspp clean -qfd
git -C ppsspp submodule update --init --recursive --force --depth 1 --jobs 8
# Tudo o que o EmuFlow muda no PPSSPP, inclusive o JIT de IR para WebAssembly (Core/MIPS/IR/IRWasmJit.*). Ver README.md.
git -C ppsspp apply /src/patches/emuflow.patch
# MSG_PEEK, que o Emscripten não tem (fica num submódulo, por isso é um patch à parte).
git -C ppsspp/ext/aemu_postoffice apply /src/patches/aemu-postoffice-peek.patch
[ -d RetroArch/.git ] || git clone --filter=blob:none -b "$RETROARCH_BRANCH" "$RETROARCH_REPO" RetroArch
git -C RetroArch fetch -q origin
git -C RetroArch checkout -q "$RETROARCH_COMMIT"
mkdir -p RetroArch/EmulatorJS/data/cores
git -C ppsspp log -1 --format='ppsspp %h %cI %s'
git -C RetroArch log -1 --format='retroarch %h %cI %s'
