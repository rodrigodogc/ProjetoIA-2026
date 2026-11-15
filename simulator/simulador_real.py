"""Simulador do motor REAL (script único, janela tkinter): faz o papel do ESP32 + LSM6DS3 e envia o sinal ao inferidor.

Usa as 8 gravações reais de ../coletas (4 classes × 2 lados) e envia ao inferidor (ws://<ip>:8766/ws/device), no mesmo
protocolo do firmware. Três fontes de sinal:

  1. Sintético calibrado: gerado a partir das gravações (harmônicos 1×–8× e ruído colorido por eixo). Permite ajustar
     porcas no eixo (0–3, contínuo), lado, rpm, ganhos, perda de pacotes e o defeito de leitura do sensor.
  2. Gravação real reparada: repete uma gravação real já corrigida (só 4 classes × 2 lados, sem ajuste fino).
  3. Gravação real bruta: repete o arquivo .npy exatamente como o hardware entregou, COM o defeito de leitura da FIFO
     (trechos 0xFFFF e eixos girados). É o teste mais duro para o tratamento em tempo real.

    python simulador_real.py [--url ws://127.0.0.1:8766/ws/device] [--conectar] [--dados ../coletas]

Dependências: numpy, scipy, websockets (e tkinter). Não depende do restante do projeto.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import struct
import threading
import time
from pathlib import Path

import numpy as np
import tkinter as tk
from tkinter import ttk
from websockets.sync.client import connect

HERE = Path(__file__).resolve().parent
FS, G_LSB, RANGE_G = 1666.0, 8192.0, 4          # taxa nominal (Hz), LSB por g (±4 g), faixa
LSB = 1.0 / G_LSB
WIN_S, NH, PKT = 2.0, 8, 32                      # janela de calibração (s), harmônicos sintetizados, amostras por pacote
FR0 = 22.7                                       # rotação medida nas gravações (Hz) = 1362 rpm
HOP, NB = 1024, 2048                             # blocos do gerador de ruído (sobreposição de 50 %)
PORCAS = {"normal": 0, "desbalanceado_leve": 1, "desbalanceado_medio": 2, "desbalanceado_pesado": 3}
CLASSE = {v: k for k, v in PORCAS.items()}
ID_RE = re.compile(r"^(normal|desbalanceado_(?:leve|medio|pesado))(?:_(le|ld))?(?:_(\d)_porcas?)?_s\d+_")


# ------------------------------------------------------------------------------------------------ reparo (offline)
def reparar(raw, tol=2500, min_trecho=100):
    """Reparo do defeito de leitura da FIFO (mesmo da análise): marca amostras mortas (0xFFFF) e saltos > 0,3 g, gira cada
    trecho para a gravidade ficar em Z e interpola o resto. Retorna (g em g (n,3), máscara das amostras refeitas)."""
    x = raw.astype(np.int64)
    n = len(x)
    morto = ((x == -1).sum(1) >= 2) | (x == 0).all(1)
    quebra = np.zeros(n, bool)
    quebra[1:] = (np.abs(np.diff(x, axis=0)).max(1) > tol) | (morto[1:] != morto[:-1])
    bordas = np.r_[0, np.where(quebra)[0], n]
    out, bom = x.astype(np.float64), np.zeros(n, bool)
    for a, b in zip(bordas[:-1], bordas[1:]):
        if morto[a] or b - a < min_trecho:
            continue
        m = np.median(x[a:b], axis=0)
        r = int(np.argmax([np.roll(m, k)[2] for k in range(3)]))
        out[a:b] = np.roll(x[a:b], r, axis=1)
        bom[a:b] = True
    ruim, i = ~bom, np.arange(n)
    if ruim.any() and bom.any():
        for ax in range(3):
            out[ruim, ax] = np.interp(i[ruim], i[bom], out[bom, ax])
    return (out / G_LSB).astype(np.float32), ruim


# ------------------------------------------------------------------------------------------------ calibração
def calibrar(g, gaps):
    """Tabela de um sinal reparado (n,3): amplitude dos harmônicos 1×–8× e densidade espectral do ruído, por eixo.
    `gaps` são os índices de buracos reais; janelas que os cruzam são descartadas."""
    n, step = int(WIN_S * FS), int(WIN_S * FS) // 2
    W = [g[a:a + n] for a in range(0, len(g) - n, step)
         if not any(a <= p < a + n for p in gaps)]
    if len(W) < 8:
        raise ValueError("poucas janelas limpas")
    W = np.array(W, np.float64)
    W -= W.mean(1, keepdims=True)
    w = np.hanning(n)
    X = np.fft.rfft(W * w[None, :, None], axis=1)
    amp = 2 * np.abs(X) / w.sum()
    f = np.fft.rfftfreq(n, 1 / FS)
    df = f[1]
    # janelas fora do regime (motor freando etc.): o pico perto do 1× tem de estar a ±1 Hz de FR0 e ter amplitude normal
    s, band = amp.sum(2), (f >= 0.75 * FR0) & (f <= 1.25 * FR0)
    pk = np.where(band, s, 0).argmax(1)
    val = s[np.arange(len(s)), pk]
    ok = (np.abs(f[pk] - FR0) <= 1.0) & (val >= 0.5 * np.median(val))
    amp, X = amp[ok], X[ok]
    tom = np.zeros((NH, 3))
    for k in range(1, NH + 1):
        c = k * FR0
        w_ = max(0.04 * c, 1.5 * df)
        pico = (f >= c - w_) & (f <= c + w_)
        resto = (f >= 0.8 * c) & (f <= 1.2 * c) & ~pico
        A = np.median(amp[:, pico].max(1), 0)
        piso = np.median(np.median(amp[:, resto], 1), 0)
        d = c / df - round(c / df)                                          # a Hann perde amplitude fora do centro do bin (scalloping)
        tom[k - 1] = np.sqrt(np.maximum(A ** 2 - (1.8 * piso) ** 2, 0)) / (np.sinc(d) / (1 - d ** 2))   # amplitude verdadeira acima do ruído
    P = (2 * np.abs(X) ** 2 / (FS * (w ** 2).sum())).mean(0)                 # densidade (g²/Hz), (bins, 3)
    for k in range(1, NH + 1):                                               # tira os picos dos harmônicos: o ruído é só o resto
        m = np.abs(f - k * FR0) <= max(0.06 * k * FR0, 3 * df)
        for ax in range(3):
            P[m, ax] = np.exp(np.interp(f[m], f[~m], np.log(P[~m, ax] + 1e-18)))
    P = np.apply_along_axis(lambda v: np.convolve(v, np.ones(5) / 5, "same"), 0, P)
    P[0] = 0
    return {"tom": tom, "f": f, "psd": P, "grav": np.median(g, 0), "janelas": int(ok.sum())}


def carregar(pasta):
    """Lê as gravações de `pasta`. Retorna ({(porcas, lado): calibração}, {(porcas, lado): (reparado, bruto)})."""
    cal, rec = {}, {}
    for js in sorted(Path(pasta).glob("*.json")):
        meta = json.loads(js.read_text("utf-8"))
        m = ID_RE.match(meta["id"])
        npy = js.with_suffix(".npy")
        if not m or not npy.exists():
            continue
        porcas, lado = PORCAS[m.group(1)], m.group(2) or "le"               # sem lado no nome: o único é o "le" (ver notebook)
        raw = np.load(npy)
        g, ruim = reparar(raw)
        k = int(meta.get("trim_s", 0) * FS)
        sl = slice(k, len(g) - k)
        gaps = [int(p["at_sample"]) - k for p in meta.get("gaps", [])]         # pacotes perdidos
        d = np.diff(np.r_[0, ruim.astype(int), 0])                              # buracos longos (> 48 amostras) do reparo
        gaps += [int(p) - k for a, b in zip(np.where(d == 1)[0], np.where(d == -1)[0]) if b - a > 48 for p in (a, b)]
        cal[(porcas, lado)] = calibrar(g[sl], gaps)
        rec[(porcas, lado)] = (g[sl], raw[sl])
    if len(cal) != 8:
        raise SystemExit(f"esperava 8 gravações (4 classes × 2 lados) em {pasta}, achei {len(cal)}")
    return cal, rec


# ------------------------------------------------------------------------------------------------ geração
class Fonte:
    """Gera amostras int16 (n,3) na taxa do sensor. Os parâmetros p são lidos a cada bloco (a interface os altera)."""

    def __init__(self, cal, rec):
        self.cal, self.rec = cal, rec
        self.rng = np.random.default_rng()
        self.p = dict(fonte=1, porcas=1.0, lado="le", rpm=FR0 * 60, g_tom=1.0, g_ruido=1.0)
        self.win = np.sin(np.pi * (np.arange(NB) + 0.5) / NB)               # janela seno: w²(n) + w²(n+HOP) = 1
        self.cauda = np.zeros((HOP, 3))
        self.fase, self.dev, self.tom_atual = 0.0, 0.0, None
        self.psi = self.rng.uniform(0, 2 * np.pi, (NH, 3))
        self.buf, self.chave, self.pos = np.zeros((0, 3), np.int16), None, {}

    def alvo(self, porcas, lado):
        """Tabela interpolada entre as duas classes vizinhas (em log), para `porcas` contínuo de 0 a 3."""
        i = int(min(math.floor(porcas), 2))
        t = float(np.clip(porcas - i, 0, 1))
        a, b = self.cal[(i, lado)], self.cal[(i + 1, lado)]
        mix = lambda x, y: np.exp((1 - t) * np.log(x + 1e-9) + t * np.log(y + 1e-9))
        fb = np.arange(NB // 2 + 1) * FS / NB
        psd = np.stack([np.interp(fb, a["f"], mix(a["psd"][:, ax], b["psd"][:, ax])) for ax in range(3)], 1)
        return mix(a["tom"], b["tom"]), psd, (1 - t) * a["grav"] + t * b["grav"]

    def sintetico(self):
        """Um bloco de HOP amostras em g: gravidade + ruído colorido + harmônicos 1×–8× com rotação levemente variável."""
        p = self.p
        tom, psd, grav = self.alvo(float(np.clip(p["porcas"], 0, 3)), p["lado"])
        tom = tom * p["g_tom"] * (p["rpm"] / 60 / FR0) ** 2                  # força de desbalanceamento ~ rotação² (suposição)
        z = (self.rng.standard_normal(psd.shape) + 1j * self.rng.standard_normal(psd.shape)) / math.sqrt(2)
        X = z * np.sqrt(NB * psd * FS / 2) * p["g_ruido"]
        X[0] = 0
        x = np.fft.irfft(X, NB, axis=0) * self.win[:, None]
        ruido, self.cauda = x[:HOP] + self.cauda, x[HOP:]
        dt = HOP / FS                                                       # rotação: passeio lento de ±0,15 % (os picos reais têm largura)
        dev1 = self.dev + (-self.dev / 4.0) * dt + 0.0015 * math.sqrt(2 * dt / 4.0) * self.rng.standard_normal()
        dev = np.linspace(self.dev, dev1, HOP, endpoint=False)
        self.dev = dev1
        fase = self.fase + np.cumsum(2 * np.pi * (p["rpm"] / 60) * (1 + dev) / FS)
        self.fase = fase[-1] % (2 * np.pi)
        k = np.arange(1, NH + 1)
        S = np.sin(k[None, :, None] * fase[:, None, None] + self.psi[None])    # (HOP, NH, 3)
        a0 = tom if self.tom_atual is None else self.tom_atual
        rampa = np.linspace(0, 1, HOP)[:, None, None]
        self.tom_atual = tom
        return grav + ruido + (S * (a0 + (tom - a0) * rampa)).sum(1)

    def bloco(self):
        p = self.p
        if p["fonte"] == 1:
            return np.clip(np.round(self.sintetico() / LSB), -32768, 32767).astype(np.int16)
        ch = (int(round(p["porcas"])), p["lado"])
        arr = self.rec[ch][0 if p["fonte"] == 2 else 1]
        i = self.pos.setdefault((p["fonte"],) + ch, int(self.rng.integers(0, len(arr))))
        idx = (np.arange(HOP) + i) % len(arr)
        self.pos[(p["fonte"],) + ch] = (i + HOP) % len(arr)
        b = arr[idx]
        return b if p["fonte"] == 3 else np.clip(np.round(b / LSB), -32768, 32767).astype(np.int16)

    def ler(self, n):
        p = self.p
        chave = (p["fonte"], p["lado"], int(round(p["porcas"])) if p["fonte"] != 1 else 0)
        if chave != self.chave:                                             # trocou de fonte/gravação: descarta o que estava pronto
            self.chave, self.buf = chave, np.zeros((0, 3), np.int16)
        while len(self.buf) < n:
            self.buf = np.concatenate([self.buf, self.bloco()])
        out, self.buf = self.buf[:n], self.buf[n:]
        return out


class Defeito:
    """Reproduz o defeito real de leitura da FIFO: de vez em quando um trecho de até 16 amostras vem como 0xFFFF (-1) e,
    daí em diante, os eixos chegam girados (x,y,z → y,z,x) até o próximo evento."""

    def __init__(self):
        self.rng, self.rot, self.restam = np.random.default_rng(), 0, 0

    def aplicar(self, raw, por_90s):
        n = len(raw)
        out = raw.copy()
        eventos = sorted(self.rng.integers(0, n, self.rng.poisson(por_90s / 90.0 / FS * n))) if por_90s > 0 else []
        ini = 0
        for e in eventos + [n]:
            if e < ini:
                continue
            out[ini:e] = np.roll(raw[ini:e], self.rot, axis=1)
            if e < n:
                fim = min(n, e + int(self.rng.integers(1, 17)))
                out[e:fim] = -1
                self.rot = (self.rot + int(self.rng.integers(1, 3))) % 3
                ini = fim
        if eventos:
            out[ini:] = np.roll(raw[ini:], self.rot, axis=1)
        return out


class Sim(threading.Thread):
    """Gera no ritmo do sensor, envia pacotes ao inferidor (se conectado) e guarda os últimos 4096 pontos para a tela."""

    def __init__(self, fonte):
        super().__init__(daemon=True)
        self.fonte, self.defeito = fonte, Defeito()
        self.por_90s, self.perda = 0.0, 0.0
        self.url, self.estado, self.erro = "", "desconectado", ""
        self.ws, self.seq, self.enviados, self.perdidos = None, 0, 0, 0
        self.ring, self.total = np.zeros((4096, 3), np.float32), 0
        self.parar = threading.Event()
        self._con = None

    # ---- conexão
    def conectar(self, url):
        self.desconectar()
        self.url, self._quer = url, threading.Event()
        self._con = threading.Thread(target=self._laco, args=(url, self._quer), daemon=True)
        self._con.start()

    def desconectar(self):
        if self._con is not None:
            self._quer.set()
            ws = self.ws
            if ws is not None:
                try:
                    ws.close()
                except Exception:
                    pass
            self._con = None
        self.estado = "desconectado"

    def _laco(self, url, parar):
        while not parar.is_set():
            self.estado = "conectando"
            try:
                with connect(url, max_size=None, open_timeout=4) as ws:
                    ws.send(json.dumps({"type": "hello", "device": "sim-motor-real", "fw": "sim-real-1", "fs": FS,
                                        "lsb_g": LSB, "range_g": RANGE_G}))
                    self.seq, self.erro, self.ws, self.estado = 0, "", ws, "conectado"
                    while not parar.is_set():
                        try:
                            ws.recv(timeout=0.5)
                        except TimeoutError:
                            continue
            except Exception as e:
                self.erro = str(e) or type(e).__name__
            finally:
                self.ws = None
            self.estado = "desconectado" if parar.is_set() else "reconectando"
            parar.wait(2.0)

    # ---- laço de tempo real
    def run(self):
        nxt = time.perf_counter()
        while not self.parar.is_set():
            raw = self.fonte.ler(PKT)
            if self.fonte.p["fonte"] != 3:
                raw = self.defeito.aplicar(raw, self.por_90s)
            i = self.total % len(self.ring)
            self.ring[(np.arange(PKT) + i) % len(self.ring)] = raw * np.float32(LSB)
            self.total += PKT
            ws = self.ws
            if ws is not None:
                seq, self.seq = self.seq, (self.seq + 1) & 0xFFFF
                if self.perda and np.random.random() < self.perda:          # o seq avança e nada é enviado: o inferidor vê o buraco
                    self.perdidos += 1
                else:
                    try:
                        ws.send(struct.pack("<2sHBB", b"\xa5\x5a", seq, PKT, 0) + np.ascontiguousarray(raw, "<i2").tobytes())
                        self.enviados += 1
                    except Exception:
                        pass
            nxt += PKT / FS
            espera = nxt - time.perf_counter()
            if espera > 0:
                time.sleep(espera)
            elif espera < -1.0:
                nxt = time.perf_counter()

    def ultimos(self, n):
        n = min(n, self.total, len(self.ring))
        e = self.total % len(self.ring)
        return self.ring[(np.arange(e - n, e)) % len(self.ring)].copy()


# ------------------------------------------------------------------------------------------------ tela
BG, PANEL, FG, MUTED, GRID = "#0b0f14", "#111722", "#e7edf5", "#8a9bb0", "#1b2536"
OK, WARN, BAD, ACCENT = "#4ade80", "#fbbf24", "#ff5d6c", "#4cc2ff"
EIXO = ["#4cc2ff", "#ffb347", "#7ee08a"]


class Plot:
    """Gráfico mínimo (Canvas): séries, grade e escala logarítmica opcional no eixo y."""
    L, R, T, B = 48, 10, 8, 20

    def __init__(self, parent, altura):
        self.cv = tk.Canvas(parent, bg=PANEL, highlightthickness=0, height=altura)

    def draw(self, series, xr, yr, ylog=False, xtit="", ytit=""):
        cv = self.cv
        cv.delete("all")
        w, h = cv.winfo_width(), cv.winfo_height()
        if w < 80 or h < 50:
            return
        L, T = self.L, self.T
        pw, ph = w - L - self.R, h - T - self.B
        (x0, x1), (y0, y1) = xr, yr
        if ylog:
            fy = lambda v: T + (1 - (np.log10(np.maximum(v, y0)) - math.log10(y0)) / (math.log10(y1) - math.log10(y0))) * ph
            marcas = [10.0 ** e for e in range(math.ceil(math.log10(y0)), math.floor(math.log10(y1)) + 1)]
        else:
            fy = lambda v: T + (1 - (v - y0) / (y1 - y0)) * ph
            marcas = [y0 + (y1 - y0) * i / 4 for i in range(5)]
        for v in marcas:
            cv.create_line(L, fy(v), L + pw, fy(v), fill=GRID)
            cv.create_text(L - 5, fy(v), text=f"{v:.3g}", fill=MUTED, anchor="e", font=("Consolas", 8))
        for i in range(5):
            x = x0 + (x1 - x0) * i / 4
            px = L + pw * i / 4
            cv.create_line(px, T, px, T + ph, fill=GRID)
            cv.create_text(px, T + ph + 4, text=f"{x:.3g}", fill=MUTED, anchor="n", font=("Consolas", 8))
        cv.create_text(L + 4, T + 2, text=ytit, fill=MUTED, anchor="nw", font=("Consolas", 8))
        cv.create_text(L + pw, T + ph - 2, text=xtit, fill=MUTED, anchor="se", font=("Consolas", 8))
        for xs, ys, cor in series:
            px = L + (xs - x0) / (x1 - x0) * pw
            if len(px) > 2 * pw:                                            # decimação min/max por coluna de pixel
                k = len(px) // pw
                m = pw * k
                a = np.asarray(ys)[:m].reshape(pw, k)
                px = np.repeat(px[:m].reshape(pw, k)[:, 0], 2)
                ys = np.stack([a.min(1), a.max(1)], 1).ravel()
            py = np.clip(fy(np.asarray(ys)), T, T + ph)
            cv.create_line(np.column_stack([px, py]).ravel().tolist(), fill=cor)


class App(tk.Tk):
    def __init__(self, sim, args):
        super().__init__()
        self.sim, self._fechando = sim, False
        self.title("Simulador do motor real")
        self.geometry("1100x720")
        self.configure(bg=BG)
        s = ttk.Style(self)
        s.theme_use("clam")
        s.configure(".", background=PANEL, foreground=FG, fieldbackground="#161e2c", font=("Segoe UI", 9))
        s.configure("TLabelframe", background=PANEL, bordercolor="#1f2a3b")
        s.configure("TLabelframe.Label", background=PANEL, foreground=MUTED, font=("Segoe UI", 9, "bold"))
        s.configure("TRadiobutton", background=PANEL)
        s.configure("Horizontal.TScale", background=PANEL, troughcolor="#161e2c")
        s.configure("TButton", background="#1f6f9f", foreground="#ffffff", padding=(10, 4))
        s.map("TButton", background=[("active", "#2a86bd")])
        s.configure("TEntry", insertcolor=FG)
        self.v = dict(fonte=tk.IntVar(value=1), porcas=tk.DoubleVar(value=args.porcas), lado=tk.StringVar(value=args.lado),
                      rpm=tk.DoubleVar(value=FR0 * 60), g_tom=tk.DoubleVar(value=1.0), g_ruido=tk.DoubleVar(value=1.0),
                      perda=tk.DoubleVar(value=0.0), defeito=tk.DoubleVar(value=0.0), url=tk.StringVar(value=args.url))
        self._montar()
        self.protocol("WM_DELETE_WINDOW", self._fechar)
        if args.conectar:
            self.after(300, self._conectar)
        self.after(100, self._tick)

    def _slider(self, pai, texto, var, lo, hi, fmt):
        f = ttk.Frame(pai)
        f.pack(fill="x", pady=1)
        topo = ttk.Frame(f)
        topo.pack(fill="x")
        ttk.Label(topo, text=texto).pack(side="left")
        val = ttk.Label(topo, foreground=ACCENT, font=("Consolas", 9))
        val.pack(side="right")
        ttk.Scale(f, from_=lo, to=hi, variable=var, orient="horizontal").pack(fill="x")
        atualiza = lambda *_: val.config(text=fmt(var.get()))
        var.trace_add("write", atualiza)
        atualiza()

    def _montar(self):
        raiz = ttk.Frame(self, padding=8)
        raiz.pack(fill="both", expand=True)
        raiz.columnconfigure(1, weight=1)
        raiz.rowconfigure(0, weight=1)
        esq = ttk.Frame(raiz, width=330)
        esq.grid(row=0, column=0, sticky="ns", padx=(0, 8))
        esq.grid_propagate(False)

        sec = ttk.LabelFrame(esq, text="Inferidor", padding=(8, 4))
        sec.pack(fill="x", pady=(0, 6))
        ttk.Entry(sec, textvariable=self.v["url"]).pack(fill="x")
        linha = ttk.Frame(sec)
        linha.pack(fill="x", pady=(4, 0))
        self.btn = ttk.Button(linha, text="Conectar", command=self._conectar)
        self.btn.pack(side="left")
        self.lbl_con = ttk.Label(linha, text="desconectado", foreground=BAD, wraplength=210)
        self.lbl_con.pack(side="left", padx=8)

        sec = ttk.LabelFrame(esq, text="Fonte do sinal", padding=(8, 4))
        sec.pack(fill="x", pady=(0, 6))
        for n, t in ((1, "Sintético calibrado (ajustável)"), (2, "Gravação real reparada"), (3, "Gravação real bruta (com o defeito)")):
            ttk.Radiobutton(sec, text=t, value=n, variable=self.v["fonte"]).pack(anchor="w")

        sec = ttk.LabelFrame(esq, text="Motor", padding=(8, 4))
        sec.pack(fill="x", pady=(0, 6))
        lf = ttk.Frame(sec)
        lf.pack(fill="x")
        ttk.Label(lf, text="Lado do sensor").pack(side="left")
        for lado, t in (("ld", "direito (ld)"), ("le", "esquerdo (le)")):
            ttk.Radiobutton(lf, text=t, value=lado, variable=self.v["lado"]).pack(side="right", padx=2)
        self._slider(sec, "Porcas no eixo (0 = normal)", self.v["porcas"], 0, 3, lambda x: f"{x:.2f}")
        self.lbl_esp = tk.Label(sec, bg=PANEL, fg=OK, font=("Segoe UI", 11, "bold"), anchor="w")
        self.lbl_esp.pack(fill="x")
        self._slider(sec, "Rotação", self.v["rpm"], 900, 1800, lambda x: f"{x:.0f} rpm")
        self._slider(sec, "Ganho da vibração (harmônicos)", self.v["g_tom"], 0.3, 2.5, lambda x: f"×{x:.2f}")
        self._slider(sec, "Ganho do ruído de fundo", self.v["g_ruido"], 0.0, 3.0, lambda x: f"×{x:.2f}")
        ttk.Label(sec, foreground=MUTED, wraplength=290,
                  text="rpm e ganhos valem só no sintético. Os dados reais têm uma rotação só (1362 rpm); fora dela é extrapolação.").pack(anchor="w", pady=(3, 0))

        sec = ttk.LabelFrame(esq, text="Rede e sensor", padding=(8, 4))
        sec.pack(fill="x", pady=(0, 6))
        self._slider(sec, "Pacotes perdidos", self.v["perda"], 0, 10, lambda x: f"{x:.1f} %")
        self._slider(sec, "Defeito de leitura (eventos / 90 s)", self.v["defeito"], 0, 250, lambda x: f"{x:.0f}")
        ttk.Label(sec, foreground=MUTED, wraplength=290,
                  text="No real: ≈ 35 no lado ld e ≈ 190 no lado le. Vale no sintético e na gravação reparada (a bruta já traz o seu).").pack(anchor="w", pady=(3, 0))

        dir_ = ttk.Frame(raiz)
        dir_.grid(row=0, column=1, sticky="nsew")
        dir_.columnconfigure(0, weight=1)
        dir_.rowconfigure(1, weight=1)
        dir_.rowconfigure(2, weight=1)
        self.lbl_info = tk.Label(dir_, bg=PANEL, fg=MUTED, font=("Consolas", 9), anchor="w", justify="left", padx=8, pady=6)
        self.lbl_info.grid(row=0, column=0, sticky="ew")
        self.p_onda, self.p_esp = Plot(dir_, 200), Plot(dir_, 200)
        self.p_onda.cv.grid(row=1, column=0, sticky="nsew", pady=(8, 0))
        self.p_esp.cv.grid(row=2, column=0, sticky="nsew", pady=(8, 0))

    # ---- ações
    def _conectar(self):
        if self.sim.estado == "desconectado":
            self.sim.conectar(self.v["url"].get().strip())
        else:
            self.sim.desconectar()

    def _tick(self):
        if self._fechando:
            return
        try:
            self._atualizar()
        finally:
            self.after(100, self._tick)

    def _atualizar(self):
        v, sim = self.v, self.sim
        p = sim.fonte.p
        p.update(fonte=v["fonte"].get(), porcas=v["porcas"].get(), lado=v["lado"].get(), rpm=v["rpm"].get(),
                 g_tom=v["g_tom"].get(), g_ruido=v["g_ruido"].get())
        sim.por_90s, sim.perda = v["defeito"].get(), v["perda"].get() / 100
        n = v["porcas"].get() if p["fonte"] == 1 else round(v["porcas"].get())
        i, f = int(min(math.floor(n), 2)), n - min(math.floor(n), 2)
        txt = CLASSE[round(n)] if abs(n - round(n)) < 0.1 else f"entre {CLASSE[i]} e {CLASSE[i + 1]}"
        self.lbl_esp.config(text="esperado: " + txt)
        est = sim.estado
        self.btn.config(text="Desconectar" if est != "desconectado" else "Conectar")
        self.lbl_con.config(text=est + (f" · enviados {sim.enviados} · perdidos {sim.perdidos}" if est == "conectado" else
                                        f" ({sim.erro[:50]})" if sim.erro and est != "desconectado" else ""),
                            foreground=OK if est == "conectado" else WARN if est != "desconectado" else BAD)
        x = sim.ultimos(4096)
        if len(x) < 2048:
            return
        ac = x[-int(2 * FS):] - x[-int(2 * FS):].mean(0)
        m = max(float(np.abs(ac).max()) * 1.1, 0.02)
        t = (np.arange(len(ac)) - len(ac) + 1) / FS
        self.p_onda.draw([(t, ac[:, a], EIXO[a]) for a in range(3)], (-2, 0), (-m, m), xtit="s", ytit="g sem DC · X azul · Y laranja · Z verde")
        xs = x[-4096:] - x[-4096:].mean(0)
        w = np.hanning(len(xs))[:, None]
        amp = 2 * np.abs(np.fft.rfft(xs * w, axis=0)) / w.sum()
        fr = np.fft.rfftfreq(len(xs), 1 / FS)
        self.p_esp.draw([(fr, amp[:, a], EIXO[a]) for a in range(3)], (0, 400), (1e-4, 1.0), ylog=True, xtit="Hz", ytit="g (pico)")
        rms = x[-int(2 * FS):].std(0) * 1000
        self.lbl_info.config(text=f"rms X/Y/Z {rms[0]:.1f} / {rms[1]:.1f} / {rms[2]:.1f} mg   ·   rotação {p['rpm'] / 60:.1f} Hz   ·   "
                                  f"{FS:.0f} Hz, {PKT} amostras por pacote")

    def _fechar(self):
        self._fechando = True
        self.sim.parar.set()
        self.sim.desconectar()
        self.destroy()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", default="ws://127.0.0.1:8766/ws/device")
    ap.add_argument("--dados", type=Path, default=HERE.parent / "coletas", help="pasta com os .json/.npy reais")
    ap.add_argument("--conectar", action="store_true", help="já conecta ao abrir")
    ap.add_argument("--porcas", type=float, default=0.0, help="porcas no eixo inicial (0 a 3)")
    ap.add_argument("--lado", choices=("le", "ld"), default="le")
    args = ap.parse_args()
    print("calibrando com as gravações reais...", flush=True)
    t0 = time.time()
    cal, rec = carregar(args.dados)
    print(f"pronto em {time.time() - t0:.1f} s", flush=True)
    sim = Sim(Fonte(cal, rec))
    sim.start()
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    try:
        App(sim, args).mainloop()
    except KeyboardInterrupt:
        pass
    finally:
        os._exit(0)


if __name__ == "__main__":
    main()
