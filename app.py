import calendar
from datetime import date
import io
import os
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
import calendar
from datetime import date
import io
import os
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from firebase_db import (
    CAMINHO_JSON,
    NOMES_MESES,
    USUARIOS,
    agora_brasil,
    calcular_comissao,
    carregar_dados_firebase,
    editar_venda_firebase,
    enviar_json_github,
    excluir_venda_firebase,
    formatar_brl,
    registrar_venda_rapida,
    salvar_folgas_firebase,
    salvar_meta_firebase,
    status_sync_github_configurado,
)
from styles import aplicar_estilo_avancado


def obter_caminho_logo() -> str | None:
    for nome_arquivo in ["logo.png", "Analista de Dados em Ação.png"]:
        if os.path.exists(nome_arquivo):
            return nome_arquivo
    return None


def proximo_ano_mes(ano: int, mes: int) -> str:
    if mes == 12:
        return f"{ano + 1:04d}-01"
    return f"{ano:04d}-{mes + 1:02d}"


def numero_semana_apos_domingo(d: date) -> int:
    """
    Conta semanas dentro do mês fechando todo domingo (weekday == 6) e iniciando
    uma nova semana sempre na segunda-feira seguinte (após o domingo).
    """
    domingos_anteriores = sum(
        1
        for dia_num in range(1, d.day)
        if date(d.year, d.month, dia_num).weekday() == 6
    )
    return domingos_anteriores + 1


def peso_dia_expediente(d: date, bloqueadas: set[str], peso_sabado: float = 0.5) -> float:
    """
    Retorna o peso de expediente do dia:
    - Domingo (weekday == 6) ou dia sem expediente bloqueado: 0.0
    - Sábado (weekday == 5): peso_sabado (padrão 0.5 = meio expediente)
    - Seg–Sex: 1.0 (dia integral)
    """
    if d.weekday() == 6 or d.strftime("%Y-%m-%d") in bloqueadas:
        return 0.0
    if d.weekday() == 5:
        return peso_sabado
    return 1.0


def calcular_calendario_comercial(
    ano: int,
    mes: int,
    hoje: date,
    datas_sem_expediente_str: list[str],
    peso_sabado: float = 0.5,
) -> dict:
    """
    Calcula dias úteis ponderados por expediente (sábado com peso configurável,
    padrão 0,5) e redistribuição dinâmica da meta restante.
    """
    num_dias = calendar.monthrange(ano, mes)[1]
    todas_datas = [date(ano, mes, d) for d in range(1, num_dias + 1)]
    bloqueadas = set(datas_sem_expediente_str)

    dias_uteis = [
        d for d in todas_datas
        if d.weekday() < 6 and d.strftime("%Y-%m-%d") not in bloqueadas
    ]

    total_uteis = len(dias_uteis)
    peso_total_mes = sum(peso_dia_expediente(d, bloqueadas, peso_sabado) for d in dias_uteis)
    peso_hoje = peso_dia_expediente(hoje, bloqueadas, peso_sabado) if (hoje.year == ano and hoje.month == mes) else 1.0

    ym_sel = f"{ano:04d}-{mes:02d}"
    ym_hoje = hoje.strftime("%Y-%m")

    if ym_sel < ym_hoje:
        passados = total_uteis
        restantes = 0
        peso_passado = peso_total_mes
        peso_restante = 0.0
    elif ym_sel > ym_hoje:
        passados = 0
        restantes = total_uteis
        peso_passado = 0.0
        peso_restante = peso_total_mes
    else:
        passados = max(1, len([d for d in dias_uteis if d <= hoje]))
        restantes = len([d for d in dias_uteis if d >= hoje])
        peso_passado = max(
            peso_sabado if peso_sabado > 0 else 0.5,
            sum(peso_dia_expediente(d, bloqueadas, peso_sabado) for d in dias_uteis if d <= hoje),
        )
        peso_restante = sum(peso_dia_expediente(d, bloqueadas, peso_sabado) for d in dias_uteis if d >= hoje)

    qtd_bloqueadas = len([
        d for d in todas_datas
        if d.weekday() < 6 and d.strftime("%Y-%m-%d") in bloqueadas
    ])
    qtd_sabados = len([
        d for d in todas_datas
        if d.weekday() == 5 and d.strftime("%Y-%m-%d") not in bloqueadas
    ])

    label_sab = f"Sáb={peso_sabado:g}x" if peso_sabado != 1.0 else "Sáb=1x"
    nota_regra = f"Seg–Sáb ({label_sab}, {qtd_sabados} sáb, {qtd_bloqueadas} folga(s))"

    return {
        "todas_datas": todas_datas,
        "dias_uteis": dias_uteis,
        "bloqueadas": bloqueadas,
        "total_uteis": total_uteis,
        "passados": passados,
        "restantes": restantes,
        "peso_total_mes": peso_total_mes,
        "peso_passado": peso_passado,
        "peso_restante": peso_restante,
        "peso_hoje": peso_hoje,
        "nota_regra": nota_regra,
    }


CAMINHO_LOGO = obter_caminho_logo()

st.set_page_config(
    page_title="Gestão de Vendas & Comissões",
    page_icon=CAMINHO_LOGO if CAMINHO_LOGO else "📈",
    layout="wide",
)

aplicar_estilo_avancado()


if "usuario_logado" not in st.session_state:
    params = st.query_params
    if "user" in params and params["user"] == "guiadm":
        st.session_state["usuario_logado"] = "guiadm"

if "editando_venda_id" not in st.session_state:
    st.session_state["editando_venda_id"] = None


def tela_login():
    st.markdown("<br>", unsafe_allow_html=True)
    col1, col2, col3 = st.columns([1, 1.15, 1])
    with col2:
        if CAMINHO_LOGO:
            c_img1, c_img2, c_img3 = st.columns([1, 1.3, 1])
            with c_img2:
                st.image(CAMINHO_LOGO, use_container_width=True)

        st.markdown(
            """
            <div style="text-align:center; margin-bottom: 14px;">
                <h2 style="margin:0; color:#f8fafc; font-weight:800;">🔐 Acesso ao Sistema</h2>
                <p style="color:#94a3b8; font-size:0.9rem; margin-top:4px;">
                    Painel Pessoal de Vendas, Metas e Comissões
                </p>
            </div>
            """,
            unsafe_allow_html=True,
        )

        with st.form("form_login"):
            login = st.text_input("Usuário", placeholder="Digite seu usuário").strip().lower()
            senha = st.text_input("Senha", type="password", placeholder="Digite sua senha")
            entrar = st.form_submit_button("Entrar no Painel", use_container_width=True)

            if entrar:
                if login == "guiadm" and login in USUARIOS and USUARIOS[login]["senha"] == senha:
                    st.session_state["usuario_logado"] = login
                    st.query_params["user"] = login
                    st.rerun()
                else:
                    st.error("Usuário ou senha incorretos.")


def app_principal():
    login = "guiadm"
    info_user = USUARIOS[login]

    agora = agora_brasil()
    hoje_date = agora.date()
    hoje_br = agora.strftime("%d/%m/%Y")
    mes_atual_str = agora.strftime("%Y-%m")
    mes_seguinte_str = proximo_ano_mes(hoje_date.year, hoje_date.month)

    dias_semana_pt = ["Segunda-feira", "Terça-feira", "Quarta-feira", "Quinta-feira", "Sexta-feira", "Sábado", "Domingo"]
    nome_dia_hoje = dias_semana_pt[hoje_date.weekday()]

    df_v, df_m, folgas_por_mes, _ = carregar_dados_firebase()
    sync_ativo = status_sync_github_configurado()

    # Filtra estritamente os dados do usuário guiadm para não somar registros de outros usuários
    df_v_pessoal = df_v[df_v["usuario"].astype(str).str.strip().str.lower() == login].copy()
    df_m_pessoal = df_m[df_m["usuario"].astype(str).str.strip().str.lower() == login].copy()

    meses_base = set(df_m_pessoal["ano_mes"].tolist() + df_v_pessoal["ano_mes"].tolist())
    meses_base.add(mes_atual_str)
    meses_base.add(mes_seguinte_str)
    meses_disponiveis = sorted(list(meses_base), reverse=True)

    with st.sidebar:
        if CAMINHO_LOGO:
            st.image(CAMINHO_LOGO, use_container_width=True)
            st.divider()

        st.markdown(f"### 👤 {info_user['nome']}")
        st.caption("Painel Pessoal • **guiadm**")

        if sync_ativo:
            st.success("🟢 Auto-sync GitHub ativo")
        else:
            st.info("🟡 Salvo no JSON local")

       if st.button("🔄 Atualizar Agora", use_container_width=True, key="btn_atualizar_agora"):
    st.rerun()

        st.divider()

        idx_padrao = (
            meses_disponiveis.index(mes_atual_str)
            if mes_atual_str in meses_disponiveis
            else 0
        )

        mes_selecionado = st.selectbox(
            "Mês em Análise:",
            options=meses_disponiveis,
            index=idx_padrao,
            format_func=lambda ym: f"{NOMES_MESES.get(ym.split('-')[1], ym)}/{ym.split('-')[0]}",
        )

        ano_sel, mes_sel_num = map(int, mes_selecionado.split("-"))
        ultimo_dia_mes = calendar.monthrange(ano_sel, mes_sel_num)[1]
        data_min_mes = date(ano_sel, mes_sel_num, 1)
        data_max_mes = date(ano_sel, mes_sel_num, ultimo_dia_mes)

        data_default_cal = (
            hoje_date
            if (hoje_date.year == ano_sel and hoje_date.month == mes_sel_num)
            else data_min_mes
        )

        if st.session_state.get("_ultimo_hoje_gerenciado") != hoje_date:
            st.session_state["_ultimo_hoje_gerenciado"] = hoje_date
            st.session_state["dia_gerenciado_input"] = data_default_cal

        st.divider()
        st.markdown("### 📆 Dia em Gerenciamento")
        dia_gerenciado = st.date_input(
            "Dia em gerenciamento",
            min_value=date(2026, 1, 1),
            max_value=hoje_date,
            key="dia_gerenciado_input",
            label_visibility="collapsed",
        )
        dia_ger_str = dia_gerenciado.strftime("%Y-%m-%d")
        dia_ger_br = dia_gerenciado.strftime("%d/%m/%Y")
        nome_dia_ger = dias_semana_pt[dia_gerenciado.weekday()]

        st.divider()
        st.markdown("### ⏱️ Peso do Sábado")
        peso_sabado = st.select_slider(
            "Expediente aos sábados:",
            options=[0.0, 0.25, 0.5, 0.75, 1.0],
            value=0.5,
            format_func=lambda v: f"{v:g} dia ({int(v*100)}%)",
        )

        st.divider()
        st.markdown("### 📅 Dias Sem Expediente")
        st.caption(f"Escolha a data em **{mes_selecionado}**:")

        folgas_atuais_mes = folgas_por_mes.get(mes_selecionado, [])
        dia_escolhido = st.date_input(
            "Calendário sem expediente",
            value=data_default_cal,
            min_value=data_min_mes,
            max_value=data_max_mes,
            key=f"cal_folga_{mes_selecionado}",
            label_visibility="collapsed",
        )

        dia_escolhido_str = dia_escolhido.strftime("%Y-%m-%d")

        col_add_f, col_rem_f = st.columns(2)
        with col_add_f:
            if st.button("➕ Bloquear", use_container_width=True, key="btn_add_folga"):
                if dia_escolhido_str not in folgas_atuais_mes:
                    novas_folgas = sorted(folgas_atuais_mes + [dia_escolhido_str])
                    if salvar_folgas_firebase(mes_selecionado, novas_folgas):
                        st.rerun()
        with col_rem_f:
            if st.button("✖️ Liberar", use_container_width=True, key="btn_rem_folga"):
                if dia_escolhido_str in folgas_atuais_mes:
                    novas_folgas = [d for d in folgas_atuais_mes if d != dia_escolhido_str]
                    if salvar_folgas_firebase(mes_selecionado, novas_folgas):
                        st.rerun()

        if folgas_atuais_mes:
            datas_formatadas = ", ".join(
                sorted([f"{d.split('-')[2]}/{d.split('-')[1]}" for d in folgas_atuais_mes])
            )
            st.caption(f"Sem expediente ({len(folgas_atuais_mes)}): **{datas_formatadas}**")
        else:
            st.caption("Nenhum dia sem expediente marcado.")

        st.divider()
        if st.button("🚪 Sair", use_container_width=True):
            del st.session_state["usuario_logado"]
            if "user" in st.query_params:
                del st.query_params["user"]
            st.rerun()

    df_v_filtrado = df_v_pessoal.copy()
    df_m_filtrado = df_m_pessoal.copy()
    nome_visao = "Guilherme"

    cal_info = calcular_calendario_comercial(
        ano_sel, mes_sel_num, hoje_date, folgas_atuais_mes, peso_sabado=peso_sabado
    )
    todas_datas_mes = cal_info["todas_datas"]
    bloqueadas_set = cal_info["bloqueadas"]
    dias_uteis_mes = cal_info["total_uteis"]
    dias_uteis_passados = cal_info["passados"]
    dias_uteis_restantes = cal_info["restantes"]
    peso_total_mes = cal_info["peso_total_mes"]
    peso_passado = cal_info["peso_passado"]
    peso_restante = cal_info["peso_restante"]
    peso_hoje = cal_info["peso_hoje"]
    nota_regra = cal_info["nota_regra"]

    col_ban_esq, col_ban_dir = st.columns([1.45, 1], vertical_alignment="center")

    with col_ban_esq:
        c_logo, c_txt = st.columns([0.17, 0.83], vertical_alignment="center")
        with c_logo:
            if CAMINHO_LOGO:
                st.image(CAMINHO_LOGO, use_container_width=True)
        with c_txt:
            status_badge = "🟢 JSON + AUTO-SYNC GITHUB" if sync_ativo else "🟡 JSON LOCAL"
            st.markdown(
                f"""
                <div class="top-banner" style="margin-bottom:0;">
                    <div>
                        <span class="badge-live">{status_badge} • Hoje: {nome_dia_hoje}, {hoje_br}</span>
                        <span class="badge-workdays">🗓️ {dias_uteis_passados}/{dias_uteis_mes} dias úteis ({dias_uteis_restantes} restantes)</span>
                    </div>
                    <div class="welcome-title">👋 Bem vindo, {info_user['nome']}</div>
                    <div class="welcome-sub">Painel: <b>{nome_visao}</b> • Dia Gerenciado: <b>{dia_ger_br}</b> • {nota_regra}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

    with col_ban_dir:
        st.markdown('<div class="quick-add-box">', unsafe_allow_html=True)
        st.markdown(
            f"""
            <div style="font-size:0.86rem; font-weight:800; color:#f8fafc; margin-bottom:6px;">
                ⚡ Lançamento em {dia_ger_br} (Apenas Valor)
            </div>
            """,
            unsafe_allow_html=True,
        )
        with st.form("form_venda_rapida", clear_on_submit=True):
            c_val, c_btn = st.columns([1.45, 1], vertical_alignment="bottom")
            valor_rapido = c_val.number_input(
                "Valor da Venda (R$)",
                min_value=0.01,
                value=None,
                step=50.0,
                format="%.2f",
                placeholder="Digite o valor (Ex: 450,00)",
                label_visibility="collapsed",
            )
            enviado = c_btn.form_submit_button("➕ Registrar", use_container_width=True)

            if enviado:
                if valor_rapido and valor_rapido > 0:
                    if registrar_venda_rapida(login, float(valor_rapido), data_ref=dia_ger_str):
                        st.rerun()
                    else:
                        st.error("Erro ao salvar no arquivo JSON.")
                else:
                    st.warning("Digite o valor da venda.")
        st.markdown("</div>", unsafe_allow_html=True)

    st.markdown("<br>", unsafe_allow_html=True)

    df_mes_atual = df_v_filtrado[df_v_filtrado["ano_mes"] == mes_selecionado].copy()
    if not df_mes_atual.empty:
        df_mes_atual["NumSemana"] = df_mes_atual["data"].dt.date.map(numero_semana_apos_domingo)
        df_mes_atual["Semana"] = df_mes_atual["NumSemana"].map(lambda s: f"Semana {s}")

    df_dia_ger = df_v_filtrado[df_v_filtrado["data_str"] == dia_ger_str].copy()
    total_dia_ger = df_dia_ger["valor"].sum() if not df_dia_ger.empty else 0.0
    qtd_dia_ger = len(df_dia_ger)
    ticket_dia_ger = (total_dia_ger / qtd_dia_ger) if qtd_dia_ger > 0 else 0.0

    vendido_mes = df_mes_atual["valor"].sum() if not df_mes_atual.empty else 0.0
    meta_mes = df_m_filtrado[df_m_filtrado["ano_mes"] == mes_selecionado]["meta"].sum()
    com_base, com_bonus, com_total = calcular_comissao(vendido_mes, meta_mes)
    falta_meta = max(0.0, meta_mes - vendido_mes)
    excedente_meta = max(0.0, vendido_mes - meta_mes)
    pct_meta = (vendido_mes / meta_mes * 100) if meta_mes > 0 else 0.0

    valor_por_peso_restante = (falta_meta / peso_restante) if (falta_meta > 0 and peso_restante > 0) else 0.0
    ritmo_necessario = valor_por_peso_restante * peso_hoje
    ritmo_dia_cheio = valor_por_peso_restante

    saldo_dia_vs_meta = total_dia_ger - ritmo_necessario
    peso_apos_hoje = max(0.0, peso_restante - peso_hoje)
    nova_media_apos_hoje = (
        max(0.0, falta_meta - total_dia_ger) / peso_apos_hoje
        if peso_apos_hoje > 0
        else 0.0
    )
    delta_proximo_dia = nova_media_apos_hoje - ritmo_dia_cheio

    semana_ref_num = (
        numero_semana_apos_domingo(dia_gerenciado)
        if (dia_gerenciado.year == ano_sel and dia_gerenciado.month == mes_sel_num)
        else (
            numero_semana_apos_domingo(hoje_date)
            if (hoje_date.year == ano_sel and hoje_date.month == mes_sel_num)
            else 1
        )
    )
    valor_ponto_mensal = (meta_mes / peso_total_mes) if peso_total_mes > 0 else 0.0

    semanas_do_mes = sorted(
        list({numero_semana_apos_domingo(d) for d in todas_datas_mes})
    )
    pesos_por_semana = {
        s_num: sum(
            peso_dia_expediente(d, bloqueadas_set, peso_sabado)
            for d in todas_datas_mes
            if numero_semana_apos_domingo(d) == s_num
        )
        for s_num in semanas_do_mes
    }
    vendas_por_semana = {
        s_num: (
            float(df_mes_atual[df_mes_atual["NumSemana"] == s_num]["valor"].sum())
            if not df_mes_atual.empty
            else 0.0
        )
        for s_num in semanas_do_mes
    }

    metas_dinamicas_semana = {}
    saldo_acumulado_redistribuir = 0.0
    ym_sel = f"{ano_sel:04d}-{mes_sel_num:02d}"
    ym_hoje = hoje_date.strftime("%Y-%m")

    for idx_s, s_num in enumerate(semanas_do_mes):
        peso_s = pesos_por_semana[s_num]
        meta_base_s = valor_ponto_mensal * peso_s
        vendido_s = vendas_por_semana[s_num]

        dias_s = [d for d in todas_datas_mes if numero_semana_apos_domingo(d) == s_num]
        semana_ja_fechada = (
            all(d < hoje_date for d in dias_s)
            if ym_sel == ym_hoje
            else (ym_sel < ym_hoje)
        )

        if idx_s == 0:
            meta_s = meta_base_s
        else:
            peso_restante_semanas = sum(pesos_por_semana[k] for k in semanas_do_mes[idx_s:])
            ajuste_s = (
                (saldo_acumulado_redistribuir * (peso_s / peso_restante_semanas))
                if peso_restante_semanas > 0
                else 0.0
            )
            meta_s = max(0.0, meta_base_s + ajuste_s)

        metas_dinamicas_semana[s_num] = meta_s

        if semana_ja_fechada:
            saldo_acumulado_redistribuir += (meta_s - vendido_s)

    peso_semana_mes = pesos_por_semana.get(semana_ref_num, 0.0)
    meta_semana_dinamica = metas_dinamicas_semana.get(
        semana_ref_num, valor_ponto_mensal * peso_semana_mes
    )
    vendido_semana_ref = vendas_por_semana.get(semana_ref_num, 0.0)
    falta_semana_ref = max(0.0, meta_semana_dinamica - vendido_semana_ref)
    pct_semana_ref = (
        (vendido_semana_ref / meta_semana_dinamica * 100)
        if meta_semana_dinamica > 0
        else (100.0 if vendido_semana_ref > 0 else 0.0)
    )

    media_util_atual = (vendido_mes / peso_passado) if peso_passado > 0 else 0.0
    projecao_mes = (
        vendido_mes + (media_util_atual * peso_restante)
        if mes_selecionado == mes_atual_str
        else vendido_mes
    )
    pct_dia_vs_meta_dia = (
        (total_dia_ger / ritmo_necessario * 100)
        if ritmo_necessario > 0
        else (100.0 if total_dia_ger > 0 else 0.0)
    )

    total_ano_2026 = df_v_filtrado["valor"].sum()
    todos_meses_base = sorted(list(set(df_m_pessoal["ano_mes"].tolist() + [mes_atual_str, mes_seguinte_str])))
    comissao_ano_2026 = 0.0
    for ym_item in todos_meses_base:
        v_item = df_v_filtrado[df_v_filtrado["ano_mes"] == ym_item]["valor"].sum()
        m_item = df_m_filtrado[df_m_filtrado["ano_mes"] == ym_item]["meta"].sum()
        _, _, c_item = calcular_comissao(v_item, m_item)
        comissao_ano_2026 += c_item

    st.markdown(f'<div class="section-header">🔥 Operação do Dia — {nome_dia_ger}, {dia_ger_br}</div>', unsafe_allow_html=True)

    col_hoje_kpis, col_hoje_lista = st.columns([1.2, 1.3], gap="medium")

    with col_hoje_kpis:
        hk1, hk2 = st.columns(2)
        with hk1:
            st.markdown(
                f"""
                <div class="kpi-card kpi-accent-green">
                    <div class="kpi-label">Vendido em {dia_ger_br}</div>
                    <div class="kpi-value">{formatar_brl(total_dia_ger)}</div>
                    <div class="kpi-delta"><span class="delta-pos">{qtd_dia_ger} entrada(s)</span> • Ticket: {formatar_brl(ticket_dia_ger)}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        with hk2:
            if falta_meta > 0 and peso_restante > 0:
                if peso_hoje != 1.0:
                    sub_ritmo = f"Dia cheio: {formatar_brl(ritmo_dia_cheio)} • Restam <span class='delta-warn'>{peso_restante:g} pts</span>"
                else:
                    sub_ritmo = f"Redistribuída • Restam <span class='delta-warn'>{peso_restante:g} pts</span>"
                st.markdown(
                    f"""
                    <div class="kpi-card kpi-accent-amber">
                        <div class="kpi-label">Meta Ajustada Hoje ({peso_hoje:g}x)</div>
                        <div class="kpi-value">{formatar_brl(ritmo_necessario)}</div>
                        <div class="kpi-delta">{sub_ritmo}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
            else:
                st.markdown(
                    f"""
                    <div class="kpi-card kpi-accent-green">
                        <div class="kpi-label">Meta Mensal</div>
                        <div class="kpi-value">Concluída! 🏆</div>
                        <div class="kpi-delta">Excedente: <span class="delta-pos">+{formatar_brl(excedente_meta)}</span></div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

        st.markdown("<div style='height:10px;'></div>", unsafe_allow_html=True)

        hk3, hk4 = st.columns(2)
        with hk3:
            st.markdown(
                f"""
                <div class="kpi-card kpi-accent-blue">
                    <div class="kpi-label">Média / Dia Cheio</div>
                    <div class="kpi-value">{formatar_brl(media_util_atual)}</div>
                    <div class="kpi-delta">Base: <b>{peso_passado:g} pts</b> ({dias_uteis_passados} dias)</div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        with hk4:
            _, _, com_proj = calcular_comissao(projecao_mes, meta_mes)
            st.markdown(
                f"""
                <div class="kpi-card kpi-accent-purple">
                    <div class="kpi-label">Projeção Fechamento</div>
                    <div class="kpi-value">{formatar_brl(projecao_mes)}</div>
                    <div class="kpi-delta">Comissão proj.: <span class="delta-pos">{formatar_brl(com_proj)}</span></div>
                </div>
                """,
                unsafe_allow_html=True,
            )

        if ritmo_necessario > 0:
            if saldo_dia_vs_meta >= 0:
                status_dia_txt = f"🟢 Sobrou no Dia: <b>+{formatar_brl(saldo_dia_vs_meta)}</b>"
                impacto_txt = (
                    f"Alivia próx. dias em <b>-{formatar_brl(abs(delta_proximo_dia))}/dia cheio</b>"
                    if peso_apos_hoje > 0
                    else "Último dia ponderado do mês"
                )
            else:
                status_dia_txt = f"🔴 Faltou no Dia: <b>-{formatar_brl(abs(saldo_dia_vs_meta))}</b>"
                impacto_txt = (
                    f"Puxa próx. dias em <b>+{formatar_brl(abs(delta_proximo_dia))}/dia cheio</b>"
                    if peso_apos_hoje > 0
                    else "Sem dias restantes no mês"
                )
        else:
            status_dia_txt = f"🟢 Dia com Meta Concluída: <b>{formatar_brl(total_dia_ger)}</b>"
            impacto_txt = "Meta mensal já batida"

        larg_dia = min(pct_dia_vs_meta_dia, 100.0)
        st.markdown(
            f"""
            <div class="prog-container">
                <div style="display:flex; justify-content:space-between; font-size:0.82rem; color:#cbd5e1; gap:8px; flex-wrap:wrap;">
                    <span>{status_dia_txt} ({pct_dia_vs_meta_dia:.1f}%)</span>
                    <span style="color:#94a3b8;">{impacto_txt}</span>
                </div>
                <div class="prog-wrap">
                    <div class="prog-fill-day" style="width: {larg_dia:.1f}%;"></div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        st.markdown("<div style='height:8px;'></div>", unsafe_allow_html=True)
        semana_sub = (
            f"Faltam <span class='delta-warn'>{formatar_brl(falta_semana_ref)}</span>"
            if falta_semana_ref > 0
            else "<span class='delta-pos'>Meta da semana batida! ✅</span>"
        )
        st.markdown(
            f"""
            <div class="kpi-card kpi-accent-amber" style="padding: 12px 16px;">
                <div style="display:flex; justify-content:space-between; align-items:baseline; gap:8px; flex-wrap:wrap;">
                    <span class="kpi-label">📅 Meta Semana {semana_ref_num} (Dinâmica • Fecha no Dom)</span>
                    <span style="font-size:0.8rem; color:#cbd5e1;"><b>{pct_semana_ref:.1f}%</b> ({peso_semana_mes:g} pts úteis)</span>
                </div>
                <div style="font-size:1.05rem; font-weight:800; color:#f8fafc; margin-top:2px;">
                    {formatar_brl(vendido_semana_ref)} <span style="font-size:0.82rem; font-weight:500; color:#94a3b8;">/ meta {formatar_brl(meta_semana_dinamica)}</span>
                </div>
                <div class="kpi-delta" style="margin-top:4px;">{semana_sub}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with col_hoje_lista:
        st.markdown(
            f"""
            <div style="background: rgba(15, 23, 42, 0.78); border: 1px solid rgba(255,255,255,0.08); border-radius: 16px; padding: 16px 18px; height: 100%;">
                <div style="font-size:0.88rem; font-weight:800; color:#f1f5f9; margin-bottom:10px;">
                    🧾 Entradas Registradas em {dia_ger_br}
                </div>
            """,
            unsafe_allow_html=True,
        )
        if df_dia_ger.empty:
            st.info(f"Nenhuma venda registrada em {dia_ger_br}. Digite apenas o valor lá no topo para lançar.")
        else:
            df_dia_ord = df_dia_ger.iloc[::-1].copy()
            for _, row in df_dia_ord.iterrows():
                vend_nome = USUARIOS.get(row["usuario"], {}).get("nome", "Guilherme")
                hora_txt = row.get("hora", "--:--")
                reg_id = row["id"]
                c_item_info, c_item_edit, c_item_del = st.columns([0.74, 0.13, 0.13], vertical_alignment="center")
                with c_item_info:
                    st.markdown(
                        f"""
                        <div class="sale-row">
                            <div>
                                <div class="sale-val">{formatar_brl(row['valor'])}</div>
                                <div class="sale-meta">👤 {vend_nome} • 🕒 {hora_txt} • {row['observacao']}</div>
                            </div>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )
                with c_item_edit:
                    if st.button("✏️", key=f"edit_dia_{reg_id}", help="Editar valor desta entrada"):
                        st.session_state["editando_venda_id"] = (
                            None if st.session_state.get("editando_venda_id") == reg_id else reg_id
                        )
                        st.rerun()
                with c_item_del:
                    if st.button("🗑️", key=f"del_dia_{reg_id}", help="Apagar este lançamento"):
                        if excluir_venda_firebase(reg_id):
                            if st.session_state.get("editando_venda_id") == reg_id:
                                st.session_state["editando_venda_id"] = None
                            st.rerun()

                if st.session_state.get("editando_venda_id") == reg_id:
                    with st.form(f"form_edit_venda_{reg_id}"):
                        c_nv, c_ok, c_cc = st.columns([1.4, 0.6, 0.6], vertical_alignment="bottom")
                        novo_val = c_nv.number_input(
                            "Novo valor (R$)",
                            min_value=0.0,
                            value=float(row["valor"]),
                            step=50.0,
                            format="%.2f",
                            key=f"input_edit_val_{reg_id}",
                        )
                        salvar_ed = c_ok.form_submit_button("💾 Salvar", use_container_width=True)
                        cancel_ed = c_cc.form_submit_button("✖", use_container_width=True)

                        if salvar_ed:
                            if editar_venda_firebase(reg_id, float(novo_val)):
                                st.session_state["editando_venda_id"] = None
                                st.rerun()
                            else:
                                st.error("Erro ao atualizar valor.")
                        if cancel_ed:
                            st.session_state["editando_venda_id"] = None
                            st.rerun()

        st.markdown("</div>", unsafe_allow_html=True)

    st.divider()

    st.markdown(f'<div class="section-header">📊 Fechamento do Mês ({mes_selecionado}) & Acumulado</div>', unsafe_allow_html=True)

    k1, k2, k3, k4 = st.columns(4)
    with k1:
        st.markdown(
            f"""
            <div class="kpi-card kpi-accent-blue">
                <div class="kpi-label">Faturamento no Mês</div>
                <div class="kpi-value">{formatar_brl(vendido_mes)}</div>
                <div class="kpi-delta"><span class="delta-pos">{pct_meta:.1f}%</span> da meta atingida</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with k2:
        if excedente_meta > 0:
            sub_meta = f'<span class="delta-pos">Superou em {formatar_brl(excedente_meta)} 🚀</span>'
        else:
            sub_meta = f'Falta <span class="delta-warn">{formatar_brl(falta_meta)}</span>'
        st.markdown(
            f"""
            <div class="kpi-card kpi-accent-amber">
                <div class="kpi-label">Meta Mensal</div>
                <div class="kpi-value">{formatar_brl(meta_mes)}</div>
                <div class="kpi-delta">{sub_meta}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with k3:
        st.markdown(
            f"""
            <div class="kpi-card kpi-accent-green">
                <div class="kpi-label">Comissão Total (Mês)</div>
                <div class="kpi-value">{formatar_brl(com_total)}</div>
                <div class="kpi-delta">0,15%: {formatar_brl(com_base)} | +0,5%: {formatar_brl(com_bonus)}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with k4:
        st.markdown(
            f"""
            <div class="kpi-card kpi-accent-red">
                <div class="kpi-label">Acumulado Geral</div>
                <div class="kpi-value">{formatar_brl(total_ano_2026)}</div>
                <div class="kpi-delta">Comissões acum.: <span class="delta-pos">{formatar_brl(comissao_ano_2026)}</span></div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    st.markdown("<br>", unsafe_allow_html=True)

    resumo_mensal = []
    for ym in todos_meses_base:
        v_m = df_v_filtrado[df_v_filtrado["ano_mes"] == ym]["valor"].sum()
        m_m = df_m_filtrado[df_m_filtrado["ano_mes"] == ym]["meta"].sum()
        _, _, c_m = calcular_comissao(v_m, m_m)
        mes_label = f"{NOMES_MESES.get(ym.split('-')[1], ym)}/{ym.split('-')[0][2:]}"
        resumo_mensal.append(
            {
                "ano_mes": ym,
                "Mês": mes_label,
                "Realizado": v_m,
                "Meta": m_m,
                "Comissão": c_m,
                "Bateu": v_m >= m_m and m_m > 0,
            }
        )
    df_resumo = pd.DataFrame(resumo_mensal)

    col_g_gauge, col_g_mensal = st.columns([1.05, 1.55], gap="medium")

    with col_g_gauge:
        st.markdown('<div class="section-header">🎯 Velocímetro da Meta</div>', unsafe_allow_html=True)
        fig_gauge = go.Figure(
            go.Indicator(
                mode="gauge+number+delta",
                value=pct_meta,
                number={"suffix": "%", "font": {"size": 28, "color": "#f8fafc"}},
                delta={"reference": 100.0, "increasing": {"color": "#10b981"}, "decreasing": {"color": "#f43f5e"}},
                gauge={
                    "axis": {"range": [0, max(130, pct_meta + 10)], "tickcolor": "#94a3b8"},
                    "bar": {"color": "#10b981" if pct_meta >= 100 else "#e11d48"},
                    "bgcolor": "rgba(15,23,42,0.6)",
                    "steps": [
                        {"range": [0, 70], "color": "rgba(225, 29, 72, 0.18)"},
                        {"range": [70, 100], "color": "rgba(245, 158, 11, 0.22)"},
                        {"range": [100, max(130, pct_meta + 10)], "color": "rgba(16, 185, 129, 0.25)"},
                    ],
                    "threshold": {
                        "line": {"color": "#fbbf24", "width": 4},
                        "thickness": 0.8,
                        "value": 100,
                    },
                },
            )
        )
        fig_gauge.update_layout(
            height=300,
            margin=dict(l=15, r=15, t=30, b=10),
            paper_bgcolor="rgba(0,0,0,0)",
            font=dict(color="#e2e8f0"),
        )
        st.plotly_chart(fig_gauge, use_container_width=True)

    with col_g_mensal:
        st.markdown('<div class="section-header">📈 Evolução Mensal</div>', unsafe_allow_html=True)
        if not df_resumo.empty:
            cores_barras = ["#10b981" if b else "#e11d48" for b in df_resumo["Bateu"]]
            fig_mensal = go.Figure()
            fig_mensal.add_trace(
                go.Bar(
                    x=df_resumo["Mês"],
                    y=df_resumo["Realizado"],
                    name="Realizado (R$)",
                    marker_color=cores_barras,
                )
            )
            fig_mensal.add_trace(
                go.Scatter(
                    x=df_resumo["Mês"],
                    y=df_resumo["Meta"],
                    name="Meta (R$)",
                    mode="lines+markers",
                    line=dict(color="#f59e0b", width=3, dash="dash"),
                    marker=dict(size=6),
                )
            )
            fig_mensal.update_layout(
                height=300,
                margin=dict(l=10, r=10, t=20, b=10),
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(15,23,42,0.45)",
                font=dict(color="#e2e8f0"),
                hovermode="x unified",
                legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
            )
            st.plotly_chart(fig_mensal, use_container_width=True)

    st.markdown(f'<div class="section-header">📉 Linha Acumulada vs. Ritmo Esperado — {mes_selecionado}</div>', unsafe_allow_html=True)
    vendas_por_dia_map = (
        df_mes_atual.groupby("data_str")["valor"].sum().to_dict()
        if not df_mes_atual.empty
        else {}
    )
    acum_real = 0.0
    acum_ideal = 0.0
    linhas_curva = []
    for d_item in todas_datas_mes:
        d_str = d_item.strftime("%Y-%m-%d")
        v_dia = float(vendas_por_dia_map.get(d_str, 0.0))
        peso_d = peso_dia_expediente(d_item, bloqueadas_set, peso_sabado)
        acum_real += v_dia
        acum_ideal += valor_ponto_mensal * peso_d
        linhas_curva.append(
            {
                "Dia": d_item.strftime("%d/%m"),
                "Acumulado Real (R$)": acum_real if d_item <= hoje_date or mes_selecionado < mes_atual_str else None,
                "Ritmo Ideal (R$)": acum_ideal,
            }
        )
    df_curva = pd.DataFrame(linhas_curva)
    fig_curva = go.Figure()
    fig_curva.add_trace(
        go.Scatter(
            x=df_curva["Dia"],
            y=df_curva["Acumulado Real (R$)"],
            name="Acumulado Real (R$)",
            mode="lines+markers",
            line=dict(color="#10b981", width=3),
            marker=dict(size=5),
        )
    )
    fig_curva.add_trace(
        go.Scatter(
            x=df_curva["Dia"],
            y=df_curva["Ritmo Ideal (R$)"],
            name="Ritmo Ideal / Curva da Meta (R$)",
            mode="lines",
            line=dict(color="#f59e0b", width=2.5, dash="dash"),
        )
    )
    fig_curva.update_layout(
        height=280,
        margin=dict(l=10, r=10, t=20, b=10),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(15,23,42,0.45)",
        font=dict(color="#e2e8f0"),
        hovermode="x unified",
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
    )
    st.plotly_chart(fig_curva, use_container_width=True)

    col_g_dia, col_g_sem = st.columns([1.35, 1], gap="medium")

    with col_g_dia:
        st.markdown(f'<div class="section-header">📅 Evolução Diária — {mes_selecionado}</div>', unsafe_allow_html=True)
        df_diario = (
            df_mes_atual.groupby("data", as_index=False)["valor"]
            .sum()
            .sort_values("data")
        )
        if not df_diario.empty:
            df_diario["Dia"] = df_diario["data"].dt.strftime("%d/%m")
            fig_dia = px.bar(
                df_diario,
                x="Dia",
                y="valor",
                labels={"Dia": "Data", "valor": "Vendido (R$)"},
                color_discrete_sequence=["#3b82f6"],
            )
            if ritmo_dia_cheio > 0:
                fig_dia.add_hline(
                    y=ritmo_dia_cheio,
                    line_dash="dot",
                    line_color="#f59e0b",
                    annotation_text="Meta/Dia Cheio",
                    annotation_position="top left",
                )
            fig_dia.update_layout(
                height=280,
                margin=dict(l=10, r=10, t=20, b=10),
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(15,23,42,0.45)",
                font=dict(color="#e2e8f0"),
            )
            st.plotly_chart(fig_dia, use_container_width=True)
        else:
            st.info("Nenhum lançamento neste mês ainda.")

    with col_g_sem:
        st.markdown(f'<div class="section-header">📊 Ritmo por Semana — {mes_selecionado}</div>', unsafe_allow_html=True)
        if not df_mes_atual.empty:
            df_semanal = (
                df_mes_atual.groupby(["NumSemana", "Semana"], as_index=False)["valor"]
                .sum()
                .sort_values("NumSemana")
            )
            fig_sem = px.bar(
                df_semanal,
                x="Semana",
                y="valor",
                text_auto=".2s",
                labels={"Semana": "Semana do Mês", "valor": "Total (R$)"},
                color_discrete_sequence=["#a855f7"],
            )
            fig_sem.update_layout(
                height=280,
                margin=dict(l=10, r=10, t=20, b=10),
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(15,23,42,0.45)",
                font=dict(color="#e2e8f0"),
            )
            st.plotly_chart(fig_sem, use_container_width=True)
        else:
            st.info("Sem dados semanais para este mês.")

    st.markdown(f'<div class="section-header">🗓️ Desempenho por Dia da Semana (Seg a Sáb) — {mes_selecionado}</div>', unsafe_allow_html=True)
    nomes_curtos_seg_sab = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb"]
    if not df_mes_atual.empty:
        df_seg_sab = df_mes_atual[df_mes_atual["data"].dt.weekday < 6].copy()
        df_seg_sab["wd"] = df_seg_sab["data"].dt.weekday
        tot_por_wd = df_seg_sab.groupby("wd")["valor"].sum().to_dict()
        linhas_wd = [
            {
                "Dia da Semana": nomes_curtos_seg_sab[idx],
                "Total Vendido (R$)": float(tot_por_wd.get(idx, 0.0)),
            }
            for idx in range(6)
        ]
        df_wd_plot = pd.DataFrame(linhas_wd)
        fig_wd = px.bar(
            df_wd_plot,
            x="Dia da Semana",
            y="Total Vendido (R$)",
            text_auto=".2s",
            color_discrete_sequence=["#06b6d4"],
        )
        fig_wd.update_layout(
            height=260,
            margin=dict(l=10, r=10, t=20, b=10),
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(15,23,42,0.45)",
            font=dict(color="#e2e8f0"),
        )
        st.plotly_chart(fig_wd, use_container_width=True)
    else:
        st.info("Sem dados por dia da semana para este mês.")

    st.divider()
    col_hist, col_gestao = st.columns([1.45, 1.05], gap="medium")

    with col_hist:
        st.markdown('<div class="section-header">📋 Histórico Completo de Lançamentos</div>', unsafe_allow_html=True)
        df_exibir = df_v_filtrado.sort_values(["data", "hora"], ascending=[False, False]).copy()
        df_exibir["Data"] = df_exibir["data"].dt.strftime("%d/%m/%Y")
        df_exibir["Hora"] = df_exibir["hora"]
        df_exibir["Usuário"] = df_exibir["usuario"].map(lambda u: USUARIOS.get(u, {}).get("nome", "Guilherme"))
        df_exibir["Valor (R$)"] = df_exibir["valor"]
        df_exibir["Observação"] = df_exibir["observacao"]

        st.dataframe(
            df_exibir[["Data", "Hora", "Usuário", "Valor (R$)", "Observação"]],
            use_container_width=True,
            hide_index=True,
            height=270,
        )

        buffer = io.BytesIO()
        with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
            df_exibir[["Data", "Hora", "Usuário", "Valor (R$)", "Observação"]].to_excel(
                writer, index=False, sheet_name="Lancamentos"
            )
            if not df_resumo.empty:
                df_resumo[["Mês", "Realizado", "Meta", "Comissão"]].to_excel(
                    writer, index=False, sheet_name="Resumo_Mensal"
                )

        st.download_button(
            label="📥 Exportar Relatório Completo (.xlsx)",
            data=buffer.getvalue(),
            file_name=f"relatorio_vendas_{agora.strftime('%Y%m%d')}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True,
        )

        c_dl_json, c_sync_gh = st.columns(2)
        with c_dl_json:
            if os.path.exists(CAMINHO_JSON):
                with open(CAMINHO_JSON, "r", encoding="utf-8") as f_json:
                    conteudo_json = f_json.read()
                st.download_button(
                    label="💾 Baixar JSON",
                    data=conteudo_json,
                    file_name=CAMINHO_JSON,
                    mime="application/json",
                    use_container_width=True,
                )
        with c_sync_gh:
            if st.button("☁️ Enviar ao GitHub", use_container_width=True):
                ok_s, msg_s = enviar_json_github("Sincronização manual de vendas")
                if ok_s:
                    st.success(msg_s)
                else:
                    st.warning(msg_s)

    with col_gestao:
        st.markdown('<div class="section-header">🧮 Simulador & Configurações</div>', unsafe_allow_html=True)

        with st.expander("💰 Simulador Rápido de Comissão", expanded=True):
            alvo_padrao = float(max(vendido_mes, meta_mes, 150000.0))
            valor_simulado = st.slider(
                "Simular fechamento do mês em (R$):",
                min_value=50000.0,
                max_value=300000.0,
                value=min(300000.0, alvo_padrao),
                step=2500.0,
            )
            s_base, s_bonus, s_tot = calcular_comissao(valor_simulado, meta_mes)
            st.markdown(
                f"""
                <div style="font-size:0.88rem; color:#cbd5e1; line-height:1.6;">
                    • Comissão Base (0,15%): <b>{formatar_brl(s_base)}</b><br>
                    • Bônus Acima da Meta (0,5%): <b style="color:#34d399;">{formatar_brl(s_bonus)}</b><br>
                    • <b>Total a Receber: <span style="color:#fbbf24; font-size:1.05rem;">{formatar_brl(s_tot)}</span></b>
                </div>
                """,
                unsafe_allow_html=True,
            )

        with st.expander("🎯 Configurar Metas Mensais"):
            with st.form("form_editar_meta"):
                mes_edit = st.selectbox(
                    "Mês:",
                    options=meses_disponiveis,
                    index=meses_disponiveis.index(mes_selecionado) if mes_selecionado in meses_disponiveis else 0,
                    format_func=lambda ym: f"{NOMES_MESES.get(ym.split('-')[1], ym)}/{ym.split('-')[0]}",
                )
                valor_atual_meta = df_m_pessoal[
                    df_m_pessoal["ano_mes"] == mes_edit
                ]["meta"].sum()
                nova_meta = st.number_input(
                    "Nova Meta (R$):",
                    min_value=0.0,
                    value=float(valor_atual_meta),
                    step=5000.0,
                    format="%.2f",
                )
                if st.form_submit_button("Salvar Meta", use_container_width=True):
                    if salvar_meta_firebase(mes_edit, "guiadm", nova_meta):
                        st.success(f"Meta de {mes_edit} atualizada!")
                        st.rerun()

        if not df_exibir.empty:
            with st.expander("🗑️ Excluir Lançamento Antigo"):
                opcoes_del = {
                    row["id"]: f"{row['Data']} ({row['Hora']}) — {formatar_brl(row['valor'])}"
                    for _, row in df_exibir.iterrows()
                }
                id_para_excluir = st.selectbox(
                    "Registro:",
                    options=list(opcoes_del.keys()),
                    format_func=lambda k: opcoes_del[k],
                )
                if st.button("Apagar Registro", use_container_width=True):
                    if excluir_venda_firebase(id_para_excluir):
                        st.success("Registro removido!")
                        st.rerun()


if "usuario_logado" not in st.session_state:
    tela_login()
else:
    app_principal()

from firebase_db import (
    CAMINHO_JSON,
    NOMES_MESES,
    USUARIOS,
    agora_brasil,
    calcular_comissao,
    carregar_dados_firebase,
    editar_venda_firebase,
    enviar_json_github,
    excluir_venda_firebase,
    formatar_brl,
    registrar_venda_rapida,
    salvar_folgas_firebase,
    salvar_meta_firebase,
    status_sync_github_configurado,
)
from styles import aplicar_estilo_avancado


def obter_caminho_logo() -> str | None:
    for nome_arquivo in ["logo.png", "Analista de Dados em Ação.png"]:
        if os.path.exists(nome_arquivo):
            return nome_arquivo
    return None


def proximo_ano_mes(ano: int, mes: int) -> str:
    if mes == 12:
        return f"{ano + 1:04d}-01"
    return f"{ano:04d}-{mes + 1:02d}"


def numero_semana_apos_domingo(d: date) -> int:
    """
    Conta semanas dentro do mês fechando todo domingo (weekday == 6) e iniciando
    uma nova semana sempre na segunda-feira seguinte (após o domingo).
    """
    domingos_anteriores = sum(
        1
        for dia_num in range(1, d.day)
        if date(d.year, d.month, dia_num).weekday() == 6
    )
    return domingos_anteriores + 1


def peso_dia_expediente(d: date, bloqueadas: set[str], peso_sabado: float = 0.5) -> float:
    """
    Retorna o peso de expediente do dia:
    - Domingo (weekday == 6) ou dia sem expediente bloqueado: 0.0
    - Sábado (weekday == 5): peso_sabado (padrão 0.5 = meio expediente)
    - Seg–Sex: 1.0 (dia integral)
    """
    if d.weekday() == 6 or d.strftime("%Y-%m-%d") in bloqueadas:
        return 0.0
    if d.weekday() == 5:
        return peso_sabado
    return 1.0


def calcular_calendario_comercial(
    ano: int,
    mes: int,
    hoje: date,
    datas_sem_expediente_str: list[str],
    peso_sabado: float = 0.5,
) -> dict:
    """
    Calcula dias úteis ponderados por expediente (sábado com peso configurável,
    padrão 0,5) e redistribuição dinâmica da meta restante.
    """
    num_dias = calendar.monthrange(ano, mes)[1]
    todas_datas = [date(ano, mes, d) for d in range(1, num_dias + 1)]
    bloqueadas = set(datas_sem_expediente_str)

    dias_uteis = [
        d for d in todas_datas
        if d.weekday() < 6 and d.strftime("%Y-%m-%d") not in bloqueadas
    ]

    total_uteis = len(dias_uteis)
    peso_total_mes = sum(peso_dia_expediente(d, bloqueadas, peso_sabado) for d in dias_uteis)
    peso_hoje = peso_dia_expediente(hoje, bloqueadas, peso_sabado) if (hoje.year == ano and hoje.month == mes) else 1.0

    ym_sel = f"{ano:04d}-{mes:02d}"
    ym_hoje = hoje.strftime("%Y-%m")

    if ym_sel < ym_hoje:
        passados = total_uteis
        restantes = 0
        peso_passado = peso_total_mes
        peso_restante = 0.0
    elif ym_sel > ym_hoje:
        passados = 0
        restantes = total_uteis
        peso_passado = 0.0
        peso_restante = peso_total_mes
    else:
        passados = max(1, len([d for d in dias_uteis if d <= hoje]))
        restantes = len([d for d in dias_uteis if d >= hoje])
        peso_passado = max(
            peso_sabado if peso_sabado > 0 else 0.5,
            sum(peso_dia_expediente(d, bloqueadas, peso_sabado) for d in dias_uteis if d <= hoje),
        )
        peso_restante = sum(peso_dia_expediente(d, bloqueadas, peso_sabado) for d in dias_uteis if d >= hoje)

    qtd_bloqueadas = len([
        d for d in todas_datas
        if d.weekday() < 6 and d.strftime("%Y-%m-%d") in bloqueadas
    ])
    qtd_sabados = len([
        d for d in todas_datas
        if d.weekday() == 5 and d.strftime("%Y-%m-%d") not in bloqueadas
    ])

    label_sab = f"Sáb={peso_sabado:g}x" if peso_sabado != 1.0 else "Sáb=1x"
    nota_regra = f"Seg–Sáb ({label_sab}, {qtd_sabados} sáb, {qtd_bloqueadas} folga(s))"

    return {
        "todas_datas": todas_datas,
        "dias_uteis": dias_uteis,
        "bloqueadas": bloqueadas,
        "total_uteis": total_uteis,
        "passados": passados,
        "restantes": restantes,
        "peso_total_mes": peso_total_mes,
        "peso_passado": peso_passado,
        "peso_restante": peso_restante,
        "peso_hoje": peso_hoje,
        "nota_regra": nota_regra,
    }


CAMINHO_LOGO = obter_caminho_logo()

st.set_page_config(
    page_title="Gestão de Vendas & Comissões",
    page_icon=CAMINHO_LOGO if CAMINHO_LOGO else "📈",
    layout="wide",
)

aplicar_estilo_avancado()


if "usuario_logado" not in st.session_state:
    params = st.query_params
    if "user" in params and params["user"] == "guiadm":
        st.session_state["usuario_logado"] = "guiadm"

if "editando_venda_id" not in st.session_state:
    st.session_state["editando_venda_id"] = None


def tela_login():
    st.markdown("<br>", unsafe_allow_html=True)
    col1, col2, col3 = st.columns([1, 1.15, 1])
    with col2:
        if CAMINHO_LOGO:
            c_img1, c_img2, c_img3 = st.columns([1, 1.3, 1])
            with c_img2:
                st.image(CAMINHO_LOGO, use_container_width=True)

        st.markdown(
            """
            <div style="text-align:center; margin-bottom: 14px;">
                <h2 style="margin:0; color:#f8fafc; font-weight:800;">🔐 Acesso ao Sistema</h2>
                <p style="color:#94a3b8; font-size:0.9rem; margin-top:4px;">
                    Painel Pessoal de Vendas, Metas e Comissões
                </p>
            </div>
            """,
            unsafe_allow_html=True,
        )

        with st.form("form_login"):
            login = st.text_input("Usuário", placeholder="Digite seu usuário").strip().lower()
            senha = st.text_input("Senha", type="password", placeholder="Digite sua senha")
            entrar = st.form_submit_button("Entrar no Painel", use_container_width=True)

            if entrar:
                if login == "guiadm" and login in USUARIOS and USUARIOS[login]["senha"] == senha:
                    st.session_state["usuario_logado"] = login
                    st.query_params["user"] = login
                    st.rerun()
                else:
                    st.error("Usuário ou senha incorretos.")


def app_principal():
    login = "guiadm"
    info_user = USUARIOS[login]

    agora = agora_brasil()
    hoje_date = agora.date()
    hoje_br = agora.strftime("%d/%m/%Y")
    mes_atual_str = agora.strftime("%Y-%m")
    mes_seguinte_str = proximo_ano_mes(hoje_date.year, hoje_date.month)

    dias_semana_pt = ["Segunda-feira", "Terça-feira", "Quarta-feira", "Quinta-feira", "Sexta-feira", "Sábado", "Domingo"]
    nome_dia_hoje = dias_semana_pt[hoje_date.weekday()]

    df_v, df_m, folgas_por_mes, _ = carregar_dados_firebase()
    sync_ativo = status_sync_github_configurado()

    meses_base = set(df_m["ano_mes"].tolist() + df_v["ano_mes"].tolist())
    meses_base.add(mes_atual_str)
    meses_base.add(mes_seguinte_str)
    meses_disponiveis = sorted(list(meses_base), reverse=True)

    with st.sidebar:
        if CAMINHO_LOGO:
            st.image(CAMINHO_LOGO, use_container_width=True)
            st.divider()

        st.markdown(f"### 👤 {info_user['nome']}")
        st.caption("Painel Pessoal • **guiadm**")

        if sync_ativo:
            st.success("🟢 Auto-sync GitHub ativo")
        else:
            st.info("🟡 Salvo no JSON local")

        if st.button("🔄 Atualizar Agora", use_container_width=True):
            st.rerun()

        st.divider()

        idx_padrao = (
            meses_disponiveis.index(mes_atual_str)
            if mes_atual_str in meses_disponiveis
            else 0
        )

        mes_selecionado = st.selectbox(
            "Mês em Análise:",
            options=meses_disponiveis,
            index=idx_padrao,
            format_func=lambda ym: f"{NOMES_MESES.get(ym.split('-')[1], ym)}/{ym.split('-')[0]}",
        )

        ano_sel, mes_sel_num = map(int, mes_selecionado.split("-"))
        ultimo_dia_mes = calendar.monthrange(ano_sel, mes_sel_num)[1]
        data_min_mes = date(ano_sel, mes_sel_num, 1)
        data_max_mes = date(ano_sel, mes_sel_num, ultimo_dia_mes)

        data_default_cal = (
            hoje_date
            if (hoje_date.year == ano_sel and hoje_date.month == mes_sel_num)
            else data_min_mes
        )

        if st.session_state.get("_ultimo_hoje_gerenciado") != hoje_date:
            st.session_state["_ultimo_hoje_gerenciado"] = hoje_date
            st.session_state["dia_gerenciado_input"] = data_default_cal

        st.divider()
        st.markdown("### 📆 Dia em Gerenciamento")
        dia_gerenciado = st.date_input(
            "Dia em gerenciamento",
            min_value=date(2026, 1, 1),
            max_value=hoje_date,
            key="dia_gerenciado_input",
            label_visibility="collapsed",
        )
        dia_ger_str = dia_gerenciado.strftime("%Y-%m-%d")
        dia_ger_br = dia_gerenciado.strftime("%d/%m/%Y")
        nome_dia_ger = dias_semana_pt[dia_gerenciado.weekday()]

        st.divider()
        st.markdown("### ⏱️ Peso do Sábado")
        peso_sabado = st.select_slider(
            "Expediente aos sábados:",
            options=[0.0, 0.25, 0.5, 0.75, 1.0],
            value=0.5,
            format_func=lambda v: f"{v:g} dia ({int(v*100)}%)",
        )

        st.divider()
        st.markdown("### 📅 Dias Sem Expediente")
        st.caption(f"Escolha a data em **{mes_selecionado}**:")

        folgas_atuais_mes = folgas_por_mes.get(mes_selecionado, [])
        dia_escolhido = st.date_input(
            "Calendário sem expediente",
            value=data_default_cal,
            min_value=data_min_mes,
            max_value=data_max_mes,
            key=f"cal_folga_{mes_selecionado}",
            label_visibility="collapsed",
        )

        dia_escolhido_str = dia_escolhido.strftime("%Y-%m-%d")

        col_add_f, col_rem_f = st.columns(2)
        with col_add_f:
            if st.button("➕ Bloquear", use_container_width=True, key="btn_add_folga"):
                if dia_escolhido_str not in folgas_atuais_mes:
                    novas_folgas = sorted(folgas_atuais_mes + [dia_escolhido_str])
                    if salvar_folgas_firebase(mes_selecionado, novas_folgas):
                        st.rerun()
        with col_rem_f:
            if st.button("✖️ Liberar", use_container_width=True, key="btn_rem_folga"):
                if dia_escolhido_str in folgas_atuais_mes:
                    novas_folgas = [d for d in folgas_atuais_mes if d != dia_escolhido_str]
                    if salvar_folgas_firebase(mes_selecionado, novas_folgas):
                        st.rerun()

        if folgas_atuais_mes:
            datas_formatadas = ", ".join(
                sorted([f"{d.split('-')[2]}/{d.split('-')[1]}" for d in folgas_atuais_mes])
            )
            st.caption(f"Sem expediente ({len(folgas_atuais_mes)}): **{datas_formatadas}**")
        else:
            st.caption("Nenhum dia sem expediente marcado.")

        st.divider()
        if st.button("🚪 Sair", use_container_width=True):
            del st.session_state["usuario_logado"]
            if "user" in st.query_params:
                del st.query_params["user"]
            st.rerun()

    df_v_filtrado = df_v.copy()
    df_m_filtrado = df_m.copy()
    nome_visao = "Guilherme"

    cal_info = calcular_calendario_comercial(
        ano_sel, mes_sel_num, hoje_date, folgas_atuais_mes, peso_sabado=peso_sabado
    )
    todas_datas_mes = cal_info["todas_datas"]
    bloqueadas_set = cal_info["bloqueadas"]
    dias_uteis_mes = cal_info["total_uteis"]
    dias_uteis_passados = cal_info["passados"]
    dias_uteis_restantes = cal_info["restantes"]
    peso_total_mes = cal_info["peso_total_mes"]
    peso_passado = cal_info["peso_passado"]
    peso_restante = cal_info["peso_restante"]
    peso_hoje = cal_info["peso_hoje"]
    nota_regra = cal_info["nota_regra"]

    col_ban_esq, col_ban_dir = st.columns([1.45, 1], vertical_alignment="center")

    with col_ban_esq:
        c_logo, c_txt = st.columns([0.17, 0.83], vertical_alignment="center")
        with c_logo:
            if CAMINHO_LOGO:
                st.image(CAMINHO_LOGO, use_container_width=True)
        with c_txt:
            status_badge = "🟢 JSON + AUTO-SYNC GITHUB" if sync_ativo else "🟡 JSON LOCAL"
            st.markdown(
                f"""
                <div class="top-banner" style="margin-bottom:0;">
                    <div>
                        <span class="badge-live">{status_badge} • Hoje: {nome_dia_hoje}, {hoje_br}</span>
                        <span class="badge-workdays">🗓️ {dias_uteis_passados}/{dias_uteis_mes} dias úteis ({dias_uteis_restantes} restantes)</span>
                    </div>
                    <div class="welcome-title">👋 Bem vindo, {info_user['nome']}</div>
                    <div class="welcome-sub">Painel: <b>{nome_visao}</b> • Dia Gerenciado: <b>{dia_ger_br}</b> • {nota_regra}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

    with col_ban_dir:
        st.markdown('<div class="quick-add-box">', unsafe_allow_html=True)
        st.markdown(
            f"""
            <div style="font-size:0.86rem; font-weight:800; color:#f8fafc; margin-bottom:6px;">
                ⚡ Lançamento em {dia_ger_br} (Apenas Valor)
            </div>
            """,
            unsafe_allow_html=True,
        )
        with st.form("form_venda_rapida", clear_on_submit=True):
            c_val, c_btn = st.columns([1.45, 1], vertical_alignment="bottom")
            valor_rapido = c_val.number_input(
                "Valor da Venda (R$)",
                min_value=0.01,
                value=None,
                step=50.0,
                format="%.2f",
                placeholder="Digite o valor (Ex: 450,00)",
                label_visibility="collapsed",
            )
            enviado = c_btn.form_submit_button("➕ Registrar", use_container_width=True)

            if enviado:
                if valor_rapido and valor_rapido > 0:
                    if registrar_venda_rapida(login, float(valor_rapido), data_ref=dia_ger_str):
                        st.rerun()
                    else:
                        st.error("Erro ao salvar no arquivo JSON.")
                else:
                    st.warning("Digite o valor da venda.")
        st.markdown("</div>", unsafe_allow_html=True)

    st.markdown("<br>", unsafe_allow_html=True)

    df_mes_atual = df_v_filtrado[df_v_filtrado["ano_mes"] == mes_selecionado].copy()
    if not df_mes_atual.empty:
        df_mes_atual["NumSemana"] = df_mes_atual["data"].dt.date.map(numero_semana_apos_domingo)
        df_mes_atual["Semana"] = df_mes_atual["NumSemana"].map(lambda s: f"Semana {s}")

    df_dia_ger = df_v_filtrado[df_v_filtrado["data_str"] == dia_ger_str].copy()
    total_dia_ger = df_dia_ger["valor"].sum() if not df_dia_ger.empty else 0.0
    qtd_dia_ger = len(df_dia_ger)
    ticket_dia_ger = (total_dia_ger / qtd_dia_ger) if qtd_dia_ger > 0 else 0.0

    vendido_mes = df_mes_atual["valor"].sum() if not df_mes_atual.empty else 0.0
    meta_mes = df_m_filtrado[df_m_filtrado["ano_mes"] == mes_selecionado]["meta"].sum()
    com_base, com_bonus, com_total = calcular_comissao(vendido_mes, meta_mes)
    falta_meta = max(0.0, meta_mes - vendido_mes)
    excedente_meta = max(0.0, vendido_mes - meta_mes)
    pct_meta = (vendido_mes / meta_mes * 100) if meta_mes > 0 else 0.0

    # Meta diária dinâmica ponderada pelo peso do dia (ex: sábado = 0.5x)
    valor_por_peso_restante = (falta_meta / peso_restante) if (falta_meta > 0 and peso_restante > 0) else 0.0
    ritmo_necessario = valor_por_peso_restante * peso_hoje
    ritmo_dia_cheio = valor_por_peso_restante

    # Indicador "Sobrou / Faltou no Dia" e impacto nos próximos dias
    saldo_dia_vs_meta = total_dia_ger - ritmo_necessario
    peso_apos_hoje = max(0.0, peso_restante - peso_hoje)
    nova_media_apos_hoje = (
        max(0.0, falta_meta - total_dia_ger) / peso_apos_hoje
        if peso_apos_hoje > 0
        else 0.0
    )
    delta_proximo_dia = nova_media_apos_hoje - ritmo_dia_cheio

    # Meta semanal dinâmica: redistribui faltas e desconta excedentes nas demais semanas
    semana_ref_num = (
        numero_semana_apos_domingo(dia_gerenciado)
        if (dia_gerenciado.year == ano_sel and dia_gerenciado.month == mes_sel_num)
        else (
            numero_semana_apos_domingo(hoje_date)
            if (hoje_date.year == ano_sel and hoje_date.month == mes_sel_num)
            else 1
        )
    )
    valor_ponto_mensal = (meta_mes / peso_total_mes) if peso_total_mes > 0 else 0.0

    semanas_do_mes = sorted(
        list({numero_semana_apos_domingo(d) for d in todas_datas_mes})
    )
    pesos_por_semana = {
        s_num: sum(
            peso_dia_expediente(d, bloqueadas_set, peso_sabado)
            for d in todas_datas_mes
            if numero_semana_apos_domingo(d) == s_num
        )
        for s_num in semanas_do_mes
    }
    vendas_por_semana = {
        s_num: (
            float(df_mes_atual[df_mes_atual["NumSemana"] == s_num]["valor"].sum())
            if not df_mes_atual.empty
            else 0.0
        )
        for s_num in semanas_do_mes
    }

    metas_dinamicas_semana = {}
    saldo_acumulado_redistribuir = 0.0
    ym_sel = f"{ano_sel:04d}-{mes_sel_num:02d}"
    ym_hoje = hoje_date.strftime("%Y-%m")

    for idx_s, s_num in enumerate(semanas_do_mes):
        peso_s = pesos_por_semana[s_num]
        meta_base_s = valor_ponto_mensal * peso_s
        vendido_s = vendas_por_semana[s_num]

        dias_s = [d for d in todas_datas_mes if numero_semana_apos_domingo(d) == s_num]
        semana_ja_fechada = (
            all(d < hoje_date for d in dias_s)
            if ym_sel == ym_hoje
            else (ym_sel < ym_hoje)
        )

        if idx_s == 0:
            meta_s = meta_base_s
        else:
            peso_restante_semanas = sum(pesos_por_semana[k] for k in semanas_do_mes[idx_s:])
            ajuste_s = (
                (saldo_acumulado_redistribuir * (peso_s / peso_restante_semanas))
                if peso_restante_semanas > 0
                else 0.0
            )
            meta_s = max(0.0, meta_base_s + ajuste_s)

        metas_dinamicas_semana[s_num] = meta_s

        if semana_ja_fechada:
            saldo_acumulado_redistribuir += (meta_s - vendido_s)

    peso_semana_mes = pesos_por_semana.get(semana_ref_num, 0.0)
    meta_semana_dinamica = metas_dinamicas_semana.get(
        semana_ref_num, valor_ponto_mensal * peso_semana_mes
    )
    vendido_semana_ref = vendas_por_semana.get(semana_ref_num, 0.0)
    falta_semana_ref = max(0.0, meta_semana_dinamica - vendido_semana_ref)
    pct_semana_ref = (
        (vendido_semana_ref / meta_semana_dinamica * 100)
        if meta_semana_dinamica > 0
        else (100.0 if vendido_semana_ref > 0 else 0.0)
    )

    media_util_atual = (vendido_mes / peso_passado) if peso_passado > 0 else 0.0
    projecao_mes = (
        vendido_mes + (media_util_atual * peso_restante)
        if mes_selecionado == mes_atual_str
        else vendido_mes
    )
    pct_dia_vs_meta_dia = (
        (total_dia_ger / ritmo_necessario * 100)
        if ritmo_necessario > 0
        else (100.0 if total_dia_ger > 0 else 0.0)
    )

    total_ano_2026 = df_v_filtrado["valor"].sum()
    todos_meses_base = sorted(list(set(df_m["ano_mes"].tolist() + [mes_atual_str, mes_seguinte_str])))
    comissao_ano_2026 = 0.0
    for ym_item in todos_meses_base:
        v_item = df_v_filtrado[df_v_filtrado["ano_mes"] == ym_item]["valor"].sum()
        m_item = df_m_filtrado[df_m_filtrado["ano_mes"] == ym_item]["meta"].sum()
        _, _, c_item = calcular_comissao(v_item, m_item)
        comissao_ano_2026 += c_item

    st.markdown(f'<div class="section-header">🔥 Operação do Dia — {nome_dia_ger}, {dia_ger_br}</div>', unsafe_allow_html=True)

    col_hoje_kpis, col_hoje_lista = st.columns([1.2, 1.3], gap="medium")

    with col_hoje_kpis:
        hk1, hk2 = st.columns(2)
        with hk1:
            st.markdown(
                f"""
                <div class="kpi-card kpi-accent-green">
                    <div class="kpi-label">Vendido em {dia_ger_br}</div>
                    <div class="kpi-value">{formatar_brl(total_dia_ger)}</div>
                    <div class="kpi-delta"><span class="delta-pos">{qtd_dia_ger} entrada(s)</span> • Ticket: {formatar_brl(ticket_dia_ger)}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        with hk2:
            if falta_meta > 0 and peso_restante > 0:
                if peso_hoje != 1.0:
                    sub_ritmo = f"Dia cheio: {formatar_brl(ritmo_dia_cheio)} • Restam <span class='delta-warn'>{peso_restante:g} pts</span>"
                else:
                    sub_ritmo = f"Redistribuída • Restam <span class='delta-warn'>{peso_restante:g} pts</span>"
                st.markdown(
                    f"""
                    <div class="kpi-card kpi-accent-amber">
                        <div class="kpi-label">Meta Ajustada Hoje ({peso_hoje:g}x)</div>
                        <div class="kpi-value">{formatar_brl(ritmo_necessario)}</div>
                        <div class="kpi-delta">{sub_ritmo}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
            else:
                st.markdown(
                    f"""
                    <div class="kpi-card kpi-accent-green">
                        <div class="kpi-label">Meta Mensal</div>
                        <div class="kpi-value">Concluída! 🏆</div>
                        <div class="kpi-delta">Excedente: <span class="delta-pos">+{formatar_brl(excedente_meta)}</span></div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

        st.markdown("<div style='height:10px;'></div>", unsafe_allow_html=True)

        hk3, hk4 = st.columns(2)
        with hk3:
            st.markdown(
                f"""
                <div class="kpi-card kpi-accent-blue">
                    <div class="kpi-label">Média / Dia Cheio</div>
                    <div class="kpi-value">{formatar_brl(media_util_atual)}</div>
                    <div class="kpi-delta">Base: <b>{peso_passado:g} pts</b> ({dias_uteis_passados} dias)</div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        with hk4:
            _, _, com_proj = calcular_comissao(projecao_mes, meta_mes)
            st.markdown(
                f"""
                <div class="kpi-card kpi-accent-purple">
                    <div class="kpi-label">Projeção Fechamento</div>
                    <div class="kpi-value">{formatar_brl(projecao_mes)}</div>
                    <div class="kpi-delta">Comissão proj.: <span class="delta-pos">{formatar_brl(com_proj)}</span></div>
                </div>
                """,
                unsafe_allow_html=True,
            )

        if ritmo_necessario > 0:
            if saldo_dia_vs_meta >= 0:
                status_dia_txt = f"🟢 Sobrou no Dia: <b>+{formatar_brl(saldo_dia_vs_meta)}</b>"
                impacto_txt = (
                    f"Alivia próx. dias em <b>-{formatar_brl(abs(delta_proximo_dia))}/dia cheio</b>"
                    if peso_apos_hoje > 0
                    else "Último dia ponderado do mês"
                )
            else:
                status_dia_txt = f"🔴 Faltou no Dia: <b>-{formatar_brl(abs(saldo_dia_vs_meta))}</b>"
                impacto_txt = (
                    f"Puxa próx. dias em <b>+{formatar_brl(abs(delta_proximo_dia))}/dia cheio</b>"
                    if peso_apos_hoje > 0
                    else "Sem dias restantes no mês"
                )
        else:
            status_dia_txt = f"🟢 Dia com Meta Concluída: <b>{formatar_brl(total_dia_ger)}</b>"
            impacto_txt = "Meta mensal já batida"

        larg_dia = min(pct_dia_vs_meta_dia, 100.0)
        st.markdown(
            f"""
            <div class="prog-container">
                <div style="display:flex; justify-content:space-between; font-size:0.82rem; color:#cbd5e1; gap:8px; flex-wrap:wrap;">
                    <span>{status_dia_txt} ({pct_dia_vs_meta_dia:.1f}%)</span>
                    <span style="color:#94a3b8;">{impacto_txt}</span>
                </div>
                <div class="prog-wrap">
                    <div class="prog-fill-day" style="width: {larg_dia:.1f}%;"></div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        st.markdown("<div style='height:8px;'></div>", unsafe_allow_html=True)
        semana_sub = (
            f"Faltam <span class='delta-warn'>{formatar_brl(falta_semana_ref)}</span>"
            if falta_semana_ref > 0
            else "<span class='delta-pos'>Meta da semana batida! ✅</span>"
        )
        st.markdown(
            f"""
            <div class="kpi-card kpi-accent-amber" style="padding: 12px 16px;">
                <div style="display:flex; justify-content:space-between; align-items:baseline; gap:8px; flex-wrap:wrap;">
                    <span class="kpi-label">📅 Meta Semana {semana_ref_num} (Dinâmica • Fecha no Dom)</span>
                    <span style="font-size:0.8rem; color:#cbd5e1;"><b>{pct_semana_ref:.1f}%</b> ({peso_semana_mes:g} pts úteis)</span>
                </div>
                <div style="font-size:1.05rem; font-weight:800; color:#f8fafc; margin-top:2px;">
                    {formatar_brl(vendido_semana_ref)} <span style="font-size:0.82rem; font-weight:500; color:#94a3b8;">/ meta {formatar_brl(meta_semana_dinamica)}</span>
                </div>
                <div class="kpi-delta" style="margin-top:4px;">{semana_sub}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with col_hoje_lista:
        st.markdown(
            f"""
            <div style="background: rgba(15, 23, 42, 0.78); border: 1px solid rgba(255,255,255,0.08); border-radius: 16px; padding: 16px 18px; height: 100%;">
                <div style="font-size:0.88rem; font-weight:800; color:#f1f5f9; margin-bottom:10px;">
                    🧾 Entradas Registradas em {dia_ger_br}
                </div>
            """,
            unsafe_allow_html=True,
        )
        if df_dia_ger.empty:
            st.info(f"Nenhuma venda registrada em {dia_ger_br}. Digite apenas o valor lá no topo para lançar.")
        else:
            df_dia_ord = df_dia_ger.iloc[::-1].copy()
            for _, row in df_dia_ord.iterrows():
                vend_nome = USUARIOS.get(row["usuario"], {}).get("nome", "Guilherme")
                hora_txt = row.get("hora", "--:--")
                reg_id = row["id"]
                c_item_info, c_item_edit, c_item_del = st.columns([0.74, 0.13, 0.13], vertical_alignment="center")
                with c_item_info:
                    st.markdown(
                        f"""
                        <div class="sale-row">
                            <div>
                                <div class="sale-val">{formatar_brl(row['valor'])}</div>
                                <div class="sale-meta">👤 {vend_nome} • 🕒 {hora_txt} • {row['observacao']}</div>
                            </div>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )
                with c_item_edit:
                    if st.button("✏️", key=f"edit_dia_{reg_id}", help="Editar valor desta entrada"):
                        st.session_state["editando_venda_id"] = (
                            None if st.session_state.get("editando_venda_id") == reg_id else reg_id
                        )
                        st.rerun()
                with c_item_del:
                    if st.button("🗑️", key=f"del_dia_{reg_id}", help="Apagar este lançamento"):
                        if excluir_venda_firebase(reg_id):
                            if st.session_state.get("editando_venda_id") == reg_id:
                                st.session_state["editando_venda_id"] = None
                            st.rerun()

                if st.session_state.get("editando_venda_id") == reg_id:
                    with st.form(f"form_edit_venda_{reg_id}"):
                        c_nv, c_ok, c_cc = st.columns([1.4, 0.6, 0.6], vertical_alignment="bottom")
                        novo_val = c_nv.number_input(
                            "Novo valor (R$)",
                            min_value=0.0,
                            value=float(row["valor"]),
                            step=50.0,
                            format="%.2f",
                            key=f"input_edit_val_{reg_id}",
                        )
                        salvar_ed = c_ok.form_submit_button("💾 Salvar", use_container_width=True)
                        cancel_ed = c_cc.form_submit_button("✖", use_container_width=True)

                        if salvar_ed:
                            if editar_venda_firebase(reg_id, float(novo_val)):
                                st.session_state["editando_venda_id"] = None
                                st.rerun()
                            else:
                                st.error("Erro ao atualizar valor.")
                        if cancel_ed:
                            st.session_state["editando_venda_id"] = None
                            st.rerun()

        st.markdown("</div>", unsafe_allow_html=True)

    st.divider()

    st.markdown(f'<div class="section-header">📊 Fechamento do Mês ({mes_selecionado}) & Acumulado</div>', unsafe_allow_html=True)

    k1, k2, k3, k4 = st.columns(4)
    with k1:
        st.markdown(
            f"""
            <div class="kpi-card kpi-accent-blue">
                <div class="kpi-label">Faturamento no Mês</div>
                <div class="kpi-value">{formatar_brl(vendido_mes)}</div>
                <div class="kpi-delta"><span class="delta-pos">{pct_meta:.1f}%</span> da meta atingida</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with k2:
        if excedente_meta > 0:
            sub_meta = f'<span class="delta-pos">Superou em {formatar_brl(excedente_meta)} 🚀</span>'
        else:
            sub_meta = f'Falta <span class="delta-warn">{formatar_brl(falta_meta)}</span>'
        st.markdown(
            f"""
            <div class="kpi-card kpi-accent-amber">
                <div class="kpi-label">Meta Mensal</div>
                <div class="kpi-value">{formatar_brl(meta_mes)}</div>
                <div class="kpi-delta">{sub_meta}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with k3:
        st.markdown(
            f"""
            <div class="kpi-card kpi-accent-green">
                <div class="kpi-label">Comissão Total (Mês)</div>
                <div class="kpi-value">{formatar_brl(com_total)}</div>
                <div class="kpi-delta">0,15%: {formatar_brl(com_base)} | +0,5%: {formatar_brl(com_bonus)}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with k4:
        st.markdown(
            f"""
            <div class="kpi-card kpi-accent-red">
                <div class="kpi-label">Acumulado Geral</div>
                <div class="kpi-value">{formatar_brl(total_ano_2026)}</div>
                <div class="kpi-delta">Comissões acum.: <span class="delta-pos">{formatar_brl(comissao_ano_2026)}</span></div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    st.markdown("<br>", unsafe_allow_html=True)

    resumo_mensal = []
    for ym in todos_meses_base:
        v_m = df_v_filtrado[df_v_filtrado["ano_mes"] == ym]["valor"].sum()
        m_m = df_m_filtrado[df_m_filtrado["ano_mes"] == ym]["meta"].sum()
        _, _, c_m = calcular_comissao(v_m, m_m)
        mes_label = f"{NOMES_MESES.get(ym.split('-')[1], ym)}/{ym.split('-')[0][2:]}"
        resumo_mensal.append(
            {
                "ano_mes": ym,
                "Mês": mes_label,
                "Realizado": v_m,
                "Meta": m_m,
                "Comissão": c_m,
                "Bateu": v_m >= m_m and m_m > 0,
            }
        )
    df_resumo = pd.DataFrame(resumo_mensal)

    col_g_gauge, col_g_mensal = st.columns([1.05, 1.55], gap="medium")

    with col_g_gauge:
        st.markdown('<div class="section-header">🎯 Velocímetro da Meta</div>', unsafe_allow_html=True)
        fig_gauge = go.Figure(
            go.Indicator(
                mode="gauge+number+delta",
                value=pct_meta,
                number={"suffix": "%", "font": {"size": 28, "color": "#f8fafc"}},
                delta={"reference": 100.0, "increasing": {"color": "#10b981"}, "decreasing": {"color": "#f43f5e"}},
                gauge={
                    "axis": {"range": [0, max(130, pct_meta + 10)], "tickcolor": "#94a3b8"},
                    "bar": {"color": "#10b981" if pct_meta >= 100 else "#e11d48"},
                    "bgcolor": "rgba(15,23,42,0.6)",
                    "steps": [
                        {"range": [0, 70], "color": "rgba(225, 29, 72, 0.18)"},
                        {"range": [70, 100], "color": "rgba(245, 158, 11, 0.22)"},
                        {"range": [100, max(130, pct_meta + 10)], "color": "rgba(16, 185, 129, 0.25)"},
                    ],
                    "threshold": {
                        "line": {"color": "#fbbf24", "width": 4},
                        "thickness": 0.8,
                        "value": 100,
                    },
                },
            )
        )
        fig_gauge.update_layout(
            height=300,
            margin=dict(l=15, r=15, t=30, b=10),
            paper_bgcolor="rgba(0,0,0,0)",
            font=dict(color="#e2e8f0"),
        )
        st.plotly_chart(fig_gauge, use_container_width=True)

    with col_g_mensal:
        st.markdown('<div class="section-header">📈 Evolução Mensal</div>', unsafe_allow_html=True)
        if not df_resumo.empty:
            cores_barras = ["#10b981" if b else "#e11d48" for b in df_resumo["Bateu"]]
            fig_mensal = go.Figure()
            fig_mensal.add_trace(
                go.Bar(
                    x=df_resumo["Mês"],
                    y=df_resumo["Realizado"],
                    name="Realizado (R$)",
                    marker_color=cores_barras,
                )
            )
            fig_mensal.add_trace(
                go.Scatter(
                    x=df_resumo["Mês"],
                    y=df_resumo["Meta"],
                    name="Meta (R$)",
                    mode="lines+markers",
                    line=dict(color="#f59e0b", width=3, dash="dash"),
                    marker=dict(size=6),
                )
            )
            fig_mensal.update_layout(
                height=300,
                margin=dict(l=10, r=10, t=20, b=10),
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(15,23,42,0.45)",
                font=dict(color="#e2e8f0"),
                hovermode="x unified",
                legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
            )
            st.plotly_chart(fig_mensal, use_container_width=True)

    st.markdown(f'<div class="section-header">📉 Linha Acumulada vs. Ritmo Esperado — {mes_selecionado}</div>', unsafe_allow_html=True)
    vendas_por_dia_map = (
        df_mes_atual.groupby("data_str")["valor"].sum().to_dict()
        if not df_mes_atual.empty
        else {}
    )
    acum_real = 0.0
    acum_ideal = 0.0
    linhas_curva = []
    for d_item in todas_datas_mes:
        d_str = d_item.strftime("%Y-%m-%d")
        v_dia = float(vendas_por_dia_map.get(d_str, 0.0))
        peso_d = peso_dia_expediente(d_item, bloqueadas_set, peso_sabado)
        acum_real += v_dia
        acum_ideal += valor_ponto_mensal * peso_d
        linhas_curva.append(
            {
                "Dia": d_item.strftime("%d/%m"),
                "Acumulado Real (R$)": acum_real if d_item <= hoje_date or mes_selecionado < mes_atual_str else None,
                "Ritmo Ideal (R$)": acum_ideal,
            }
        )
    df_curva = pd.DataFrame(linhas_curva)
    fig_curva = go.Figure()
    fig_curva.add_trace(
        go.Scatter(
            x=df_curva["Dia"],
            y=df_curva["Acumulado Real (R$)"],
            name="Acumulado Real (R$)",
            mode="lines+markers",
            line=dict(color="#10b981", width=3),
            marker=dict(size=5),
        )
    )
    fig_curva.add_trace(
        go.Scatter(
            x=df_curva["Dia"],
            y=df_curva["Ritmo Ideal (R$)"],
            name="Ritmo Ideal / Curva da Meta (R$)",
            mode="lines",
            line=dict(color="#f59e0b", width=2.5, dash="dash"),
        )
    )
    fig_curva.update_layout(
        height=280,
        margin=dict(l=10, r=10, t=20, b=10),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(15,23,42,0.45)",
        font=dict(color="#e2e8f0"),
        hovermode="x unified",
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
    )
    st.plotly_chart(fig_curva, use_container_width=True)

    col_g_dia, col_g_sem = st.columns([1.35, 1], gap="medium")

    with col_g_dia:
        st.markdown(f'<div class="section-header">📅 Evolução Diária — {mes_selecionado}</div>', unsafe_allow_html=True)
        df_diario = (
            df_mes_atual.groupby("data", as_index=False)["valor"]
            .sum()
            .sort_values("data")
        )
        if not df_diario.empty:
            df_diario["Dia"] = df_diario["data"].dt.strftime("%d/%m")
            fig_dia = px.bar(
                df_diario,
                x="Dia",
                y="valor",
                labels={"Dia": "Data", "valor": "Vendido (R$)"},
                color_discrete_sequence=["#3b82f6"],
            )
            if ritmo_dia_cheio > 0:
                fig_dia.add_hline(
                    y=ritmo_dia_cheio,
                    line_dash="dot",
                    line_color="#f59e0b",
                    annotation_text="Meta/Dia Cheio",
                    annotation_position="top left",
                )
            fig_dia.update_layout(
                height=280,
                margin=dict(l=10, r=10, t=20, b=10),
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(15,23,42,0.45)",
                font=dict(color="#e2e8f0"),
            )
            st.plotly_chart(fig_dia, use_container_width=True)
        else:
            st.info("Nenhum lançamento neste mês ainda.")

    with col_g_sem:
        st.markdown(f'<div class="section-header">📊 Ritmo por Semana — {mes_selecionado}</div>', unsafe_allow_html=True)
        if not df_mes_atual.empty:
            df_semanal = (
                df_mes_atual.groupby(["NumSemana", "Semana"], as_index=False)["valor"]
                .sum()
                .sort_values("NumSemana")
            )
            fig_sem = px.bar(
                df_semanal,
                x="Semana",
                y="valor",
                text_auto=".2s",
                labels={"Semana": "Semana do Mês", "valor": "Total (R$)"},
                color_discrete_sequence=["#a855f7"],
            )
            fig_sem.update_layout(
                height=280,
                margin=dict(l=10, r=10, t=20, b=10),
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(15,23,42,0.45)",
                font=dict(color="#e2e8f0"),
            )
            st.plotly_chart(fig_sem, use_container_width=True)
        else:
            st.info("Sem dados semanais para este mês.")

    st.markdown(f'<div class="section-header">🗓️ Desempenho por Dia da Semana (Seg a Sáb) — {mes_selecionado}</div>', unsafe_allow_html=True)
    nomes_curtos_seg_sab = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb"]
    if not df_mes_atual.empty:
        df_seg_sab = df_mes_atual[df_mes_atual["data"].dt.weekday < 6].copy()
        df_seg_sab["wd"] = df_seg_sab["data"].dt.weekday
        tot_por_wd = df_seg_sab.groupby("wd")["valor"].sum().to_dict()
        linhas_wd = [
            {
                "Dia da Semana": nomes_curtos_seg_sab[idx],
                "Total Vendido (R$)": float(tot_por_wd.get(idx, 0.0)),
            }
            for idx in range(6)
        ]
        df_wd_plot = pd.DataFrame(linhas_wd)
        fig_wd = px.bar(
            df_wd_plot,
            x="Dia da Semana",
            y="Total Vendido (R$)",
            text_auto=".2s",
            color_discrete_sequence=["#06b6d4"],
        )
        fig_wd.update_layout(
            height=260,
            margin=dict(l=10, r=10, t=20, b=10),
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(15,23,42,0.45)",
            font=dict(color="#e2e8f0"),
        )
        st.plotly_chart(fig_wd, use_container_width=True)
    else:
        st.info("Sem dados por dia da semana para este mês.")

    st.divider()
    col_hist, col_gestao = st.columns([1.45, 1.05], gap="medium")

    with col_hist:
        st.markdown('<div class="section-header">📋 Histórico Completo de Lançamentos</div>', unsafe_allow_html=True)
        df_exibir = df_v_filtrado.sort_values(["data", "hora"], ascending=[False, False]).copy()
        df_exibir["Data"] = df_exibir["data"].dt.strftime("%d/%m/%Y")
        df_exibir["Hora"] = df_exibir["hora"]
        df_exibir["Usuário"] = df_exibir["usuario"].map(lambda u: USUARIOS.get(u, {}).get("nome", "Guilherme"))
        df_exibir["Valor (R$)"] = df_exibir["valor"]
        df_exibir["Observação"] = df_exibir["observacao"]

        st.dataframe(
            df_exibir[["Data", "Hora", "Usuário", "Valor (R$)", "Observação"]],
            use_container_width=True,
            hide_index=True,
            height=270,
        )

        buffer = io.BytesIO()
        with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
            df_exibir[["Data", "Hora", "Usuário", "Valor (R$)", "Observação"]].to_excel(
                writer, index=False, sheet_name="Lancamentos"
            )
            if not df_resumo.empty:
                df_resumo[["Mês", "Realizado", "Meta", "Comissão"]].to_excel(
                    writer, index=False, sheet_name="Resumo_Mensal"
                )

        st.download_button(
            label="📥 Exportar Relatório Completo (.xlsx)",
            data=buffer.getvalue(),
            file_name=f"relatorio_vendas_{agora.strftime('%Y%m%d')}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True,
        )

        c_dl_json, c_sync_gh = st.columns(2)
        with c_dl_json:
            if os.path.exists(CAMINHO_JSON):
                with open(CAMINHO_JSON, "r", encoding="utf-8") as f_json:
                    conteudo_json = f_json.read()
                st.download_button(
                    label="💾 Baixar JSON",
                    data=conteudo_json,
                    file_name=CAMINHO_JSON,
                    mime="application/json",
                    use_container_width=True,
                )
        with c_sync_gh:
            if st.button("☁️ Enviar ao GitHub", use_container_width=True):
                ok_s, msg_s = enviar_json_github("Sincronização manual de vendas")
                if ok_s:
                    st.success(msg_s)
                else:
                    st.warning(msg_s)

    with col_gestao:
        st.markdown('<div class="section-header">🧮 Simulador & Configurações</div>', unsafe_allow_html=True)

        with st.expander("💰 Simulador Rápido de Comissão", expanded=True):
            alvo_padrao = float(max(vendido_mes, meta_mes, 150000.0))
            valor_simulado = st.slider(
                "Simular fechamento do mês em (R$):",
                min_value=50000.0,
                max_value=300000.0,
                value=min(300000.0, alvo_padrao),
                step=2500.0,
            )
            s_base, s_bonus, s_tot = calcular_comissao(valor_simulado, meta_mes)
            st.markdown(
                f"""
                <div style="font-size:0.88rem; color:#cbd5e1; line-height:1.6;">
                    • Comissão Base (0,15%): <b>{formatar_brl(s_base)}</b><br>
                    • Bônus Acima da Meta (0,5%): <b style="color:#34d399;">{formatar_brl(s_bonus)}</b><br>
                    • <b>Total a Receber: <span style="color:#fbbf24; font-size:1.05rem;">{formatar_brl(s_tot)}</span></b>
                </div>
                """,
                unsafe_allow_html=True,
            )

        with st.expander("🎯 Configurar Metas Mensais"):
            with st.form("form_editar_meta"):
                mes_edit = st.selectbox(
                    "Mês:",
                    options=meses_disponiveis,
                    index=meses_disponiveis.index(mes_selecionado) if mes_selecionado in meses_disponiveis else 0,
                    format_func=lambda ym: f"{NOMES_MESES.get(ym.split('-')[1], ym)}/{ym.split('-')[0]}",
                )
                valor_atual_meta = df_m[
                    (df_m["ano_mes"] == mes_edit) & (df_m["usuario"] == "guiadm")
                ]["meta"].sum()
                nova_meta = st.number_input(
                    "Nova Meta (R$):",
                    min_value=0.0,
                    value=float(valor_atual_meta),
                    step=5000.0,
                    format="%.2f",
                )
                if st.form_submit_button("Salvar Meta", use_container_width=True):
                    if salvar_meta_firebase(mes_edit, "guiadm", nova_meta):
                        st.success(f"Meta de {mes_edit} atualizada!")
                        st.rerun()

        if not df_exibir.empty:
            with st.expander("🗑️ Excluir Lançamento Antigo"):
                opcoes_del = {
                    row["id"]: f"{row['Data']} ({row['Hora']}) — {formatar_brl(row['valor'])}"
                    for _, row in df_exibir.iterrows()
                }
                id_para_excluir = st.selectbox(
                    "Registro:",
                    options=list(opcoes_del.keys()),
                    format_func=lambda k: opcoes_del[k],
                )
                if st.button("Apagar Registro", use_container_width=True):
                    if excluir_venda_firebase(id_para_excluir):
                        st.success("Registro removido!")
                        st.rerun()


if "usuario_logado" not in st.session_state:
    tela_login()
else:
    app_principal()
