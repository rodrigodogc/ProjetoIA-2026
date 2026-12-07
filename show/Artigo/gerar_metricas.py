"""Gera as métricas e as figuras do artigo a partir das coletas reais.

Reexecuta o código de coletas/analise_real.ipynb (reparo, features, validação entre lados) sem salvar o modelo,
calcula métricas extras do Random Forest e grava em show/Artigo/:
  metricas.json, tabelas/*.tex, figuras/*.pdf e *.png

Rodar com o venv da análise:
  analysis\\.venv\\Scripts\\python.exe show\\Artigo\\gerar_metricas.py
"""
import json, os, time
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parents[1]
FIG = AQUI / "figuras"; FIG.mkdir(exist_ok=True)
TAB_DIR = AQUI / "tabelas"; TAB_DIR.mkdir(exist_ok=True)

# ------------------------------------------------------------------ 1. reexecuta o notebook (sem salvar o modelo)
nb = json.loads((RAIZ / "coletas" / "analise_real.ipynb").read_text("utf-8"))
codigo = ["".join(c["source"]) for c in nb["cells"] if c["cell_type"] == "code"]
codigo = [c for c in codigo if "joblib.dump" not in c]          # não sobrescreve models/modelo_real.joblib
os.chdir(RAIZ / "coletas")
ns = {"display": lambda *a, **k: None}
t0 = time.time()
for c in codigo:
    exec(compile(c.replace("plt.show()", "plt.close('all')"), "<nb>", "exec"), ns)
print(f"notebook reexecutado em {time.time() - t0:.0f} s")

df, FS, CLASSES, Y, FINAL, TEMPO = ns["df"], ns["FS"], ns["CLASSES"], ns["Y"], ns["FINAL"], ns["TEMPO"]
TAB, TS, SENS, MODELOS, cv_lado = ns["TAB"], ns["TS"], ns["SENS"], ns["MODELOS"], ns["cv_lado"]
CURTO, COR, LADOS, fam = ns["CURTO"], ns["COR"], ns["LADOS"], ns["fam"]

from sklearn.base import clone
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import (accuracy_score, balanced_accuracy_score, cohen_kappa_score, confusion_matrix,
                             f1_score, precision_recall_fscore_support, roc_auc_score)

plt.rcParams.update({
    "figure.dpi": 150, "savefig.bbox": "tight", "font.size": 9, "axes.grid": True, "grid.alpha": .25,
    "axes.spines.top": False, "axes.spines.right": False, "legend.frameon": False, "font.family": "serif",
})
ROT = {"normal": "normal", "desbalanceado_leve": "leve", "desbalanceado_medio": "médio", "desbalanceado_pesado": "pesado"}

def salvar(fig, nome):
    fig.savefig(FIG / f"{nome}.pdf"); fig.savefig(FIG / f"{nome}.png", dpi=200); plt.close(fig)

M = {}
# ------------------------------------------------------------------ 2. métricas da validação entre lados
DOBRAS = (("le → ld", "le", "ld"), ("ld → le", "ld", "le"))
M["janelas"] = int(len(df)); M["features"] = int(len(FS))
M["janelas_por_classe_lado"] = {f"{c}|{l}": int(n) for (c, l), n in df.groupby(["classe", "lado"]).size().items()}
M["dobras"] = {}
for nome, a, b in DOBRAS:
    te = (df.lado == b).values; yt, yp, pr = Y[te], FINAL["pred"][te], FINAL["prob"][te]
    p, r, f, s = precision_recall_fscore_support(yt, yp, labels=CLASSES, zero_division=0)
    M["dobras"][nome] = {
        "acuracia": accuracy_score(yt, yp), "acuracia_balanceada": balanced_accuracy_score(yt, yp),
        "f1_macro": f1_score(yt, yp, average="macro"), "kappa": cohen_kappa_score(yt, yp),
        "auc_macro_ovr": roc_auc_score(yt, pr[:, [CLASSES.index(c) for c in sorted(CLASSES)]], multi_class="ovr", labels=sorted(CLASSES)),
        "por_classe": {c: {"precisao": p[i], "recall": r[i], "f1": f[i], "suporte": int(s[i])} for i, c in enumerate(CLASSES)},
        "confusao": confusion_matrix(yt, yp, labels=CLASSES).tolist(),
        "confianca_media": float(pr.max(1).mean()), "confianca_min": float(pr.max(1).min()),
    }
M["f1_blocos_tempo"] = TEMPO["media"]
M["comparacao_modelos"] = TAB.round(4).to_dict(orient="index")
M["subconjuntos"] = TS.round(4).to_dict(orient="index")
M["sensibilidade_reparo"] = SENS.round(4).to_dict(orient="index")

# ------------------------------------------------------------------ 3. Random Forest: OOB, sementes, hiperparâmetros
X = df[FS].values
rf_oob = RandomForestClassifier(n_estimators=300, class_weight="balanced_subsample", oob_score=True, random_state=0, n_jobs=-1).fit(X, Y)
M["oob_score_todas_janelas"] = rf_oob.oob_score_
prof = [e.get_depth() for e in rf_oob.estimators_]; folhas = [e.get_n_leaves() for e in rf_oob.estimators_]
M["arvores"] = {"profundidade_media": float(np.mean(prof)), "profundidade_max": int(np.max(prof)), "folhas_media": float(np.mean(folhas))}

sementes = [cv_lado(RandomForestClassifier(n_estimators=300, class_weight="balanced_subsample", random_state=s, n_jobs=-1), FS)["media"] for s in range(10)]
M["f1_entre_lados_10_sementes"] = {"media": float(np.mean(sementes)), "desvio": float(np.std(sementes)), "min": float(np.min(sementes)), "max": float(np.max(sementes))}

N_ARV = [1, 3, 5, 10, 25, 50, 100, 300, 500]
curva = {}
for n in N_ARV:
    v = [cv_lado(RandomForestClassifier(n_estimators=n, class_weight="balanced_subsample", random_state=s, n_jobs=-1), FS) for s in range(5)]
    curva[n] = {"le → ld": np.mean([x["f1"]["le → ld"] for x in v]), "ld → le": np.mean([x["f1"]["ld → le"] for x in v]),
                "media": np.mean([x["media"] for x in v]), "desvio": np.std([x["media"] for x in v])}
M["curva_n_arvores"] = {str(k): v for k, v in curva.items()}

MAXF = {"sqrt (padrão)": "sqrt", "log2": "log2", "0,5": 0.5, "todas (bagging)": None}
M["max_features"] = {k: cv_lado(RandomForestClassifier(n_estimators=300, max_features=v, class_weight="balanced_subsample", random_state=0, n_jobs=-1), FS)["media"]
                     for k, v in MAXF.items()}
from sklearn.tree import DecisionTreeClassifier
M["arvore_unica"] = cv_lado(DecisionTreeClassifier(random_state=0, class_weight="balanced"), FS)["f1"]

# ------------------------------------------------------------------ 4. figuras
vf, REC0, RES, REC, G_LSB, FR_HZ = ns["vf"], ns["REC0"], ns["RES"], ns["REC"], ns["G_LSB"], ns["FR_HZ"]
EIXO_COR = ns["EIXO_COR"]

# 4.1 defeito de aquisição (valores brutos)
raw = np.load(REC0[("desbalanceado_leve", "ld")].npy)
_, runs = ns["blocos_mortos"](raw)
a, b = next((a, b) for a, b in runs if b - a >= 4); lo, hi = a - 40, b + 40; t = np.arange(lo, hi)
fig, ax = plt.subplots(figsize=(6.2, 2.4))
for k, e in enumerate("xyz"):
    ax.plot((t - lo) / 1.666, raw[lo:hi, k] / G_LSB, ".-", color=EIXO_COR[e], ms=3, lw=.9, label=e.upper())
ax.axvspan((a - lo - .5) / 1.666, (b - lo - .5) / 1.666, color="k", alpha=.12)
ax.text((a + b - 2 * lo) / 2 / 1.666, 1.12, f"{b - a} amostras 0xFFFF", ha="center", fontsize=8)
ax.set_xlabel("tempo (ms)"); ax.set_ylabel("aceleração (g)"); ax.set_ylim(-.9, 1.35); ax.legend(ncol=3, loc="lower left")
salvar(fig, "defeito_fifo")

# 4.2 RMS por segundo, bruto x reparado
fig, axs = plt.subplots(1, 2, figsize=(6.4, 2.3), sharey=True)
for ax, k in zip(axs, (("normal", "le"), ("desbalanceado_pesado", "le"))):
    tt, v0 = ns["rms_1s"](np.load(REC0[k].npy) / G_LSB); _, v1 = ns["rms_1s"](RES[k]["g"])
    ax.plot(tt, v0, color="#999", lw=.9, label="bruto"); ax.plot(tt, v1, color=COR[k[0]], lw=1.5, label="reparado")
    ax.set_title(f"{ROT[k[0]]} (lado {k[1]})", fontsize=9); ax.set_xlabel("tempo (s)")
axs[0].set_ylabel("RMS 3 eixos (mg)"); axs[0].legend(loc="upper right")
salvar(fig, "rms_reparo")

# 4.3 espectros por classe (eixo X, dois lados)
ESP = ns["ESP"]
fig, axs = plt.subplots(1, 2, figsize=(6.4, 2.5), sharey=True)
for ax, lado in zip(axs, LADOS):
    for cls in CLASSES:
        f, P, _ = ESP[(cls, lado)]; m = (f > .8) & (f < 100)
        ax.semilogy(f[m], np.sqrt(P[m, 0]) * 1000, color=COR[cls], lw=1, label=ROT[cls])
    for k in (1, 2, 3, 4):
        ax.axvline(k * FR_HZ, color="k", ls=":", lw=.7, alpha=.6)
        ax.text(k * FR_HZ, 1.02, f"{k}×", ha="center", fontsize=7, transform=ax.get_xaxis_transform())
    ax.set_xlabel("frequência (Hz)"); ax.set_title(f"eixo X, lado {lado}", fontsize=9, pad=10)
axs[0].set_ylabel("mg/√Hz"); axs[0].legend(loc="upper right", fontsize=7)
salvar(fig, "espectros")

# 4.4 1x e RMS contra o número de porcas
fig, axs = plt.subplots(1, 2, figsize=(6.4, 2.4))
for ax, (pref, tit) in zip(axs, (("o1_x", "amplitude em 1× no eixo X (mg)"), ("rms_x", "RMS no eixo X (mg)"))):
    for lado, cor in (("le", "k"), ("ld", "#888")):
        g = df[df.lado == lado].groupby("porcas")[pref]; q = lambda p: 10 ** g.quantile(p) * 1000
        ax.plot(q(.5).index, q(.5).values, "o-" if lado == "le" else "s--", color=cor, ms=4, label=f"lado {lado}")
        ax.fill_between(q(.5).index, q(.25).values, q(.75).values, color=cor, alpha=.15)
    ax.set_xticks(range(4)); ax.set_xlabel("porcas no eixo"); ax.set_ylabel(tit); ax.set_ylim(bottom=0)
axs[0].legend()
salvar(fig, "resposta_porcas")

# 4.5 PCA
from sklearn.decomposition import PCA
from sklearn.preprocessing import StandardScaler
Z = StandardScaler().fit_transform(X); pca = PCA(2, random_state=0).fit(Z); P2 = pca.transform(Z)
M["pca_variancia"] = pca.explained_variance_ratio_.tolist()
fig, ax = plt.subplots(figsize=(4.2, 3))
for cls in CLASSES:
    for lado, mk in (("le", "o"), ("ld", "^")):
        m = ((df.classe == cls) & (df.lado == lado)).values
        ax.scatter(P2[m, 0], P2[m, 1], s=9, marker=mk, alpha=.7, color=COR[cls], label=f"{ROT[cls]} ({lado})")
ax.set_xlabel(f"CP1 ({pca.explained_variance_ratio_[0]:.0%} da variância)"); ax.set_ylabel(f"CP2 ({pca.explained_variance_ratio_[1]:.0%})")
ax.legend(fontsize=6.5, ncol=2, loc="best")
salvar(fig, "pca")

# 4.6 comparação de modelos
fig, ax = plt.subplots(figsize=(6.4, 2.5)); x = np.arange(len(TAB)); w = .27
for i, (col, cor, rot) in enumerate((("le → ld", "#4C78A8", "treina le, testa ld"), ("ld → le", "#E45756", "treina ld, testa le"), ("média", "#333", "média"))):
    br = ax.bar(x + (i - 1) * w, TAB[col], w, label=rot, color=cor)
    for r_, v in zip(br, TAB[col]): ax.text(r_.get_x() + r_.get_width() / 2, v + .01, f"{v:.2f}", ha="center", fontsize=6)
ax.set_xticks(x); ax.set_xticklabels(TAB.index, fontsize=8); ax.set_ylim(0, 1.18); ax.set_ylabel("F1-macro"); ax.legend(ncol=3, loc="upper right", fontsize=7)
salvar(fig, "comparacao_modelos")

# 4.7 matrizes de confusão
fig, axs = plt.subplots(1, 2, figsize=(6.2, 2.8))
for ax, (nome, a, b) in zip(axs, DOBRAS):
    te = (df.lado == b).values; cm = confusion_matrix(Y[te], FINAL["pred"][te], labels=CLASSES); pr = cm / cm.sum(1, keepdims=True)
    ax.imshow(pr, vmin=0, vmax=1, cmap="Blues"); ax.grid(False)
    for i in range(4):
        for j in range(4):
            ax.text(j, i, str(cm[i, j]), ha="center", va="center", fontsize=8, color="w" if pr[i, j] > .5 else "k")
    lab = [ROT[c] for c in CLASSES]
    ax.set_xticks(range(4)); ax.set_yticks(range(4)); ax.set_xticklabels(lab, fontsize=7); ax.set_yticklabels(lab, fontsize=7)
    ax.set_xlabel("classe prevista"); ax.set_title(f"treina {a}, testa {b} (F1 = {FINAL['f1'][nome]:.3f})".replace(".", ","), fontsize=8.5)
axs[0].set_ylabel("classe real")
salvar(fig, "confusao")

# 4.8 importância
imp = rf_oob.feature_importances_
import pandas as pd
imp = pd.Series(imp, index=FS).sort_values(ascending=False)
M["importancia_top10"] = imp.head(10).round(4).to_dict()
M["importancia_familia"] = imp.groupby([fam(c) for c in imp.index]).sum().round(4).sort_values(ascending=False).to_dict()
CF = {"ordens": "#4C78A8", "razões": "#72B7B2", "bandas": "#F58518", "tempo": "#E45756", "forma do espectro": "#B279A2", "axial/radial": "#54A24B"}
fig, axs = plt.subplots(1, 2, figsize=(6.6, 2.8), gridspec_kw={"width_ratios": [1.6, 1]})
top = imp.head(12)[::-1]
axs[0].barh(top.index, top.values, color=[CF[fam(c)] for c in top.index]); axs[0].set_xlabel("importância (redução média de Gini)")
axs[0].tick_params(axis="y", labelsize=7)
agr = imp.groupby([fam(c) for c in imp.index]).sum().sort_values()
axs[1].barh(agr.index, agr.values, color=[CF[c] for c in agr.index]); axs[1].set_xlabel("soma por família"); axs[1].tick_params(axis="y", labelsize=7)
salvar(fig, "importancia")

# 4.9 F1 contra o número de árvores
fig, ax = plt.subplots(figsize=(4.4, 2.5))
ks = list(curva)
for chave, cor, rot in (("le → ld", "#4C78A8", "treina le, testa ld"), ("ld → le", "#E45756", "treina ld, testa le"), ("media", "#333", "média")):
    ax.plot(ks, [curva[k][chave] for k in ks], "o-", ms=3.5, color=cor, label=rot, lw=1.6 if chave == "media" else 1)
ax.axhline(M["arvore_unica"]["le → ld"] * 0 + np.mean(list(M["arvore_unica"].values())), color="#999", ls="--", lw=.9, label="árvore única (sem bagging)")
ax.set_xscale("log"); ax.set_xlabel("número de árvores"); ax.set_ylabel("F1-macro entre lados"); ax.legend(fontsize=7, loc="lower right")
salvar(fig, "n_arvores")

# ------------------------------------------------------------------ 5. tempo de inferência
b = ns["MODELO"]; final = clone(b).set_params(n_jobs=1).fit(X, Y); ms = []
for r in ns["recs"]:
    W = vf.make_windows(r.load(), r.fs)[0][10:11]; t1 = time.time()
    F = vf.window_features(W, r.fs, FR_HZ); final.predict_proba(np.array([[F[c][0] for c in FS]])); ms.append((time.time() - t1) * 1000)
M["inferencia_ms_janela"] = float(np.median(ms))

# ------------------------------------------------------------------ 6. tabelas LaTeX
def num(v, d=3): return f"{v:.{d}f}".replace(".", ",")
linhas = [f"{n} & {num(r['le → ld'])} & {num(r['ld → le'])} & {num(r['média'])} \\\\" for n, r in TAB.iterrows()]
(TAB_DIR / "modelos.tex").write_text("\n".join(linhas), "utf-8")
linhas = []
for c in CLASSES:
    a_ = M["dobras"]["le → ld"]["por_classe"][c]; b_ = M["dobras"]["ld → le"]["por_classe"][c]
    linhas.append(f"{ROT[c]} & {num(a_['precisao'], 2)} & {num(a_['recall'], 2)} & {num(a_['f1'], 2)} & {a_['suporte']} & "
                  f"{num(b_['precisao'], 2)} & {num(b_['recall'], 2)} & {num(b_['f1'], 2)} & {b_['suporte']} \\\\")
(TAB_DIR / "por_classe.tex").write_text("\n".join(linhas), "utf-8")

def conv(o):
    if isinstance(o, dict): return {str(k): conv(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)): return [conv(v) for v in o]
    if isinstance(o, (np.floating, float)): return round(float(o), 4)
    if isinstance(o, np.integer): return int(o)
    return o
(AQUI / "metricas.json").write_text(json.dumps(conv(M), ensure_ascii=False, indent=2), "utf-8")
print(json.dumps(conv(M), ensure_ascii=False, indent=1))

# ------------------------------------------------------------------ 7. desenho de uma árvore da floresta
from sklearn.tree import plot_tree
est = rf_oob.estimators_[0]
nomes_cls = [ROT[c] for c in rf_oob.classes_]
fig, ax = plt.subplots(figsize=(9, 4.2))
art = plot_tree(est, feature_names=FS, class_names=nomes_cls, filled=True, rounded=True, impurity=True,
                proportion=True, precision=2, fontsize=6, ax=ax, max_depth=3)
ax.grid(False)
TROCA = {"samples": "amostras", "value": "proporção", "class =": "classe =", "gini = -0.0": "gini = 0.0"}
import matplotlib.text as mtext
for t_ in set(fig.findobj(mtext.Text)) | set(art):
    s_ = t_.get_text()
    for a_, b_ in TROCA.items(): s_ = s_.replace(a_, b_)
    s_ = {"True": "sim  ", "False": "  não"}.get(s_.strip(), s_)
    t_.set_text(s_.replace(".", ",").replace("<=", "≤"))
salvar(fig, "arvore")
print("árvore 0: profundidade", est.get_depth(), "folhas", est.get_n_leaves())

# versão maior da mesma árvore, para o slide
fig, ax = plt.subplots(figsize=(9, 4.6))
art = plot_tree(est, feature_names=FS, class_names=nomes_cls, filled=True, rounded=True, impurity=True,
                proportion=True, precision=2, fontsize=10, ax=ax, max_depth=3)
ax.grid(False)
for t_ in set(fig.findobj(mtext.Text)) | set(art):
    s_ = t_.get_text()
    for a_, b_ in TROCA.items(): s_ = s_.replace(a_, b_)
    s_ = {"True": "sim  ", "False": "  não"}.get(s_.strip(), s_)
    t_.set_text(s_.replace(".", ",").replace("<=", "≤"))
fig.savefig(FIG / "arvore_slide.png", dpi=200, bbox_inches="tight"); plt.close(fig)
