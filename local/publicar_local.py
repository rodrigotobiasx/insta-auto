"""Publicador local: roda no PC do Rodrigo (Windows), a cada 30 minutos.

1. Lê no GitHub os posts com status "pronto" (preparados pela nuvem).
2. Abre o perfil da conta no BitBrowser (API local 127.0.0.1:54345).
3. Publica o carrossel no instagram.com, com pausas de uma pessoa.
4. Guarda o que já publicou em estado.json e avisa no Telegram.
5. Segue poucas pessoas que seguem perfis parecidos (local/seguir.json no GitHub).

Uso:
  python publicar_local.py            -> publica o que estiver pronto
  python publicar_local.py --perfis   -> lista os perfis do BitBrowser
  python publicar_local.py --ensaio   -> faz tudo, menos clicar em Compartilhar
  python publicar_local.py --seguir   -> faz só a rodada de seguir agora (ignora o intervalo)
"""
import json
import os
import random
import re
import sys
import time
import traceback
from datetime import datetime, timedelta

import requests

AQUI = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(AQUI, "config.json")
ESTADO = os.path.join(AQUI, "estado.json")
TRAVA = os.path.join(AQUI, "rodando.lock")


for _saida in (sys.stdout, sys.stderr):   # emoji no texto não pode derrubar o robô no Windows
    try:
        _saida.reconfigure(errors="replace")
    except Exception:
        pass


def log(*a):
    linha = f"[{datetime.now():%d/%m %H:%M:%S}] " + " ".join(str(x) for x in a)
    try:
        print(linha, flush=True)
    except UnicodeEncodeError:  # console do Windows não mostra emoji: troca por ?
        print(linha.encode("ascii", "replace").decode(), flush=True)
    with open(os.path.join(AQUI, "log.txt"), "a", encoding="utf-8") as fh:
        fh.write(linha + "\n")


def ler(caminho, padrao):
    try:
        with open(caminho, encoding="utf-8") as fh:
            return json.load(fh)
    except (FileNotFoundError, json.JSONDecodeError):
        return padrao


def gravar(caminho, dados):
    with open(caminho, "w", encoding="utf-8") as fh:
        json.dump(dados, fh, ensure_ascii=False, indent=2)


def pausa(a=1.2, b=3.5):
    time.sleep(random.uniform(a, b))


# ---------------- Telegram ----------------

def avisar(cfg, texto):
    tok, chat = cfg.get("telegram_bot_token"), cfg.get("telegram_chat_id")
    if not tok or not chat:
        return
    try:
        requests.post(f"https://api.telegram.org/bot{tok}/sendMessage",
                      data={"chat_id": chat, "text": texto[:4000]}, timeout=30)
    except requests.RequestException:
        pass


# ---------------- GitHub (repositório público) ----------------

def raw(cfg, caminho):
    return f"https://raw.githubusercontent.com/{cfg['repo']}/{cfg.get('ramo', 'main')}/{caminho}"


def posts_prontos(cfg, conta, futuros=False):
    r = requests.get(raw(cfg, f"historico/{conta}.json"), params={"t": int(time.time())}, timeout=60)
    if r.status_code != 200:
        log(conta, "sem histórico no GitHub ainda")
        return []
    limite = datetime.now().astimezone() - timedelta(days=4)
    out = []
    for h in r.json():
        if h.get("status") != "pronto" or not h.get("slides"):
            continue
        apos = h.get("publicar_apos")
        if apos:
            try:
                if (datetime.fromisoformat(apos) > datetime.now().astimezone()) != futuros:
                    continue  # separa os que já podem sair dos que ainda vão sair
            except ValueError:
                pass
        try:
            if datetime.fromisoformat(h.get("pronto_em", h["data"])) < limite:
                continue  # velho demais: não publica atrasado
        except ValueError:
            pass
        out.append(h)
    return out


def baixar(h):
    pasta = os.path.join(AQUI, "baixados", h["id"])
    os.makedirs(pasta, exist_ok=True)
    arquivos = []
    for i, url in enumerate(h["slides"], 1):
        destino = os.path.join(pasta, f"slide_{i}.jpg")
        if not os.path.exists(destino):
            for espera in (15, 45, 90, 0):  # GitHub às vezes responde 429 (muitos pedidos): espera e tenta de novo
                r = requests.get(url, timeout=120)
                if r.status_code not in (429, 500, 502, 503) or not espera:
                    break
                time.sleep(espera)
            r.raise_for_status()
            with open(destino, "wb") as fh:
                fh.write(r.content)
        arquivos.append(destino)
    return arquivos


# ---------------- BitBrowser ----------------

def achar_exe_bitbrowser(cfg):
    if cfg.get("bitbrowser_exe") and os.path.exists(cfg["bitbrowser_exe"]):
        return cfg["bitbrowser_exe"]
    env = os.environ
    bases = [env.get("ProgramFiles", r"C:\Program Files"), env.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
             os.path.join(env.get("LOCALAPPDATA", ""), "Programs"), env.get("LOCALAPPDATA", ""), env.get("APPDATA", "")]
    for base in bases:
        for pasta in ("BitBrowser Global", "BitBrowser", "bitbrowser", "BitBrowser-global"):
            for nome in ("BitBrowser Global.exe", "BitBrowser.exe", "bitbrowser.exe"):
                c = os.path.join(base, pasta, nome)
                if base and os.path.exists(c):
                    return c
    # atalhos da Área de Trabalho e do menu Iniciar
    perfil = env.get("USERPROFILE", "")
    for pasta in (os.path.join(perfil, "Desktop"), os.path.join(perfil, "OneDrive", "Desktop"),
                  os.path.join(perfil, "Área de Trabalho"), r"C:\Users\Public\Desktop",
                  os.path.join(env.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs"),
                  r"C:\ProgramData\Microsoft\Windows\Start Menu\Programs"):
        try:
            for raiz, _, nomes in os.walk(pasta):
                for n in nomes:
                    if n.lower().endswith(".lnk") and "bit" in n.lower() and "browser" in n.lower():
                        return os.path.join(raiz, n)
        except Exception:
            pass
    return None


def iniciar_bitbrowser(cfg):
    """Se o BitBrowser estiver fechado, abre ele e espera a API local responder."""
    exe = achar_exe_bitbrowser(cfg)
    if not exe:
        log("o BitBrowser está fechado e não achei o programa para abrir; abra o BitBrowser")
        return False
    log("o BitBrowser estava fechado; abrindo:", exe)
    try:
        os.startfile(exe)
    except Exception as e:
        log("não consegui abrir o BitBrowser:", e)
        return False
    base = cfg.get("bitbrowser_api", "http://127.0.0.1:54345")
    for _ in range(24):
        time.sleep(5)
        try:
            requests.post(f"{base}/browser/list", json={"page": 0, "pageSize": 1}, timeout=10)
            time.sleep(10)
            return True
        except requests.RequestException:
            continue
    log("abri o BitBrowser, mas a API local não respondeu em 2 min (precisa estar logado no BitBrowser)")
    return False


_bb_respondeu = False


def bb(cfg, rota, dados):
    global _bb_respondeu
    base = cfg.get("bitbrowser_api", "http://127.0.0.1:54345")
    try:
        r = requests.post(f"{base}/{rota}", json=dados, timeout=120)
    except requests.ConnectionError:
        if _bb_respondeu:   # estava aberto e fechou no meio da rodada: foi o Rodrigo, não reabre
            log("o BitBrowser foi fechado durante a rodada; parando até o próximo horário")
            raise SystemExit(0)
        if not iniciar_bitbrowser(cfg):
            raise RuntimeError("O BitBrowser está fechado. Deixe o BitBrowser aberto (pode ficar minimizado).")
        r = requests.post(f"{base}/{rota}", json=dados, timeout=120)
    _bb_respondeu = True
    j = r.json()
    if not j.get("success"):
        raise RuntimeError(f"BitBrowser {rota}: {j.get('msg')}")
    return j.get("data")


def listar_perfis(cfg):
    dados = bb(cfg, "browser/list", {"page": 0, "pageSize": 200})
    return dados.get("list", []) if isinstance(dados, dict) else []


def achar_perfil(cfg, nome_ou_id):
    for p in listar_perfis(cfg):
        if nome_ou_id in (p.get("id"), p.get("name"), str(p.get("seq"))):
            return p["id"]
    raise RuntimeError(f"Perfil '{nome_ou_id}' não encontrado no BitBrowser")


def abrir_perfil(cfg, pid):
    d = bb(cfg, "browser/open", {"id": pid})
    if not d.get("ws"):  # já estava aberto: fecha e abre de novo
        bb(cfg, "browser/close", {"id": pid})
        time.sleep(5)
        d = bb(cfg, "browser/open", {"id": pid})
    return d["ws"]


# ---------------- Instagram (site) ----------------

T = {
    "criar": r"^(Criar|Create|Nova publicação|New post)$",
    "publicacao": r"^(Publicação|Post|Postar)$",
    "corte": r"(Selecionar corte|Select crop|Selecionar recorte)",
    "avancar": r"^(Avançar|Next)$",
    "compartilhar": r"^(Compartilhar|Share)$",
    "agora_nao": r"^(Agora não|Not Now|Not now)$",
    "legenda": 'div[aria-label^="Escreva uma legenda"], div[aria-label^="Write a caption"], '
               'div[aria-label^="Adicione uma legenda"]',
    "sucesso": r"(foi compartilhada|has been shared|Publicação compartilhada|Post shared|Seu post foi compartilhado)",
}


def clicar(page, papel, padrao, timeout=15000):
    alvo = page.get_by_role(papel, name=re.compile(padrao, re.I)).first
    alvo.wait_for(state="visible", timeout=timeout)
    alvo.hover()
    pausa(0.4, 1.2)
    alvo.click()
    pausa()


def fechar_avisos(page):
    for _ in range(2):
        try:
            clicar(page, "button", T["agora_nao"], timeout=2500)
        except Exception:
            break


def labels_da_pagina(page):
    try:
        return page.evaluate("""() => Array.from(document.querySelectorAll('svg[aria-label], a[aria-label], div[role=button][aria-label], a[role=link] span'))
            .map(e => e.getAttribute('aria-label') || e.innerText).filter(Boolean).slice(0, 80)""")
    except Exception:
        return []


def tem_input_arquivo(page):
    return page.locator('input[type="file"]').count() > 0


def abrir_criar(page):
    """Abre o fluxo de nova publicação, tentando vários caminhos (o layout muda conforme a largura)."""
    try:
        page.set_viewport_size({"width": 1500, "height": 950})
        pausa(1, 2)
    except Exception:
        pass
    padrao = re.compile(r"^(Postar|Post|Criar|Create|Nova publicação|New post|Novo post)$", re.I)
    tentativas = [
        lambda: page.get_by_role("link", name=padrao).first.click(timeout=4000),
        lambda: page.get_by_role("button", name=padrao).first.click(timeout=4000),
        lambda: page.locator('svg[aria-label="Postar"], svg[aria-label="Post"], svg[aria-label*="Criar"], '
                             'svg[aria-label*="Create"], svg[aria-label*="Nova publica"], '
                             'svg[aria-label*="New post"]').first.click(timeout=4000),
        lambda: page.get_by_text(padrao).first.click(timeout=4000),
    ]
    for t in tentativas:
        try:
            t()
            pausa()
            break
        except Exception:
            continue
    else:
        # menu "Mais" (≡) às vezes guarda o Criar
        try:
            page.locator('svg[aria-label="Configurações"], svg[aria-label="Settings"], svg[aria-label="Mais"], '
                         'svg[aria-label="More"]').first.click(timeout=4000)
            pausa()
            page.get_by_text(padrao).first.click(timeout=4000)
            pausa()
        except Exception:
            log("rótulos na página:", labels_da_pagina(page))
            raise RuntimeError("Não achei o botão Criar no Instagram")
    if not tem_input_arquivo(page):
        for papel in ("link", "menuitem", "button"):
            try:
                clicar(page, papel, T["publicacao"], timeout=3000)
                break
            except Exception:
                continue
        else:
            try:
                page.get_by_text(re.compile(T["publicacao"], re.I)).first.click(timeout=3000)
                pausa()
            except Exception:
                pass


def publicar_instagram(page, arquivos, legenda, ensaio=False):
    page.goto("https://www.instagram.com/", wait_until="domcontentloaded")
    pausa(4, 7)
    if "accounts/login" in page.url:
        raise RuntimeError("O perfil do BitBrowser não está logado no Instagram")
    fechar_avisos(page)
    page.mouse.wheel(0, random.randint(300, 900))  # rola o feed um pouco, como gente
    pausa(2, 5)
    page.mouse.wheel(0, -2000)
    pausa(1, 2)

    # Criar -> Publicação
    abrir_criar(page)

    # Envia as imagens (várias = carrossel)
    entrada = page.locator('input[type="file"]').first
    entrada.wait_for(state="attached", timeout=20000)
    entrada.set_input_files(arquivos)
    pausa(4, 7)

    # Corte: manter 4:5 (as artes já estão em 4:5)
    try:
        page.locator(f'svg[aria-label="Selecionar corte"], svg[aria-label="Select crop"]').first.click(timeout=8000)
        pausa(1, 2)
        for txt in ("4:5", "Original"):
            try:
                page.get_by_text(txt, exact=True).first.click(timeout=3000)
                break
            except Exception:
                continue
        pausa(1, 2)
    except Exception:
        log("aviso: não achei o botão de corte; seguindo")

    clicar(page, "button", T["avancar"], timeout=20000)   # corte -> filtros
    pausa(2, 4)
    clicar(page, "button", T["avancar"], timeout=20000)   # filtros -> legenda
    pausa(2, 4)

    caixa = page.locator(T["legenda"]).first
    caixa.wait_for(state="visible", timeout=20000)
    caixa.click()
    pausa(1, 2)
    for i, linha in enumerate(legenda.split("\n")):
        if i:
            page.keyboard.press("Shift+Enter")
        if linha:
            page.keyboard.type(linha, delay=random.randint(8, 22))
    pausa(2, 5)

    if ensaio:
        log("ENSAIO: tudo pronto, parei antes de Compartilhar")
        return False
    clicar(page, "button", T["compartilhar"], timeout=20000)
    page.get_by_text(re.compile(T["sucesso"], re.I)).first.wait_for(timeout=240000)
    pausa(3, 6)
    return True


def publicar_um(cfg, conta, h, ensaio=False):
    """Tenta até 3 vezes; se a janela do BitBrowser fechar no meio, reabre e recomeça."""
    arquivos = baixar(h)
    pid = achar_perfil(cfg, cfg["contas"][conta])
    for tentativa in range(1, 4):
        try:
            return _publicar_uma_vez(cfg, pid, h, arquivos, ensaio)
        except Exception as e:
            fechou = "has been closed" in str(e) or "Target closed" in str(e) or "TargetClosed" in type(e).__name__
            if not fechou or tentativa == 3:
                raise
            log(f"a janela do navegador fechou no meio (tentativa {tentativa}); reabrindo em 20 s")
            try:
                bb(cfg, "browser/close", {"id": pid})
            except Exception:
                pass
            time.sleep(20)


def _publicar_uma_vez(cfg, pid, h, arquivos, ensaio):
    from playwright.sync_api import sync_playwright

    ws = abrir_perfil(cfg, pid)
    pausa(5, 8)
    try:
        with sync_playwright() as pw:
            nav = pw.chromium.connect_over_cdp(ws)
            ctx = nav.contexts[0] if nav.contexts else nav.new_context()
            # usa a aba que o BitBrowser já abriu (abas novas às vezes são fechadas por ele)
            abertas = [p for p in ctx.pages if not p.is_closed()]
            page = abertas[0] if abertas else ctx.new_page()
            page.bring_to_front()
            try:
                return publicar_instagram(page, arquivos, h["legenda"], ensaio)
            except Exception:
                os.makedirs(os.path.join(AQUI, "erros"), exist_ok=True)
                foto = os.path.join(AQUI, "erros", f"{h['id']}-{int(time.time())}.png")
                try:
                    page.screenshot(path=foto, full_page=True)
                    log("print do erro:", foto)
                except Exception:
                    pass
                raise
    finally:
        try:
            bb(cfg, "browser/close", {"id": pid})
        except Exception:
            pass


def intervalo_da_conta(cfg, conta):
    """Horas mínimas entre posts: "intervalos" por conta no config.json, senão o padrão global."""
    padrao = float(cfg.get("intervalo_minimo_horas", 6))
    return float(cfg.get("intervalos", {}).get(conta, padrao)) * 3600


# ---------------- Seguir pessoas do nicho ----------------

SEGUIR_PADRAO = {"bibliaclara": {"ativo": True, "fontes": ["biblianimada23", "bibliaemarte17"],
                                  "por_vez": 3, "a_cada_horas": 2, "das": 8, "ate": 22}}


def config_seguir(cfg):
    try:
        r = requests.get(raw(cfg, "local/seguir.json"), params={"t": int(time.time())}, timeout=60)
        if r.status_code == 200:
            return r.json()
        log(f"seguir: não consegui ler o seguir.json (HTTP {r.status_code}); usando o padrão")
    except Exception as e:
        log("seguir: não consegui ler o seguir.json:", e, "; usando o padrão")
    return SEGUIR_PADRAO


def com_navegador(cfg, pid, acao):
    """Abre o perfil do BitBrowser, roda acao(page) e fecha."""
    from playwright.sync_api import sync_playwright

    ws = abrir_perfil(cfg, pid)
    pausa(5, 8)
    try:
        with sync_playwright() as pw:
            nav = pw.chromium.connect_over_cdp(ws)
            ctx = nav.contexts[0] if nav.contexts else nav.new_context()
            abertas = [p for p in ctx.pages if not p.is_closed()]
            page = abertas[0] if abertas else ctx.new_page()
            page.bring_to_front()
            try:
                page.set_viewport_size({"width": 1500, "height": 950})
            except Exception:
                pass
            return acao(page)
    finally:
        try:
            bb(cfg, "browser/close", {"id": pid})
        except Exception:
            pass


BLOQUEIO = re.compile(r"(Tente novamente mais tarde|Try again later|Ação bloqueada|Action blocked|restring|limitamos)", re.I)


def guardar_tela(page, fonte):
    """Quando o seguir falha, guarda o que estava na tela para achar a causa."""
    try:
        log("seguir: janelas abertas:", page.evaluate("""() => [...document.querySelectorAll('[role=dialog]')]
            .map(d => d.innerText.trim().replace(/\\s+/g, ' ').slice(0, 600))"""))
        log("seguir: links/botões na página:", page.evaluate("""() => [...document.querySelectorAll(
            '[role=dialog] a, [role=dialog] button, [role=dialog] [role=button], main a, main button')]
            .map(e => e.tagName + ' ' + (e.innerText || e.getAttribute('aria-label') || '').trim().replace(/\\s+/g, ' ').slice(0, 40)
                 + ' > ' + (e.getAttribute('href') || '')).slice(0, 40)"""))
        foto = os.path.join(AQUI, "erros", f"seguir-{fonte}-{int(time.time())}.png")
        os.makedirs(os.path.dirname(foto), exist_ok=True)
        page.screenshot(path=foto)
        log("seguir: print da tela:", foto)
    except Exception as e:
        log("seguir: não consegui guardar o print:", str(e)[:150])


def abrir_seguidores(page, fonte):
    """Clica em "N seguidores"; o Instagram muda o link com frequência, então tenta mais de um jeito."""
    texto = re.compile(r"^[\d.,\s]*(mil|mi|k|m)?\s*(seguidores|followers)$", re.I)
    candidatos = [
        page.get_by_role("link", name=texto),   # "369 mil seguidores" (o endereço às vezes é só "#")
        page.locator('a[href*="/followers"]:not([href*="mutual"])'),   # mutualOnly = só os em comum
        page.get_by_role("button", name=texto),
        page.get_by_text(texto),
    ]
    try:
        page.get_by_text(re.compile(r"seguidores|followers", re.I)).first.wait_for(state="visible", timeout=25000)
    except Exception:
        pass
    for c in candidatos:
        try:
            if not c.count():
                continue
            c.first.click(timeout=6000)
            page.locator('div[role="dialog"]').get_by_role(
                "button", name=re.compile(r"^Seguir$|^Follow$|^Seguindo$|^Following$")).first.wait_for(state="visible", timeout=12000)
            todos = page.locator('div[role="dialog"]').get_by_text(re.compile(r"^(Ver todos os seguidores|See all followers)$", re.I))
            if todos.count():   # abriu só a lista de seguidores em comum
                todos.first.click(timeout=6000)
                pausa(3, 5)
            return True
        except Exception:
            continue
    return False


def seguir_na_pagina(page, fontes, quantos, ja_seguidos, seguidos=None):
    """Abre a lista de seguidores de um perfil parecido e segue alguns. Devolve (seguidos, bloqueado)."""
    seguidos = [] if seguidos is None else seguidos
    random.shuffle(fontes)
    for fonte in fontes:
        if len(seguidos) >= quantos:
            break
        page.goto(f"https://www.instagram.com/{fonte}/", wait_until="domcontentloaded")
        pausa(4, 7)
        if "accounts/login" in page.url:
            raise RuntimeError("O perfil do BitBrowser não está logado no Instagram")
        fechar_avisos(page)
        if not abrir_seguidores(page, fonte):
            page.goto(f"https://www.instagram.com/{fonte}/followers/", wait_until="domcontentloaded")
            pausa(5, 8)
        if not page.locator('div[role="dialog"]').get_by_role(
                "button", name=re.compile(r"^Seguir$|^Follow$|^Seguindo$|^Following$")).count():
            log(f"seguir: não consegui abrir os seguidores de @{fonte}; endereço: {page.url}")
            guardar_tela(page, fonte)
            continue
        dialogo = page.locator('div[role="dialog"]').filter(
            has=page.get_by_role("button", name=re.compile(r"^Seguir$|^Follow$|^Seguindo$|^Following$"))).last
        antes = len(seguidos)
        try:
            dialogo.wait_for(state="visible", timeout=15000)
        except Exception:
            continue
        pausa(3, 5)
        rolagens = 0
        while len(seguidos) < quantos and rolagens < 8:
            botoes = dialogo.get_by_role("button", name=re.compile(r"^Seguir$|^Follow$"))
            achou = False
            for i in range(botoes.count()):
                if len(seguidos) >= quantos:
                    break
                b = botoes.nth(i)
                try:
                    nome = b.evaluate("""el => { let n = el; for (let k = 0; k < 8 && n; k++) {
                        const a = n.querySelector && n.querySelector('a[href^="/"][role="link"], a[href^="/"]');
                        if (a) return a.getAttribute('href').replaceAll('/', ''); n = n.parentElement; } return ''; }""")
                except Exception:
                    nome = ""
                if not nome or nome in ja_seguidos or nome == fonte:
                    continue
                achou = True
                b.scroll_into_view_if_needed()
                pausa(1, 3)
                b.click()
                pausa(3, 5)
                if BLOQUEIO.search(page.locator("body").inner_text()[:20000]):
                    log("seguir: o Instagram mostrou aviso de bloqueio; parando")
                    return seguidos, True
                seguidos.append(nome)
                ja_seguidos.add(nome)
                log(f"seguir: segui @{nome} (seguidor de @{fonte})")
                if len(seguidos) < quantos:
                    time.sleep(random.uniform(25, 80))  # espaço entre um e outro, como gente
            if not achou or len(seguidos) < quantos:
                try:
                    cx = dialogo.bounding_box()
                    page.mouse.move(cx["x"] + cx["width"] / 2, cx["y"] + cx["height"] * 0.7)
                    page.mouse.wheel(0, random.randint(500, 900))
                except Exception:
                    pass
                pausa(2, 4)
                rolagens += 1
        if len(seguidos) == antes:
            log(f"seguir: abri a lista de @{fonte}, mas não achei ninguém para seguir")
            guardar_tela(page, fonte)
        try:
            page.keyboard.press("Escape")
        except Exception:
            pass
        pausa(2, 4)
    return seguidos, False


# ---------------- Comentar em posts de perfis parecidos ----------------

def config_comentar(cfg):
    try:
        r = requests.get(raw(cfg, "local/comentar.json"), params={"t": int(time.time())}, timeout=60)
        return r.json() if r.status_code == 200 else {}
    except Exception:
        return {}


def comentar_na_pagina(page, fontes, frases, ja_comentados, ultimas_frases):
    """Abre o post mais recente ainda não comentado de um perfil parecido e deixa um comentário curto."""
    random.shuffle(fontes)
    for fonte in fontes:
        page.goto(f"https://www.instagram.com/{fonte}/", wait_until="domcontentloaded")
        pausa(5, 8)
        if "accounts/login" in page.url:
            raise RuntimeError("O perfil do BitBrowser não está logado no Instagram")
        fechar_avisos(page)
        links = []
        for a in page.locator('a[href*="/p/"], a[href*="/reel/"]').all()[:9]:
            try:
                h = a.get_attribute("href") or ""
            except Exception:
                continue
            h = h.split("?")[0]
            if h and h not in links:
                links.append(h)
        alvo = next((h for h in links[1:6] + links[:1] if h not in ja_comentados), None)  # pula o 1º (pode ser fixado)
        if not alvo:
            continue
        page.goto("https://www.instagram.com" + alvo, wait_until="domcontentloaded")
        pausa(6, 9)
        fechar_avisos(page)
        opcoes = [f for f in frases if f not in ultimas_frases] or frases
        texto = random.choice(opcoes)
        caixa = page.locator('textarea[aria-label*="coment" i], textarea[aria-label*="comment" i], textarea[placeholder*="coment" i]').first
        try:
            caixa.click(timeout=10000)
        except Exception:
            log(f"comentar: não achei a caixa de comentário em {alvo}")
            continue
        pausa(1, 2)
        caixa = page.locator('textarea[aria-label*="coment" i], textarea[aria-label*="comment" i], textarea[placeholder*="coment" i]').first
        for letra in texto:
            caixa.type(letra, delay=random.randint(40, 120))
        pausa(1, 3)
        enviado = False
        for nome in (re.compile(r"^Publicar$|^Post$", re.I),):
            b = page.get_by_role("button", name=nome)
            if b.count():
                try:
                    b.last.click(timeout=6000)
                    enviado = True
                except Exception:
                    pass
        if not enviado:
            page.keyboard.press("Enter")
        pausa(4, 6)
        if BLOQUEIO.search(page.locator("body").inner_text()[:20000]):
            log("comentar: o Instagram mostrou aviso de bloqueio; parando")
            return None, True
        log(f"comentar: comentei em {alvo} (@{fonte}): {texto}")
        return (alvo, texto), False
    return None, False


def rodada_comentar(cfg, forcar=False):
    conf_geral = config_comentar(cfg)
    for conta, pid_nome in cfg["contas"].items():
        conf = conf_geral.get(conta) or {}
        if not conf.get("ativo") or not conf.get("frases"):
            continue
        estado = ler(ESTADO, {"publicados": {}, "ultimo": {}})
        info = estado.setdefault("comentar", {}).setdefault(conta, {"ultimo": 0, "pausado_ate": 0, "posts": [], "frases": []})
        if not forcar:
            if time.time() < info.get("pausado_ate", 0):
                continue
            if time.time() - info.get("ultimo", 0) < float(conf.get("a_cada_horas", 4)) * 3600 - 600:
                continue
        log(conta, "comentar: começando")
        try:
            feito, bloqueado = com_navegador(cfg, achar_perfil(cfg, pid_nome), lambda page: comentar_na_pagina(
                page, list(conf.get("fontes", [])), list(conf["frases"]), set(info.get("posts", [])), info.get("frases", [])[-8:]))
        except Exception as e:
            log(conta, "comentar ERRO:", e)
            feito, bloqueado = None, False
        estado = ler(ESTADO, {"publicados": {}, "ultimo": {}})
        info = estado.setdefault("comentar", {}).setdefault(conta, info)
        info["ultimo"] = time.time()
        if feito:
            info["posts"] = (info.get("posts", []) + [feito[0]])[-500:]
            info["frases"] = (info.get("frases", []) + [feito[1]])[-50:]
        if bloqueado:
            info["pausado_ate"] = time.time() + 48 * 3600
            avisar(cfg, f"⚠️ {conta}: Instagram mostrou aviso ao comentar; pausei os comentários por 48 h")
        gravar(ESTADO, estado)


def rodada_seguir(cfg, forcar=False):
    conf_geral = config_seguir(cfg)
    estado = ler(ESTADO, {"publicados": {}, "ultimo": {}})
    seg = estado.setdefault("seguir", {})
    agora = datetime.now()
    for conta, pid_nome in cfg["contas"].items():
        conf = conf_geral.get(conta) or {}
        if not conf.get("ativo"):
            continue
        info0 = seg.get(conta, {})
        if not forcar and not (int(conf.get("das", 8)) <= agora.hour < int(conf.get("ate", 22))):
            continue
        if not forcar and time.time() - info0.get("ultimo", 0) < float(conf.get("a_cada_horas", 2)) * 3600 - 300:
            continue
        log(conta, "seguir: chegou a hora de seguir")
        info = seg.setdefault(conta, {"ultimo": 0, "pausado_ate": 0, "seguidos": []})
        if not forcar:
            if time.time() < info.get("pausado_ate", 0):
                continue
            if not (int(conf.get("das", 8)) <= agora.hour < int(conf.get("ate", 22))):
                continue
            if time.time() - info.get("ultimo", 0) < float(conf.get("a_cada_horas", 2)) * 3600 - 300:
                continue
        pid = achar_perfil(cfg, pid_nome)
        ja = set(info.get("seguidos", []))
        log(conta, "seguir: começando")
        parcial, bloqueado = [], False
        quantos = int(conf.get("por_vez", 3))
        for tentativa in range(1, 4):  # se a janela do BitBrowser fechar no meio, reabre e continua de onde parou
            try:
                _, bloqueado = com_navegador(
                    cfg, pid, lambda page: seguir_na_pagina(page, list(conf.get("fontes", [])), quantos, ja, parcial))
                break
            except Exception as e:
                log(conta, f"seguir ERRO (tentativa {tentativa}):", e)
                if "has been closed" not in str(e) and "TargetClosed" not in type(e).__name__:
                    break
                time.sleep(20)
        feitos = parcial   # inclui quem já foi seguido antes de um erro
        if feitos or bloqueado:
            info["ultimo"] = time.time()
        else:  # ninguém seguido: tenta de novo em uns 20 min (o robô agora acorda a cada 5)
            info["ultimo"] = time.time() - float(conf.get("a_cada_horas", 2)) * 3600 + 300 + 20 * 60
        info["seguidos"] = (info.get("seguidos", []) + feitos)[-5000:]
        if bloqueado:
            info["pausado_ate"] = time.time() + 48 * 3600
            avisar(cfg, f"⚠️ {conta}: Instagram mostrou aviso ao seguir; pausei o seguir por 48 h")
        estado = ler(ESTADO, {"publicados": {}, "ultimo": {}})
        estado.setdefault("seguir", {})[conta] = info
        gravar(ESTADO, estado)
        log(conta, f"seguir: {len(feitos)} seguidos nesta rodada")


# ---------------- Exploração do Meta Business Suite (só olha, não publica) ----------------

def explorar_meta(cfg):
    """Abre o editor do Business Suite, anexa 3 slides, grava o que aparece na tela e cancela. Roda uma vez."""
    try:
        r = requests.get(raw(cfg, "local/explorar_meta.json"), params={"t": int(time.time())}, timeout=60)
        pedido = r.json() if r.status_code == 200 else {}
    except Exception:
        return
    if not pedido.get("ativo"):
        return
    estado = ler(ESTADO, {"publicados": {}, "ultimo": {}})
    if estado.get("explorado_meta") == pedido.get("versao"):
        return
    conta = pedido.get("conta", "bibliaclara")
    pasta_erros = os.path.join(AQUI, "erros")
    os.makedirs(pasta_erros, exist_ok=True)
    saida = os.path.join(pasta_erros, "explorar-meta.txt")
    slides = []
    base = os.path.join(AQUI, "baixados")
    for d in sorted(os.listdir(base)) if os.path.isdir(base) else []:
        fs = sorted(f for f in os.listdir(os.path.join(base, d)) if f.endswith(".jpg"))
        if len(fs) >= 3:
            slides = [os.path.join(base, d, f) for f in fs[:3]]
            break

    def textos(page):
        try:
            return page.evaluate("""() => Array.from(document.querySelectorAll('[role=button],button,[aria-label],label,span,div[role=switch],input'))
                .map(e => (e.getAttribute('aria-label') || e.innerText || e.getAttribute('placeholder') || '').trim())
                .filter(t => t && t.length < 80).filter((t,i,a) => a.indexOf(t) === i).slice(0, 400)""")
        except Exception as e:
            return [f"erro: {e}"]

    def acao(page):
        linhas = []
        page.goto(pedido["url"], wait_until="domcontentloaded")
        pausa(8, 10)
        linhas.append("== editor aberto ==")
        linhas += textos(page)
        page.screenshot(path=os.path.join(pasta_erros, "explorar-meta-1.png"))
        if slides:
            entradas = page.locator('input[type="file"]')
            linhas.append(f"== inputs de arquivo: {entradas.count()} ==")
            try:
                entradas.first.set_input_files(slides)
                pausa(10, 12)
            except Exception as e:
                linhas.append(f"erro ao anexar: {e}")
        linhas.append("== depois de anexar ==")
        linhas += textos(page)
        page.screenshot(path=os.path.join(pasta_erros, "explorar-meta-2.png"), full_page=True)
        def conta_musica(etapa):
            for palavra in ("música", "Música", "áudio", "Áudio", "Music", "Audio"):
                linhas.append(f"[{etapa}] tem '{palavra}': {page.get_by_text(palavra).count()}")

        conta_musica("anexado")
        # Prosseguir pelo fluxo (nunca clica em Publicar/Programar/Compartilhar)
        seguir_pat = re.compile(r"^(Avançar|Próximo|Prosseguir|Continuar|Next|Continue)$", re.I)
        for etapa in range(1, 4):
            botao = page.get_by_role("button", name=seguir_pat)
            if botao.count() == 0:
                linhas.append(f"== etapa {etapa}: nenhum botão de prosseguir ==")
                break
            try:
                botao.first.click(timeout=8000)
            except Exception as e:
                linhas.append(f"erro ao prosseguir: {e}")
                break
            pausa(5, 7)
            linhas.append(f"== depois de prosseguir {etapa} ==")
            linhas += textos(page)
            page.screenshot(path=os.path.join(pasta_erros, f"explorar-meta-3-{etapa}.png"), full_page=True)
            conta_musica(f"etapa {etapa}")
            alvo = page.get_by_text(re.compile(r"(Adicionar música|Adicionar áudio|Música|Áudio)", re.I))
            if alvo.count():
                try:
                    alvo.first.click(timeout=6000)
                    pausa(4, 6)
                    linhas.append("== tela de música aberta ==")
                    linhas += textos(page)
                    page.screenshot(path=os.path.join(pasta_erros, "explorar-meta-4-musica.png"), full_page=True)
                except Exception as e:
                    linhas.append(f"erro ao abrir música: {e}")
                break
        return linhas

    pid = achar_perfil(cfg, cfg["contas"][conta])
    log("explorando o editor do Meta Business Suite (não publica nada)")
    try:
        linhas = com_navegador(cfg, pid, acao)
    except Exception as e:
        linhas = [f"ERRO: {e}", traceback.format_exc()]
    with open(saida, "w", encoding="utf-8") as fh:
        fh.write("\n".join(str(x) for x in linhas))
    estado = ler(ESTADO, {"publicados": {}, "ultimo": {}})
    estado["explorado_meta"] = pedido.get("versao")
    gravar(ESTADO, estado)
    log("exploração do Business Suite gravada em", saida)


def uma_rodada(cfg, ensaio=False):
    estado = ler(ESTADO, {"publicados": {}, "ultimo": {}})
    contas = list(cfg["contas"].items())
    random.shuffle(contas)
    for n, (conta, _) in enumerate(contas):
        ultimo = estado["ultimo"].get(conta, 0)
        if not ensaio and time.time() - ultimo < intervalo_da_conta(cfg, conta):
            continue
        fila = [h for h in posts_prontos(cfg, conta) if h["id"] not in estado["publicados"]]
        if not fila:
            continue
        h = sorted(fila, key=lambda x: (x.get("publicar_apos") or "", x["id"]))[0]
        log(conta, "publicando", h["id"], "(ensaio)" if ensaio else "")
        try:
            ok = publicar_um(cfg, conta, h, ensaio)
            if ok:
                estado["publicados"][h["id"]] = datetime.now().isoformat()
                estado["ultimo"][conta] = time.time()
                gravar(ESTADO, estado)
                log(conta, "publicado:", h["id"])
                avisar(cfg, f"✅ Publicado pelo BitBrowser: {h['id']}")
        except Exception as e:
            log(conta, "ERRO:", e)
            log(traceback.format_exc())
            avisar(cfg, f"⚠️ O PC não conseguiu publicar {h['id']}: {str(e)[:300]}")
        # só espera se outra conta também tiver post para sair agora
        if any(h2["id"] not in estado["publicados"] for c2, _ in contas[n + 1:] for h2 in posts_prontos(cfg, c2)):
            time.sleep(random.uniform(120, 420))  # contas em momentos diferentes


def proximo_horario(cfg):
    """Momento (epoch) em que o próximo post pode sair: o horário marcado ou o fim do intervalo mínimo."""
    estado = ler(ESTADO, {"publicados": {}, "ultimo": {}})
    candidatos = []
    for conta in cfg["contas"]:
        livre = estado["ultimo"].get(conta, 0) + intervalo_da_conta(cfg, conta)
        try:
            atrasados = [h for h in posts_prontos(cfg, conta) if h["id"] not in estado["publicados"]]
            futuros = [h for h in posts_prontos(cfg, conta, futuros=True) if h["id"] not in estado["publicados"]]
        except Exception:
            continue
        if atrasados:
            candidatos.append(livre)
        for h in futuros:
            try:
                candidatos.append(max(livre, datetime.fromisoformat(h["publicar_apos"]).timestamp()))
            except Exception:
                pass
    return min(candidatos) if candidatos else None


JANELAS_PADRAO = ["08:00-08:59", "09:00-09:59", "10:00-10:59", "11:00-11:59"]


def dentro_da_janela(cfg, quando=None):
    """O robô só abre o BitBrowser nas janelas de local/janelas.json (padrão: 08h, 09h, 10h e 11h)."""
    try:
        r = requests.get(raw(cfg, "local/janelas.json"), params={"t": int(time.time())}, timeout=30)
        dados = r.json() if r.status_code == 200 else {}
        janelas = dados.get("janelas")
        extra = (dados.get("extras") or {}).get((quando or datetime.now()).strftime("%Y-%m-%d"))
        if extra:   # horários a mais só para aquele dia
            janelas = (janelas or JANELAS_PADRAO) + extra
    except Exception:
        janelas = None
    janelas = janelas or JANELAS_PADRAO
    agora = (quando or datetime.now()).strftime("%H:%M")
    return any(j.split("-")[0] <= agora <= j.split("-")[1] for j in janelas)


def main():
    cfg = ler(CONFIG, None)
    if not cfg:
        print("Falta o config.json (rode o instalar.ps1).")
        sys.exit(1)
    if "--perfis" in sys.argv:
        for p in listar_perfis(cfg):
            print(f"- nome: {p.get('name')} | id: {p.get('id')} | nº {p.get('seq')}")
        return
    ensaio = "--ensaio" in sys.argv
    manual = any(x in sys.argv for x in ("--ensaio", "--seguir", "--explorar", "--agora", "--comentar"))
    if not manual and not dentro_da_janela(cfg):
        return   # fora dos horários permitidos: não abre nada (nem o BitBrowser)
    try:
        pz0 = requests.get(raw(cfg, "local/pausa.json"), params={"t": int(time.time())}, timeout=30)
        ate0 = pz0.json().get("ate") if pz0.status_code == 200 else None
        if not manual and ate0 and datetime.now().astimezone() < datetime.fromisoformat(ate0):
            return   # pausado: não toca no BitBrowser
    except Exception:
        pass
    try:  # lista local dos perfis (nome e id), para ligar contas novas no config.json
        gravar(os.path.join(AQUI, "perfis.json"),
               [{"nome": p.get("name"), "id": p.get("id"), "seq": p.get("seq")} for p in listar_perfis(cfg)])
    except Exception as e:
        log("não consegui listar os perfis do BitBrowser:", e)

    try:
        pz = requests.get(raw(cfg, "local/pausa.json"), params={"t": int(time.time())}, timeout=30)
        ate = pz.json().get("ate") if pz.status_code == 200 else None
        if ate and datetime.now().astimezone() < datetime.fromisoformat(ate):
            log(f"robô pausado até {ate} (agendamento manual no Business Suite); saindo")
            return
    except Exception:
        pass
    if os.path.exists(TRAVA) and time.time() - os.path.getmtime(TRAVA) < 3 * 3600:
        log("outra rodada ainda está em andamento; saindo")
        return
    open(TRAVA, "w").close()
    try:
        if "--seguir" in sys.argv:
            rodada_seguir(cfg, forcar=True)
            return
        if "--comentar" in sys.argv:
            rodada_comentar(cfg, forcar=True)
            return
        if "--explorar" in sys.argv:
            explorar_meta(cfg)
            return
        inicio = time.time()
        limite = inicio + 28 * 60   # o Agendador chama de novo em 30 min
        while True:
            uma_rodada(cfg, ensaio)
            if ensaio:
                break
            try:
                rodada_seguir(cfg)
            except Exception as e:
                log("seguir ERRO:", e)
            try:
                rodada_comentar(cfg)
            except Exception as e:
                log("comentar ERRO:", e)
            try:
                explorar_meta(cfg)
            except Exception as e:
                log("explorar ERRO:", e)
            prox = proximo_horario(cfg)
            if prox and not dentro_da_janela(cfg, datetime.fromtimestamp(prox)):
                break   # o próximo post cai fora das janelas: sai e espera a próxima janela
            if not prox or prox > limite or prox <= time.time():
                break   # nada para hoje nesta meia hora, ou o post que devia sair falhou (tenta de novo na próxima)
            espera = max(0, prox - time.time()) + random.uniform(20, 90)
            log(f"próximo post às {datetime.fromtimestamp(prox).strftime('%H:%M')}; esperando para publicar na hora")
            time.sleep(espera)
    finally:
        try:
            os.remove(TRAVA)
        except OSError:
            pass


if __name__ == "__main__":
    main()
