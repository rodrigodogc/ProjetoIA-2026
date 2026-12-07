# Tira os resultados do artigo (ficam para depois do teste) e guarda o texto removido em resultados_removidos.tex.
# Uso: python tira_resultados.py main.tex
import sys
from pathlib import Path

NOVO = {
    "resumo": r"\textcolor{red}{[Resultados do teste: a completar.]}",
    "abstract": r"\textcolor{red}{[Test results: to be added.]}",
    "intro": (r"e foi o melhor entre os modelos comparados na validação descrita na seção~\ref{sec:metodologia}.",
              r"e é comparado com outros classificadores na validação descrita na seção~\ref{sec:metodologia}."),
    "resultados": r"""\section{Apresentação dos resultados}

\textcolor{red}{[A completar com os resultados do teste: comparação dos modelos, matriz de confusão, precisão, recall e F1 por classe, uma árvore da floresta e a importância das características.]}

\section{Análise dos resultados}

\textcolor{red}{[A completar com a análise dos resultados do teste.]}

Como vantagens, o sistema usa um sensor e um microcontrolador de baixo custo e um modelo leve, que classifica em tempo real e permite ver quais características pesam na decisão. Entre as desvantagens, o modelo depende de amplitudes absolutas, então uma fixação diferente do sensor ou outro motor exigem novo treino, e ele sempre responde com uma das quatro classes que conhece, mesmo diante de uma falha nova.

Ficaram de fora deste trabalho: coletas em várias sessões, com o sensor remontado a cada uma; outras velocidades de rotação; a condição de motor parado no conjunto de treino; e outras falhas planejadas, como folga na fixação e desalinhamento. Falhas de rolamento também ficaram fora, porque não podiam ser provocadas na bancada. A mudança no firmware que descarta as leituras afetadas pelo ruído foi testada apenas com o motor parado.

""",
    "finais": r"""
O trabalho montou um sistema completo de diagnóstico de desbalanceamento por vibração, do sensor ao classificador, com componentes de baixo custo. Um Random Forest classifica cada janela de 2~s de sinal em quatro níveis de desbalanceamento a partir de 77 características espectrais e temporais. \textcolor{red}{[Completar com o desempenho obtido no teste.]}

A coleta também mostrou o peso da qualidade do sinal: o ruído eletromagnético do motor obrigou a trocar o Wi-Fi pelo cabo USB e a corrigir as leituras afetadas antes do treino. Os próximos passos são coletar dados em várias sessões e velocidades, incluir as classes de motor parado, folga e desalinhamento, e validar o modelo com o sensor remontado entre as coletas.""",
}

# (início, fim) de cada trecho trocado; o fim não é incluído
MARCAS = {
    "resumo": ("Treinando com as gravações de um lado", "\n\n \\vspace{\\onelineskip}"),
    "abstract": ("Trained on the recordings from one side", "\n\n   \\vspace{\\onelineskip}"),
    "resultados": ("\\section{Apresentação dos resultados}", "% ---\n% Finaliza a parte no bookmark"),
    "finais": ("\\addcontentsline{toc}{section}{Considerações finais}\n", "\n\n% ----------------------------------------------------------\n% ELEMENTOS PÓS-TEXTUAIS"),
}

p = Path(sys.argv[1]); s = p.read_text("utf-8")
removido = []
for chave, (a, b) in MARCAS.items():
    i = s.index(a) + (len(a) if chave == "finais" else 0)
    j = s.index(b, i)
    removido.append(f"% ===== {chave} =====\n{s[i:j]}\n")
    s = s[:i] + NOVO[chave] + s[j:]
a, b = NOVO["intro"]; assert s.count(a) == 1; s = s.replace(a, b)
removido.append(f"% ===== intro =====\n{a}\n")
(p.parent / "resultados_removidos.tex").write_text(
    "% Trechos de resultados tirados do artigo em 07/12/2026 (coletas reais de 11/11/2026), para reaproveitar.\n\n" + "\n".join(removido), "utf-8")
p.write_text(s, "utf-8"); print("ok")
