#!/bin/bash
# Varre a frequência do I2C: grava, captura N s e resume. Uso: teste/varre_i2c.sh 60 400000 300000 ...  (restaura o valor original no fim)
cd "$(dirname "$0")/.."
dur=$1; shift
orig=$(grep -oP 'define I2C_HZ \K[0-9]+' include/configuracao.h)
for f in "$@"; do
  sed -i "s/define I2C_HZ [0-9]*/define I2C_HZ $f/" include/configuracao.h
  PYTHONUTF8=1 ~/.platformio/penv/Scripts/pio.exe run -t upload --upload-port COM3 >/dev/null 2>&1 || { echo "falha ao gravar $f"; continue; }
  sleep 4
  echo "##### I2C_HZ = $f"
  PYTHONUTF8=1 ../../analysis/.venv/Scripts/python.exe teste/estabilidade.py COM3 $dur | grep -E "^taxa|atraso|STAT:|perdidos|0xFFFF|girados"
done
sed -i "s/define I2C_HZ [0-9]*/define I2C_HZ $orig/" include/configuracao.h
