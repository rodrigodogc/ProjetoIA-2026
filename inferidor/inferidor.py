"""Inferidor de falhas em motor: aplicativo único (tkinter), sem depender de nenhuma outra parte do projeto.

Carregue um modelo (.joblib), escolha a porta serial (UART/USB) do sensor ESP32 e clique em "Iniciar escuta". O inferidor
lê os quadros direto da porta (o mesmo formato do coletor). Para os simuladores existe também a opção "WebSocket"
(ws://<ip deste PC>:8766/ws/device). A cada 1 s a última janela de 2 s é classificada e a falha aparece na tela.
Este programa NÃO precisa do coletor: ele ocupa o lugar dele (a COM só abre uma vez, feche o coletor antes).

    python inferidor.py [--modelo arquivo.joblib] [--serial COM3] [--rpm 1800] [--iniciar]
    python inferidor.py --porta 8766            (WebSocket, para os simuladores)

As funções de features (seção "features") são uma cópia de analysis/vibfeatures.py: se mudar lá, mude aqui.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import signal
import socket
import struct
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, ttk

import joblib
import numpy as np
from scipy import signal as sps
from scipy import stats
from websockets.sync.server import serve

try:
    import serial
    from serial.tools import list_ports
except ImportError:                                                # só o WebSocket (simuladores) funciona sem pyserial
    serial = list_ports = None

if getattr(sys, "frozen", False):                              # inferidor.exe (PyInstaller): config e modelos ao lado do .exe
    HERE, PACOTE = Path(sys.executable).resolve().parent, Path(sys._MEIPASS)    # PACOTE = o que vai dentro do .exe
else:
    HERE = PACOTE = Path(__file__).resolve().parent
CONFIG = HERE / "inferidor.json"  # só guarda o último modelo escolhido pela interface
WIN_S, STEP_S = 2.0, 1.0          # janela classificada e intervalo entre classificações
LONG_S, MIN_S = 10.0, 5.0         # trecho para achar a rotação; mínimo antes de decidir
STALE_S = 1.5                     # sem pacotes há mais que isso = "sem dados"
MAX_RUIM = 0.50                   # fração máxima de amostras refeitas (pacotes perdidos) numa janela para ainda classificar
MAX_FURO_S = 2.0                  # buraco maior que isso (sensor travou/caiu): descarta o buffer em vez de inventar o sinal
TIMELINE_S = 120
PARADO_MG = 10.0                  # vibração (rms do pior eixo) abaixo disso = motor parado. Medido: parado ≈ 2 mg, normal girando ≥ 28 mg
SEM_1X_MG = 8.0                   # modelo de rotação fixa: 1× menor que isso (normal girando: ≥ 19 mg) = não é o motor girando
REP_ESPERA = 128                  # reparo do defeito da FIFO: amostras esperando para ver o fim do trecho (≈ 77 ms de atraso)
REP_JANELA = 16                   # amostras de cada lado para comparar o nível médio
REP_MAX_FRAC = 0.25               # mais que isso do sinal "reparado" não é defeito (real: <= 9 %): suspende o reparo
REP_MIN = 100                     # trecho (entre dois eventos) mais curto que isso é descartado e refeito
REP_SALTO_G = 0.305               # salto entre amostras seguidas maior que isso (g) é candidato a "a FIFO mudou de fase"...
REP_NIVEL_G = 0.20                # ...e só vale se a média das 16 amostras depois também difere da das 16 antes por isso (g):
                                  # eixos girados mudam o nível (gravidade); vibração forte só oscila em torno dele

# ------------------------------------------------------------------------------------------------ features
AXES = "xyz"
ORDERS = [0.5, 1, 1.5, 2, 2.5, 3, 4, 5, 6, 7, 8]
BANDS = [(2, 10), (10, 50), (50, 100), (100, 200), (200, 400), (400, 800)]
EPS = 1e-5


def estimar_fr(g, fs, faixa, thr=1.0, min_peakiness=6.0):
    """Frequência de rotação (Hz) dentro de `faixa`, ou NaN se o motor parece parado."""
    f, P = sps.welch(g - g.mean(0), fs=fs, nperseg=min(8192, len(g)), axis=0)
    A = np.sqrt(P.sum(axis=1))
    band = (f >= faixa[0]) & (f <= faixa[1])
    idx, _ = sps.find_peaks(np.where(band, A, 0.0))
    if len(idx) == 0 or A[idx].max() / (np.median(A[band]) + 1e-12) < min_peakiness:
        return float("nan")
    k = idx[A[idx] >= thr * A[idx].max()].min()
    y0, y1, y2 = A[k - 1], A[k], A[k + 1]
    den = y0 - 2 * y1 + y2
    delta = 0.5 * (y0 - y2) / den if den != 0 else 0.0
    return float((k + np.clip(delta, -0.5, 0.5)) * (f[1] - f[0]))


def _peak_in(amp, f, f0, tol, df):
    w = max(tol * f0, 1.5 * df)
    m = (f >= f0 - w) & (f <= f0 + w)
    if not m.any():
        return np.full((amp.shape[0],) + amp.shape[2:], EPS)
    return amp[:, m].max(axis=1)


def features(W, fs, fr):
    """Features de um lote de janelas W (m, n, 3) em g, dada a rotação fr (Hz)."""
    m, n, _ = W.shape
    W = W - W.mean(axis=1, keepdims=True)
    hann = np.hanning(n)
    amp = 2.0 * np.abs(np.fft.rfft(W * hann[None, :, None], axis=1)) / hann.sum()
    f = np.fft.rfftfreq(n, 1.0 / fs)
    df = f[1]
    F = {}
    lg = lambda x: np.log10(np.asarray(x) + EPS)

    rms = W.std(axis=1)
    peak = np.abs(W).max(axis=1)
    kurt = stats.kurtosis(W, axis=1)
    A1 = {}
    for a, ax in enumerate(AXES):
        F[f"rms_{ax}"] = lg(rms[:, a])
        F[f"crest_{ax}"] = peak[:, a] / (rms[:, a] + EPS)
        F[f"kurt_{ax}"] = kurt[:, a]
    for k in ORDERS:
        Ak = _peak_in(amp, f, k * fr, 0.04, df)
        for a, ax in enumerate(AXES):
            F[f"o{k:g}_{ax}"] = lg(Ak[:, a])
        if k == 1:
            A1 = Ak
    for k in (0.5, 2, 3):
        Ak = _peak_in(amp, f, k * fr, 0.04, df)
        for a, ax in enumerate(AXES):
            F[f"r{k:g}_{ax}"] = lg(Ak[:, a]) - lg(A1[:, a])
    pw = amp ** 2 / 2.0
    for lo, hi in BANDS:
        mb = (f >= lo) & (f < hi)
        e = pw[:, mb].sum(axis=1)
        for a, ax in enumerate(AXES):
            F[f"b{lo}_{hi}_{ax}"] = 0.5 * np.log10(e[:, a] + EPS ** 2)
    ms = (f >= 2) & (f <= 800)
    tot = pw[:, ms].sum(axis=1) + EPS ** 2
    for a, ax in enumerate(AXES):
        F[f"centroid_{ax}"] = (f[ms][None, :] * pw[:, ms, a]).sum(axis=1) / tot[:, a]
        F[f"hf_{ax}"] = pw[:, f > 200, a].sum(axis=1) / tot[:, a]
    F["ax_rad_1x"] = F["o1_y"] - 0.5 * (F["o1_x"] + F["o1_z"])
    F["ax_rad_2x"] = F["o2_y"] - 0.5 * (F["o2_x"] + F["o2_z"])
    F["fr"] = np.full(m, np.log10(fr))
    return F


# ------------------------------------------------------------------------------------------------ sensor + inferência
def pacotes(buf):
    """Pacotes do sensor: A5 5A | seq u16 | n u8 | 0 | n × (x, y, z int16). Vários podem vir juntos."""
    i = 0
    while i + 6 <= len(buf):
        magic, seq, n, _ = struct.unpack_from("<2sHBB", buf, i)
        end = i + 6 + 6 * n
        if magic != b"\xa5\x5a" or end > len(buf):
            return
        yield seq, np.frombuffer(buf, "<i2", 3 * n, i + 6).reshape(n, 3)
        i = end


def crc8(b, crc=0):
    for x in b:
        crc ^= x
        for _ in range(8):
            crc = ((crc << 1) ^ 0x07) & 0xFF if crc & 0x80 else (crc << 1) & 0xFF
    return crc


def quadros_serial(buf):
    """Consome `buf` (bytearray da UART) e gera ('t', linha '#...'), ('q', seq, amostras) ou ('crc', 0, None).
    Quadro do firmware: A5 5A | seq u16 | count u8 | crc8 | count × (x, y, z int16); o crc8 (poly 0x07) cobre seq, count e amostras."""
    while True:
        i, j = buf.find(b"\xa5\x5a"), buf.find(b"#")
        if j >= 0 and (i < 0 or j < i):
            k = buf.find(b"\n", j)
            if k < 0:
                return
            linha = bytes(buf[j:k]).decode("latin1")
            del buf[:k + 1]
            yield "t", linha, None
            continue
        if i < 0:
            del buf[:-1]
            return
        del buf[:i]
        if len(buf) < 6:
            return
        tam = 6 + buf[4] * 6
        if len(buf) < tam:
            return
        if crc8(bytes(buf[6:tam]), crc8(bytes(buf[2:5]))) != buf[5]:
            del buf[:2]                                            # quadro corrompido: o seq vira buraco, o inferidor preenche
            yield "crc", 0, None
            continue
        yield "q", buf[2] | buf[3] << 8, np.frombuffer(bytes(buf[6:tam]), "<i2").reshape(-1, 3)
        del buf[:tam]


class Reparo:
    """Reparo causal do defeito de leitura da FIFO do LSM6DS3 (versão em tempo real do `reparar` da análise).

    O defeito: uma leitura cortada devolve 0xFFFF até o fim do bloco e a FIFO fica defasada, então os eixos passam a vir
    girados (x,y,z -> y,z,x) até o próximo evento. Aqui: amostra morta (>= 2 palavras 0xFFFF, ou tudo zero) ou salto > 0,3 g
    começa um trecho novo; cada trecho é girado até a gravidade cair no mesmo lugar da referência (a do começo: a FIFO começa
    alinhada no boot e após cada limpeza); trecho morto ou curto vira buraco, que o Fluxo preenche (`refazer`). Para ver o fim
    do trecho, segura `REP_ESPERA` amostras (≈ 77 ms). Com o firmware 0.4 não deve haver eventos; é uma rede de segurança."""

    def __init__(self):
        self.x = np.zeros((0, 3), np.int64)                        # amostras brutas ainda esperando
        self.ant, self.morto_ant, self.rot, self.gref = None, False, None, None
        self.eventos, self.frac, self.suspenso = 0, 0.0, False
        self.refs = []                                             # gravidades (g) do treino do modelo, para orientar o começo

    def recomecar(self):
        """Houve um buraco (pacotes perdidos): a próxima amostra abre um trecho novo."""
        self.ant, self.rot = None, None

    def alimentar(self, raw, lsb, liberar_tudo=False):
        """Entra com amostras brutas; sai (valores em LSB já girados, máscara das refeitas) das amostras já decididas."""
        x = np.concatenate([self.x, raw.astype(np.int64)])
        m = len(x)
        nrel = m if liberar_tudo else m - REP_ESPERA
        if nrel <= 0:
            self.x = x
            return np.zeros((0, 3), np.float32), np.zeros(0, bool)
        morto = ((x == -1).sum(1) >= 2) | (x == 0).all(1)
        xx = np.vstack([x[:1] if self.ant is None else self.ant, x])
        salto = np.abs(np.diff(xx, axis=0)).max(1) > REP_SALTO_G / lsb
        for j in np.flatnonzero(salto):                            # vibração forte (ex.: celular) também dá saltos grandes
            if np.abs(x[j:j + REP_JANELA].mean(0) - xx[max(0, j + 1 - REP_JANELA):j + 1].mean(0)).max() <= REP_NIVEL_G / lsb:
                salto[j] = False
        quebra = salto | (morto != np.r_[self.morto_ant, morto[:-1]])
        if self.ant is None:
            quebra[0] = True
        bordas = np.unique(np.r_[0, np.flatnonzero(quebra), m])
        out, ruim = x[:nrel].astype(np.float32), np.zeros(nrel, bool)
        for a, b in zip(bordas[:-1], bordas[1:]):
            if a >= nrel:
                break
            e, continua = min(b, nrel), a == 0 and not quebra[0]
            if morto[a] or (not (continua and self.rot is not None) and b - a < REP_MIN and b < m):
                ruim[a:e], self.rot = True, None
                continue
            r = self.rot if continua and self.rot is not None else self._girar(x[a:min(b, a + 400)], lsb)
            out[a:e], self.rot = np.roll(x[a:e], r, axis=1), r
        self.eventos += int(np.count_nonzero(np.diff(ruim.astype(np.int8)) == 1)) + int(ruim[:1].any())
        self.ant, self.morto_ant, self.x = x[nrel - 1], bool(morto[nrel - 1]), x[nrel:]
        self.frac = 0.95 * self.frac + 0.05 * float(ruim.mean())   # fração recente refeita (≈ 0,8 s de memória)
        self.suspenso = self.frac > REP_MAX_FRAC or (self.suspenso and self.frac > REP_MAX_FRAC / 3)
        if self.suspenso:                                          # reparo se confundindo (vibração forte): usa o sinal como veio
            return x[:nrel].astype(np.float32), np.zeros(nrel, bool)
        return out, ruim

    def _girar(self, seg, lsb):
        """Rotação (0, 1 ou 2 eixos) que põe a gravidade do trecho onde estava a de referência."""
        g = np.median(seg, axis=0) * lsb
        if self.gref is None:                                      # começo do sinal: orienta pelas gravidades do treino, se houver
            k, d = 0, 9.0
            for ref in self.refs:
                for r in range(3):
                    dr = float(np.linalg.norm(np.roll(g, r) - ref))
                    if dr < d:
                        k, d = r, dr
            if d > 0.25:                                           # montagem diferente da do treino (ou sem referência): confia na FIFO
                k = 0
            self.gref = np.roll(g, k)
            return k
        d = [float(np.linalg.norm(np.roll(g, k) - self.gref)) for k in range(3)]
        k = int(np.argmin(d))
        if d[k] > 0.25:                                            # nenhuma rotação explica: o sensor foi movido, nova referência
            self.gref = g
            return 0
        self.gref = 0.95 * self.gref + 0.05 * np.roll(g, k)
        return k


class LeitorSerial:
    """Lê o sensor pela UART (USB serial do ESP32-C3) numa thread e alimenta o Fluxo. Se a porta some (cabo solto), tenta de novo."""

    BAUD = 921600                                                  # na USB nativa do C3 é ignorado

    def __init__(self, fluxo, com):
        self.f, self.com, self.fim = fluxo, com, threading.Event()
        threading.Thread(target=self._laco, daemon=True).start()

    def shutdown(self):
        self.fim.set()

    def _laco(self):
        f = self.f
        while not self.fim.is_set():
            try:
                s = serial.Serial()
                s.port, s.baudrate, s.timeout = self.com, self.BAUD, 0.1
                s.dtr = s.rts = False                              # abrir com DTR/RTS ligados reinicia o ESP32-C3
                s.open()
            except (serial.SerialException, OSError) as e:
                f.erro = f"não foi possível abrir {self.com}: {(str(e).splitlines() or ['?'])[0][:80]}"
                self.fim.wait(1.5)
                continue
            f.erro = ""
            try:
                self._sessao(s)
            except (serial.SerialException, OSError):
                f.erro = f"{self.com} desconectada, tentando de novo..."
            finally:
                f.conectado = False
                try:
                    s.close()
                except Exception:
                    pass
            self.fim.wait(1.0)

    def _sessao(self, s):
        f, buf, ola, pedido = self.f, bytearray(), False, 0.0
        while not self.fim.is_set():
            if not ola and time.monotonic() - pedido > 2:
                s.write(b"?\n")                                    # pede o #HELLO (a placa pode ter acabado de abrir)
                pedido = time.monotonic()
            buf += s.read(4096)
            for tipo, a, b in quadros_serial(buf):
                if tipo == "t" and a.startswith("#HELLO "):
                    try:
                        d = json.loads(a[7:])
                        fs, lsb = float(d["fs"]), float(d["lsb_g"])
                    except (ValueError, KeyError):
                        continue
                    f.zerar()
                    f.fs, f.lsb, f.device, f.conectado, ola = fs, lsb, str(d.get("device", "sensor")), True, True
                elif tipo == "t" and a.startswith("#STAT "):
                    f.stat = a[6:]
                elif tipo == "crc":
                    f.crc_ruim += 1
                elif tipo == "q" and ola:
                    f.entrada(a, b)


def grupo(c):
    """Família de uma feature, pelo nome."""
    if c == "fr":
        return "rotação"
    if c.startswith(("rms", "crest", "kurt")):
        return "tempo"
    if c.startswith("ax_rad"):
        return "eixos"
    if c.startswith(("centroid", "hf")):
        return "forma"
    if c.startswith("b"):
        return "bandas"
    return "razões" if c[0] == "r" else "ordens" if c[0] == "o" else "outros"


def detalhes_modelo(caminho, b, classes):
    """Resumo do arquivo do modelo para a barra lateral."""
    m, feats = b["model"], list(b["features"])
    p = m.get_params() if hasattr(m, "get_params") else {}
    nomes = {"RandomForestClassifier": "Random Forest", "ExtraTreesClassifier": "Extra Trees", "SVC": "SVM",
             "LogisticRegression": "Regressão logística", "HistGradientBoostingClassifier": "Gradient Boosting",
             "MLPClassifier": "Rede MLP", "Pipeline": "Pipeline"}
    alg = nomes.get(type(m).__name__, type(m).__name__)
    extra = [t for t in (f"{p['n_estimators']} árvores" if "n_estimators" in p else "",
                         f"folha mín. {p['min_samples_leaf']}" if "min_samples_leaf" in p else "",
                         f"pesos {p['class_weight']}" if p.get("class_weight") else "") if t]
    fam: dict[str, int] = {}
    for c in feats:
        fam[grupo(c)] = fam.get(grupo(c), 0) + 1
    imp = None
    if getattr(m, "feature_importances_", None) is not None:
        imp: dict[str, float] = {}
        for c, v in zip(feats, m.feature_importances_):
            imp[grupo(c)] = imp.get(grupo(c), 0.0) + float(v)
        imp = sorted(imp.items(), key=lambda kv: -kv[1])
    win = b.get("win_s")
    return {"arquivo": Path(caminho).name, "tamanho": os.path.getsize(caminho),
            "salvo": time.strftime("%d/%m/%Y %H:%M", time.localtime(os.path.getmtime(caminho))),
            "algoritmo": alg + (" · " + " · ".join(extra) if extra else ""), "treino": b.get("trained_on", "?"),
            "janela": win, "fs": b.get("fs"), "n_feats": len(feats), "familias": fam, "importancia": imp, "classes": classes,
            "aviso": f"janela do modelo ({win:g} s) difere da usada aqui ({WIN_S:g} s)" if win and abs(win - WIN_S) > 1e-6 else ""}


class Fluxo:
    """Servidor do sensor + classificação. A tela só lê atributos (atribuições atômicas, sem trava)."""

    def __init__(self):
        self.modelo, self.detalhes = None, {}                  # modelo = (estimador, features, classes), trocado de uma vez só
        self.fr_ref = None                                     # rotação (Hz) em que o modelo foi treinado, se ele declarar `fr_hz`
        self.rpm, self.limiar, self.suave = 1800.0, 0.6, 3
        self.srv, self.ws, self.erro = None, None, ""
        self.modo, self.stat, self.crc_ruim = "uart", "", 0     # fonte do sinal: "uart" (sensor) ou "ws" (simuladores)
        self.linha: list[tuple[float, str]] = []              # (instante, classe) para a linha do tempo
        self.zerar()

    def zerar(self):
        self.fs, self.lsb, self.device = 1600.0, 0.0039, ""
        self.buf = np.zeros((0, 3), np.float32)
        self.ruim = np.zeros(0, bool)                          # True onde a amostra foi refeita (pacote perdido)
        self.total = self.proximo = 0
        self.last_seq = None
        self.hist: list[np.ndarray] = []
        refs = self.reparo.refs if hasattr(self, "reparo") else []     # o modelo carregado sobrevive ao zerar()
        self.reparo, self.reparar = Reparo(), True
        self.reparo.refs = refs                # `reparar` = False só para testar o sinal bruto
        self.lost, self.conectado, self.t_ultimo = 0, False, 0.0
        self.resultado, self.nota = None, ""

    @property
    def faixa(self):
        fr0 = self.rpm / 60.0
        return fr0 * 0.75, fr0 * 1.25                          # onde procurar o 1×

    @property
    def classes(self):
        return self.modelo[2] if self.modelo else []

    def carregar(self, caminho):
        """Troca o modelo (pode ser feito com o sensor transmitindo). Levanta ValueError se o arquivo não servir."""
        b = joblib.load(caminho)
        if not (isinstance(b, dict) and "model" in b and "features" in b):
            raise ValueError("não é um modelo deste projeto (esperado um dicionário com 'model' e 'features')")
        model, feats = b["model"], list(b["features"])
        teste = np.random.default_rng(0).normal(0, 0.02, (1, int(WIN_S * 1666), 3))
        falta = sorted(set(feats) - set(features(teste, 1666.0, 30.0)))
        if falta:
            raise ValueError(f"o modelo usa features que este inferidor não calcula ({', '.join(falta[:3])}...)")
        classes = [str(c) for c in model.classes_]
        det = detalhes_modelo(caminho, b, classes)
        self.modelo, self.detalhes = (model, feats, classes), det
        self.fr_ref = float(b["fr_hz"]) if b.get("fr_hz") else None
        self.reparo.refs = [np.array(v, float) for v in b.get("gravidade_g", [])]
        self.hist, self.resultado, self.linha = [], None, []

    # ---- servidor
    def iniciar_serial(self, com):
        self.modo, self.erro, self.stat, self.crc_ruim = "uart", "", "", 0
        self.zerar()
        self.srv = LeitorSerial(self, com)

    def iniciar(self, porta):
        self.modo = "ws"
        self.srv = serve(self.atender, "0.0.0.0", porta, max_size=None)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def parar(self):
        srv, ws, self.srv, self.conectado = self.srv, self.ws, None, False
        for fn in ((ws.close if ws else None), (srv.shutdown if srv else None)):
            if fn:
                threading.Thread(target=lambda f=fn: self._seguro(f), daemon=True).start()

    @staticmethod
    def _seguro(fn):
        try:
            fn()
        except Exception:
            pass

    def atender(self, ws):
        """Uma conexão de sensor."""
        if self.ws is not None and self.ws is not ws:          # um sensor por vez: o novo substitui o antigo
            self._seguro(self.ws.close)
        self.ws = ws
        self.zerar()
        self.conectado = True
        try:
            for msg in ws:
                if isinstance(msg, str):
                    d = json.loads(msg)
                    if d.get("type") == "hello":
                        self.fs, self.lsb = float(d["fs"]), float(d["lsb_g"])
                        self.device = str(d.get("device", "sensor"))
                        ws.send(json.dumps({"type": "welcome", "server": "inferidor", "protocol": 1, "recording": False}))
                    elif d.get("type") == "ping":
                        ws.send(json.dumps({"type": "pong"}))
                    continue
                for seq, raw in pacotes(msg):
                    self.entrada(seq, raw)
        except Exception:
            pass
        finally:
            if self.ws is ws:
                self.ws, self.conectado, self.resultado = None, False, None

    def entrada(self, seq, raw):
        n = len(raw)
        if self.last_seq is not None:
            salto = (seq - self.last_seq - 1) & 0xFFFF
            if 0 < salto < 0x8000:                             # perdeu pacotes: refaz o buraco para manter o tempo certo
                self.lost += salto
                self.anexar(*self.reparo.alimentar(raw[:0], self.lsb, True))   # solta o que esperava antes do buraco
                self.reparo.recomecar()
                self.refazer(salto * n)
        self.last_seq = seq
        self.t_ultimo = time.monotonic()
        fs = self.fs
        if self.reparar:
            self.anexar(*self.reparo.alimentar(raw, self.lsb))
        else:
            self.anexar(raw.astype(np.float32), np.zeros(n, bool))
        if self.total < self.proximo:
            return
        self.proximo = self.total + int(STEP_S * fs)
        if self.modelo is None:
            self.nota = "carregue um modelo para classificar"
        elif len(self.buf) < MIN_S * fs:
            self.nota = f"enchendo o buffer ({len(self.buf) / fs:.0f}/{MIN_S:.0f} s)"
        elif self.ruim[-int(WIN_S * fs):].mean() > MAX_RUIM:
            self.nota = (f"perda de pacotes: {self.ruim[-int(WIN_S * fs):].mean():.0%} da janela refeita "
                         f"(máx. {MAX_RUIM:.0%}), mantendo o último resultado")
        else:
            try:
                self.classificar()
            except Exception as e:                             # um erro aqui não pode derrubar a conexão do sensor
                self.nota = f"erro ao classificar: {e}"

    def anexar(self, x, ruim):
        """Entrada do reparo: amostras boas vão direto ao buffer; os trechos refeitos (evento da FIFO) são preenchidos
        com o mesmo método dos pacotes perdidos."""
        if not len(x):
            return
        x = x * np.float32(self.lsb)
        bordas = np.r_[0, np.flatnonzero(ruim[1:] != ruim[:-1]) + 1, len(x)]
        for a, b in zip(bordas[:-1], bordas[1:]):
            if ruim[a]:
                self.refazer(b - a)
            else:
                self.juntar(x[a:b], False)
                self.total += b - a

    def juntar(self, x, ruim):
        """Acrescenta amostras ao buffer (e à máscara de refeitas), guardando só o necessário."""
        k = int((LONG_S + WIN_S) * self.fs)
        self.buf = np.concatenate([self.buf, x])[-k:]
        self.ruim = np.concatenate([self.ruim, np.full(len(x), ruim)])[-k:]

    def refazer(self, m):
        """Pacotes perdidos: preenche as `m` amostras que faltam, para o buffer continuar alinhado no tempo e a janela não ser
        jogada fora. O motor é quase periódico, então cada amostra faltante é copiada de uma ou mais rotações antes (posição
        fracionária, interpolada); isso mantém o 1× e os harmônicos no lugar e o nível de ruído, o que uma reta entre as
        pontas não faz. Buraco longo (sensor travado): descarta o buffer, é melhor esperar do que inventar."""
        fs, buf = self.fs, self.buf
        if m > MAX_FURO_S * fs:
            self.buf, self.ruim = buf[:0], self.ruim[:0]
            return
        fr = self.fr_ref or (self.resultado["fr"] if self.resultado is not None else float("nan"))
        P = fs / (fr if np.isfinite(fr) and fr > 0 else self.rpm / 60.0)       # período da rotação, em amostras
        n0 = len(buf)
        if n0 < 3 * P + 2:                                     # quase sem histórico: repete a última amostra
            novo = np.repeat(buf[-1:] if n0 else np.zeros((1, 3), np.float32), m, axis=0)
        else:
            i = np.arange(m)
            src = n0 + i - np.ceil((i + 1) / P) * P            # sempre dentro do que já chegou (< n0)
            x = np.arange(n0)
            novo = np.stack([np.interp(src, x, buf[:, a]) for a in range(3)], 1).astype(np.float32)
        self.juntar(novo, True)
        self.total += m

    def classificar(self):
        model, feats, classes = self.modelo                    # uma leitura só: a troca de modelo não pega no meio
        fs, t0 = self.fs, time.perf_counter()
        janela = self.buf[-int(WIN_S * fs):]
        rms = janela.std(axis=0) * 1000
        fr = estimar_fr(self.buf[-int(LONG_S * fs):], fs, self.faixa)
        if rms.max() < PARADO_MG:                              # sem vibração: o modelo não tem classe "parado", então não classifica
            self.hist = []
            self.nota = ""
            self.resultado = {"probs": np.zeros(len(classes)), "classes": classes, "conf": 1.0, "classe": "parado", "melhor": "parado",
                              "ruim": float(self.ruim[-int(WIN_S * fs):].mean()), "fr": fr, "rms_mg": rms, "um_x": 0.0,
                              "ms": (time.perf_counter() - t0) * 1000, "t": time.strftime("%H:%M:%S")}
            self.linha = (self.linha + [(time.time(), "parado")])[-400:]
            return
        # modelo com `fr_hz` (treinado numa rotação só): usa essa rotação, como no treino; a estimada só serve de aviso.
        # Sem `fr_hz`: usa a estimada e, com o motor parado, uma rotação neutra, como no treino.
        fr_uso = self.fr_ref or (fr if np.isfinite(fr) else 30.0)
        F = features(self.buf[-int(WIN_S * fs):][None], fs, fr_uso)
        self.hist = (self.hist + [model.predict_proba(np.array([[F[k][0] for k in feats]]))[0]])[-8:]
        p = np.mean([h for h in self.hist[-self.suave:] if len(h) == len(classes)], axis=0)
        k = int(p.argmax())
        classe = classes[k] if p[k] >= self.limiar else "incerto"
        w = np.hanning(len(janela))
        sp = np.abs(np.fft.rfft((janela - janela.mean(0)) * w[:, None], axis=0)) * 2 / w.sum()
        fq = np.fft.rfftfreq(len(janela), 1 / fs)
        um_x = float(sp[np.abs(fq - fr_uso) < 1.0].max() * 1000)          # amplitude do 1× (mg), no pior eixo
        self.nota = (f"rotação {fr:.1f} Hz fora do regime do treino ({self.fr_ref:.1f} Hz): resultado não confiável"
                     if self.fr_ref and np.isfinite(fr) and abs(fr - self.fr_ref) > 1.0 else "")
        if self.fr_ref and um_x < SEM_1X_MG:                   # tem vibração mas não é o motor girando na rotação do treino
            classe = "incerto"
            self.nota = f"sem 1× em {fr_uso:.1f} Hz ({um_x:.1f} mg): a vibração não vem do motor girando nessa rotação"
        self.resultado = {"probs": p, "classes": classes, "conf": float(p[k]), "classe": classe, "melhor": classes[k],
                          "ruim": float(self.ruim[-int(WIN_S * fs):].mean()), "fr": fr, "rms_mg": rms, "um_x": um_x,
                          "ms": (time.perf_counter() - t0) * 1000, "t": time.strftime("%H:%M:%S")}
        self.linha = (self.linha + [(time.time(), classe)])[-400:]


# ------------------------------------------------------------------------------------------------ tela
BG, PANEL, PANEL2, BORDER = "#0b0f14", "#111722", "#161e2c", "#1f2a3b"
FG, MUTED, GRID = "#e7edf5", "#8a9bb0", "#1b2536"
ACCENT, OK, WARN, BAD = "#4cc2ff", "#4ade80", "#fbbf24", "#ff5d6c"
AXIS_COLORS = ["#4cc2ff", "#ffb347", "#7ee08a"]
COR = {"normal": OK, "parado": "#6b7a90", "desbalanceado_leve": WARN, "desbalanceado_forte": BAD, "folga": "#e879f9",
       "desalinhado": "#22d3ee", "incerto": "#475569"}
NOME = {"parado": "MOTOR PARADO", "desbalanceado_leve": "DESBALANCEADO LEVE", "desbalanceado_forte": "DESBALANCEADO FORTE",
        "folga": "FOLGA (parafuso frouxo)"}
cor = lambda c: COR.get(c, "#7aa2f7")
nome = lambda c: NOME.get(c, c.replace("_", " ").upper())


def nice_ticks(a, b, n=5):
    if not b > a:
        return [a]
    raw = (b - a) / n
    p = 10 ** math.floor(math.log10(raw))
    f = raw / p
    step = (1 if f < 1.5 else 2 if f < 3 else 5 if f < 7 else 10) * p
    v = math.ceil(a / step - 1e-9) * step
    out = []
    while v <= b + step * 1e-6:
        out.append(0.0 if abs(v) < step * 1e-9 else round(v, 12))
        v += step
    return out


class Plot:
    """Gráfico de linhas simples num Canvas (eixos, grade, séries decimadas, linhas verticais)."""
    L, R, T, B = 54, 12, 14, 24

    def __init__(self, parent, height):
        self.cv = tk.Canvas(parent, bg=PANEL, highlightthickness=0, height=height)

    def draw(self, series, xr, yr, ylog=False, xfmt=None, ylabel="", vlines=(), empty=""):
        cv = self.cv
        cv.delete("all")
        w, h = cv.winfo_width(), cv.winfo_height()
        if w < 80 or h < 60:
            return
        L, R, T, B = self.L, self.R, self.T, self.B
        pw, ph = w - L - R, h - T - B
        x0, x1 = xr
        y0, y1 = yr

        def fy(v):
            if ylog:
                lo, hi = math.log10(y0), math.log10(y1)
                return T + (1 - (np.log10(np.maximum(v, y0)) - lo) / (hi - lo)) * ph
            return T + (1 - (v - y0) / (y1 - y0)) * ph

        fx = lambda v: L + (v - x0) / (x1 - x0) * pw
        yt = [10 ** e for e in range(math.ceil(math.log10(y0)), math.floor(math.log10(y1)) + 1)] if ylog else nice_ticks(y0, y1, 5)
        ystep = (yt[1] - yt[0]) if len(yt) > 1 else 1
        dec = 0 if ylog else max(0, -math.floor(math.log10(ystep) + 1e-9))
        for v in yt:
            y = fy(v)
            cv.create_line(L, y, L + pw, y, fill=GRID)
            cv.create_text(L - 6, y, text=(f"{v:g}" if ylog else f"{v:.{dec}f}"), fill=MUTED, anchor="e", font=("Consolas", 8))
        for v in nice_ticks(x0, x1, max(3, pw // 90)):
            x = fx(v)
            cv.create_line(x, T, x, T + ph, fill=GRID)
            anchor = "ne" if x > L + pw - 24 else "nw" if x < L + 12 else "n"
            cv.create_text(x, T + ph + 5, text=(xfmt(v) if xfmt else f"{v:g}"), fill=MUTED, anchor=anchor, font=("Consolas", 8))
        if ylabel:
            cv.create_text(L + 6, T + 2, text=ylabel, fill=MUTED, anchor="nw", font=("Consolas", 8))
        for xs, ys, color in series:
            if len(xs) < 2:
                continue
            px = L + (xs - x0) / (x1 - x0) * pw
            py = np.clip(fy(ys), T, T + ph)
            if len(px) > 2 * pw:                                     # decimação min/max por coluna de pixel
                k = -(-len(px) // pw)
                cols = len(px) // k
                m = cols * k
                a = py[:m].reshape(cols, k)
                px = np.repeat(px[:m].reshape(cols, k)[:, 0], 2)
                py = np.stack([a.min(1), a.max(1)], 1).ravel()
            cv.create_line(np.column_stack([px, py]).ravel().tolist(), fill=color, width=1)
        for x, color, label in vlines:
            if x0 <= x <= x1:
                cv.create_line(fx(x), T, fx(x), T + ph, fill=color, dash=(3, 4))
                cv.create_text(fx(x) + 3, T + 16, text=label, fill=color, anchor="nw", font=("Consolas", 8))
        if empty:
            cv.create_text(L + pw / 2, T + ph / 2, text=empty, fill=MUTED, font=("Consolas", 10))


class App(tk.Tk):
    def __init__(self, args):
        super().__init__()
        self.title("Inferidor de falhas em motor")
        self.geometry("1240x860")
        self.minsize(1000, 700)
        self.configure(bg=BG)
        self._style()
        self.fluxo = Fluxo()
        self.shot, self._closing = args.shot, False
        self.v_porta = tk.StringVar(value=str(args.porta))
        self.v_fonte = tk.StringVar(value=args.serial or self._porta_padrao())
        self.v_rpm = tk.StringVar(value=f"{args.rpm:g}")
        self.v_limiar = tk.DoubleVar(value=60)
        self.v_suave = tk.DoubleVar(value=3)
        self._build()
        modelo = args.modelo or self._ultimo_modelo() or next(iter(sorted((HERE / "modelos").glob("*.joblib")) + sorted((PACOTE / "modelos").glob("*.joblib"))), None)
        if modelo:
            self._carregar(modelo)
        if args.iniciar:
            self._toggle_escuta()
        signal.signal(signal.SIGINT, lambda *_: self.after(0, self._close))     # Ctrl+C no terminal
        self.protocol("WM_DELETE_WINDOW", self._close)
        self.after(100, self._tick)
        if self.shot:
            self.after(int(args.shot_after * 1000), self._take_shot)

    # ------------------------------------------------------------------ visual
    def _style(self):
        s = ttk.Style(self)
        s.theme_use("clam")
        s.configure(".", background=PANEL, foreground=FG, fieldbackground=PANEL2, bordercolor=BORDER,
                    lightcolor=PANEL2, darkcolor=PANEL2, troughcolor=PANEL2, font=("Segoe UI", 9))
        s.configure("TFrame", background=PANEL)
        s.configure("TLabel", background=PANEL, foreground=FG)
        s.configure("Muted.TLabel", foreground=MUTED)
        s.configure("Val.TLabel", foreground=ACCENT, font=("Consolas", 9))
        s.configure("TLabelframe", background=PANEL, bordercolor=BORDER)
        s.configure("TLabelframe.Label", background=PANEL, foreground=MUTED, font=("Segoe UI", 9, "bold"))
        s.configure("TButton", background=PANEL2, foreground=FG, padding=(8, 4), borderwidth=1)
        s.map("TButton", background=[("active", "#1b2638"), ("disabled", PANEL)], foreground=[("disabled", MUTED)])
        s.configure("Accent.TButton", background="#1f6f9f", foreground="#ffffff")
        s.map("Accent.TButton", background=[("active", "#2a86bd")])
        s.configure("Horizontal.TScale", background=PANEL, troughcolor=PANEL2)
        s.configure("TCombobox", fieldbackground=PANEL2, background=PANEL2, foreground=FG, arrowcolor=FG)
        s.map("TCombobox", fieldbackground=[("readonly", PANEL2)], foreground=[("readonly", FG)], selectbackground=[("readonly", PANEL2)],
              selectforeground=[("readonly", FG)])
        self.option_add("*TCombobox*Listbox.background", PANEL2)
        self.option_add("*TCombobox*Listbox.foreground", FG)

    def _section(self, parent, title):
        lf = ttk.LabelFrame(parent, text=title, padding=(8, 4))
        lf.pack(fill="x", pady=(0, 6))
        return lf

    def _scale(self, parent, text, var, lo, hi, fmt):
        f = ttk.Frame(parent)
        f.pack(fill="x", pady=1)
        top = ttk.Frame(f)
        top.pack(fill="x")
        ttk.Label(top, text=text).pack(side="left")
        val = ttk.Label(top, style="Val.TLabel")
        val.pack(side="right")
        ttk.Scale(f, from_=lo, to=hi, variable=var, orient="horizontal").pack(fill="x")
        upd = lambda *_: val.config(text=fmt(var.get()))
        var.trace_add("write", upd)
        upd()

    def _build(self):
        root = ttk.Frame(self, padding=8)
        root.pack(fill="both", expand=True)
        root.columnconfigure(1, weight=1)
        root.rowconfigure(0, weight=1)

        left = ttk.Frame(root, width=310)
        left.grid(row=0, column=0, sticky="ns", padx=(0, 8))
        left.grid_propagate(False)

        sec = self._section(left, "Modelo")
        ttk.Button(sec, text="Carregar outro modelo (.joblib)...", style="Accent.TButton", command=self._escolher_modelo).pack(fill="x")
        self.lbl_modelo = ttk.Label(sec, style="Muted.TLabel", wraplength=280, text="nenhum modelo carregado")
        self.lbl_modelo.pack(anchor="w", pady=(4, 0))
        self.det = ttk.Frame(sec)
        self.det.pack(fill="x", pady=(4, 0))

        sec = self._section(left, "Sensor")
        ttk.Label(sec, text="Fonte do sinal (UART = sensor na porta serial):", style="Muted.TLabel").pack(anchor="w")
        self.cb_fonte = ttk.Combobox(sec, textvariable=self.v_fonte, values=self._fontes(), state="readonly",
                                     postcommand=lambda: self.cb_fonte.config(values=self._fontes()))
        self.cb_fonte.pack(fill="x", pady=(2, 4))
        self.e_url = ttk.Entry(sec, state="readonly")
        self.e_url.pack(fill="x", pady=(0, 4))
        pf = ttk.Frame(sec)
        pf.pack(fill="x")
        ttk.Label(pf, text="Porta WebSocket").pack(side="left")
        ttk.Entry(pf, textvariable=self.v_porta, width=7).pack(side="left", padx=6)
        self.btn_escuta = ttk.Button(pf, text="Iniciar escuta", style="Accent.TButton", command=self._toggle_escuta)
        self.btn_escuta.pack(side="right")
        self.lbl_sensor = ttk.Label(sec, text="escuta desligada", foreground=BAD, wraplength=280)
        self.lbl_sensor.pack(anchor="w", pady=(4, 0))
        self.v_porta.trace_add("write", lambda *_: self._url())

        sec = self._section(left, "Motor")
        rf = ttk.Frame(sec)
        rf.pack(fill="x")
        ttk.Label(rf, text="Rotação aproximada").pack(side="left")
        ttk.Label(rf, text="rpm").pack(side="right")
        ttk.Combobox(rf, textvariable=self.v_rpm, values=["1200", "1800", "2700"], width=7).pack(side="right", padx=6)
        self.lbl_faixa = ttk.Label(sec, style="Muted.TLabel")
        self.lbl_faixa.pack(anchor="w", pady=(2, 0))

        sec = self._section(left, "Decisão")
        self._scale(sec, "Limiar de confiança", self.v_limiar, 30, 95, lambda x: f"{x:.0f} %")
        self._scale(sec, "Média de janelas", self.v_suave, 1, 8, lambda x: f"{x:.0f}")
        ttk.Label(sec, style="Muted.TLabel", wraplength=280,
                  text="Abaixo do limiar a resposta é INCERTO. Mais janelas = resposta mais estável, porém mais lenta.").pack(anchor="w", pady=(4, 0))

        right = ttk.Frame(root)
        right.grid(row=0, column=1, sticky="nsew")
        right.columnconfigure(0, weight=1)
        right.rowconfigure(3, weight=1)
        right.rowconfigure(4, weight=1)

        card = tk.Frame(right, bg=PANEL2, highlightbackground=BORDER, highlightthickness=1)
        card.grid(row=0, column=0, sticky="ew")
        card.columnconfigure(0, weight=1)
        self.lbl_diag = tk.Label(card, text="", bg=PANEL2, fg=MUTED, font=("Segoe UI", 30, "bold"), anchor="w")
        self.lbl_diag.grid(row=0, column=0, sticky="ew", padx=16, pady=(10, 0))
        self.lbl_sub = tk.Label(card, text="", bg=PANEL2, fg=MUTED, font=("Segoe UI", 11), anchor="w")
        self.lbl_sub.grid(row=1, column=0, sticky="ew", padx=16, pady=(0, 10))
        self.lbl_stats = tk.Label(card, text="", bg=PANEL2, fg=MUTED, font=("Consolas", 9), justify="left", anchor="e")
        self.lbl_stats.grid(row=0, column=1, rowspan=2, padx=16)
        self.lbl_sub.config(justify="left")
        self.card = card

        self.cv_bars = tk.Canvas(right, bg=PANEL, highlightthickness=0, height=150)
        self.cv_bars.grid(row=1, column=0, sticky="ew", pady=(8, 0))
        self.cv_time = tk.Canvas(right, bg=PANEL, highlightthickness=0, height=62)
        self.cv_time.grid(row=2, column=0, sticky="ew", pady=(8, 0))
        self.p_wave = Plot(right, 200)
        self.p_wave.cv.grid(row=3, column=0, sticky="nsew", pady=(8, 0))
        self.p_spec = Plot(right, 200)
        self.p_spec.cv.grid(row=4, column=0, sticky="nsew", pady=(8, 0))
        self._url()

    # ------------------------------------------------------------------ ações
    WS = "WebSocket (simuladores)"

    def _fontes(self):
        """Portas seriais presentes (ESP32-C3 em USB nativo = VID 303A) mais a opção WebSocket para os simuladores."""
        coms = [f"{p.device} · {p.description.split(' (')[0]}" for p in sorted(list_ports.comports(), key=lambda p: p.device)] \
            if list_ports else []
        return coms + [self.WS]

    def _porta_padrao(self):
        if list_ports:
            for p in list_ports.comports():
                if p.vid == 0x303A:
                    return f"{p.device} · {p.description.split(' (')[0]}"
        return self.WS

    def _url(self):
        try:
            ip = socket.gethostbyname(socket.gethostname())
        except OSError:
            ip = "<ip-deste-pc>"
        self.e_url.config(state="normal")
        self.e_url.delete(0, "end")
        self.e_url.insert(0, f"ws://{ip}:{self.v_porta.get()}/ws/device")
        self.e_url.config(state="readonly")

    def _ultimo_modelo(self):
        """Último modelo carregado pela interface (guardado ao lado do programa), se o arquivo ainda existir."""
        try:
            p = Path(json.loads(CONFIG.read_text("utf-8"))["modelo"])
            return p if p.is_file() else None
        except Exception:
            return None

    def _escolher_modelo(self):
        ultimo = self._ultimo_modelo()
        p = filedialog.askopenfilename(title="Escolha o modelo (.joblib)", initialdir=(ultimo.parent if ultimo else HERE / "modelos"),
                                       filetypes=[("Modelo joblib", "*.joblib"), ("Todos os arquivos", "*.*")])
        if p:
            self._carregar(p, lembrar=True)

    def _carregar(self, caminho, lembrar=False):
        """Se o arquivo não servir, o modelo anterior continua valendo."""
        try:
            self.fluxo.carregar(caminho)
        except Exception as e:
            aviso = f"não foi possível carregar {Path(caminho).name}: {(str(e).splitlines() or [type(e).__name__])[0][:90]}"
            self.lbl_modelo.config(text=aviso, foreground=BAD)
            self.after(8000, lambda: self.lbl_modelo.cget("text") == aviso and self.lbl_modelo.config(text=""))
            return
        self.lbl_modelo.config(text="", foreground=FG)
        if self.fluxo.fr_ref:                                      # a faixa de busca do 1× passa a ser a do modelo
            self.v_rpm.set(f"{self.fluxo.fr_ref * 60:.0f}")
        self._detalhes()
        if lembrar:
            try:
                CONFIG.write_text(json.dumps({"modelo": str(Path(caminho).resolve())}), "utf-8")
            except OSError:
                pass

    def _detalhes(self):
        """Resumo do modelo carregado na barra lateral."""
        for w in self.det.winfo_children():
            w.destroy()
        d = self.fluxo.detalhes
        if not d:
            return

        def linha(chave, valor, cor_=FG):
            r = ttk.Frame(self.det)
            r.pack(fill="x", pady=1)
            ttk.Label(r, text=chave, style="Muted.TLabel", width=12).pack(side="left", anchor="n")
            tk.Label(r, text=valor, bg=PANEL, fg=cor_, font=("Segoe UI", 9), justify="left", anchor="w",
                     wraplength=180).pack(side="left", fill="x")

        linha("arquivo", f"{d['arquivo']} ({d['tamanho'] / 1e6:.1f} MB)")
        linha("salvo em", d["salvo"])
        linha("algoritmo", d["algoritmo"])
        linha("treinado com", f"dados '{d['treino']}'")
        if d["janela"]:
            linha("janela", f"{d['janela']:g} s" + (f" · {d['fs']:g} Hz" if d["fs"] else ""))
        linha("entradas", f"{d['n_feats']} features: " + " · ".join(f"{k} {v}" for k, v in d["familias"].items()))
        if d["aviso"]:
            linha("atenção", d["aviso"], BAD)
        r = ttk.Frame(self.det)
        r.pack(fill="x", pady=1)
        ttk.Label(r, text=f"{len(d['classes'])} classes", style="Muted.TLabel", width=12).pack(side="left", anchor="n")
        col = ttk.Frame(r)
        col.pack(side="left", fill="x")
        for c in d["classes"]:
            tk.Label(col, text="● " + (nome(c).lower() if c in NOME else c), bg=PANEL, fg=cor(c), anchor="w",
                     font=("Segoe UI", 9)).pack(anchor="w")
        if d["importancia"]:
            ttk.Label(self.det, style="Muted.TLabel", wraplength=280, text="Peso de cada grupo nas árvores (Gini); "
                      "grupos são redundantes, então é só uma pista:").pack(anchor="w", pady=(6, 2))
            cv = tk.Canvas(self.det, bg=PANEL, highlightthickness=0, width=280, height=16 * len(d["importancia"]))
            cv.pack(anchor="w")
            top = max(v for _, v in d["importancia"]) or 1.0
            for i, (g, v) in enumerate(d["importancia"]):
                y = 16 * i
                cv.create_text(0, y + 8, text=g, fill=FG, anchor="w", font=("Segoe UI", 8))
                cv.create_rectangle(62, y + 3, 62 + 160 * v / top, y + 13, fill=ACCENT, outline="")
                cv.create_text(228, y + 8, text=f"{v:.0%}", fill=MUTED, anchor="w", font=("Consolas", 8))

    def _toggle_escuta(self):
        f = self.fluxo
        if f.srv is not None:
            f.parar()
            f.zerar()
            return
        fonte = self.v_fonte.get()
        try:
            if fonte == self.WS:
                f.iniciar(int(self.v_porta.get()))
                f.erro = ""
            elif serial is None:
                f.erro = "falta o pyserial (pip install pyserial) para ler a porta serial"
            else:
                f.iniciar_serial(fonte.split(" · ")[0].strip())
        except (OSError, ValueError) as e:
            f.erro = f"não foi possível escutar: {e}"

    def _ler_controles(self):
        f = self.fluxo
        try:
            f.rpm = max(60.0, float(self.v_rpm.get().replace(",", ".")))
        except ValueError:
            pass
        f.limiar, f.suave = self.v_limiar.get() / 100, int(round(self.v_suave.get()))
        self.lbl_faixa.config(text=f"1× procurado em {f.faixa[0]:.0f}–{f.faixa[1]:.0f} Hz")

    # ------------------------------------------------------------------ laço de tela
    def _tick(self):
        if self._closing:
            return
        try:
            self._ler_controles()
            self._textos()
            self._barras()
            self._tempo()
            self._sinal()
        finally:
            self.after(100, self._tick)

    def _textos(self):
        f = self.fluxo
        stale = f.conectado and time.monotonic() - f.t_ultimo > STALE_S
        ligado = f.srv is not None
        self.btn_escuta.config(text="Parar escuta" if ligado else "Iniciar escuta")
        if f.erro and not ligado:
            self.lbl_sensor.config(text=f.erro, foreground=BAD)
        elif not ligado:
            self.lbl_sensor.config(text="escuta desligada", foreground=BAD)
        elif not f.conectado:
            self.lbl_sensor.config(text=f.erro or "aguardando o sensor conectar...", foreground=BAD if f.erro else WARN)
        else:
            self.lbl_sensor.config(text=f"{f.device}: {f.fs:.0f} Hz · pacotes perdidos {f.lost}"
                                        + (f" · CRC ruim {f.crc_ruim}" if f.crc_ruim else "") + (" · SEM DADOS" if stale else "")
                                        + (f"\n{f.stat}" if f.stat else ""),
                                   foreground=WARN if stale else OK)
        r = f.resultado
        if f.modelo is None:
            txt, c, sub = "SEM MODELO", MUTED, "clique em Carregar modelo, à esquerda"
        elif not ligado:
            txt, c, sub = "ESCUTA DESLIGADA", MUTED, "clique em Iniciar escuta"
        elif not f.conectado:
            txt, c, sub = "AGUARDANDO SENSOR", MUTED, ("conecte o sensor na porta serial à esquerda" if f.modo == "uart" else "aponte o simulador para a URL à esquerda")
        elif stale:
            txt, c, sub = "SEM DADOS", WARN, "o sensor parou de enviar"
        elif r is None:
            txt, c, sub = "COLETANDO...", MUTED, f.nota
        else:
            txt, c = nome(r["classe"]), cor(r["classe"])
            if r["classe"] == "parado":
                sub = f"vibração {r['rms_mg'].max():.1f} mg, abaixo de {PARADO_MG:g} mg: não há o que classificar"
            else:
                sub = f"confiança {r['conf']:.0%}" + (f" · mais provável: {nome(r['melhor']).lower()}" if r["classe"] == "incerto" else "") \
                      + (f" · {f.nota}" if f.nota else "")
        self.lbl_diag.config(text=txt, fg=c)
        self.lbl_sub.config(text=sub)
        if r is not None and f.conectado:
            rot = f"{r['fr'] * 60:.0f} rpm ({r['fr']:.1f} Hz)" if np.isfinite(r["fr"]) else "sem rotação detectada"
            pk = getattr(self, "_pico", None)
            pico = f"\npico dominante  {pk[0]:.1f} Hz = {pk[0] * 60:.0f} rpm ({pk[1]:.1f} mg)" if pk else ""
            self.lbl_stats.config(text=f"rotação estimada  {rot}{pico}\nrms X/Y/Z  " + " / ".join(f"{v:.1f}" for v in r["rms_mg"])
                                       + f" mg\njanela das {r['t']} · inferência {r['ms']:.0f} ms"
                                       + (f"\namostras refeitas: {r['ruim']:.0%} da janela (pacotes perdidos ou defeito)" if r["ruim"] > 0 else "")
                                       + (f"\ndefeito da FIFO reparado: {f.reparo.eventos} eventos" if f.reparo.eventos else "")
                                       + ("\nreparo suspenso: eventos demais (vibração forte?)" if f.reparo.suspenso else ""))
        else:
            self.lbl_stats.config(text="")
        self.lbl_sub.config(wraplength=max(240, self.card.winfo_width() - self.lbl_stats.winfo_reqwidth() - 130))   # quebra a frase em vez de ser cortada

    def _barras(self):
        cv, f, r = self.cv_bars, self.fluxo, self.fluxo.resultado
        cv.delete("all")
        w = cv.winfo_width()
        classes = r["classes"] if r is not None else f.classes     # as classes do resultado, mesmo se o modelo acabou de trocar
        n = max(len(classes), 1)
        if w < 200 or not classes:
            return
        x0, x1, h = 190, w - 70, 150 / n
        cv.create_text(8, 4, text="Probabilidade por classe (média das últimas janelas)", fill=MUTED, anchor="nw", font=("Segoe UI", 8))
        for i, c in enumerate(classes):
            y = 18 + i * (150 - 22) / n
            hh = (150 - 22) / n
            p = float(r["probs"][i]) if r is not None and f.conectado else 0.0
            cv.create_text(8, y + hh / 2, text=nome(c).lower() if c in NOME else c, fill=FG, anchor="w", font=("Segoe UI", 9))
            cv.create_rectangle(x0, y + 3, x1, y + hh - 3, fill=PANEL2, outline="")
            if p > 0:
                cv.create_rectangle(x0, y + 3, x0 + (x1 - x0) * p, y + hh - 3, fill=cor(c), outline="")
            cv.create_text(x1 + 8, y + hh / 2, text=f"{p:.0%}", fill=FG, anchor="w", font=("Consolas", 9))
        xl = x0 + (x1 - x0) * f.limiar
        cv.create_line(xl, 16, xl, 148, fill=MUTED, dash=(3, 3))
        cv.create_text(xl + 3, 4, text=f"limiar {f.limiar:.0%}", fill=MUTED, anchor="nw", font=("Segoe UI", 8))

    def _tempo(self):
        cv, f = self.cv_time, self.fluxo
        cv.delete("all")
        w = cv.winfo_width()
        if w < 200:
            return
        x0, x1, now = 8, w - 8, time.time()
        cv.create_text(x0, 3, text=f"Diagnóstico nos últimos {TIMELINE_S // 60} min", fill=MUTED, anchor="nw", font=("Segoe UI", 8))
        cv.create_rectangle(x0, 20, x1, 44, fill=PANEL2, outline="")
        fx = lambda t: x0 + (x1 - x0) * (1 - (now - t) / TIMELINE_S)
        for i, (t, c) in enumerate(f.linha):
            fim = f.linha[i + 1][0] if i + 1 < len(f.linha) else t + STEP_S
            fim = min(fim, t + 2.5 * STEP_S)                       # buraco (sensor caiu): deixa em branco
            a, b = max(fx(t), x0), min(fx(fim), x1)
            if b > a:
                cv.create_rectangle(a, 20, b, 44, fill=cor(c), outline="")
        cv.create_text(x0, 48, text=f"-{TIMELINE_S} s", fill=MUTED, anchor="nw", font=("Consolas", 8))
        cv.create_text(x1, 48, text="agora", fill=MUTED, anchor="ne", font=("Consolas", 8))

    def _sinal(self):
        f = self.fluxo
        fs = f.fs
        if not f.conectado or len(f.buf) < int(fs):
            for p, msg in ((self.p_wave, "sem sinal"), (self.p_spec, "sem sinal")):
                p.draw([], (0, 1), (0, 1), empty=msg)
            return
        buf = f.buf
        ac = buf[-int(2 * fs):] - buf[-int(2 * fs):].mean(0)
        m = max(float(np.abs(ac).max()) * 1.15, 0.01)
        self._ylim = m if m > getattr(self, "_ylim", 0) else self._ylim * 0.92 + m * 0.08
        t = (np.arange(len(ac)) - len(ac) + 1) / fs
        self.p_wave.draw([(t, ac[:, a], AXIS_COLORS[a]) for a in range(3)], (-2, 0), (-self._ylim, self._ylim),
                         xfmt=lambda v: f"{v:g} s", ylabel="g (sem DC) · X azul · Y laranja · Z verde")
        seg = buf[-4096:]
        if len(seg) >= 1024:
            x = seg - seg.mean(0)
            w = np.hanning(len(x))[:, None]
            amp = 2 * np.abs(np.fft.rfft(x * w, axis=0)) / w.sum()
            fr_ = np.fft.rfftfreq(len(x), 1 / fs)
            top = 10 ** math.ceil(math.log10(max(amp[2:].max() * 1.3, 2e-4)))
            r = f.resultado
            fr = r["fr"] if r is not None and np.isfinite(r["fr"]) else float("nan")
            marks = [(k * fr, MUTED, f"{k:g}×") for k in (0.5, 1, 2, 3, 4)] if np.isfinite(fr) else []
            # pico dominante do espectro (acima de 2 Hz, pior eixo), com interpolação parabólica entre os bins
            pa = amp.max(axis=1)
            i = 2 + int(pa[2:len(pa) - 1].argmax())
            a0, a1, a2 = np.log(pa[i - 1] + 1e-12), np.log(pa[i] + 1e-12), np.log(pa[i + 1] + 1e-12)
            d = 0.5 * (a0 - a2) / (a0 - 2 * a1 + a2) if (a0 - 2 * a1 + a2) < 0 else 0.0
            f_pk = float((i + max(-0.5, min(0.5, d))) * fs / len(x))
            self._pico = (f_pk, float(pa[i]) * 1000)
            if f_pk <= min(400, fs / 2):
                marks.append((f_pk, ACCENT, f"pico {f_pk:.1f} Hz = {f_pk * 60:.0f} rpm"))
            self.p_spec.draw([(fr_, amp[:, a], AXIS_COLORS[a]) for a in range(3)], (0, min(400, fs / 2)), (1e-4, top), ylog=True,
                             xfmt=lambda v: f"{v:g} Hz", ylabel="g (pico)", vlines=marks)

    # ------------------------------------------------------------------ saída
    def _take_shot(self):
        try:
            from PIL import ImageGrab
            self.attributes("-topmost", True)                      # nada por cima da janela na hora da captura
            self.update()
            time.sleep(0.5)
            self.update()
            x, y, w, h = self.winfo_rootx(), self.winfo_rooty(), self.winfo_width(), self.winfo_height()
            ImageGrab.grab(bbox=(x, y, x + w, y + h)).save(self.shot)
        finally:
            self._close()

    def _close(self):
        if self._closing:
            return
        self._closing = True
        self.fluxo.parar()
        self.destroy()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--modelo", type=Path, help="padrão: o primeiro .joblib da pasta modelos/")
    ap.add_argument("--serial", help="porta serial do sensor (ex.: COM3); sem ela usa o ESP32 achado ou o WebSocket")
    ap.add_argument("--porta", type=int, default=8766, help="porta do WebSocket, para os simuladores")
    ap.add_argument("--rpm", type=float, default=1800, help="rotação aproximada do motor")
    ap.add_argument("--iniciar", action="store_true", help="já começa escutando")
    ap.add_argument("--shot", help="(dev) salva uma captura da janela e fecha")
    ap.add_argument("--shot-after", type=float, default=6.0)
    args = ap.parse_args()
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)             # nítido em telas com escala > 100 %
    except Exception:
        pass
    try:
        App(args).mainloop()
    except KeyboardInterrupt:
        pass
    finally:
        os._exit(0)                                                 # garante o fim mesmo com threads de conexão abertas


if __name__ == "__main__":
    main()
