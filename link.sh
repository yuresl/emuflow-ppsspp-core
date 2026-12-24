#!/bin/bash
# Etapa 2: liga o .bc no RetroArch do EmulatorJS e empacota ppsspp-thread-wasm.data em /out/<nome>.
# Uso: link.sh <nome> [profiling] [minasync] [jit] [cheevos]
#   profiling: mantém os nomes das funções no wasm (o código é o mesmo), para perfilar.
#   minasync:  Asyncify só no laço principal (MIN_ASYNC), em vez de em quase todo o wasm.
#   cheevos:   conquistas ao vivo do RetroAchievements (ponte ejs_cheevos.c de emuflow-link-cores/rcheevos,
#              montada em /cheevos).
set -euo pipefail
NAME=$1; shift
PROFILING=0; JIT=0; CHEEVOS=0; EJS_ASYNC=1; EXTRA_MAKE=""
for opt in "$@"; do
  case "$opt" in
    profiling) PROFILING=1 ;;
    jit) JIT=1 ;;
    cheevos) CHEEVOS=1 ;;
    minasync) EJS_ASYNC=0; EXTRA_MAKE="$EXTRA_MAKE MIN_ASYNC=1" ;;
    *) echo "opção desconhecida: $opt"; exit 1 ;;
  esac
done

cd /work/RetroArch
git checkout -q -- Makefile.emulatorjs emulatorjs/build-emulatorjs.sh audio/audio_driver.c runloop.c
# Controle de taxa do áudio com o tom suavizado.
tr -d '\r' < /src/patches/retroarch-audio-suave.patch | git apply
if [ "$CHEEVOS" = 1 ]; then
  [ -f /cheevos/retroarch-cheevos.sh ] || { echo "cheevos: monte a pasta rcheevos em /cheevos"; exit 1; }
  tr -d '\r' < /cheevos/retroarch-cheevos.sh > /tmp/retroarch-cheevos.sh
  bash /tmp/retroarch-cheevos.sh /work/RetroArch /cheevos
  # O PPSSPP traz o próprio rcheevos (12.5), e a ponte usa o do RetroArch (12.1). Os nomes que se repetem ganham
  # um prefixo do lado do RetroArch, para cada um ficar com a sua versão.
  find /work/ppsspp/ext/rcheevos -name '*.o' -print0 | xargs -0 /emsdk/upstream/bin/llvm-nm --defined-only --extern-only 2>/dev/null \
    | awk 'NF == 3 && $3 ~ /^[A-Za-z_][A-Za-z0-9_]*$/ { print "#define " $3 " ejs_ra_" $3 }' | sort -u > /tmp/rc_rename.h
  [ -s /tmp/rc_rename.h ] || { echo "cheevos: sem os objetos do rcheevos do PPSSPP (rode build-core.sh)"; exit 1; }
  sed -i 's#-DRC_NO_THREADS#-DRC_NO_THREADS -include /tmp/rc_rename.h#' Makefile.emulatorjs
fi
rm -rf ffmpeg emulatorjs/*.bc
cp -r /work/ppsspp/libretro/emscripten/build ffmpeg
cp /work/ppsspp/libretro/emscripten/build/*.bc emulatorjs/

# O script fixa ASYNC para o ppsspp; aqui vira variável, e o Makefile aceita flags extras de ligação.
sed -i 's/^\( *\)async=1$/\1async=${EJS_ASYNC:-1}/' emulatorjs/build-emulatorjs.sh
printf '\nLDFLAGS += $(EXTRA_LDFLAGS)\n' >> Makefile.emulatorjs
# Desde o merge do PPSSPP oficial o FFmpeg vem dentro do .bc.
sed -i '/additional_libs = ffmpeg/d' Makefile.emulatorjs

EXTRA_LDFLAGS=""
# A tabela de funções cresce: o JIT (jit/, fora do core publicado) instala nela as funções que gera.
[ "$JIT" = 1 ] && EXTRA_LDFLAGS="-sALLOW_TABLE_GROWTH=1"
[ "$PROFILING" = 1 ] && EXTRA_LDFLAGS="$EXTRA_LDFLAGS --profiling-funcs"

rm -f EmulatorJS/data/cores/ppsspp-thread-wasm.data ../EmulatorJS/data/cores/ppsspp-thread-wasm.data
(cd emulatorjs && EJS_CHEEVOS=$([ "$CHEEVOS" = 1 ] && echo 1) EJS_ASYNC=$EJS_ASYNC EXTRA_LDFLAGS="$EXTRA_LDFLAGS" MAKEFLAGS="$EXTRA_MAKE" emmake bash ./build-emulatorjs.sh --clean --threads)

DATA=/work/EmulatorJS/data/cores/ppsspp-thread-wasm.data
[ -f "$DATA" ] || DATA=/work/RetroArch/EmulatorJS/data/cores/ppsspp-thread-wasm.data

OUT=/out/$NAME
mkdir -p "$OUT"
rm -f "$OUT/ppsspp-thread-wasm.data"
cp "$DATA" "$OUT/ppsspp-thread-wasm.data"

META=$(mktemp -d)
cp /work/ppsspp/LICENSE.TXT "$META/license.txt"
cat > "$META/core.json" <<'EOF'
{"name":"ppsspp","extensions":["elf","iso","cso","prx","pbp"],"options":{"defaultWebGL2":true,"requireThreads":true},"save":false,"license":"LICENSE.TXT","repo":"https://github.com/EmulatorJS/ppsspp"}
EOF
printf '{\n    "minimumEJSVersion": "4.3.0",\n    "version": "2.0.3"\n}\n' > "$META/build.json"
(cd "$META" && 7z a -bd -t7z "$OUT/ppsspp-thread-wasm.data" core.json license.txt build.json > /dev/null)
rm -rf "$META"

{
  git -C /work/ppsspp log -1 --format='ppsspp %H'
  git -C /work/RetroArch log -1 --format='retroarch %H'
  echo "emscripten $(emcc --version | head -1)"
  echo "opcoes $*"
} > "$OUT/versions.txt"
ls -la "$OUT"
sha256sum "$OUT/ppsspp-thread-wasm.data"
