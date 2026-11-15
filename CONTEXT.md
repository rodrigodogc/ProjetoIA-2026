# Contexto do projeto

Projeto final da disciplina de IA: **detector de falhas em eixo de motor** por vibração (acelerômetro de 3 eixos).
Deve ser simples, mas "impactante". Idioma da conversa e das interfaces: português (pt-BR).
Última atualização: 03/11/2026.

> **Estratégia atual (mudou em nov/2026):** **não é mais TinyML.** O ESP32-C3 + LSM6DS3 são só um **sensor de
> vibração**; os modelos de ML rodam em **Python no Windows**. **Mudança de 03/11/2026: o Wi-Fi foi abandonado** (o ruído
> eletromagnético do motor derrubava a conexão do ESP o tempo todo); a coleta é por **cabo USB / porta COM** para o
> `collector/`, que virou um programa Windows (`coletor.exe` único, janela própria com a interface web). Como **ainda não
> existe motor** (a coleta real é na bancada, roteiro em `COLETA.md`), há um **simulador de vibração** e uma pasta de **análise em
> Jupyter**. Tudo que era TinyML (int8, TFLM, `firmware/infer/`) foi abandonado.

## Entrega (enunciado: UFPE, DEE, Inteligência Artificial, Prof. Jeydson Lopes da Silva, Projeto Final 2026.2)

- Aplicação prática com as **ferramentas de IA vistas na disciplina** (o enunciado não lista quais; confirmar com o professor/ementa que classificadores como Random Forest/SVM/MLP se encaixam).
- **Relatório em forma de artigo** (template do professor em anexo, não está na pasta) com: Introdução (problema, conceitos, alternativas, proposta, justificativas), Metodologia, Apresentação dos Resultados, Análise dos resultados (pontos positivos/negativos, vantagens/desvantagens, **o que não foi feito**), Considerações Finais, Referências (ABNT completas).
- **Vídeo** de apresentação (seminário) cobrindo os mesmos tópicos. Critérios: qualidade e clareza da apresentação, texto + referências, conhecimento do assunto.
- Implicação: os resultados sobre dados **simulados** precisam ser declarados como tal no artigo; coletar dados reais com o motor fortalece muito a seção de resultados. O notebook já segue a ordem do artigo e documenta limitações.

## Hardware e ambiente

- **Sensor:** ESP32-C3 + **LSM6DS3** (I2C), só acelerômetro, 1,66 kHz, ±4 g. (O WROOM existe mas não é usado.) A Orange Pi Zero 3 (1 GB) não tem papel agora; poderia ser gateway/dashboard no futuro.
- **PC:** Windows 11, usuário `rodri`, Python 3.12.10. PlatformIO está instalado (extensão do VS Code, em `~/.platformio/penv/Scripts/pio.exe`).
- **Armadilhas do ambiente:**
  - A porta 8000 é do Docker; o coletor usa **8765**. **O usuário também roda o coletor nessa porta**: ao testar, use outra (`COLLECTOR_PORT=8799`) e outra pasta (`COLLECTOR_DATA`), senão o teste cai na instância dele (já aconteceu uma vez; ver "Incidentes").
  - `localhost` pode levar ~2 s no Windows; use `127.0.0.1`.
  - `Set-Content` do PowerShell 5.1 sem `-Encoding utf8` corrompe acentos. Processos iniciados em segundo plano pelo venv deixam o filho órfão (usar `run_in_background` com término próprio, p. ex. `os._exit` por timer).
  - `pip` escreve avisos no stderr; o PowerShell os trata como erro (ignorar).

## Estrutura

```
Projeto_IA/
├─ README.md / COLETA.md       visão geral do projeto e roteiro de coleta em bancada (só bancada)
├─ CONTEXT.md                  este arquivo
├─ Projeto IA 2026.2.pdf       enunciado da disciplina (lido em 01/11/2026; resumo na seção "Entrega")
├─ collector/                  coletor Windows: lê a COM, janela pywebview, gera coletor.exe — testado com o sensor real
├─ firmware/collect/           firmware do sensor: LSM6DS3 -> quadros binários na serial USB — testado em hardware
├─ simulator/                  simulador de motor com GUI + gerador de dataset (motorsim/) e simulador_real.py (calibrado com coletas/) — testado
├─ analysis/                   análise e classificação em Jupyter — executada sobre dados simulados
├─ inferidor/                  app com janela que mostra a falha ao vivo (servidor do sensor) — testado com o simulador
└─ coletas/                    gravações REAIS de 11/11/2026 (8 × 90 s) + analise_real.ipynb + models/modelo_real.joblib
```

**Regra do usuário: cada aplicação (coletor, simulador, inferidor) é 100 % standalone**: pasta própria, `run.bat`, `.venv` e `requirements.txt` próprios, sem importar código das outras. O que é compartilhado é cópia (ex.: as features do inferidor), nunca import.

### `collector/`

**Reescrito em 03/11/2026** (o FastAPI antigo foi removido; está no git). Programa Windows em **um arquivo Python** (`coletor.py`) + `ui/` (HTML/JS/CSS) + `drive/` (Apps Script). Detalhes e protocolo em `collector/README.md`.

- Fluxo: **serial (COM, pyserial) -> `coletor.py` -> WebSocket local `127.0.0.1:8765/ws` -> página**. A página (a mesma interface que rodou dentro do ESP) faz FFT/espectro, contagem de perdas por salto de `seq`, gravação, `.npy` (v1.0 int16 `(n,3)`) + `.json`, lista, Google Drive. O Python decodifica quadros (CRC8, ressincroniza), repassa, e salva em disco o que a página mandar (`POST /api/salvar`).
- Janela própria com **pywebview** (WebView2 do Windows 11, não leva Chromium) com `private_mode=False` e `storage_path` em `%LOCALAPPDATA%\ColetorVibracao` (sem isso o localStorage/IndexedDB do Drive, formulário e fila se perderiam a cada execução). **A porta HTTP é fixa (8765)** porque o armazenamento do navegador é por origem; se ocupada, tenta as 9 seguintes e avisa. Se pywebview faltar, cai no navegador.
- **Salvar em disco**: ao terminar cada gravação (e nos botões `.npy`/`.json`), a página faz POST para `/api/salvar?nome=...` e o arquivo vai para `data/recordings/` ao lado do exe (ou do `coletor.py`; `--dados`/`COLLECTOR_DATA` mudam). Opção *Salvar em disco ao terminar* (padrão ligada, decisão minha pela rotina de bancada: com 20 gravações seria tedioso clicar em cada). Nada é baixado pelo navegador. Gravação interrompida por perda do sensor também é salva, com `issues`. Coluna **Disco** na lista.
- Seleção de porta: automática (VID Espressif 0x303A, depois qualquer USB) ou escolhida no botão **Porta** (salva em `config.json`). Reabre sozinho se o cabo sair/voltar; `DTR/RTS=False` antes de abrir (senão a placa reinicia). Descarta os ~10 primeiros quadros após abrir (buffer velho de 4 KB da USB do ESP). Estados enviados à página: `status` (`ok | aguardando | sem_porta | erro` + aviso) e `hello`.
- Segurança local: só `Host`/`Origin` `127.0.0.1`/`localhost`; POST exige cabeçalho `X-Coletor: 1`; nome de arquivo validado (`[A-Za-z0-9._-]+.(npy|json)`); corpo sempre lido (senão quebra a conexão keep-alive).
- Modos: `--demo` (sensor simulado 1000 rpm), `--navegador`, `--servidor` (dev), `--porta`, `--dados`, `--http`.
- **Build**: `collector/build.bat` -> `dist/coletor.exe` (**~10,2 MB**, PyInstaller onefile, `--noconsole --optimize 2`, exclui tkinter/unittest/pydoc/numpy/Qt/etc., sem UPX). Armadilha: `--exclude-module distutils` quebra o PyInstaller (hook de alias). Venv próprio em `collector/.venv` (pyserial, pywebview; pythonnet 3.2.1 entra por dependência).
- **Testado com o sensor real** (COM3): 386 quadros/15 s, 0 perdidos, ~1660 Hz pelo WebSocket; janela pywebview e `coletor.exe` dirigidos por **CDP** (`WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=--remote-debugging-port=9333` + Node): pílula, porta, gravação de 8 s salva e lida com NumPy, reabertura lembra Drive/formulário/lista, troca para porta inexistente mostra "COM9 não encontrada" e volta, gravação interrompida salva com aviso. **Não testado:** cabo físico solto (simulado trocando de porta), upload real ao Drive. Ao testar, cuidado: `Get-CimInstance ... -match 'coletor.py'` no PowerShell casa com o próprio comando e mata a sessão; mate por PID.
- Os dados antigos do coletor continuam em `collector/data/` (ignorada pelo git): pastas `teste_rapido_45x20s/` e `completa_75x60s/` (simulados em tempo real), `recordings/` vazia para as coletas reais. `data/config.json` é do coletor antigo (sem uso).

### `firmware/collect/`

**Reescrito em 03/11/2026 para serial USB** (compilado, gravado e testado na COM3; PlatformIO em `~/.platformio/penv/Scripts/pio.exe`, fora do PATH). Estrutura: `include/` (`configuracao.h` só com pinos e baud, `coletor.h`, `lsm6ds3.h`), `src/` (`main.cpp`, `coletor.cpp`, `lsm6ds3.cpp`), `README.md`. Sem bibliotecas externas, sem LittleFS, **rádio desligado** (ajuda no ruído).

- Quadro serial: `A5 5A | seq u16 | count u8 | crc8 | count × (int16 x,y,z)`, `count` = 64 (4 leituras de 16, ~26 quadros/s); crc8 poly 0x07 sobre seq+count+amostras. Texto: linhas `#HELLO {json}`, `#ERRO ...`, `#AUTOTESTE ...`; o PC manda `?` para pedir o `#HELLO`.
- USB nativa (HWCDC): `setTxBufferSize(4096)`, `setTxTimeoutMs(0)`; **quadro inteiro ou nada** (`availableForWrite() < PKT+16` => descarta e o `seq` já contado deixa o buraco visível). Sem isso, sem PC lendo, a escrita travava o laço e a FIFO do sensor estourava.
- Medido: 1658 Hz entregues; WHO_AM_I 0x69, autoteste |a| = 0,97 g; 0 overruns.
- Histórico (descartado): servidor Wi-Fi com `ESPAsyncWebServer`+links2004 WebSockets servindo a interface do LittleFS e o Google Drive pelo navegador do celular. Lições que valem se o Wi-Fi voltar: `AsyncWebSocket` trava após 40–80 s e entrega só ~20 msg/s (usar links2004 + pacotes de 128 amostras); salvar o Wi-Fi com a página aberta matava o stream sem FIN/RST (watchdog na página, `WEBSOCKETS_TCP_TIMEOUT=400`, escrita do links2004 é bloqueante); `ARDUINO_USB_CDC_ON_BOOT=1` exige `-DARDUINO_USB_MODE=1`; um `src/config.h` antigo ofuscava `include/config.h`; `namespace link` colide com `link()` do POSIX; abrir a COM com DTR/RTS ligados reinicia a ESP-C3.

### `simulator/`

- **`simulador_real.py` (15/11/2026, script único, pedido do usuário):** simula o motor REAL calibrado com as 8 gravações de `coletas/` e conecta no inferidor (`ws://<pc>:8766/ws/device`, mesmo protocolo do firmware, 32 amostras/pacote). `run_real.bat` abre a janela. Três fontes: (1) **sintético calibrado**: ruído colorido por eixo (densidade espectral medida, sem os picos) + harmônicos 1×–8× por eixo (amplitude corrigida do scalloping da Hann), interpolando em log entre as classes vizinhas, então "porcas no eixo" é contínuo de 0 a 3; lado `le`/`ld`; rpm; ganhos de vibração e ruído; perda de pacotes; **injeção do defeito real da FIFO** (eventos/90 s; real ≈ 35 `ld`, ≈ 190 `le`); (2) gravação real **reparada** repetida; (3) gravação real **bruta** repetida (com o defeito). Calibra em ~1 s ao abrir (reparo e Welch próprios, código copiado do notebook). Rotação em 1362 rpm vem dos dados; o slider de rpm e a escala ∝ rpm² dos harmônicos são **extrapolação**. Fidelidade conferida com as funções do inferidor e `modelo_real.joblib`: sintético 8/8 estados com 100 % de acerto por janela, features dentro de ~0,03 em log das reais (exceto o 4×, o sintético fica mais alto no ruído), replay reparado 99 %; **isto mede fidelidade ao modelo treinado com os mesmos dados, não generalização**. Com o defeito ligado e sem reparo no receptor o acerto cai a 24–60 % (sintético, 80 eventos/90 s) e o inferidor mostra INCERTO ou erra (teste de ponta a ponta com a janela do inferidor).
- `run.bat` abre a GUI (tkinter; deps: numpy, scipy, websockets). **Conectar** envia ao coletor como o ESP (`sim-motor`). `python -m motorsim --headless ...` roda sem GUI. Modo `--shot` (dev) captura a janela.
- **Escopo das falhas (decisão do usuário, 01/11/2026): só falhas simples que dá para provocar ao vivo na bancada**, como amarrar um peso (maior ou menor) no eixo, ou afrouxar o parafuso de fixação. **Rolamentos foram removidos** de todo o projeto (simulador, GUI, features, notebook). Desalinhamento (calço sob o motor) existe no simulador mas fora do dataset padrão.
- GUI: sliders de severidade (peso preso ao eixo = desbalanceamento, parafuso frouxo = folga, calço = desalinhamento), presets (Normal, Parado, Peso pequeno, Peso grande, Parafuso frouxo, Calço), motor ligado/desligado, inversor (rpm 600–6000) ou rede 60 Hz, carga, ruído, perda de pacotes, **Remontar sensor** (nova sessão), rótulo sugerido para digitar no coletor, ondas dos 3 eixos, espectro com marcas 1×–4× (e 0,5×/1,5× na folga) e órbita X×Z.
- Modelo (`motorsim/engine.py`): rotor com inércia e flutuação; estrutura com ressonância por eixo (resposta de excitação rotativa, ~f⁴); 1× residual; componente elétrica em 2×f_alimentação modulada pelo escorregamento; assinaturas de falha por ordem (desbalanceamento: 1× radial/órbita elíptica; desalinhamento: 1× e 2× axiais, 2× radial; folga: harmônicos, sub-harmônicos intermitentes, impactos 1×/rot excitando a ressonância da carcaça); sensor com gravidade/inclinação, offset, ganho, ruído, anti-aliasing 520 Hz, ODR real ±1,5 %, quantização de 0,122 mg, saturação ±4 g. Eixos: X radial horizontal, Y axial, Z radial vertical. Amplitudes seguem ISO 10816-3 (100 % ≈ 7 mm/s RMS ≈ 0,19 g a 1800 rpm).
- **Sem calibração com dados reais**: nenhum dataset público foi baixado ou usado; parâmetros vêm da literatura de análise de vibração. Candidato para calibrar depois: MaFaulDa (UFRJ; desbalanceamento com massas conhecidas). Resultados sobre o simulado são **otimistas**.
- Gerador: `python -m motorsim.dataset --sessions 5 --duration 60` → `simulator/data/recordings/` (formato do coletor + `"source":"simulator"` e verdade-terreno em `"sim"`, que **não** deve virar feature). Existem **75 gravações** (5 classes × 3 velocidades × 5 sessões × 60 s, ~43 MB): `parado, normal, desbalanceado_leve` (peso pequeno)`, desbalanceado_forte` (peso grande)`, folga` (parafuso frouxo); `baixa`≈1200, `media`≈1800, `alta`≈2700 rpm. Cada sessão = uma montagem do sensor. `--classes desalinhado` inclui o calço.

### `analysis/`

- `run.bat` abre o JupyterLab em `analise.ipynb` (deps em `requirements.txt`, venv próprio). `vibfeatures.py` = carga + features (reutilizável ao vivo). `models/rf_falhas.joblib` = modelo final (ignorado pelo git).
- `DATA_DIR`/`SOURCE` na 1ª célula escolhem simulado (`../simulator/data/recordings`) ou real (`../collector/data/recordings`, `SOURCE=None`). `SPEED_BANDS_HZ` = faixa esperada de rotação por velocidade (no real, vem do setpoint do motor).

## Decisões de ML (justificativas completas no topo do notebook)

- **Algoritmo: Random Forest** (scikit-learn) sobre ~90 features espectrais. Desafiantes: regressão logística, SVM-RBF, Extra Trees, Gradient Boosting. Regra fixada antes dos resultados: vence o maior F1-macro em validação por sessão; empate dentro de 1 desvio → o mais simples/estável (RF). **Sem deep learning**: poucas sessões independentes, a rede decora a montagem do sensor; falhas de eixo têm assinatura conhecida.
- **Features em ordens da rotação** (0,5×…8×, razões 0,5×/1×, 2×/1×, 3×/1×), curtose/crest, bandas, relação axial/radial, `fr` (~80 features). Janela de 2 s, 50 % de sobreposição.
- **Validação: leave-one-session-out** (nunca por janela). Métricas: F1-macro, acurácia balanceada, matriz de confusão. Extras no notebook: recall por classe×velocidade, velocidade nunca vista, ablação por família de features, sem `fr`, ruído extra, **curva de aprendizado em nº de sessões**, suavização causal de N janelas, limiar de confiança ("incerto"), Isolation Forest só com "normal" e falha inédita por baixa confiança.
- **A rotação precisa ser informada** (faixa esperada pelo setpoint): estimativa cega é ambígua (0,5×/1×/2×); no simulado errou em folga (pega 0,5×) e, quando presente, desalinhamento (pega 2×).

## Resultados da análise (dados SIMULADOS; notebook executado, reproduzível: duas execuções deram números idênticos)

Dataset: 75 gravações, 5 sessões, 3 velocidades, 4125 janelas de 2 s (825 por classe), 78 features. Validação leave-one-session-out.

- **F1-macro (média ± desvio entre sessões):** Random Forest **0,918 ± 0,108** (pior sessão 0,71), SVM-RBF **0,918 ± 0,077** (pior 0,79), MLP 0,909 ± 0,104, regressão logística 0,903 ± 0,095, Gradient Boosting 0,895 ± 0,092, Extra Trees 0,882 ± 0,139. **Empate técnico RF/SVM**; pela regra pré-fixada ficou o **Random Forest** (SVM é a alternativa se os dados reais repetirem o padrão).
- **Onde acerta/erra:** `parado`, `normal` e `folga` 100 %. Todo o erro é a graduação do peso: `desbalanceado_leve` recall 0,75 (20 % viram normal; em baixa rotação 0,50), `desbalanceado_forte` 0,87. A amplitude do desbalanço cai ~f⁴ com a rotação, então peso leve em baixa rotação se confunde com o motor saudável (limite físico, não do algoritmo).
- **Suavização de N janelas não ajuda** (F1 0,922 → 0,925 com N = 15): erros são sistemáticos por sessão. Limiar de confiança serve para o "incerto".
- **Velocidade nunca vista:** F1 0,48–0,67 (o modelo não extrapola) → treinar com todas as velocidades.
- **Ruído extra:** treinado limpo, 0,92 → 0,84 (+5 mg) → **colapsa para 1 classe** (0,067) com +15 mg. Com augmentation de ruído: 0,88–0,90 em todos os níveis.
- **Sessões no treino (curva de aprendizado):** 0,80 (1) → 0,87 (2) → 0,89 (3) → 0,91 (4), ainda subindo → **≥ 4–5 sessões com remontagem** na coleta real.
- **Importância por grupo:** bandas absolutas (0,12), tempo/curtose (0,11), razões entre ordens (0,09); o modelo usa níveis absolutos (daí a sensibilidade a ruído/ganho). Sem `fr`: 0,898.
- **Anomalia (Isolation Forest só com `normal`):** AUROC folga 1,00, peso forte 0,91, peso leve 0,76. **Falha inédita** pela baixa confiança: folga 0,97, leve 0,93, forte 0,54.
- **Custo:** 1 janela de 2 s = ~30 ms (features + modelo), 1,5 % do tempo real; treino ~1 s. Modelo em `analysis/models/rf_falhas.joblib`.
- **Ressalvas:** dados simulados = otimistas; só 5 sessões (desvio grande); rotação precisa ser informada (a estimativa cega erra −50 % na folga).

## Coletas reais (11/11/2026) e `coletas/analise_real.ipynb` (executado em 14/11/2026)

- **O que há:** 8 gravações de 90 s, 1 só sessão e 1 só velocidade (rotação medida 22,7 Hz ≈ 1362 rpm, não os 1000 rpm do `COLETA.md`). Classes `normal` e desbalanço com 1/2/3 porcas (`leve`/`medio`/`pesado`), cada uma com o sensor instalado no lado esquerdo (`le`) ou direito (`ld`) do motor (informado pelo usuário). Eixos (desenho do usuário, vista superior, sensor na chapa ao lado do eixo): X horizontal radial, Y paralelo ao eixo do motor (axial), Z vertical para cima (radial, gravidade +1 g). Medido: inclinação de ≈30° (`le`) e 23° (`ld`) no plano X–Z, em sentidos opostos; 1× em Y = 50–95% do 1× em X. `normal_s1_...` (sem lado) é `le`. Os `.json`/`.npy` foram **renomeados à mão pelo usuário** (em 14/11 o token de velocidade `_media` foi tirado dos nomes e dos `id`) e os `id`/`label` no JSON estavam errados; em 14/11 foram acertados para bater com o nome do arquivo (o valor antigo ficou em `id_original`/`label_original`).
- **DEFEITO DE AQUISIÇÃO (armadilha):** o sensor devolve `0xFFFF` por até 16 amostras (um bloco de leitura) e, depois, **a FIFO fica deslocada em palavras de 16 bits: os eixos vêm rodados (x,y,z → y,z,x) até o evento seguinte**. 31–48 eventos em 90 s nas `ld` e 164–214 nas `le`. Parece vibração (degraus de ~1 g, RMS por segundo oscilando 100–800 mg) mas não é. Suspeita: I²C a 400 kHz com fios expostos à interferência do motor; `main.cpp` dá `break` numa leitura falha e nunca realinha a FIFO. **Corrigir na fonte antes de coletar de novo** (validar blocos, `fifoReset()`+`skipSeq()` em anomalia, I²C a 100 kHz, fios curtos e trançados). Não corrigido ainda.
- **Reparo (no notebook, não no coletor):** quebra o sinal nos saltos > 0,3 g e nas amostras mortas, gira cada trecho para a gravidade ficar em Z, interpola buracos ≤ 48 amostras (maiores viram gap). Prova: depois dele o vetor de gravidade fica idêntico em todas as gravações de cada lado (`le` ≈ 0,52/0,08/0,90 g; `ld` ≈ −0,40/0,10/0,93 g).
- **Regime:** em `medio · ld`, 56–62 s, o motor desacelerou quase até parar (1× cai de 22,7 para ~5 Hz); 7 janelas descartadas por critério automático (pico de 1× longe de `FR_HZ`).
- **Modelo (`coletas/models/modelo_real.joblib`):** Random Forest, 77 features, rotação **fixa** em 22,7 Hz (o `estimate_fr` falha no `normal`/`le` porque o 1× fica perto do ruído e ele diz "parado"). Validação **entre lados** (treina um, testa o outro): F1-macro 1,00 e 0,99; blocos de tempo 1,00; sem o reparo ≈ 0,87. Extra Trees 0,94, regressão logística 0,82, SVM 0,74, gradient boosting 0,56. Alternativa mais robusta: 53 features sem bandas e forma do espectro (F1 0,985).
- **Ressalvas:** 8 gravações, 1 sessão, 4 gravações de teste por direção; as 4 classes já se separam pelo nível de vibração; sem `parado` nem outras falhas; usa amplitudes absolutas. **O sinal ao vivo tem o mesmo defeito**: o `inferidor/` precisa do mesmo reparo em tempo real (ou da correção na fonte) antes de usar este modelo. Testado no `inferidor/` com `simulator/simulador_real.py` (15/11/2026): sem defeito acerta; com o defeito (fonte bruta) fica INCERTO ou erra. **Perda de pacotes (requisito ESSENCIAL do usuário, 15/11/2026):** o inferidor refaz as amostras faltantes copiando-as de uma ou mais rotações antes (`Fluxo.refazer`), mantém uma máscara `ruim` e classifica com até 50 % da janela refeito (`MAX_RUIM`); buraco > 2 s (`MAX_FURO_S`) reinicia o buffer. Antes descartava 2 s por perda e com 3 % quase nunca classificava. Medido (modelo_real, simulador): perda aleatória ou em rajadas de 4–8 pacotes, 10–40 %: acerto ≈ 1,00 (gravação real repetida: 0,98–1,00; pior caso 0,86 em rajada 4 com 30 %), ≥ 83 % das janelas classificadas; repetir a última amostra em vez de copiar a rotação piorava (pior caso 0,57 a 30 %). Limite: assume rotação quase constante. O `inferidor/` ainda NÃO tem o reparo causal do defeito da FIFO; ele já usa `fr_hz` do modelo (ver `inferidor/README.md`) e `modelos/modelo_real.joblib` é cópia do de `coletas/models/`.

## Incidentes e cuidados

- Em 01/11/2026 meu teste de ponta a ponta caiu no coletor que o usuário já tinha rodando na 8765 (meu servidor não conseguiu subir e o simulador conectou no dele). Isso pode ter **derrubado a conexão do ESP real dele** (nova conexão substitui a anterior) e criou 1 gravação de teste, **já apagada**. Não resta nada meu em `collector/data/recordings/`.
- O dataset sintético foi movido para `simulator/data/` para não se misturar com dados reais.

## Pendências e próximos passos

1. ~~Firmware e coletor por serial~~ **feito** (03/11/2026, ver `firmware/collect/` e `collector/`). Falta: publicar o Apps Script do Drive (`collector/drive/LEIA-ME.md`) e testar o upload real; **coletar** (`COLETA.md`: 5 classes, **1 velocidade = 1000 rpm**, 4 sessões com remontagem, 30 s, motor solto sobre a bancada, calço sob um pé = classe `desalinhado` no lugar de `folga`); e **resolver a incompatibilidade**: `simulator/` e `inferidor/` falam o protocolo WebSocket antigo (`ws://<pc>:PORTA/ws/device`, o ESP/simulador como **cliente**). O coletor novo não tem `/ws/device` e o firmware não tem Wi-Fi, então o simulador não alimenta mais o coletor e o inferidor não recebe o sensor real. Opções: (a) o inferidor ganha uma fonte serial (copiar o leitor de `coletor.py`); (b) o coletor ganha `/ws/device` para o simulador. Não decidido.
2. Comprar/montar o motor; coletar de verdade (≥ 3–4 sessões com remontagem do sensor, 1 velocidade (1000 rpm), classes do simulador viáveis na bancada) e rodar o notebook com `DATA_DIR` apontando para `collector/data/recordings`.
3. Registrar o rpm (ou a faixa) de cada gravação; hoje o coletor só guarda um rótulo de velocidade.
4. Calibrar o simulador com MaFaulDa/CWRU se quiser medir quanto os resultados simulados superestimam.
5. ~~Classificador ao vivo~~ **feito**: `inferidor/` (app com janela tkinter, arquivo único `inferidor.py`, `modelos/rf_falhas.joblib` copiado, venv próprio com scikit-learn fixado em 1.9.1). Duas versões anteriores foram descartadas a pedido do usuário (uma lia o `/ws/ui` do coletor e era complexa; a seguinte era só console, sem interface, e o Ctrl+C não fechava). É um **servidor WebSocket** no protocolo do coletor (porta 8766): o ESP/simulador conecta nele no lugar do coletor, sem coletor. Janela de 2 s a cada 1 s, rotação procurada em ±25 % de `--rpm` num buffer de até 10 s, média causal de N janelas (padrão 3), "incerto" abaixo do limiar (padrão 60 %); perda de pacotes invalida a janela. Tela: diagnóstico grande, barras de probabilidade, linha do tempo de 2 min, onda e espectro. As features são **cópia** de `vibfeatures.py` (diferença 0,0 conferida); se mudar uma, mude a outra. Fecha pelo botão ou Ctrl+C (testado com sensor transmitindo; processo sai com `os._exit`). Modelo escolhido pela interface (botão "Carregar outro modelo", troca ao vivo sem derrubar o sensor; valida o arquivo; lembra o último em `inferidor.json`); barra lateral mostra detalhes do modelo (algoritmo, treino, famílias de features, classes, importância Gini por grupo). Um erro ao classificar não derruba a conexão do sensor (vira nota na tela). Testado só com o simulador: normal → forte → folga → parado → leve; peso leve fica "incerto" (~0,54), coerente com o recall 0,75 do notebook. Modelo treinado apenas com dados simulados.
6. Escrever o artigo (template do professor) e gravar o vídeo; confirmar com a ementa quais ferramentas de IA a disciplina cobriu e se falta algum paradigma que o professor espera ver (ex.: redes neurais, que já entram como desafiante MLP no notebook).
