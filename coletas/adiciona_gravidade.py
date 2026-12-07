"""Acrescenta `gravidade_g` ao modelo: a gravidade (g, eixos x,y,z) do sinal reparado de cada lado do treino. O inferidor usa isso
para saber, no começo do sinal ao vivo, qual rotação de eixos põe a gravidade onde o modelo foi treinado (Reparo, inferidor.py).
Uso: python coletas/adiciona_gravidade.py coletas/models/modelo_real.joblib inferidor/modelos/modelo_real.joblib"""
import glob
import re
import sys
from pathlib import Path

import joblib
import numpy as np

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "simulator"))
import simulador_real as S  # noqa: E402  (usa o mesmo reparo offline da análise)

por_lado = {}
for f in sorted(glob.glob(str(RAIZ / "coletas" / "*.npy"))):
    m = S.ID_RE.match(Path(f).name)
    lado = (m.group(2) if m and m.group(2) else "le")
    g, _ = S.reparar(np.load(f))
    por_lado.setdefault(lado, []).append(np.median(g, axis=0))
grav = {k: np.median(v, axis=0).round(3).tolist() for k, v in por_lado.items()}
print("gravidade por lado:", grav)
for p in sys.argv[1:]:
    b = joblib.load(p)
    b["gravidade_g"] = list(grav.values())
    joblib.dump(b, p)
    print("atualizado", p)
