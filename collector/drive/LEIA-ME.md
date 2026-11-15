# Enviar as coletas para uma pasta do Google Drive

A interface do coletor roda em `http://127.0.0.1` (HTTP), então não usa o "Entrar com Google" (o OAuth exige HTTPS).
Por isso o envio passa por um **Google Apps Script** que roda na sua conta e mexe na pasta que você escolher.
A interface só conhece a URL do script e uma senha.

## Configurar (uma vez, ~5 min)

1. No Drive, crie (ou escolha) a pasta das coletas e copie o **ID** dela: é o final da URL,
   `drive.google.com/drive/folders/`**`<ID>`**.
2. Abra <https://script.google.com> → **Novo projeto**. Apague o conteúdo e cole o de [`Code.gs`](Code.gs).
3. No topo do arquivo, troque `FOLDER_ID` pelo ID da pasta e `TOKEN` por uma senha longa (só você sabe).
4. **Implantar → Nova implantação → tipo "Aplicativo da Web"**:
   - *Executar como*: **Eu**.
   - *Quem tem acesso*: **Qualquer pessoa** (a senha `TOKEN` é o que protege; sem ela o script recusa tudo).
5. Autorize quando o Google pedir (aviso "app não verificado" → *Avançado* → *Acessar*; é o seu próprio script).
6. Copie a **URL do aplicativo da Web** (termina em `/exec`).
7. No coletor: o popup do **Drive** abre sozinho enquanto não houver senha (a URL já vem preenchida com a padrão,
   definida em `DRIVE_URL_PADRAO` no `ui/app.js`). Digite a senha → **Testar conexão** (o resultado aparece dentro do
   popup, abaixo dos botões; deve mostrar o nome da pasta) → **Salvar**. O Drive só liga depois de salvar a senha.
   **Não usar o Drive** desativa e não pergunta mais; o botão **Drive** do cabeçalho reabre quando quiser.

O Drive é opcional: sem senha (ou com "Não usar"), as gravações são salvas só em disco (`data\recordings\`).

Se você mudar o `Code.gs` depois, use **Implantar → Gerenciar implantações → editar → Nova versão**; senão a URL continua
rodando a versão antiga.

## Como funciona

- Ao terminar cada gravação (se o Drive estiver ligado), o coletor envia `<id>.npy` + `<id>.json` para a pasta.
  Reenviar a mesma gravação não duplica. O salvamento em disco acontece independente do Drive.
- **Sem internet**: a gravação fica na fila (guardada no navegador embutido, sobrevive a fechar o programa) e sobe sozinha
  quando houver conexão. O selo na lista mostra *na fila* / *enviando* / *no Drive*.
- A lista de gravações junta o que está nesta janela com o que já está no Drive (inclusive de outro computador).
  **Ver** e **.npy** de uma gravação que só está no Drive baixam o arquivo na hora.
- **Excluir** manda os dois arquivos para a **lixeira do Drive** (recuperável); os arquivos em disco não são apagados.
- Depois de enviada, a gravação sai da memória do programa; ela volta a ser baixada do Drive quando você abre.

## Limites e cuidados

- A URL + senha ficam no armazenamento do navegador embutido (`%LOCALAPPDATA%\ColetorVibracao`), em texto. Quem tiver os
  dois grava e apaga na pasta. Troque o `TOKEN` (e reimplante) se vazar.
- O armazenamento é **por endereço**: mantenha a porta 8765 do coletor (ele avisa se tiver que usar outra).
- O Apps Script tem cota diária de execuções e de leitura/escrita do Drive; uso normal de coleta não chega perto.
  A listagem lê um `.json` por gravação (com cache de 6 h), então com centenas de gravações a primeira abertura demora;
  ela devolve só as 200 mais recentes.
- Gravações muito longas aumentam o envio: ~0,9 MB por 90 s (≈1,2 MB em base64).
