# insta-auto — piloto automático de carrosséis no Instagram

Todo dia, sem computador ligado:

1. **16h (Brasília) — preparar**: a IA (Gemini, plano gratuito) escolhe um tema novo, num ângulo diferente do último post,
   escreve 13 ganchos, os slides e a legenda; uma segunda chamada revisa as referências bíblicas;
   o gerador gratuito (Pollinations/FLUX) cria a arte; os slides são montados (gancho grande, sem cobrir a arte).
   A prévia chega no seu Telegram com botões para **trocar o gancho** ou **cancelar**.
2. **19h30 — publicar**: se você não cancelou, o carrossel é publicado pela API oficial do Instagram,
   com o rótulo de conteúdo de IA. O link chega no Telegram.
3. **Segunda 9h — renovar**: o token do Instagram é renovado sozinho (ele vence em 60 dias).

Nada roda no seu PC: tudo roda no GitHub Actions (gratuito).

## O que fica onde

| Pasta | Conteúdo |
|---|---|
| `contas/` | Um arquivo `.yaml` por perfil (tema, público, ângulos, estilo da arte, CTA) |
| `core/` | Geração (Claude), revisão, imagem (Gemini), Instagram, Telegram |
| `render/` | Os scripts que desenham os slides |
| `fila/` | Posts preparados e publicados (imagens públicas para o Instagram buscar) |
| `historico/` | O que já foi postado em cada conta (evita repetir tema e ângulo) |
| `tokens/` | Tokens renovados, criptografados |

## Segredos (Settings → Secrets and variables → Actions)

| Nome | O que é |
|---|---|
| `GEMINI_API_KEY` | Chave gratuita da API do Gemini (aistudio.google.com) — escreve e revisa os posts |
| `POLLINATIONS_TOKEN` | Opcional e gratuito (auth.pollinations.ai): tira marca d'água e limite da imagem |
| `ANTHROPIC_API_KEY` | Opcional e pago: se existir, usa o Claude no lugar do Gemini para escrever |
| `TOKEN_KEY` | Chave que criptografa os tokens renovados (gerada uma vez) |
| `IG_TOKEN_BIBLIACLARA` | Token do Instagram da conta `bibliaclara` |
| `TELEGRAM_BOT_TOKEN` | Token do seu bot (BotFather) — opcional |
| `TELEGRAM_CHAT_ID` | Seu chat com o bot — opcional |

Sem Telegram, os posts saem direto, sem prévia.

## Adicionar outra conta

1. Copie `contas/bibliaclara.yaml` para `contas/<novo_id>.yaml` e ajuste os textos.
2. Só no modo `api`: crie o segredo `IG_TOKEN_<NOVO_ID>` e acrescente a linha dele no `env:` dos três arquivos em `.github/workflows/`.
3. Pronto: no dia seguinte ela entra no rodízio.

Use temas, visuais e horários diferentes em cada conta: conteúdo quase igual em várias contas
pode ser tratado pela Meta como comportamento coordenado.

## Rodar na hora

Aba **Actions** → escolha `preparar` ou `publicar` → **Run workflow**.

## Teste local (sem APIs)

```
pip install -r requirements.txt
python pipeline.py testar
```

## Publicação pelo BitBrowser (sem Facebook)

Na conta com `publicacao: bitbrowser`, a nuvem prepara o post e deixa com status `pronto`.
O PC publica pelo perfil do BitBrowser:

1. BitBrowser aberto e logado, com o Instagram logado no perfil da conta.
2. Instalação (uma vez), no PowerShell:
   ```
   irm https://raw.githubusercontent.com/rodrigotobiasx/insta-auto/main/local/instalar.ps1 -OutFile $env:TEMP\i.ps1
   powershell -ExecutionPolicy Bypass -File $env:TEMP\i.ps1 -Perfil "NOME DO PERFIL"
   ```
3. O Agendador de Tarefas roda a cada 30 min e publica no máximo 1 post a cada 6 horas por conta.
   Pasta: `%USERPROFILE%\insta-auto-local` (config.json, log.txt, prints de erro em `erros\`).

Teste sem publicar: `py publicar_local.py --ensaio` (para antes de Compartilhar).
