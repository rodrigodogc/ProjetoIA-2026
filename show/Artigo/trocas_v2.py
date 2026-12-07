# Trocas da revisão 2 do artigo: restaura o texto original dos colegas (resumo, introdução, abstract)
# e troca a seção de correção do sinal por uma sobre o ruído do motor.
# Uso: python trocas_v2.py main.tex   (também serve de fonte para o script aplicado no Overleaf)
import sys

TROCAS = [
(r"""É possível identificar a severidade do desbalanceamento de um motor elétrico pela sua vibração. Neste trabalho,""",
 r"""É possível categorizar severidade de desbalanceamento em motores elétricos através de medições de sua vibração. Ao treinar um modelo de inteligêcia artificial com esses dados, conseguimos monitorar e prever quando será necessário reparos do equipamento, antes que o desbalanceamento prejudique o processo ou os operadores. Neste trabalho,"""),
(r"""\textbf{Palavras-chave}: diagnóstico de falhas. vibração. desbalanceamento. random forest. inteligência artificial.""",
 r"""\textbf{Palavras-chaves}: previsão de falhas. vibração. motor. inteligência artificial. random forest."""),
(r"""Motores elétricos movem bombas, ventiladores, esteiras e compressores na maior parte dos processos industriais, e uma parada não planejada costuma custar mais do que o próprio motor. Com o uso, o desgaste de rolamentos e do eixo, o acúmulo de sujeira e a montagem imprecisa de peças giratórias deslocam o centro de massa do rotor para fora do eixo de rotação. Esse é o desbalanceamento: a massa excêntrica gera uma força centrífuga que gira junto com o eixo, na frequência de rotação, e se transmite aos mancais e à carcaça \cite{randall2011}.

O desbalanceamento acelera o desgaste dos mancais e pode aquecer o motor a ponto de degradar o isolamento do estator, o que reduz a vida útil da máquina \cite{rotmachine}. Segundo \citeonline{alsaedi2014}, falhas mecânicas respondem por mais de 40\% dos defeitos em motores elétricos, e o aumento de temperatura também produz falhas mecânicas, de modo que um defeito tende a provocar outros.

A análise dessas falhas é feita tradicionalmente por medições de corrente e tensão ou por inspeções periódicas, que exigem baterias de testes e, muitas vezes, a interrupção do processo. A análise de vibração""",
 r"""Máquinas elétricas, especialmente motores, estão presentes em áreas diversas do mundo moderno e desempenham papéis indispensáveis em processos industriais como os conhecemos, então é crítico que cada um desses equipamentos estejam funcionando de forma contínua, estável e previsível. O uso contínuo de tais máquinas, porém, inevitavelmente causa desgaste em seus rolamentos e eixos, que fazem com que o centro de massa do seu rotor se torne desbalanceado. Com o centro de massa fora do eixo de rotação, surge uma força centrífuga que gira junto com o eixo, na frequência de rotação, e se transmite aos mancais e à carcaça \cite{randall2011}.

O desbalanceamento pode causar aquecimento suficiente para degradar consideravelmente o isolamento do estator, levando a uma redução do tempo de vida útil do motor. \cite{rotmachine}. Segundo \citeonline{alsaedi2014}, falhas mecânicas contabilizam mais de 40\% dos defeitos em motores elétricos, e que o aumento da temperatura também é fonte de erros mecânicos, criando então um ciclo de defeitos exarcebando defeitos.

A análise de tais erros é tradicionalmente feita por levantamentos de corrente e tensão que exigem múltiplas baterias de teste e interrupção do processo para realiza-los. A análise de vibração"""),
(r"""The severity of unbalance in an electric motor can be identified from its vibration. In this work,""",
 r"""It is possible to categorize the severity of the unbalance present on electric motors through measurements of its vibration. By training an artificial intelligence model on this data, we can monitor and predict when repairs are necessary for the equipment, before its unbalance impacts both the process at large or its operators. In this work,"""),
(r"""\textbf{Keywords}: fault diagnosis. vibration. unbalance. random forest. artificial intelligence.""",
 r"""\textbf{Key-words}: failure prediction. vibration. motor. artificial intelligence. random forest."""),
(r"""\section{Metodologia}
\label{sec:metodologia}
""",
 r"""\section{Metodologia}
\label{sec:metodologia}

% Notas originais do roteiro (mantidas como comentário):
% [acoplar sensor na carcaça do motor(lembrar de especificar dados do motor e do sensor usado)]
% [3-4 testes para levantamento de dados. 1 sem carga, restante com carga crescente de PESO]
% [cada teste levou 1 minuto de gravação]
% [dados são usados para treinar uma RandomForest com SPECS]
% [são refeitos os testes e conferidos os resultados]
"""),
(r""" A transmissão por Wi-Fi foi testada e abandonada, porque a interferência eletromagnética do motor derrubava a conexão.""", r""""""),
(r"""\subsection{Correção do sinal}

A inspeção dos dados brutos mostrou um defeito de aquisição. Algumas dezenas de vezes por gravação, a leitura da FIFO devolveu valores inválidos (\texttt{0xFFFF}) e, a partir daí, os eixos chegaram trocados de posição até o evento seguinte (Figura~\ref{fig:defeito}). A causa provável é a interferência do motor nos fios do barramento I$^2$C. O lado esquerdo teve de 164 a 214 eventos por gravação e o direito, de 31 a 48.""",
 r"""\subsection{Ruído eletromagnético do motor}

O ruído eletromagnético gerado pelo motor foi o principal obstáculo da coleta. A primeira versão do sistema enviava os dados por Wi-Fi, e a interferência derrubava a conexão com frequência; por isso a coleta passou a ser feita por cabo USB. O ruído também atingiu os fios entre o sensor e o microcontrolador. Algumas dezenas de vezes por gravação, a leitura devolveu valores inválidos (\texttt{0xFFFF}) e, a partir daí, os eixos chegaram trocados de posição (Figura~\ref{fig:defeito}). O problema foi bem mais frequente com o sensor no lado esquerdo do motor, com 164 a 214 ocorrências por gravação, contra 31 a 48 no lado direito."""),
(r"""Para aproveitar as gravações, o sinal foi reparado sem usar o rótulo da classe. O algoritmo divide o sinal nos saltos maiores que 0,3~g, gira cada trecho para que a gravidade volte ao eixo Z e interpola buracos de até 48 amostras (29~ms); buracos maiores são descartados. O reparo refez de 0,2\% a 3,2\% das amostras. O firmware foi corrigido depois da coleta para detectar e descartar esses blocos na origem.""",
 r"""Esses trechos foram corrigidos por software antes da extração de características, sem usar o rótulo das classes, e o firmware foi alterado depois da coleta para descartar as leituras inválidas na origem."""),
(r"""que perdeu mais janelas por causa do defeito de aquisição.""", r"""que perdeu mais janelas por causa do ruído."""),
(r"""{Reparo do\\sinal e janelas\\de 2 s}""", r"""{Correção do\\sinal e janelas\\de 2 s}"""),
(r"""As curvas dos dois lados quase coincidem depois do reparo do sinal.""", r"""As curvas dos dois lados quase coincidem depois da correção do sinal."""),
(r"""Sem o reparo do sinal, o mesmo modelo cai""", r"""Sem a correção do sinal, o mesmo modelo cai"""),
(r"""O defeito de aquisição obrigou a reparar o sinal, e o reparo deixa pequenos artefatos abaixo de 20~Hz, justamente a faixa de algumas características importantes;""",
 r"""O ruído do motor obrigou a corrigir o sinal, e a correção pode deixar pequenos artefatos em baixa frequência, faixa de algumas características importantes;"""),
(r"""A correção do defeito de aquisição no firmware foi testada com o motor parado, e ainda falta confirmá-la com o motor ligado.""",
 r"""A mudança no firmware que descarta as leituras afetadas pelo ruído foi testada apenas com o motor parado."""),
(r"""sem a correção do defeito de leitura do sensor, o F1-macro caiu de 0,99 para 0,87.""",
 r"""sem corrigir os trechos afetados pelo ruído do motor, o F1-macro caiu de 0,99 para 0,87."""),
]

if __name__ == "__main__":
    p = sys.argv[1]; s = open(p, encoding="utf-8").read()
    faltam = [i for i, (a, _) in enumerate(TROCAS) if s.count(a) != 1]
    if faltam: sys.exit(f"não encontrei exatamente uma vez: {faltam}")
    for a, b in TROCAS: s = s.replace(a, b)
    open(p, "w", encoding="utf-8").write(s); print("ok", len(TROCAS))
