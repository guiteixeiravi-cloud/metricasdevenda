from datetime import datetime, timedelta, timezone
import base64
import json
import os
import uuid
import pandas as pd
import requests
import streamlit as st

FUSO_BR = timezone(timedelta(hours=-3))
CAMINHO_JSON = "loguii-default-rtdb-export.json"

USUARIOS = {
    "guiadm": {
        "senha": "gui123",
        "nome": "Guilherme",
        "label": "Guilherme (guiadm)",
        "perfil": "admin",
    },
    "samarete": {
        "senha": "samaretevidalouca",
        "nome": "Samara",
        "label": "Samara (samarete)",
        "perfil": "user",
    },
}

HISTORICO_2026_USUARIO_1 = {
    "init_2026_01": {"data": "2026-01-31", "hora": "18:00", "usuario": "guiadm", "valor": 117343.52, "observacao": "Fechamento Janeiro/2026"},
    "init_2026_02": {"data": "2026-02-28", "hora": "18:00", "usuario": "guiadm", "valor": 102232.69, "observacao": "Fechamento Fevereiro/2026"},
    "init_2026_03": {"data": "2026-03-31", "hora": "18:00", "usuario": "guiadm", "valor": 121330.00, "observacao": "Fechamento Março/2026"},
    "init_2026_04": {"data": "2026-04-30", "hora": "18:00", "usuario": "guiadm", "valor": 137153.08, "observacao": "Fechamento Abril/2026"},
    "init_2026_05": {"data": "2026-05-31", "hora": "18:00", "usuario": "guiadm", "valor": 107225.29, "observacao": "Fechamento Maio/2026"},
    "init_2026_06": {"data": "2026-06-30", "hora": "18:00", "usuario": "guiadm", "valor": 136796.42, "observacao": "Fechamento Junho/2026"},
    "init_2026_07": {"data": "2026-07-31", "hora": "18:00", "usuario": "guiadm", "valor": 148812.13, "observacao": "Fechamento Julho/2026"},
    "init_2026_08": {"data": "2026-08-31", "hora": "18:00", "usuario": "guiadm", "valor": 152361.81, "observacao": "Fechamento Agosto/2026"},
    "init_2026_09": {"data": "2026-09-30", "hora": "18:00", "usuario": "guiadm", "valor": 201982.79, "observacao": "Fechamento Setembro/2026"},
    "init_2026_10": {"data": "2026-10-31", "hora": "18:00", "usuario": "guiadm", "valor": 178483.27, "observacao": "Fechamento Outubro/2026"},
    "init_2026_11": {"data": "2026-11-17", "hora": "12:00", "usuario": "guiadm", "valor": 81636.40, "observacao": "Acumulado Parcial Novembro/2026"},
}

METAS_INICIAIS_2026 = {
    "2026-01_guiadm": {"ano_mes": "2026-01", "usuario": "guiadm", "meta": 110000.00},
    "2026-02_guiadm": {"ano_mes": "2026-02", "usuario": "guiadm", "meta": 100000.00},
    "2026-03_guiadm": {"ano_mes": "2026-03", "usuario": "guiadm", "meta": 105000.00},
    "2026-04_guiadm": {"ano_mes": "2026-04", "usuario": "guiadm", "meta": 105000.00},
    "2026-05_guiadm": {"ano_mes": "2026-05", "usuario": "guiadm", "meta": 120000.00},
    "2026-06_guiadm": {"ano_mes": "2026-06", "usuario": "guiadm", "meta": 125000.00},
    "2026-07_guiadm": {"ano_mes": "2026-07", "usuario": "guiadm", "meta": 130000.00},
    "2026-08_guiadm": {"ano_mes": "2026-08", "usuario": "guiadm", "meta": 140000.00},
    "2026-09_guiadm": {"ano_mes": "2026-09", "usuario": "guiadm", "meta": 150000.00},
    "2026-10_guiadm": {"ano_mes": "2026-10", "usuario": "guiadm", "meta": 150000.00},
    "2026-11_guiadm": {"ano_mes": "2026-11", "usuario": "guiadm", "meta": 150000.00},
    "2026-12_guiadm": {"ano_mes": "2026-12", "usuario": "guiadm", "meta": 150000.00},
}

NOMES_MESES = {
    "01": "Jan", "02": "Fev", "03": "Mar", "04": "Abr",
    "05": "Mai", "06": "Jun", "07": "Jul", "08": "Ago",
    "09": "Set", "10": "Out", "11": "Nov", "12": "Dez",
}


def agora_brasil() -> datetime:
    return datetime.now(FUSO_BR)


def formatar_brl(valor: float) -> str:
    return f"R$ {valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def calcular_comissao(vendido: float, meta: float) -> tuple[float, float, float]:
    comissao_base = vendido * 0.0015
    excedente = max(0.0, vendido - meta)
    bonus_meta = excedente * 0.005
    return comissao_base, bonus_meta, comissao_base + bonus_meta


def _ler_json() -> dict:
    if os.path.exists(CAMINHO_JSON):
        try:
            with open(CAMINHO_JSON, "r", encoding="utf-8") as f:
                dados = json.load(f)
            if isinstance(dados, dict):
                if "sistema_vendas_2026" in dados and isinstance(dados["sistema_vendas_2026"], dict):
                    return dados["sistema_vendas_2026"]
                return dados
        except Exception:
            pass
    return {
        "vendas": dict(HISTORICO_2026_USUARIO_1),
        "metas": dict(METAS_INICIAIS_2026),
        "folgas": {},
    }


def _salvar_json_local(dados: dict) -> bool:
    try:
        with open(CAMINHO_JSON, "w", encoding="utf-8") as f:
            json.dump(dados, f, ensure_ascii=False, indent=2)
        return True
    except Exception:
        return False


def enviar_json_github(mensagem: str = "Atualiza dados de vendas") -> tuple[bool, str]:
    """
    Envia o arquivo local CAMINHO_JSON diretamente para o repositório do GitHub
    usando GITHUB_TOKEN e GITHUB_REPO configurados em st.secrets.
    """
    try:
        token = st.secrets.get("GITHUB_TOKEN")
        repo = st.secrets.get("GITHUB_REPO")
        branch = st.secrets.get("GITHUB_BRANCH", "main")
        path = st.secrets.get("GITHUB_JSON_PATH", CAMINHO_JSON)
    except Exception:
        token = None
        repo = None
        branch = "main"
        path = CAMINHO_JSON

    if not os.path.exists(CAMINHO_JSON):
        return False, f"Arquivo {CAMINHO_JSON} não encontrado."

    if not token or not repo:
        return False, "Salvo no app. Configure GITHUB_TOKEN e GITHUB_REPO nos Secrets para envio automático ao GitHub."

    url = f"https://api.github.com/repos/{repo}/contents/{path}"
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
    }

    try:
        with open(CAMINHO_JSON, "r", encoding="utf-8") as f:
            conteudo_str = f.read()

        sha = None
        resp_get = requests.get(url, headers=headers, params={"ref": branch}, timeout=10)
        if resp_get.status_code == 200:
            sha = resp_get.json().get("sha")

        payload = {
            "message": mensagem,
            "content": base64.b64encode(conteudo_str.encode("utf-8")).decode("utf-8"),
            "branch": branch,
        }
        if sha:
            payload["sha"] = sha

        resp_put = requests.put(url, headers=headers, json=payload, timeout=15)
        if resp_put.status_code in (200, 201):
            return True, "Salvo no app e enviado automaticamente para o GitHub!"
        return False, f"Salvo no app (GitHub {resp_put.status_code}: {resp_put.text[:100]})"
    except Exception as e:
        return False, f"Salvo no app (erro ao enviar ao GitHub: {e})"


def _persistir_dados(dados: dict, mensagem_commit: str) -> bool:
    ok_local = _salvar_json_local(dados)
    _, msg_sync = enviar_json_github(mensagem_commit)
    st.toast(msg_sync, icon="💾")
    return ok_local


def status_sync_github_configurado() -> bool:
    try:
        return bool(st.secrets.get("GITHUB_TOKEN")) and bool(st.secrets.get("GITHUB_REPO"))
    except Exception:
        return False


def carregar_dados_firebase() -> tuple[pd.DataFrame, pd.DataFrame, dict[str, list[str]], bool]:
    base = _ler_json()
    dados_v = base.get("vendas") if isinstance(base.get("vendas"), dict) else dict(HISTORICO_2026_USUARIO_1)
    dados_m = base.get("metas") if isinstance(base.get("metas"), dict) else dict(METAS_INICIAIS_2026)
    dados_f = base.get("folgas") if isinstance(base.get("folgas"), dict) else {}

    folgas_por_mes: dict[str, list[str]] = {}
    for ym, lista_datas in dados_f.items():
        if isinstance(lista_datas, list):
            folgas_por_mes[str(ym)] = sorted(list({str(d) for d in lista_datas}))

    lista_v = []
    for reg_id, item in dados_v.items():
        if isinstance(item, dict):
            lista_v.append(
                {
                    "id": reg_id,
                    "data": item.get("data"),
                    "hora": item.get("hora", "--:--"),
                    "usuario": item.get("usuario", "guiadm"),
                    "valor": float(item.get("valor", 0.0)),
                    "observacao": item.get("observacao", "Venda diária"),
                }
            )

    lista_m = []
    for reg_id, item in dados_m.items():
        if isinstance(item, dict):
            lista_m.append(
                {
                    "id": reg_id,
                    "ano_mes": item.get("ano_mes"),
                    "usuario": item.get("usuario", "guiadm"),
                    "meta": float(item.get("meta", 0.0)),
                }
            )

    df_v = pd.DataFrame(lista_v)
    df_m = pd.DataFrame(lista_m)

    if not df_v.empty:
        df_v["data"] = pd.to_datetime(df_v["data"])
        df_v = df_v[df_v["data"].dt.year >= 2026].copy()
        df_v["ano_mes"] = df_v["data"].dt.strftime("%Y-%m")
        df_v["data_str"] = df_v["data"].dt.strftime("%Y-%m-%d")
    else:
        df_v = pd.DataFrame(columns=["id", "data", "hora", "usuario", "valor", "observacao", "ano_mes", "data_str"])

    return df_v, df_m, folgas_por_mes, True


def salvar_folgas_firebase(ano_mes: str, datas_str: list[str]) -> bool:
    base = _ler_json()
    folgas = base.get("folgas") if isinstance(base.get("folgas"), dict) else {}
    folgas[ano_mes] = sorted(list({str(d) for d in datas_str}))
    base["folgas"] = folgas
    return _persistir_dados(base, f"Atualiza folgas {ano_mes}")


def registrar_venda_rapida(usuario: str, valor: float, data_ref: str | None = None) -> bool:
    agora = agora_brasil()
    data_lancamento = data_ref if data_ref else agora.strftime("%Y-%m-%d")
    obs_texto = (
        f"Lançamento ({agora.strftime('%H:%M')})"
        if data_lancamento == agora.strftime("%Y-%m-%d")
        else f"Lançamento retroativo ({data_lancamento})"
    )
    reg_id = f"venda_{agora.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
    base = _ler_json()
    vendas = base.get("vendas") if isinstance(base.get("vendas"), dict) else {}
    vendas[reg_id] = {
        "data": data_lancamento,
        "hora": agora.strftime("%H:%M"),
        "usuario": usuario,
        "valor": float(valor),
        "observacao": obs_texto,
    }
    base["vendas"] = vendas
    return _persistir_dados(base, f"Registra venda em {data_lancamento}")


def editar_venda_firebase(reg_id: str, novo_valor: float) -> bool:
    agora = agora_brasil()
    base = _ler_json()
    vendas = base.get("vendas") if isinstance(base.get("vendas"), dict) else {}
    if reg_id in vendas and isinstance(vendas[reg_id], dict):
        vendas[reg_id]["valor"] = float(novo_valor)
        vendas[reg_id]["observacao"] = f"Editado às {agora.strftime('%H:%M')}"
        base["vendas"] = vendas
        return _persistir_dados(base, f"Edita venda {reg_id}")
    return False


def excluir_venda_firebase(reg_id: str) -> bool:
    base = _ler_json()
    vendas = base.get("vendas") if isinstance(base.get("vendas"), dict) else {}
    if reg_id in vendas:
        del vendas[reg_id]
        base["vendas"] = vendas
        return _persistir_dados(base, f"Remove venda {reg_id}")
    return False


def salvar_meta_firebase(ano_mes: str, usuario: str, meta: float) -> bool:
    chave = f"{ano_mes}_{usuario}"
    base = _ler_json()
    metas = base.get("metas") if isinstance(base.get("metas"), dict) else {}
    metas[chave] = {
        "ano_mes": ano_mes,
        "usuario": usuario,
        "meta": float(meta),
    }
    base["metas"] = metas
    return _persistir_dados(base, f"Salva meta {chave}")
