# Core de PSP do EmuFlow

Receita do core de PSP usado no [EmuFlow](https://emuflow.com.br): o [PPSSPP](https://github.com/hrydgard/ppsspp) oficial, com os patches desta pasta, ligado ao [RetroArch do EmulatorJS](https://github.com/EmulatorJS/RetroArch). O código é publicado para cumprir a licença do PPSSPP (GPL-2.0 ou posterior, em `LICENSE.TXT`). Os patches seguem a mesma licença.

## O que muda em relação ao oficial

| Patch | O que faz |
|---|---|
| `patches/emuflow.patch` | Tudo o que o EmuFlow muda no PPSSPP (lista abaixo) |
| `patches/aemu-postoffice-peek.patch` | `MSG_PEEK`, que o Emscripten ignora |
| `patches/retroarch-audio-suave.patch` | Controle da taxa de áudio com o tom suavizado (RetroArch) |

O `emuflow.patch` reúne:

- **JIT para o navegador** (`Core/MIPS/IR/IRWasmJit.cpp`): traduz o código do PSP para WebAssembly durante o jogo. Veja `jit/README.md`.
- **Disco lido sob demanda** e espera ativa no relógio resolvida.
- **Ad hoc por relay local**, sem DNS nem tabela de rotas.
- **Memory Stick de 9 GB:** com 16 GB, jogos antigos veem 0 livre.
- **A thread do navegador não espera o quadro do PSP**, e o último quadro continua na tela.
- **Pulo de quadros automático corrigido:** o jogo atrasado não perde mais tempo esperando.
- **Menos atraso nos controles:** a imagem é entregue antes da espera pela hora do quadro, e `Module._emuflow_input_now()` leva o botão ao core sem esperar o quadro da página.
- **Contadores** em `Module._emuflow_ppsspp_stat(n)`.

`patches/antigos/` guarda os patches separados que valiam para a base anterior. `versions.env` fixa os commits usados.

## Como compilar

Precisa de Docker, com a imagem do `Dockerfile` e o volume `emuflow-ppsspp-work`:

```bash
docker build -t emuflow-ppsspp-build .
./run.sh fetch.sh
./run.sh clean-core.sh
./run.sh build-core.sh
CHEEVOS_DIR=<pasta rcheevos de emuflow-link-cores> ./run.sh link.sh <nome> minasync jit cheevos
./run.sh assets.sh <nome>
```

O resultado fica em `out/<nome>/`. **O core do site usa as três opções:**

- `minasync`: sem ela, o core funciona, mas fica mais lento.
- `jit`: sem ela, a tabela de funções não cresce, e o JIT não consegue instalar o código que gera.
- `cheevos`: conquistas ao vivo do RetroAchievements (a ponte `ejs_cheevos.c` é a de `emuflow-link-cores/rcheevos`). O PPSSPP também traz um rcheevos, de outra versão; o `link.sh` renomeia os símbolos do lado do RetroArch para os dois não se misturarem.

Core e assets andam juntos: publique sempre os dois da mesma compilação.

O `clean-core.sh` é necessário quando um patch muda cabeçalhos: o Makefile não os acompanha, e objetos velhos geram erros de assinatura no navegador.

Os `variant-*.sh` são da base anterior e não rodam mais sobre esta.
