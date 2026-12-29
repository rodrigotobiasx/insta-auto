"""Funções compartilhadas: configuração, segredos, HTTP e arquivos."""
import json
import os
import re
import time

import requests
import yaml

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def log(*a):
    print("[insta-auto]", *a, flush=True)


def carregar_conta(conta_id):
    with open(os.path.join(RAIZ, "contas", f"{conta_id}.yaml"), encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def contas_ativas():
    out = []
    for nome in sorted(os.listdir(os.path.join(RAIZ, "contas"))):
        if nome.endswith(".yaml"):
            c = carregar_conta(nome[:-5])
            if c.get("ativa", True):
                out.append(c["id"])
    return out


_SEGREDOS = None


def segredo(nome, obrigatorio=True):
    """Lê do ambiente ou do JSON com todos os segredos do GitHub (SECRETS_JSON)."""
    global _SEGREDOS
    if nome in os.environ and os.environ[nome]:
        return os.environ[nome]
    if _SEGREDOS is None:
        try:
            _SEGREDOS = json.loads(os.environ.get("SECRETS_JSON", "{}") or "{}")
        except json.JSONDecodeError:
            _SEGREDOS = {}
    val = _SEGREDOS.get(nome)
    if not val and obrigatorio:
        raise RuntimeError(f"Segredo {nome} não configurado no GitHub.")
    return val


def teste():
    return os.environ.get("MODO_TESTE") == "1"


def http(metodo, url, tentativas=3, **kw):
    kw.setdefault("timeout", 120)
    ultimo = None
    for i in range(tentativas):
        try:
            r = requests.request(metodo, url, **kw)
            if r.status_code >= 500 or r.status_code == 429:
                ultimo = RuntimeError(f"{r.status_code}: {r.text[:400]}")
                time.sleep(5 * (i + 1))
                continue
            return r
        except requests.RequestException as e:
            ultimo = e
            time.sleep(5 * (i + 1))
    raise RuntimeError(f"Falha em {url}: {ultimo}")


def extrair_json(texto):
    m = re.search(r"<json>(.*?)</json>", texto, re.S)
    bruto = m.group(1) if m else texto
    bruto = bruto.strip()
    if bruto.startswith("```"):
        bruto = re.sub(r"^```(json)?|```$", "", bruto, flags=re.M).strip()
    ini, fim = bruto.find("{"), bruto.rfind("}")
    return json.loads(bruto[ini:fim + 1])


def ler_json(caminho, padrao):
    try:
        with open(caminho, encoding="utf-8") as fh:
            return json.load(fh)
    except (FileNotFoundError, json.JSONDecodeError):
        return padrao


def gravar_json(caminho, dados):
    os.makedirs(os.path.dirname(caminho), exist_ok=True)
    with open(caminho, "w", encoding="utf-8") as fh:
        json.dump(dados, fh, ensure_ascii=False, indent=2)
