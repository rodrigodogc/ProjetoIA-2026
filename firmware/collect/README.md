# Firmware de coleta (ESP32-C3 + LSM6DS3)

Lê o acelerômetro e transmite as amostras brutas pela **porta serial USB** para o `collector/` no PC.
Sem Wi-Fi: o ruído eletromagnético do motor derrubava a conexão, então o rádio nem é ligado.

## Gravar

```
pio run -t upload
```

Não há sistema de arquivos nem bibliotecas externas. (O `pio` da extensão do VS Code fica em
`~/.platformio/penv/Scripts/pio.exe`.)

## Ligações

LSM6DS3 no I2C: SDA = GPIO 8, SCL = GPIO 9, 3V3, GND, CS em 3V3 (modo I2C). Endereço 0x6A ou 0x6B (detecta sozinho).

## Funcionamento

| Parte | Arquivo | Observação |
|---|---|---|
| Sensor | `src/lsm6ds3.cpp` | FIFO interna, ODR 1,66 kHz, ±4 g, leitura em rajada de 16 amostras |
| Saída serial | `src/coletor.cpp` | junta 4 leituras em um quadro de 64 amostras e escreve na USB |
| Laço | `src/main.cpp` | esvazia a FIFO; overrun, falha de leitura ou bloco cortado limpam a FIFO e pulam um `seq` |

Quadro: `A5 5A | seq u16 | count u8 | crc8 | count × (int16 x,y,z)` (little-endian, `crc8` polinômio 0x07 sobre `seq`,
`count` e amostras). Linhas de texto começam com `#`: `#HELLO {json}` no boot e quando o PC manda `?`, `#ERRO ...` e
`#AUTOTESTE ...` (módulo da aceleração, ~1 g parado) e, a cada 10 s, `#STAT blocos=.. ruins=.. i2c=.. overrun=..` (o coletor ignora). Detalhes em [`../../collector/README.md`](../../collector/README.md).

- USB nativa do C3 (`-DARDUINO_USB_MODE=1 -DARDUINO_USB_CDC_ON_BOOT=1`): a "velocidade" da serial é ignorada.
- Buffer de TX de 4 KB e timeout de escrita 0: sem PC lendo, o quadro é **descartado inteiro** (nunca trava o laço, que
  também esvazia a FIFO). O `seq` continua contando, então o PC vê o buraco como pacote perdido.
- Medido: 1658 Hz entregues (1666 declarados), 386 quadros em 15 s, 0 perdidos pelo coletor.

## Defeito de leitura da FIFO (firmware 0.4)

As gravações feitas com o firmware 0.3 (`../../coletas/`) têm um defeito: a leitura de um bloco de 16 amostras é cortada, o trecho
do corte até o **fim do bloco** vem como `0xFFFF` e a FIFO fica defasada, então os eixos passam a vir girados (x,y,z → y,z,x)
até o evento seguinte. Medido: 885 de 885 trechos mortos terminam exatamente no fim de um bloco; 31–50 eventos em 90 s nas
gravações `ld` e 164–221 nas `le`. O 0.4 faz três coisas:

1. **Detecta**: `imu::blocoValido()` rejeita o bloco se a última palavra for `0xFFFF` (pega 100 % dos eventos das 8 gravações;
   1–10 disparos extras por gravação). Falha de I²C no meio da leitura também conta.
2. **Recupera**: `fifoReset()` (a FIFO recomeça em x) e `skipSeq()` (o PC registra o buraco). O bloco ruim é descartado, não
   inventado. Perda estimada: ~1–2 % nas `ld` e ~7–9 % nas `le` se os eventos continuarem na mesma taxa (cada evento custa ≤ 1 quadro).
3. **Tenta evitar** (hipótese **não confirmada**): lê a FIFO em transações de `LEITURA_AMOSTRAS` = 4 amostras (24 B) em vez de uma
   de 96 B. O FIFO de hardware do I²C do ESP32-C3 tem 32 B; uma leitura maior depende de interrupção para reabastecê-lo, e um
   atraso (serial USB) cortaria a leitura. Para comparar, grave com `LEITURA_AMOSTRAS 16` (comportamento antigo, em
   `configuracao.h`) e olhe `ruins/blocos` no `#STAT`.

O I²C **fica em 300 kHz** (`I2C_HZ`): 100 kHz não comporta (1666 amostras/s × 6 B × 9 bits ≈ 90 kbit/s mais o status). Varredura medida com
`teste/varre_i2c.sh` (60 s cada, motor parado): barramento ocupado 34 % a 400 kHz, 43 % a 300, 50 % a 250, 60 % a 200, 75 % a 150; em todas
taxa de 1662 Hz, 0 overrun e atraso máximo da FIFO de ~26 amostras (16 ms, de 1365). 300 kHz mantém o desempenho de 400 kHz e deixa
folga de mais da metade do barramento. Reduzir mais aumenta o tempo exposto a ruído. O `#STAT` agora traz `fifopico=` (atraso máx. em
amostras) e `barramento=` (% do tempo em transações I²C).

**Testado na placa (15/11/2026, COM3, LSM6DS3 em 0x6B, motor PARADO):** gravado e estável. 300 s com `LEITURA_AMOSTRAS 4` e 300 s com `16`:
0 blocos ruins, 0 falhas de I²C, 0 palavras `0xFFFF` em 1,48 M, 0 janelas de 1 s com eixo girado, 0 CRC ruim, ~1651 Hz, 1 overrun só no boot.
**Isso não prova a correção:** com o motor parado a versão antiga (16) também não tem o defeito, que nas gravações só aparecia com o motor
girando. A comparação 4 × 16 precisa ser feita com o motor ligado (`teste/estabilidade.py`, abaixo). O buraco de `seq` no início de cada
captura são quadros velhos do buffer da USB, de antes de a porta ser aberta (esperado). O detector foi validado nas gravações.
Se `ruins` continuar alto, a causa é elétrica (fios longos, interferência do motor):
encurte e trance SDA/SCL, confira os pull-ups (4,7 kΩ) e afaste dos fios do motor.

### Teste de estabilidade

`teste/estabilidade.py` lê a serial direto (pyserial + numpy), valida o CRC e relata quadros, perdas de `seq`, taxa, palavras `0xFFFF`,
janelas de 1 s com a gravidade fora do lugar (eixos girados) e o último `#STAT`:

```
python teste/estabilidade.py COM3 300 captura.npy
```

Feche o coletor antes (a COM só abre uma vez). Critério de aprovação com o motor ligado: `ruins/blocos` do `#STAT` bem abaixo dos ~2 %
das gravações antigas (de preferência zero), 0 `0xFFFF` e 0 janelas com eixo girado.

Não abra a COM em outro programa ao mesmo tempo (o monitor serial do PlatformIO segura a porta e mostra lixo binário).
Abrir a porta com DTR/RTS ligados reinicia a placa; o coletor abre com os dois desligados.
