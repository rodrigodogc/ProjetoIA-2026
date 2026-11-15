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
| Laço | `src/main.cpp` | esvazia a FIFO; overrun limpa a FIFO e pula um `seq` |

Quadro: `A5 5A | seq u16 | count u8 | crc8 | count × (int16 x,y,z)` (little-endian, `crc8` polinômio 0x07 sobre `seq`,
`count` e amostras). Linhas de texto começam com `#`: `#HELLO {json}` no boot e quando o PC manda `?`, `#ERRO ...` e
`#AUTOTESTE ...` (módulo da aceleração, ~1 g parado). Detalhes em [`../../collector/README.md`](../../collector/README.md).

- USB nativa do C3 (`-DARDUINO_USB_MODE=1 -DARDUINO_USB_CDC_ON_BOOT=1`): a "velocidade" da serial é ignorada.
- Buffer de TX de 4 KB e timeout de escrita 0: sem PC lendo, o quadro é **descartado inteiro** (nunca trava o laço, que
  também esvazia a FIFO). O `seq` continua contando, então o PC vê o buraco como pacote perdido.
- Medido: 1658 Hz entregues (1666 declarados), 386 quadros em 15 s, 0 perdidos pelo coletor.

Não abra a COM em outro programa ao mesmo tempo (o monitor serial do PlatformIO segura a porta e mostra lixo binário).
Abrir a porta com DTR/RTS ligados reinicia a placa; o coletor abre com os dois desligados.
