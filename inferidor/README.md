# Inferidor de falhas em motor

Aplicativo independente (janela, tkinter): carrega um modelo e mostra, em tempo real, qual é a falha do motor. Não depende
do coletor, do simulador nem do notebook; só precisa do arquivo do modelo.

## Rodar

Dê dois cliques em `run.bat` (cria o `.venv`, instala as dependências e abre a janela).

1. **Modelo:** o botão *Carregar outro modelo (.joblib)* abre qualquer arquivo, mesmo com o sensor transmitindo; o
   último escolhido fica lembrado (`inferidor.json`). Na primeira vez abre o primeiro `.joblib` de `modelos/` (vem com
   `rf_falhas.joblib`). Um arquivo inválido (não é um modelo deste projeto, ou usa features que o inferidor não calcula) é
   recusado e o modelo atual continua valendo. A barra lateral mostra o algoritmo, o treino, as entradas, as classes e o
   peso de cada grupo de features.
2. **Fonte do sinal e Iniciar escuta:** com o sensor real, escolha a **porta serial (UART/USB) do ESP32** (ele já vem marcada se
   achar um ESP32-C3) e clique em *Iniciar escuta*: o inferidor lê os quadros direto da COM, confere o CRC, pede o `#HELLO` e
   mostra as linhas `#STAT` do firmware (`ruins`, `overrun`, `fifopico`, `barramento`). Se o cabo sair, ele reconecta sozinho. A COM só
   abre uma vez: **feche o coletor antes**. Para os **simuladores** escolha *WebSocket (simuladores)*: o inferidor vira o servidor
   (`ws://<ip deste PC>:8766/ws/device`) e o simulador conecta nessa URL, no campo ao lado de *Conectar*.
3. **Rotação aproximada:** informe o rpm do motor (1200, 1800, 2700...). O modelo trabalha em ordens da rotação e precisa
   saber onde procurar o 1×.
4. Em ~6 s aparece o diagnóstico: falha atual, probabilidade por classe, linha do tempo dos últimos 2 min, onda e espectro
   (com as marcas 0,5×, 1×, 2×, 3×, 4×).

Não rode junto com o coletor na mesma porta (o coletor usa 8765, o inferidor 8766). Fecha pelo botão da janela ou com
Ctrl+C no terminal.

## Executável (`inferidor.exe`)

`build.bat` gera `dist\inferidor.exe` (um arquivo só, sem console, ~60 MB, sem Python instalado na máquina de destino). O modelo
`modelos\modelo_real.joblib` vai dentro; um `.joblib` colocado numa pasta `modelos` ao lado do `.exe` tem preferência, e
`inferidor.json` (último modelo escolhido) também fica ao lado dele. Cortes de tamanho: `--optimize 2`, sem UPX (antivírus costuma
reclamar), sem matplotlib/pandas/PIL e afins. Não dá para cortar mais com segurança: `pydoc`, `unittest` e partes do `scipy`
(`spatial`, `optimize`) são importados por dentro do `joblib`/`scipy.signal`, e o scikit-learn precisa dos `--hidden-import`
(o `.joblib` os usa ao abrir e o PyInstaller não os vê). Testado abrindo o `.exe` com o sensor real: modelo carregado, UART lida.

Opções de linha de comando: `--modelo arquivo.joblib`, `--serial COM3`, `--porta 8766` (WebSocket), `--rpm 1800`, `--iniciar` (já começa escutando).

## Modelo treinado numa rotação só (`fr_hz`)

Se o `.joblib` traz `fr_hz` (como `modelos/modelo_real.joblib`, treinado a 22,7 Hz = 1362 rpm), o inferidor usa essa rotação nas
*features*, como no treino, e o campo de rpm passa a ser o do modelo. A rotação estimada só serve de aviso: se ela se afastar
mais de 1 Hz, aparece "rotação fora do regime do treino". Sem `fr_hz`, vale o comportamento antigo (rotação estimada; com o
motor parado, uma neutra).

**Defeito de leitura da FIFO (reparo em tempo real, `Reparo` em `inferidor.py`):** o sensor com o firmware 0.3 devolve trechos
`0xFFFF` e depois os eixos vêm girados. O firmware 0.4 descarta esses blocos na origem; o inferidor também repara, como rede de
segurança (e para gravações/placas antigas): amostra morta ou salto > 0,3 g abre um trecho novo, cada trecho é girado até a gravidade
cair onde estava (a referência do começo vem de `gravidade_g` no modelo, gravado por `coletas/adiciona_gravidade.py`; sem ela, confia
no alinhamento do firmware) e trecho morto ou curto vira buraco, preenchido como pacote perdido. Atraso ≈ 77 ms. Medido repetindo as 8
gravações brutas: acerto **0,988** com o reparo (igual ao reparo offline) contra **0,183** sem ele. O contador "defeito da FIFO
reparado" na tela deve ficar em zero com o firmware 0.4.

**Motor parado:** vibração (rms do pior eixo) abaixo de 10 mg mostra **MOTOR PARADO** e não classifica (o modelo não tem essa classe e
dava NORMAL 90 % com o motor parado; medido: parado ≈ 2 mg, normal girando ≥ 28 mg). Com modelo de rotação fixa, se há vibração mas o
1× na rotação do treino é menor que 8 mg (normal girando: ≥ 19 mg), o resultado é INCERTO ("sem 1×"), por exemplo sensor sendo
manuseado ou motor em outra rotação.

## Como decide

- A cada 1 s classifica a última janela de 2 s (mesmas features usadas no treino).
- Média das últimas N probabilidades (controle *Média de janelas*) e **INCERTO** quando a maior probabilidade fica abaixo
  do *Limiar de confiança*.
- **Perda de pacotes não derruba a classificação.** O `seq` revela quantas amostras faltaram; o inferidor as refaz no lugar certo
  (cada amostra é copiada de uma ou mais rotações antes, o que mantém 1× e harmônicos e o nível de ruído) e marca a janela com a
  fração refeita. Classifica enquanto a janela tiver até 50 % refeito (`MAX_RUIM`); acima disso mantém o último resultado e diz
  por quê. Buraco maior que 2 s (`MAX_FURO_S`, sensor travado) descarta o buffer e volta a classificar após 5 s de dados novos.
  Testado com perda aleatória e em rajadas (até 8 pacotes seguidos), 10–40 %: acerto ≈ 1,00 e ≥ 83 % das janelas classificadas
  (antes, uma perda só inutilizava 2 s e com 3 % quase nunca classificava). Medido com sinal sintético e gravações reais repetidas.
- Mais lento para reagir que uma janela só (2 a 3 s), em troca de menos oscilação.

## Observações

- `inferidor.py` é um arquivo só. As funções de features são **cópia** de `analysis/vibfeatures.py`; se mudar lá, mude aqui
  (conferido: diferença 0,0 na mesma janela).
- `scikit-learn` está fixado em 1.9.1, a versão que salvou o modelo; outra versão pode não abrir o `.joblib`.
- O modelo que acompanha foi treinado só com dados **simulados**. Com o motor real, treine de novo (`analysis/analise.ipynb`)
  e carregue o novo `.joblib`.
