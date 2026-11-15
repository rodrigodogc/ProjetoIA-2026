# Coletor de vibração (PC, porta COM)

Programa para Windows que lê o sensor (ESP32-C3 + LSM6DS3) pela **porta serial USB**, mostra forma de onda e espectro
em tempo real, grava e salva `<id>.npy` + `<id>.json` em disco. Opcionalmente também envia para uma pasta do Google Drive.
Roda como **um único `coletor.exe`** (~10 MB, sem instalar nada) numa janela própria.

## Usar

1. Ligue o sensor na USB. O Windows cria uma porta COM (o programa acha sozinho a placa ESP32; o botão **Porta** troca).
2. Abra `coletor.exe`. A pílula do topo mostra `esp32c3-lsm6ds3 · COM3` quando há dados.
3. Preencha **Classe**, **Velocidade**, **Sessão** e clique em **Gravar**. Ao terminar, o `.npy` e o `.json` são salvos
   em **`data\recordings\`** ao lado do `coletor.exe` (botão **Abrir pasta**). Desmarque *Salvar em disco ao terminar*
   para só guardar na lista e salvar depois pelos botões `.npy`/`.json` de cada linha.

Se a janela mostrar *"Sem conexão com o coletor"*, o programa foi fechado. *"Porta em uso por outro programa"*: feche
o monitor serial do PlatformIO/Arduino, que segura a COM.

Fechar a janela encerra tudo. Dados do navegador embutido (Drive, fila, formulário) ficam em
`%LOCALAPPDATA%\ColetorVibracao`.

### Executar sem o exe

```
run.bat                       # cria .venv, instala pyserial + pywebview e abre a janela
run.bat --demo                # sensor simulado (1000 rpm), sem hardware
run.bat --navegador           # abre no navegador em vez da janela própria
run.bat --servidor            # só o servidor local (http://127.0.0.1:8765), para desenvolvimento
run.bat --porta COM5 --dados D:\coleta
```

Opções: `--porta` (padrão: detecta o ESP32), `--dados` (pasta base; grava em `<dados>\recordings`; também vale a variável
`COLLECTOR_DATA`), `--http` (porta HTTP local, padrão 8765).

### Gerar o exe

`build.bat` cria `dist\coletor.exe` (PyInstaller, um arquivo, sem console, bytecode otimizado, sem UPX, módulos não usados
excluídos). A janela usa o **WebView2** do Windows 11 (já vem instalado), então não leva um Chromium junto.

## Como funciona

```
ESP32-C3 --USB/COM--> coletor.py --WebSocket 127.0.0.1:8765/ws--> página (ui/) 
                          |                                         FFT, gravação, .npy/.json, Drive
                          +-- HTTP: serve ui/, /api/portas, /api/porta, /api/salvar, /api/abrir
```

- `coletor.py` (arquivo único): leitor da serial com ressincronização, servidor HTTP/WebSocket de biblioteca padrão,
  janela (`pywebview`). Reabre a porta sozinho se o cabo sair e volta; DTR/RTS ficam desligados para a placa não reiniciar.
- `ui/`: a mesma interface que antes rodava dentro do ESP (forma de onda, espectro, gravação no navegador, lista, Drive).
  Mudou só a origem dos dados (WebSocket do coletor local), o botão **Porta** no lugar de **Rede** e o salvamento em disco.
- A porta HTTP é **fixa (8765)**: o navegador guarda dados por endereço (inclusive a porta), então mudar a porta
  esconde a fila do Drive e a senha. Se a 8765 estiver ocupada por outro programa, o coletor usa a próxima e avisa.
- Só aceita pedidos de `127.0.0.1`/`localhost`; os POST exigem o cabeçalho `X-Coletor` (um site aberto no seu navegador
  não consegue gravar arquivos por ele).

### Protocolo do sensor (serial)

Quadro binário: `A5 5A | seq u16 | count u8 | crc8 | count × (int16 x,y,z)`, little-endian; `crc8` (polinômio 0x07) cobre
`seq`, `count` e as amostras. O firmware manda quadros de 64 amostras (~26 por segundo). Quadro com CRC errado ou lixo
no meio é descartado até o próximo `A5 5A` válido. Linhas de texto começam com `#`: `#HELLO {json}` (fs, escala, faixa) e
`#ERRO ...`. O programa envia `?` para pedir o `#HELLO`.

Perda de quadro = salto no `seq`: o firmware descarta o quadro inteiro (e conta o `seq`) se o PC não estiver lendo, então a
perda aparece como "N perdidos" e fica registrada nos `gaps` da gravação.

### Arquivos gravados

`<id>.npy`: int16 little-endian, formato `(n_amostras, 3)` = x, y, z; `g = valor × lsb_g`.
`<id>.json`: `id, label, speed, session, notes, started_at, device, fw, fs, lsb_g, range_g, axes, target_duration_s, trim_s,
format, n_samples, duration_s, stopped_by, lost_packets, gaps, clipped, issues, quality`. `id` =
`<classe>_<velocidade>_s<sessão>_<data>-<hora>`. `quality` é `ok` ou `warn` (perda de pacotes, saturação, gravação
interrompida, poucos dados úteis). Mesmo formato lido por `analysis/vibfeatures.py`.

## Google Drive (opcional)

Envio automático das gravações para uma pasta do Drive via Google Apps Script: [`drive/LEIA-ME.md`](drive/LEIA-ME.md) e
[`drive/Code.gs`](drive/Code.gs). O botão **Drive** guarda URL e senha; sem internet a gravação fica numa fila e sobe depois.

## Testado

Com o sensor real (COM3), janela `pywebview` e `coletor.exe` gerado: 386 quadros em 15 s, 0 perdidos, ~1660 Hz; gravação
de 8 s salva em disco e lida com NumPy (`(13328, 3)` int16); formulário, lista e senha do Drive lembrados ao reabrir;
troca de porta; gravação interrompida pela perda do sensor salva com aviso (`interrompida: sensor desconectou`).
Não testado: cabo desconectado fisicamente (simulado trocando para uma porta inexistente), upload real ao Drive.
