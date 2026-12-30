"""Cria o conteúdo do post (tema, 13 ganchos, slides, legenda, prompt da imagem),
revisa a parte bíblica e escolhe os recortes de cada slide olhando a imagem."""
import json

from .claude import bloco_imagem, perguntar_json

BIBLIA_CONTEUDO = """- Tudo em português do Brasil, frases curtas, linguagem que uma criança de 7 anos entende.
- A história é explicada em passos, uma ideia por slide, com reviravolta ou detalhe surpreendente.
- Só afirme o que o texto bíblico diz. Se a Bíblia não explica algo, diga isso. Nada inventado.
- Cada slide de conteúdo tem a referência exata (livro capítulo:versículos) que sustenta o texto.
- Não cite literalmente traduções protegidas (NVI, NAA, NVT etc.): parafraseie. Citação literal só de {traducao}.
- Sem polêmica denominacional, sem atacar igrejas, sem prometer cura, prosperidade ou proteção.
- Sem ameaçar o leitor ("se não compartilhar...").
- O perfil nunca se apresenta como pastor, padre ou teólogo."""

REGRAS = """
REGRAS DE CONTEÚDO (obrigatórias):
{conteudo}

REGRAS DE GANCHO:
- 13 ganchos: os 10 primeiros com a MESMA ideia central, os 3 últimos com ângulos diferentes.
- Cada gancho tem "tag" (2 a 4 palavras, maiúsculas, vai numa faixa vermelha) e "linhas" (1 ou 2 linhas
  curtas em MAIÚSCULAS, no máximo 32 caracteres por linha). Marque o trecho de destaque entre *asteriscos*.
- O gancho precisa gerar curiosidade forte para {publico_gancho}: de preferência uma PERGUNTA ou uma
  frase de curiosidade que faça a pessoa parar de rolar (ex.: "VOCÊ ACHA QUE É *TARDE*? / MOISÉS TINHA 80.",
  "A *ÚLTIMA ORAÇÃO* / DE SANSÃO", "O QUE FEZ PEDRO / *AFUNDAR*?"). Escolha sozinho o mais forte.
- O gancho não pode prometer algo que o carrossel não entrega.

FORMATO DOS SLIDES:
- 5 a 7 slides de conteúdo (sem contar capa e CTA).
- "tag": 1 a 3 palavras maiúsculas (ex.: PRIMEIRO, DEPOIS, O DETALHE, O FINAL, A LIÇÃO).
- "titulo": 2 ou 3 linhas curtas em MAIÚSCULAS (máx. 22 caracteres por linha), destaque entre *asteriscos*.
- "texto": 1 ou 2 frases simples (máx. 180 caracteres).
{regra_ref}
- "foco": o que da imagem combina com esse slide (ex.: "rosto do rei", "a mão na parede").

PROMPT DA IMAGEM (escreva em INGLÊS, o gerador de imagem entende melhor):
- Descreva uma única cena que resume a história, com personagens, época e ação, em até 90 palavras.
- Os personagens principais devem aparecer grandes, iluminados e reconhecíveis (nada de cena escura onde não se vê ninguém).
- Composição: personagens no terço superior e central; terço inferior simples e com pouco detalhe.
- Sem texto, letras ou símbolos legíveis. Sem sangue ou violência explícita. Sem sensualidade.
- Não descreva personagens protegidos de filmes, séries ou marcas.

LEGENDA:
- Primeira linha repete a ideia do gancho escolhido.
- Explica em 3 a 5 passos numerados com emojis 1️⃣ 2️⃣ 3️⃣{com_refs}.
- Fecha com a lição, uma pergunta para comentários e depois o CTA (será adicionado pelo sistema).
- Não coloque o CTA nem hashtags na legenda; devolva hashtags separadas (6 a 8, só em português, sem repetir as base).
"""

SISTEMA = """Você é o estrategista de conteúdo e roteirista de um perfil de Instagram sobre {assunto}.
Perfil: {perfil}
Público: {publico}
{regras}
Responda somente com um JSON dentro de <json></json>."""


def criar(conta, angulo, historico):
    usados = [f"- {h['passagem']} | {h['tema']} | ângulo {h['angulo']}" for h in historico[-80:]]
    rotulo_passagem = conta.get("rotulo_tema", "Livro capítulo (ex.: Daniel 5)")
    pedido = f"""Crie o próximo post (carrossel).

Ângulo obrigatório deste post: {angulo['nome']} — {angulo['descricao']}
Estilo da arte: {angulo['arte']} ({'desenho claro à mão' if angulo['arte'] == 'claro' else 'cinematográfico escuro'}).

Passagens e temas JÁ USADOS (não repita a mesma história nem o mesmo tema):
{chr(10).join(usados) or '- nenhum ainda'}

Devolva este JSON:
{{
  "passagem": "{rotulo_passagem}",
  "tema": "resumo do tema em poucas palavras",
  "ideia_central": "a ideia que o gancho vende",
  "ganchos": [{{"tag": "...", "linhas": ["...", "..."]}}, ... 13 itens],
  "gancho_escolhido": 0,
  "motivo_escolha": "por que esse gancho é o mais forte",
  "slides": [{{"tag": "...", "titulo": ["...", "..."], "texto": "...", "ref": "...", "foco": "..."}}],
  "legenda": "...",
  "hashtags": ["#...", "..."],
  "prompt_imagem": "..."
}}"""
    biblia = conta.get("exige_referencia", True)
    conteudo = conta.get("regras_conteudo") or BIBLIA_CONTEUDO.format(traducao=conta.get("traducao_literal", "ARC"))
    regras = REGRAS.format(
        conteudo=conteudo,
        publico_gancho=conta.get("publico_gancho", "um cristão que acha que já conhece a história"),
        regra_ref=('- "ref": referência em MAIÚSCULAS (ex.: "DANIEL 5:6"). O último slide de conteúdo (a lição) '
                   'pode ficar sem ref.') if biblia else '- "ref": deixe vazio ("").',
        com_refs=", com referências" if biblia else "")
    sistema = SISTEMA.format(perfil=conta["perfil"], publico=conta["publico"], regras=regras,
                             assunto=conta.get("assunto", "a Bíblia"))
    return perguntar_json(sistema, pedido, max_tokens=8000)


REVISOR = """Você é um revisor bíblico rigoroso e neutro (sem viés denominacional).
Confira um carrossel de Instagram antes de ser publicado. Para cada afirmação, verifique se o texto
bíblico citado realmente diz isso e se a referência (livro, capítulo, versículos) está correta.
Seja especialmente duro com: afirmações sobre história, arte, tradição ou estatística que não estão no texto bíblico (remova ou corrija); interpretação apresentada como se fosse o que o texto diz (reescreva como o texto diz). Verifique também: gancho que promete o que o post não entrega, exagero, invenção, polêmica,
citação literal de tradução protegida, promessa de cura/prosperidade.
Corrija o que der para corrigir mantendo o estilo. Se o post depender de algo falso que não tem
conserto, reprove.
Responda somente com JSON dentro de <json></json>:
{"aprovado": true/false, "problemas": ["..."], "post": { ...o post completo já corrigido, mesmo formato... }}"""


def revisar(post, conta=None):
    return perguntar_json((conta or {}).get("revisor") or REVISOR, "Post para revisar:\n" + json.dumps(post, ensure_ascii=False, indent=2),
                          max_tokens=9000)


RECORTES = """Você recebe a arte de capa de um carrossel (proporção 4:5) e a lista de slides.
1) Para a CAPA: onde colocar o gancho para ficar legível SEM cobrir o assunto principal?
   "bottom" se o terço inferior for simples/vazio, "center" só se o centro for a área mais vazia.
2) Para cada slide, escolha um recorte da imagem que combine com o "foco":
   "crop": [cx, cy, zoom], com cx e cy de 0 a 1 (centro do recorte, 0,0 = canto superior esquerdo)
   e zoom de 1.0 (imagem inteira) a 2.4. Varie os recortes entre os slides.
Responda somente com JSON dentro de <json></json>:
{"capa_pos": "bottom", "crops": [[cx, cy, zoom], ...]}"""


def escolher_recortes(caminho_imagem, slides):
    lista = "\n".join(f"{i + 1}. {s.get('tag')}: foco = {s.get('foco', '')}" for i, s in enumerate(slides))
    try:
        r = perguntar_json(RECORTES, [bloco_imagem(caminho_imagem),
                                      {"type": "text", "text": "Slides:\n" + lista}], max_tokens=1500)
        crops = r.get("crops", [])
        pos = r.get("capa_pos", "bottom")
    except Exception:
        crops, pos = [], "bottom"
    padrao = [[0.5, 0.35, 1.6], [0.35, 0.45, 1.8], [0.65, 0.4, 1.8], [0.5, 0.25, 1.5],
              [0.4, 0.6, 1.7], [0.6, 0.55, 1.6], [0.5, 0.45, 1.3]]
    out = []
    for i in range(len(slides)):
        c = crops[i] if i < len(crops) else padrao[i % len(padrao)]
        try:
            cx, cy, z = float(c[0]), float(c[1]), float(c[2])
            out.append([min(max(cx, 0), 1), min(max(cy, 0), 1), min(max(z, 1.0), 2.4)])
        except (TypeError, ValueError, IndexError):
            out.append(padrao[i % len(padrao)])
    return out, ("center" if pos == "center" else "bottom")
