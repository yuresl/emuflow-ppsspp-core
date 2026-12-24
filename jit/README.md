# JIT de IR para WebAssembly

O JIT **está no core publicado**. O código final fica em `patches/emuflow.patch` (`Core/MIPS/IR/IRWasmJit.cpp` e `.h`).
Os scripts desta pasta são o histórico de como ele foi montado e não fazem parte da compilação.

A base é o `IRWasmJit` de [xandps/ppsspp-wasm](https://github.com/xandps/ppsspp-wasm) (GPL, commit `aa60f45`). Na primeira
tentativa ele perdeu do interpretador (decisão D100 da documentação do EmuFlow). O que mudou desde então:

- `port_mobile.py`: arredondamento, seno, cosseno, raiz inversa e mín/máx viram WebAssembly, e os registradores de ponto
  flutuante ficam em locais `f32`.
- `port_region.py`: blocos quentes e ligados entre si são compilados juntos, numa função só.
- `port_bounds.py`: **o ganho decisivo no celular.** No Android, o Chrome compara cada acesso à memória com o tamanho dela.
  Os módulos gerados passam a declarar o tamanho atual como mínimo e a usar endereços fixos para o estado da CPU, e o
  navegador dispensa a conferência. No Mi 9, uma gravação cai de 0,90 ns para 0,28 ns.
- `port_new_ops.py`: operações que entraram no PPSSPP oficial depois do porte.
- `port.py`, `port_opt.py`: o porte original. `port_rtc.py`, `port_remote.py`: espera ativa e disco sob demanda.

Descartado com medição: chamadas em cauda (`return_call`) e o tamanho das regiões (1, 12 ou 24 blocos dão o mesmo).

Controles no console do navegador:

- `Module._emuflow_wasmjit_mode(0|1|2|3)`: interpretador, JIT, JIT conferido contra o interpretador, JIT sem encadeamento.
- `_emuflow_wasmjit_region(blocos, operações)`: tamanho das regiões.
- `_emuflow_wasmjit_native(máscara)`: liga cada grupo de operações nativas.
- `_emuflow_wasmjit_stat(i)`: contadores.
