// Gera show/Apresentacao.pptx (pptxgenjs) e show/Artigo/Apresentacao.html (impressa em PDF pelo Edge).
// Os dois saem da mesma descrição dos slides (função montar), então ficam iguais.
// Os slides explicam o trabalho com esquemas, sem resultados: são para gravar o vídeo durante o teste.
// Uso: node gerar_slides.js   (NODE_PATH apontando para um node_modules com pptxgenjs)
const fs = require("fs");
const path = require("path");
const pptxgen = require("pptxgenjs");

const SAIDA = path.join(__dirname, "..");
const W = 10, H = 5.625;

const COR = {
  escuro: "1E2B38", texto: "1E2B38", suave: "5B6773", linha: "8A96A3", claro: "EEF1F4", branco: "FFFFFF",
  normal: "4C78A8", leve: "D9A800", medio: "F28E2B", pesado: "B22222", verde: "2E8B57", roxo: "B279A2", agua: "72B7B2",
  metal: "7D8B99",
};
const FT = { titulo: "Cambria", corpo: "Calibri" };

// ------------------------------------------------------------------ descrição dos slides
function montar(S) {
  const titulo = (t) => S.text(0.5, 0.32, 9, 0.7, t, { size: 26, bold: true, font: FT.titulo, color: COR.texto });
  const bolinhas = (x, y, r) => [COR.normal, COR.leve, COR.medio, COR.pesado].forEach((c, i) => S.circle(x + i * (r * 2 + 0.12), y, r, c));
  const senoide = (x, y, w, a, ciclos, c, lw = 2) => {
    const pts = []; for (let i = 0; i <= 120; i++) { const t = i / 120; pts.push([x + t * w, y - a * Math.sin(2 * Math.PI * ciclos * t)]); }
    S.poly(pts, c, { w: lw });
  };
  const caixa = (x, y, w, h, t, cor, o = {}) => {
    S.rect(x, y, w, h, { fill: cor, radius: 0.12 });
    S.text(x, y, w, h, t, { size: o.size || 14, bold: true, color: o.cor || COR.branco, align: "center", valign: "middle" });
  };
  const xis = (cx, cy, r, c) => { S.line(cx - r, cy - r, cx + r, cy + r, c, { w: 4 }); S.line(cx - r, cy + r, cx + r, cy - r, c, { w: 4 }); };

  // 1. capa
  S.slide({ dark: true, notes: "Apresentação do grupo e do tema: identificar o grau de desbalanceamento de um motor pela vibração, com um classificador Random Forest." });
  bolinhas(0.6, 0.75, 0.13);
  S.text(0.6, 1.3, 8.6, 1.5, "Classificação de desbalanceamento em motor elétrico por vibração", { size: 34, bold: true, font: FT.titulo, color: COR.branco });
  S.text(0.6, 2.85, 8.6, 0.5, "Acelerômetro de baixo custo e Random Forest", { size: 18, color: "C9D3DD", italic: true });
  S.text(0.6, 3.7, 8.6, 0.9, [
    { t: "Marcos Barros Carvalho Melo · Nayara Nilana Soares de Souza · Rodrigo Rocha da Silva", size: 14, color: COR.branco },
    { t: "Inteligência Artificial · DEE/UFPE · 2026.2 · Prof. Jeydson Lopes da Silva", size: 12, color: "9FB0C0" },
  ]);

  // 2. o problema: rotor com massa fora do eixo
  S.slide({ notes: "O desbalanceamento acontece quando o centro de massa do rotor sai do eixo de rotação. Surge uma força que gira junto com o eixo e chega aos mancais e à carcaça. Isso desgasta o motor e, hoje, a inspeção costuma exigir parar o processo." });
  titulo("O problema: desbalanceamento");
  S.text(0.5, 1.3, 4.6, 2.4, [
    { t: "Desgaste e montagem imprecisa tiram o centro de massa do rotor do eixo", bullet: true },
    { t: "Surge uma força que gira junto com o eixo e sacode mancais e carcaça", bullet: true },
    { t: "A inspeção tradicional costuma exigir parar o processo", bullet: true },
  ], { size: 16, color: COR.texto, gap: 10 });
  S.rect(0.5, 3.75, 4.6, 1.15, { fill: COR.claro, radius: 0.12 });
  S.text(0.7, 3.8, 1.6, 1.05, ">40%", { size: 34, bold: true, font: FT.titulo, color: COR.pesado, valign: "middle" });
  S.text(2.3, 3.8, 2.7, 1.05, [{ t: "dos defeitos em motores elétricos são mecânicos" }, { t: "Alsaedi (2014)", size: 11, color: COR.suave }], { size: 13, valign: "middle", gap: 3 });
  // desenho do rotor
  const cx = 7.35, cy = 2.95, R = 1.3;
  S.circle(cx - R, cy - R, R, COR.claro, COR.linha, 1.5);
  S.circle(cx - 0.16, cy - 0.16, 0.16, COR.escuro);
  S.line(cx, cy, cx + 0.62, cy - 0.62, COR.linha, { w: 1.2, dash: true });
  S.circle(cx + 0.62 - 0.17, cy - 0.62 - 0.17, 0.17, COR.pesado);
  S.arrow(cx + 0.75, cy - 0.75, cx + 1.55, cy - 1.55, COR.pesado, { w: 3 });
  S.text(cx + 1.0, cy - 1.95, 1.6, 0.4, "força", { size: 14, bold: true, color: COR.pesado });
  const arco = []; for (let i = 0; i <= 40; i++) { const a = Math.PI * (0.62 + 0.55 * i / 40); arco.push([cx + (R + 0.22) * Math.cos(a), cy + (R + 0.22) * Math.sin(a)]); }
  S.poly(arco, COR.suave, { w: 2, arrow: true });
  S.text(cx - R - 0.2, cy + R + 0.3, 1.4, 0.35, "rotação", { size: 12, color: COR.suave, italic: true });
  S.text(cx - 0.3, cy + 0.18, 0.8, 0.3, "eixo", { size: 11, color: COR.suave });
  S.text(cx - 0.95, cy - 1.0, 1.4, 0.3, "massa extra", { size: 12, color: COR.pesado, align: "right" });

  // 3. como aparece na vibração
  S.slide({ notes: "A força do desbalanceamento gira uma vez por volta do eixo, então a vibração tem um componente na frequência de rotação, chamado 1×. No espectro, esse pico cresce com a massa fora do eixo. É essa assinatura que o modelo aprende a reconhecer. O desenho é ilustrativo." });
  titulo("Como o desbalanceamento aparece na vibração");
  S.rect(0.5, 1.3, 4.3, 2.6, { fill: COR.claro, radius: 0.12 });
  S.text(0.7, 1.4, 3.9, 0.4, "vibração no tempo", { size: 14, bold: true });
  S.line(0.75, 2.75, 4.55, 2.75, COR.linha, { w: 1 });
  senoide(0.75, 2.75, 3.8, 0.6, 3, COR.pesado, 2.5);
  S.line(0.75, 3.55, 2.02, 3.55, COR.suave, { w: 1 }); S.line(0.75, 3.45, 0.75, 3.65, COR.suave, { w: 1 }); S.line(2.02, 3.45, 2.02, 3.65, COR.suave, { w: 1 });
  S.text(2.1, 3.37, 1.6, 0.35, "1 volta do eixo", { size: 12, color: COR.suave });
  S.arrow(4.95, 2.6, 5.35, 2.6, COR.suave, { w: 2 });
  S.rect(5.5, 1.3, 4.0, 2.6, { fill: COR.claro, radius: 0.12 });
  S.text(5.7, 1.4, 3.6, 0.4, "espectro (FFT)", { size: 14, bold: true });
  S.line(5.8, 3.4, 9.2, 3.4, COR.linha, { w: 1 });
  [[1, 1.35, COR.pesado], [2, 0.45, COR.linha], [3, 0.25, COR.linha], [4, 0.18, COR.linha]].forEach(([k, h, c]) => {
    const x = 5.8 + k * 0.72; S.rect(x - 0.13, 3.4 - h, 0.26, h, { fill: c });
    S.text(x - 0.3, 3.45, 0.6, 0.3, `${k}×`, { size: 12, color: COR.suave, align: "center" });
  });
  S.text(5.7, 1.85, 3.6, 0.35, "pico na frequência de rotação", { size: 12, color: COR.pesado, italic: true, align: "right" });
  S.text(0.5, 4.2, 3.0, 0.7, "Mais massa fora do eixo, pico maior em 1×", { size: 15, color: COR.texto, valign: "middle" });
  ["normal", "leve", "medio", "pesado"].forEach((k, i) => {
    const x = 4.0 + i * 1.4, h = 0.15 + i * 0.2;
    S.rect(x, 4.75 - h, 0.5, h, { fill: COR[k] });
    S.text(x - 0.25, 4.8, 1.0, 0.3, k === "medio" ? "médio" : k, { size: 12, color: COR.texto, align: "center" });
  });
  S.text(0.5, 4.85, 3.0, 0.3, "desenho ilustrativo", { size: 11, color: COR.suave, italic: true });

  // 4. a proposta
  S.slide({ notes: "O sistema tem cinco etapas. O sensor fica preso na carcaça, o ESP32 envia os dados por USB, o computador corrige o sinal, calcula as características e o Random Forest dá a classe." });
  titulo("A proposta");
  const etapas = [
    ["Acelerômetro", "LSM6DS3\n1666 Hz, 3 eixos", COR.normal],
    ["ESP32-C3", "envia por\nUSB", COR.normal],
    ["Correção", "limpa o sinal,\njanelas de 2 s", COR.leve],
    ["Características", "77 por\njanela", COR.medio],
    ["Random Forest", "300 árvores\n→ classe", COR.pesado],
  ];
  etapas.forEach(([a, b, c], i) => {
    const x = 0.5 + i * 1.86;
    S.rect(x, 1.5, 1.5, 1.6, { fill: c, radius: 0.12 });
    S.text(x + 0.05, 1.6, 1.4, 0.5, a, { size: 14, bold: true, color: COR.branco, align: "center" });
    S.text(x + 0.05, 2.1, 1.4, 0.9, b, { size: 12, color: COR.branco, align: "center" });
    if (i < 4) S.arrow(x + 1.53, 2.3, x + 1.83, 2.3, COR.suave, { w: 2 });
  });
  S.text(0.5, 3.6, 9, 0.5, "A cada 2 s de sinal, com o motor funcionando, o sistema indica uma de quatro classes:", { size: 16, color: COR.texto });
  ["normal", "leve", "medio", "pesado"].forEach((k, i) => caixa(0.5 + i * 2.3, 4.25, 2.05, 0.6, k === "medio" ? "médio" : k, COR[k], { size: 15 }));

  // 5. bancada
  S.slide({ notes: "Na bancada, o sensor fica preso na chapa ao lado do eixo. O desbalanceamento é provocado prendendo de zero a três porcas no eixo. O sensor foi instalado nos dois lados do motor, e os dados vão por cabo USB até o computador." });
  titulo("A bancada");
  // motor visto de lado
  S.rect(0.7, 1.75, 2.4, 1.6, { fill: COR.metal, radius: 0.08 });
  for (let i = 0; i < 5; i++) S.line(0.9 + i * 0.45, 1.85, 0.9 + i * 0.45, 3.25, "6A7785", { w: 1.5 });
  S.text(0.7, 1.75, 2.4, 1.6, "motor", { size: 18, bold: true, color: COR.branco, align: "center", valign: "middle" });
  S.rect(3.1, 2.47, 1.3, 0.16, { fill: COR.escuro });
  S.rect(4.0, 2.15, 0.22, 0.8, { fill: COR.escuro, radius: 0.1 });
  S.circle(4.03, 1.86, 0.11, COR.pesado); S.circle(4.03, 2.95, 0.11, COR.pesado);
  S.text(4.3, 1.62, 1.5, 0.35, "porcas no eixo", { size: 12, color: COR.pesado });
  // sensor e eixos
  S.rect(3.35, 3.45, 0.55, 0.38, { fill: COR.normal, radius: 0.08 });
  S.text(1.6, 3.5, 1.65, 0.3, "sensor na chapa", { size: 12, color: COR.normal, align: "right" });
  S.arrow(3.9, 3.64, 4.5, 3.64, COR.verde, { w: 2 }); S.text(4.52, 3.5, 0.6, 0.3, "Y axial", { size: 11, color: COR.verde });
  S.arrow(3.62, 3.45, 3.62, 2.95, "1F77B4", { w: 2 }); S.text(3.72, 2.9, 0.5, 0.3, "Z", { size: 11, color: "1F77B4" });
  // cabo até o computador
  S.poly([[3.62, 3.83], [3.62, 4.45], [5.6, 4.45]], COR.suave, { w: 2 });
  caixa(5.6, 4.15, 1.2, 0.6, "ESP32-C3", COR.normal, { size: 13 });
  S.arrow(6.8, 4.45, 7.4, 4.45, COR.suave, { w: 2 });
  S.text(6.75, 4.5, 0.7, 0.3, "USB", { size: 11, color: COR.suave, align: "center" });
  S.rect(7.45, 3.95, 1.4, 0.9, { fill: COR.escuro, radius: 0.06 });
  S.rect(7.55, 4.03, 1.2, 0.68, { fill: "C9D3DD" });
  S.rect(7.3, 4.85, 1.7, 0.1, { fill: COR.escuro, radius: 0.05 });
  S.text(7.3, 4.97, 1.7, 0.3, "computador", { size: 11, color: COR.suave, align: "center" });
  // classes
  S.text(6.2, 1.3, 3.3, 0.4, "Classes provocadas", { size: 15, bold: true });
  [["normal", 0], ["leve", 1], ["medio", 2], ["pesado", 3]].forEach(([k, n], i) => {
    const y = 1.8 + i * 0.5;
    caixa(6.2, y, 1.35, 0.4, k === "medio" ? "médio" : k, COR[k], { size: 13 });
    for (let j = 0; j < n; j++) S.circle(7.7 + j * 0.3, y + 0.08, 0.12, COR.pesado);
    S.text(7.7 + Math.max(n, 1) * 0.3 + (n ? 0.05 : -0.3), y, 1.2, 0.4, n ? `${n} porca${n > 1 ? "s" : ""}` : "sem porca", { size: 12, color: COR.suave, valign: "middle" });
  });

  // 6. o ruído do motor
  S.slide({ notes: "O ruído eletromagnético do motor foi o maior problema da coleta. Ele derrubava o Wi-Fi, por isso passamos para o cabo USB. Também corrompia algumas leituras do sensor, que chegavam com os eixos trocados. Esses trechos foram corrigidos antes de treinar o modelo." });
  titulo("O ruído do motor");
  S.rect(0.6, 2.0, 1.8, 1.4, { fill: COR.metal, radius: 0.08 });
  S.text(0.6, 2.0, 1.8, 1.4, "motor", { size: 15, bold: true, color: COR.branco, align: "center", valign: "middle" });
  [-0.45, 0, 0.45].forEach((dy) => {
    const pts = []; for (let i = 0; i <= 10; i++) pts.push([2.55 + i * 0.09, 2.7 + dy + (i % 2 ? 0.1 : -0.1)]);
    S.poly(pts, COR.medio, { w: 2 });
  });
  S.text(2.45, 3.4, 1.4, 0.5, "interferência\neletromagnética", { size: 11, color: COR.medio, align: "center" });
  // três consequências
  const linhas = [
    [1.35, "Wi-Fi", COR.linha, "a conexão caía", "x"],
    [2.45, "Leituras do sensor", COR.linha, "valores inválidos e eixos trocados", "x"],
    [3.55, "Cabo USB + correção do sinal", COR.verde, "coleta estável e trechos ruins corrigidos antes do treino", "ok"],
  ];
  linhas.forEach(([y, a, c, b, st]) => {
    S.arrow(3.6, 2.7, 4.25, y + 0.32, COR.suave, { w: 1.5 });
    S.rect(4.3, y, 5.2, 0.85, { fill: COR.claro, radius: 0.12 });
    if (st === "x") xis(4.65, y + 0.42, 0.13, COR.pesado);
    else { S.poly([[4.5, y + 0.45], [4.62, y + 0.58], [4.85, y + 0.25]], COR.verde, { w: 4 }); }
    S.text(5.05, y + 0.08, 4.3, 0.38, a, { size: 15, bold: true, color: st === "x" ? COR.texto : COR.verde });
    S.text(5.05, y + 0.45, 4.3, 0.35, b, { size: 12, color: COR.suave });
  });

  // 7. do sinal às características
  S.slide({ notes: "O sinal é cortado em janelas de 2 segundos. De cada janela saem 77 números: a maior parte mede a amplitude em múltiplos da rotação, onde as falhas de eixo deixam marca. Esses números são a entrada do Random Forest." });
  titulo("Do sinal às 77 características");
  S.rect(0.5, 1.35, 2.3, 1.5, { fill: COR.claro, radius: 0.12 });
  senoide(0.7, 2.15, 1.9, 0.35, 4, COR.normal, 2);
  S.text(0.5, 2.9, 2.3, 0.35, "janela de 2 s", { size: 13, align: "center", color: COR.texto });
  S.arrow(2.9, 2.1, 3.4, 2.1, COR.suave, { w: 2 });
  S.rect(3.5, 1.35, 2.3, 1.5, { fill: COR.claro, radius: 0.12 });
  S.line(3.7, 2.6, 5.6, 2.6, COR.linha, { w: 1 });
  [0.9, 0.35, 0.2, 0.15, 0.5, 0.1].forEach((h, i) => S.rect(3.85 + i * 0.28, 2.6 - h, 0.16, h, { fill: i === 0 ? COR.pesado : COR.linha }));
  S.text(3.5, 2.9, 2.3, 0.35, "espectro", { size: 13, align: "center", color: COR.texto });
  S.arrow(5.9, 2.1, 6.4, 2.1, COR.suave, { w: 2 });
  const fams = [[33, COR.normal], [18, COR.medio], [9, COR.pesado], [9, COR.agua], [6, COR.roxo], [2, COR.verde]];
  let k = 0; fams.forEach(([n, c]) => { for (let j = 0; j < n; j++, k++) S.rect(6.55 + (k % 11) * 0.27, 1.38 + Math.floor(k / 11) * 0.21, 0.22, 0.16, { fill: c }); });
  S.text(6.5, 2.9, 3.0, 0.35, "77 números por janela", { size: 13, align: "center", color: COR.texto });
  const nomes = [["33", "ordens da rotação", COR.normal], ["18", "bandas de frequência", COR.medio], ["9", "RMS, curtose, crista", COR.pesado],
    ["9", "razões entre ordens", COR.agua], ["6", "forma do espectro", COR.roxo], ["2", "axial / radial", COR.verde]];
  nomes.forEach(([n, t, c], i) => {
    const x = 0.5 + (i % 3) * 3.05, y = 3.6 + Math.floor(i / 3) * 0.7;
    S.circle(x, y, 0.25, c);
    S.text(x, y, 0.5, 0.5, n, { size: 13, bold: true, color: COR.branco, align: "center", valign: "middle" });
    S.text(x + 0.62, y, 2.3, 0.5, t, { size: 14, color: COR.texto, valign: "middle" });
  });

  // 8. uma árvore de decisão
  S.slide({ notes: "Uma árvore de decisão classifica fazendo perguntas em sequência sobre as características, até chegar a uma folha com a classe. As perguntas e os limiares são aprendidos no treino. Este desenho é só um exemplo de como uma árvore decide." });
  titulo("Uma árvore de decisão");
  const no = (x, y, t) => { S.rect(x - 1.25, y, 2.5, 0.62, { fill: COR.branco, radius: 0.12, line: COR.linha }); S.text(x - 1.2, y, 2.4, 0.62, t, { size: 13, align: "center", valign: "middle" }); };
  const folha = (x, y, k) => caixa(x - 0.65, y, 1.3, 0.5, k === "medio" ? "médio" : k, COR[k], { size: 13 });
  S.line(5.0, 1.92, 2.9, 2.55, COR.linha, { w: 1.5 }); S.line(5.0, 1.92, 7.1, 2.55, COR.linha, { w: 1.5 });
  S.line(2.9, 3.17, 1.7, 3.95, COR.linha, { w: 1.5 }); S.line(2.9, 3.17, 4.1, 3.95, COR.linha, { w: 1.5 });
  S.line(7.1, 3.17, 5.9, 3.95, COR.linha, { w: 1.5 }); S.line(7.1, 3.17, 8.3, 3.95, COR.linha, { w: 1.5 });
  no(5.0, 1.3, "vibração em 1× é alta?");
  no(2.9, 2.55, "RMS acima do limiar?"); no(7.1, 2.55, "energia em 2× é alta?");
  folha(1.7, 3.95, "normal"); folha(4.1, 3.95, "leve"); folha(5.9, 3.95, "medio"); folha(8.3, 3.95, "pesado");
  S.text(3.4, 2.05, 0.8, 0.3, "não", { size: 12, color: COR.suave, italic: true }); S.text(6.0, 2.05, 0.8, 0.3, "sim", { size: 12, color: COR.suave, italic: true });
  S.text(0.5, 4.85, 9, 0.4, "Exemplo ilustrativo: as perguntas e os limiares reais são aprendidos no treino", { size: 12, color: COR.suave, italic: true, align: "center" });

  // 9. random forest
  S.slide({ notes: "O Random Forest treina centenas de árvores diferentes. Cada uma vê uma amostra sorteada dos dados e, em cada pergunta, só algumas características. No fim, a floresta faz a média das probabilidades das árvores. Os erros de uma árvore tendem a ser compensados pelas outras." });
  titulo("Random Forest: muitas árvores votando");
  const passos = [
    ["1", "Cada árvore treina com uma amostra sorteada dos dados"],
    ["2", "Em cada pergunta, só 9 das 77 características podem ser usadas"],
    ["3", "A floresta faz a média das probabilidades das árvores"],
  ];
  passos.forEach(([n, t], i) => {
    const y = 1.35 + i * 1.15;
    S.circle(0.5, y, 0.28, COR.escuro);
    S.text(0.5, y, 0.56, 0.56, n, { size: 16, bold: true, color: COR.branco, align: "center", valign: "middle" });
    S.text(1.25, y - 0.05, 3.9, 0.95, t, { size: 15, color: COR.texto, valign: "middle" });
  });
  const votos = [[COR.medio, "médio"], [COR.pesado, "pesado"], [COR.medio, "médio"]];
  votos.forEach(([c, nome], i) => {
    const cx2 = 5.95 + i * 1.25, cy2 = 1.55;
    S.line(cx2, cy2, cx2 - 0.35, cy2 + 0.55, COR.linha, { w: 1.5 }); S.line(cx2, cy2, cx2 + 0.35, cy2 + 0.55, COR.linha, { w: 1.5 });
    S.line(cx2 - 0.35, cy2 + 0.55, cx2 - 0.6, cy2 + 1.1, COR.linha, { w: 1.5 }); S.line(cx2 - 0.35, cy2 + 0.55, cx2 - 0.1, cy2 + 1.1, COR.linha, { w: 1.5 });
    S.circle(cx2 - 0.13, cy2 - 0.13, 0.13, COR.branco, COR.linha);
    S.circle(cx2 - 0.48, cy2 + 0.42, 0.13, COR.branco, COR.linha);
    S.circle(cx2 + 0.22, cy2 + 0.42, 0.13, c);
    S.circle(cx2 - 0.73, cy2 + 0.97, 0.13, COR.normal);
    S.circle(cx2 - 0.23, cy2 + 0.97, 0.13, COR.leve);
    S.text(cx2 - 0.6, cy2 + 1.35, 1.2, 0.35, "vota " + nome, { size: 11, color: COR.texto, align: "center" });
    S.arrow(cx2, cy2 + 1.75, 7.2, 3.75, COR.suave, { w: 1.5 });
  });
  S.text(8.95, 2.35, 0.6, 0.4, "…", { size: 20, color: COR.suave });
  caixa(5.6, 3.8, 3.2, 0.7, "resultado: médio", COR.medio, { size: 16 });
  S.text(5.3, 4.6, 3.8, 0.5, "300 árvores no modelo", { size: 12, color: COR.suave, italic: true, align: "center" });

  // 10. por que Random Forest
  S.slide({ notes: "O Random Forest se encaixa num conjunto pequeno de dados, não precisa normalizar as variáveis, mostra quais características pesam na decisão e é leve o bastante para classificar em tempo real." });
  titulo("Por que Random Forest");
  const porque = [
    ["Poucos dados", "funciona com centenas de exemplos, onde uma rede profunda precisaria de muito mais"],
    ["Sem normalização", "as árvores comparam limiares, então a escala das variáveis não importa"],
    ["Interpretável", "a importância de cada característica mostra o que o modelo usa"],
    ["Leve", "treina em segundos e classifica cada janela em tempo real"],
  ];
  porque.forEach(([a, b], i) => {
    const x = 0.5 + (i % 2) * 4.6, y = 1.3 + Math.floor(i / 2) * 1.85;
    S.rect(x, y, 4.3, 1.6, { fill: COR.claro, radius: 0.12 });
    S.circle(x + 0.25, y + 0.3, 0.2, [COR.normal, COR.leve, COR.medio, COR.pesado][i]);
    S.text(x + 0.8, y + 0.25, 3.3, 0.5, a, { size: 17, bold: true, color: COR.texto, valign: "middle" });
    S.text(x + 0.25, y + 0.8, 3.85, 0.7, b, { size: 14, color: COR.suave });
  });

  // 11. como avaliamos
  S.slide({ notes: "Janelas vizinhas da mesma gravação são quase iguais, então sortear janelas entre treino e teste daria um resultado otimista. Por isso o modelo é treinado com o sensor num lado do motor e testado com o sensor no outro lado. Comparamos o Random Forest com outros classificadores usando a matriz de confusão e o F1." });
  titulo("Como o modelo é avaliado");
  const lado = (x, t, rot, c) => {
    S.rect(x, 1.45, 3.4, 1.7, { fill: COR.claro, radius: 0.12 });
    S.rect(x + 0.9, 1.75, 1.6, 0.9, { fill: COR.metal, radius: 0.06 });
    S.rect(x + (t === "le" ? 0.5 : 2.55), 2.05, 0.35, 0.3, { fill: c, radius: 0.05 });
    S.text(x, 2.7, 3.4, 0.4, rot, { size: 14, bold: true, color: c, align: "center" });
  };
  lado(0.5, "le", "sensor no lado esquerdo", COR.normal);
  lado(6.1, "ld", "sensor no lado direito", COR.medio);
  S.arrow(4.05, 2.05, 5.95, 2.05, COR.suave, { w: 2.5 }); S.text(4.0, 1.6, 2.0, 0.4, "treina", { size: 14, color: COR.normal, align: "center", bold: true });
  S.arrow(5.95, 2.55, 4.05, 2.55, COR.suave, { w: 2.5 }); S.text(4.0, 2.65, 2.0, 0.4, "e o contrário", { size: 12, color: COR.suave, align: "center", italic: true });
  S.text(0.5, 3.45, 9, 0.5, "O teste usa uma posição do sensor que o treino não viu", { size: 15, color: COR.texto, align: "center" });
  ["matriz de confusão", "precisão e recall", "F1-macro", "5 classificadores comparados"].forEach((t, i) => caixa(0.5 + i * 2.3, 4.15, 2.1, 0.65, t, COR.escuro, { size: 13 }));

  // 12. diagnóstico ao vivo
  S.slide({ notes: "No teste, o aplicativo lê o sensor pela USB, corrige o sinal e mostra a classe a cada segundo, com a probabilidade de cada uma. A tela abaixo é um esboço do que aparece." });
  titulo("O diagnóstico ao vivo");
  S.rect(0.9, 1.25, 5.4, 3.75, { fill: COR.escuro, radius: 0.08 });
  S.circle(1.05, 1.36, 0.06, COR.pesado); S.circle(1.25, 1.36, 0.06, COR.leve); S.circle(1.45, 1.36, 0.06, COR.verde);
  S.rect(1.05, 1.6, 5.1, 3.25, { fill: COR.branco, radius: 0.04 });
  S.text(1.25, 1.7, 2.5, 0.3, "diagnóstico", { size: 11, color: COR.suave });
  S.text(1.25, 1.95, 2.6, 0.7, "MÉDIO", { size: 34, bold: true, font: FT.titulo, color: COR.medio });
  [["normal", 0.06], ["leve", 0.12], ["medio", 0.7], ["pesado", 0.12]].forEach(([c, p], i) => {
    const y = 2.8 + i * 0.4;
    S.text(1.25, y, 0.8, 0.3, c === "medio" ? "médio" : c, { size: 11, color: COR.texto, valign: "middle" });
    S.rect(2.05, y + 0.06, 1.7 * p, 0.18, { fill: COR[c] });
  });
  S.rect(4.0, 1.75, 2.0, 1.2, { fill: COR.claro, radius: 0.06 });
  senoide(4.1, 2.35, 1.8, 0.3, 4, COR.normal, 1.5);
  S.text(4.0, 2.95, 2.0, 0.3, "sinal ao vivo", { size: 10, color: COR.suave, align: "center" });
  S.rect(4.0, 3.35, 2.0, 1.3, { fill: COR.claro, radius: 0.06 });
  [0.5, 0.2, 0.12, 0.3, 0.08, 0.06].forEach((h, i) => S.rect(4.15 + i * 0.3, 4.35 - h * 1.6, 0.16, h * 1.6, { fill: i === 0 ? COR.pesado : COR.linha }));
  S.text(4.0, 4.4, 2.0, 0.3, "espectro", { size: 10, color: COR.suave, align: "center" });
  S.text(6.7, 1.4, 2.9, 3.4, [
    { t: "Lê o sensor pela USB", bullet: true },
    { t: "Corrige o sinal em tempo real", bullet: true },
    { t: "Mostra a classe a cada segundo, com a probabilidade de cada uma", bullet: true },
    { t: "Avisa quando o motor está parado", bullet: true },
  ], { size: 15, color: COR.texto, gap: 10 });
  S.text(0.9, 5.05, 5.4, 0.3, "Esboço da tela", { size: 11, color: COR.suave, italic: true, align: "center" });

  // 13. considerações finais
  S.slide({ dark: true, notes: "Fechamento: montamos o sistema completo, do sensor ao diagnóstico, com componentes baratos. O maior desafio foi o ruído do motor. Os próximos passos são coletar mais sessões, outras velocidades e outras falhas." });
  bolinhas(0.6, 0.6, 0.11);
  S.text(0.6, 1.0, 8.8, 0.8, "Considerações finais", { size: 32, bold: true, font: FT.titulo, color: COR.branco });
  S.text(0.6, 1.95, 8.8, 2.4, [
    { t: "Sistema completo, do sensor ao diagnóstico, com componentes de baixo custo", bullet: true },
    { t: "Random Forest sobre características da vibração medidas em ordens da rotação", bullet: true },
    { t: "O ruído do motor levou à coleta por cabo e à correção do sinal", bullet: true },
  ], { size: 17, color: COR.branco, gap: 10 });
  S.text(0.6, 4.25, 8.8, 0.8, "Próximos passos: mais sessões de coleta, outras velocidades e outras falhas, como folga e desalinhamento", { size: 15, color: "F2B36B", italic: true });

  // 14. referências
  S.slide({ notes: "Referências principais usadas no trabalho." });
  titulo("Referências");
  S.text(0.5, 1.2, 9, 3.9, [
    { t: "ALSAEDI, M. A. Fault diagnosis of three-phase induction motor: a review. Optics, v. 1, n. 4, p. 1-3, 2014." },
    { t: "BREIMAN, L. Bagging predictors. Machine Learning, v. 24, n. 2, p. 123-140, 1996." },
    { t: "BREIMAN, L. Random forests. Machine Learning, v. 45, n. 1, p. 5-32, 2001." },
    { t: "LEI, Y. et al. Applications of machine learning to machine fault diagnosis: a review and roadmap. Mechanical Systems and Signal Processing, v. 138, 106587, 2020." },
    { t: "PEDREGOSA, F. et al. Scikit-learn: machine learning in Python. Journal of Machine Learning Research, v. 12, p. 2825-2830, 2011." },
    { t: "RANDALL, R. B. Vibration-based condition monitoring. Chichester: John Wiley & Sons, 2011." },
    { t: "RUSSELL, S.; NORVIG, P. Artificial intelligence: a modern approach. 4. ed. Hoboken: Pearson, 2021." },
    { t: "STONE, G. C. Electric insulation for rotating machines. 2. ed. Toronto: IEEE Press, 2014." },
  ], { size: 12, color: COR.texto, gap: 5 });
}

// ------------------------------------------------------------------ backend PPTX
function backendPptx() {
  const pres = new pptxgen();
  pres.layout = "LAYOUT_16x9";
  pres.title = "Classificação de desbalanceamento em motor elétrico por vibração";
  pres.author = "Marcos Melo, Nayara Souza, Rodrigo Silva";
  pres.theme = { headFontFace: FT.titulo, bodyFontFace: FT.corpo };
  let s = null, n = 0;
  const S = {
    slide(o = {}) {
      n += 1; const dark = !!o.dark;
      s = pres.addSlide();
      s.background = { color: dark ? COR.escuro : COR.branco };
      if (o.notes) s.addNotes(o.notes);
      if (n > 1) s.addText(String(n), { x: 9.0, y: 5.2, w: 0.5, h: 0.3, fontSize: 10, color: dark ? "9FB0C0" : COR.suave, align: "right", fontFace: FT.corpo, isTextBox: true, margin: 0 });
    },
    text(x, y, w, h, t, o = {}) {
      const base = { fontFace: o.font || FT.corpo, fontSize: o.size || 14, color: o.color || COR.texto, bold: !!o.bold, italic: !!o.italic };
      let runs;
      if (typeof t === "string") runs = t;
      else runs = t.map((p, i) => ({
        text: p.t, options: { ...base, fontSize: p.size || base.fontSize, color: p.color || base.color, bold: p.bold ?? base.bold,
          bullet: p.bullet ? { indent: 15 } : false, breakLine: i < t.length - 1, paraSpaceAfter: o.gap || 0 },
      }));
      s.addText(runs, { x, y, w, h, ...base, align: o.align || "left", valign: o.valign || "top", margin: 0, isTextBox: true, fit: "none" });
    },
    rect(x, y, w, h, o = {}) {
      s.addShape(o.radius ? pres.ShapeType.roundRect : pres.ShapeType.rect, {
        x, y, w, h, rectRadius: o.radius || 0,
        fill: o.fill ? { color: o.fill } : { type: "none" },
        line: o.line ? { color: o.line, width: o.lw || 1.25 } : { type: "none" },
      });
    },
    circle(x, y, r, fill, line, lw) {
      s.addShape(pres.ShapeType.ellipse, { x, y, w: 2 * r, h: 2 * r, fill: fill ? { color: fill } : { type: "none" }, line: line ? { color: line, width: lw || 1.25 } : { type: "none" } });
    },
    line(x1, y1, x2, y2, c, o = {}) {
      s.addShape(pres.ShapeType.line, { x: Math.min(x1, x2), y: Math.min(y1, y2), w: Math.max(Math.abs(x2 - x1), 0.001), h: Math.max(Math.abs(y2 - y1), 0.001),
        flipH: x2 < x1, flipV: y2 < y1, line: { color: c, width: o.w || 1.5, dashType: o.dash ? "dash" : "solid", endArrowType: o.arrow ? "triangle" : undefined } });
    },
    arrow(x1, y1, x2, y2, c, o = {}) { S.line(x1, y1, x2, y2, c, { ...o, arrow: true }); },
    poly(pts, c, o = {}) {
      const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]);
      const x0 = Math.min(...xs), y0 = Math.min(...ys), w = Math.max(Math.max(...xs) - x0, 0.01), h = Math.max(Math.max(...ys) - y0, 0.01);
      const points = pts.map((p, i) => ({ x: p[0] - x0, y: p[1] - y0, ...(i === 0 ? { moveTo: true } : {}) }));
      s.addShape(pres.ShapeType.custGeom, { x: x0, y: y0, w, h, points, fill: { type: "none" },
        line: { color: c, width: o.w || 1.5, endArrowType: o.arrow ? "triangle" : undefined } });
    },
    salvar: (f) => pres.writeFile({ fileName: f }),
  };
  return S;
}

// ------------------------------------------------------------------ backend HTML (para o PDF)
function backendHtml() {
  const slides = [];
  let cur = null, n = 0, id = 0;
  const esc = (t) => String(t).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/\n/g, "<br>");
  const box = (x, y, w, h) => `left:${x}in;top:${y}in;width:${w}in;height:${h}in;`;
  const svg = (corpo, defs = "") => `<svg style="position:absolute;left:0;top:0;width:${W}in;height:${H}in;overflow:visible" viewBox="0 0 ${W} ${H}"><defs>${defs}</defs>${corpo}</svg>`;
  const seta = (c) => { id += 1; return [`m${id}`, `<marker id="m${id}" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="5" markerHeight="5" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="#${c}"/></marker>`]; };
  const S = {
    slide(o = {}) {
      n += 1; cur = { dark: !!o.dark, els: [] }; slides.push(cur);
      if (n > 1) cur.els.push(`<div class="t" style="${box(9.0, 5.2, 0.5, 0.3)}font:10pt ${FT.corpo};color:#${o.dark ? "9FB0C0" : COR.suave};text-align:right">${n}</div>`);
    },
    text(x, y, w, h, t, o = {}) {
      const st = `font-family:${o.font || FT.corpo};font-size:${o.size || 14}pt;color:#${o.color || COR.texto};font-weight:${o.bold ? 700 : 400};font-style:${o.italic ? "italic" : "normal"};text-align:${o.align || "left"};`;
      const jc = { middle: "center", bottom: "flex-end" }[o.valign] || "flex-start";
      let inner;
      if (typeof t === "string") inner = `<p>${esc(t)}</p>`;
      else inner = t.map((p) => `<p class="${p.bullet ? "b" : ""}" style="margin-bottom:${o.gap || 0}pt;${p.size ? `font-size:${p.size}pt;` : ""}${p.color ? `color:#${p.color};` : ""}${p.bold != null ? `font-weight:${p.bold ? 700 : 400};` : ""}">${esc(p.t)}</p>`).join("");
      cur.els.push(`<div class="t" style="${box(x, y, w, h)}${st}justify-content:${jc}">${inner}</div>`);
    },
    rect(x, y, w, h, o = {}) {
      cur.els.push(`<div style="position:absolute;box-sizing:border-box;${box(x, y, w, h)}background:${o.fill ? "#" + o.fill : "transparent"};${o.line ? `border:${o.lw || 1.25}pt solid #${o.line};` : ""}border-radius:${(o.radius || 0) * Math.min(w, h)}in"></div>`);
    },
    circle(x, y, r, fill, line, lw) {
      cur.els.push(`<div style="position:absolute;${box(x, y, 2 * r, 2 * r)}background:${fill ? "#" + fill : "transparent"};border-radius:50%;box-sizing:border-box;${line ? `border:${lw || 1.25}pt solid #${line}` : ""}"></div>`);
    },
    line(x1, y1, x2, y2, c, o = {}) { S.poly([[x1, y1], [x2, y2]], c, o); },
    arrow(x1, y1, x2, y2, c, o = {}) { S.poly([[x1, y1], [x2, y2]], c, { ...o, arrow: true }); },
    poly(pts, c, o = {}) {
      const [mid, mdef] = o.arrow ? seta(c) : [null, ""];
      const sw = (o.w || 1.5) / 72;
      cur.els.push(svg(`<polyline points="${pts.map((p) => p.join(",")).join(" ")}" fill="none" stroke="#${c}" stroke-width="${sw}" stroke-linejoin="round" stroke-linecap="round" ${o.dash ? `stroke-dasharray="${sw * 4},${sw * 3}"` : ""} ${mid ? `marker-end="url(#${mid})"` : ""}/>`, mdef));
    },
    salvar(f) {
      const pags = slides.map((sl) => `<section style="background:#${sl.dark ? COR.escuro : COR.branco}">${sl.els.join("")}</section>`).join("\n");
      fs.writeFileSync(f, `<!DOCTYPE html><html lang="pt-BR"><head><meta charset="utf-8"><style>
@page{size:${W}in ${H}in;margin:0}html,body{margin:0;padding:0}
section{position:relative;width:${W}in;height:${H}in;overflow:hidden;page-break-after:always;break-after:page}
.t{position:absolute;display:flex;flex-direction:column;line-height:1.12}
p{margin:0}p.b{padding-left:16pt;text-indent:-12pt}p.b::before{content:"•";display:inline-block;width:12pt;text-indent:0}
</style></head><body>${pags}</body></html>`);
    },
  };
  return S;
}

(async () => {
  const P = backendPptx(); montar(P); await P.salvar(path.join(SAIDA, "Apresentacao.pptx"));
  const Hh = backendHtml(); montar(Hh); Hh.salvar(path.join(__dirname, "Apresentacao.html"));
  console.log("ok");
})();
