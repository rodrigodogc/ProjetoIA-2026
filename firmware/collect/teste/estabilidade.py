"""Teste de estabilidade do firmware de coleta: lê a serial por N segundos e relata
quadros (CRC), perdas de seq, taxa, trechos 0xFFFF, eixos girados (gravidade fora do lugar) e as linhas #STAT.
Uso: python estabilidade.py COM3 120 [saida.npy]"""
import sys, time, struct, json
import numpy as np
import serial

porta = sys.argv[1] if len(sys.argv) > 1 else "COM3"
dur = float(sys.argv[2]) if len(sys.argv) > 2 else 60
saida = sys.argv[3] if len(sys.argv) > 3 else None


def crc8(b, crc=0):
    for x in b:
        crc ^= x
        for _ in range(8):
            crc = ((crc << 1) ^ 0x07) & 0xFF if crc & 0x80 else (crc << 1) & 0xFF
    return crc


s = serial.Serial()
s.port, s.baudrate, s.timeout = porta, 921600, 0.05
s.dtr = s.rts = False
s.open()
s.write(b"?\n")
buf = bytearray(); textos = []; quadros = []; ruins_crc = 0; lixo = 0
t0 = time.monotonic(); ped = t0
while time.monotonic() - t0 < dur:
    d = s.read(8192)
    if d: buf += d
    elif time.monotonic() - ped > 2 and not quadros:
        s.write(b"?\n"); ped = time.monotonic()
    while True:
        i = buf.find(b"\xa5\x5a"); j = buf.find(b"#")
        if j >= 0 and (i < 0 or j < i):                     # linha de texto
            k = buf.find(b"\n", j)
            if k < 0: break
            textos.append((time.monotonic() - t0, bytes(buf[j:k]).decode("latin1")))
            del buf[:k + 1]; continue
        if i < 0:
            if len(buf) > 8192: lixo += len(buf) - 1; del buf[:-1]
            break
        if i > 0: lixo += i; del buf[:i]
        if len(buf) < 6: break
        seq = buf[2] | buf[3] << 8; n = buf[4]
        tam = 6 + n * 6
        if len(buf) < tam: break
        c = crc8(bytes(buf[6:tam]), crc8(bytes(buf[2:5])))
        if c != buf[5]:
            ruins_crc += 1; del buf[:2]; continue
        quadros.append((time.monotonic() - t0, seq, np.frombuffer(bytes(buf[6:tam]), "<i2").reshape(-1, 3).copy()))
        del buf[:tam]
s.close()

print("=== textos ===")
for t, x in textos[:6]: print(f"{t:6.1f}s {x}")
stats = [x for t, x in textos if x.startswith("#STAT")]
print("... #STAT:", len(stats), "linhas; última:", stats[-1] if stats else "-")
if not quadros: print("SEM QUADROS"); sys.exit(1)

seqs = np.array([q[1] for q in quadros])
salto = (np.diff(seqs.astype(int)) - 1) & 0xFFFF
perdidos = int(salto.sum()); eventos = int((salto > 0).sum())
amostras = sum(len(q[2]) for q in quadros)
tempo = quadros[-1][0] - quadros[0][0]
print(f"\n=== fluxo ({dur:.0f} s) ===")
print(f"quadros {len(quadros)}  crc ruim {ruins_crc}  bytes soltos {lixo}")
print(f"seq perdidos {perdidos} em {eventos} buracos ({perdidos/(perdidos+len(quadros))*100:.2f}% dos quadros)")
print(f"taxa entregue {amostras/tempo:.1f} Hz (declarado 1666)")
if eventos:
    for k in np.flatnonzero(salto > 0)[:10]:
        print(f"  buraco de {int(salto[k])} quadros ({int(salto[k])*64/1666:.1f} s) aos {quadros[k+1][0]:.1f} s (quadro nº {k+1})")

# defeito: trechos 0xFFFF e eixos girados
X = np.concatenate([q[2] for q in quadros]); w = X.reshape(-1)
mortas = int((w == -1).sum())
ult = sum(1 for q in quadros for b in range(len(q[2]) // 16) if q[2][b * 16 + 15, 2] == -1)
print(f"\n=== defeito da FIFO ===")
print(f"palavras 0xFFFF {mortas} de {w.size} ({mortas/w.size*100:.4f}%); blocos com z=-1 no fim: {ult}")
# ignora a partida (o PC ainda não lia): considera só depois do último buraco grande nos primeiros 5 s
ini = 0
for k in range(len(quadros)):
    if quadros[k][0] > 5: break
    ini = k
Xc = np.concatenate([q[2] for q in quadros[ini:]]).astype(float) / 8192
nb = len(Xc) // 1666
g = Xc[:nb * 1666].reshape(nb, 1666, 3).mean(1)          # gravidade em janelas de 1 s (eixo girado muda o vetor)
mg = np.median(g, 0)
fora = np.abs(g - mg).max(1) > 0.15
print(f"gravidade mediana (g) {np.round(mg,3)} |a|={np.linalg.norm(mg):.3f}")
print(f"janelas de 1 s com gravidade fora do lugar (eixos girados?) {int(fora.sum())} de {nb}")
f, = [np.fft.rfftfreq(1666 * 4, 1 / 1666)]
sp = np.abs(np.fft.rfft((Xc[:nb // 4 * 4 * 1666] - Xc.mean(0)).reshape(-1, 1666 * 4, 3) * np.hanning(1666 * 4)[None, :, None], axis=1)).mean(0)
pk = f[5:][sp[5:].sum(1).argmax()]
print(f"pico espectral dominante {pk:.1f} Hz ({pk*60:.0f} rpm) | amplitude por eixo no pico (mg):",
      np.round(sp[5:][sp[5:].sum(1).argmax()] / (1666 * 4 / 4) * 2 * 1000, 0))
rms = (X.astype(float)/8192 - mg).std(0)*1000
print(f"ruído/vibração (desvio, mg) x,y,z = {np.round(rms,1)}")
if saida: np.save(saida, X)
import re
pk = [(int(m.group(1)), int(m.group(2))) for x in stats[2:] for m in [re.search(r"fifopico=(\d+) barramento=(\d+)%", x)] if m]
if pk:
    print(f"atraso máx. da FIFO {max(p for p, _ in pk)} amostras ({max(p for p, _ in pk)/1666*1000:.0f} ms; capacidade 1365) | "
          f"barramento ocupado {np.mean([b for _, b in pk]):.0f}% (máx. {max(b for _, b in pk)}%)")
res = {"fifopico": max((p for p, _ in pk), default=None), "barramento": max((b for _, b in pk), default=None), "quadros": len(quadros), "perdidos": perdidos, "buracos": eventos, "taxa": round(amostras/tempo, 1),
       "mortas": mortas, "fora": int(fora.sum()), "crc": ruins_crc, "stat": stats[-1] if stats else ""}
print("\nJSON", json.dumps(res))
