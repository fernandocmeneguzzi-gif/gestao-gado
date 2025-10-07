
# boi_manager_app.py
# App Streamlit para gestão de gado de corte (offline/local com SQLite)
# Execução: streamlit run boi_manager_app.py
# Versão: seed desativada por padrão + correções de IDs duplicados e datetime_input

import os
import sqlite3
import json
from datetime import datetime, date, time, timedelta
from typing import Dict, Any, List, Optional

import pandas as pd
import streamlit as st

DB_PATH = "boi_data.db"

# ------------------------------
# Utilidades de banco de dados
# ------------------------------
def get_conn():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn

def execute(conn, sql, params=()):
    cur = conn.cursor()
    cur.execute(sql, params)
    conn.commit()
    return cur

def query_df(conn, sql, params=()):
    return pd.read_sql_query(sql, conn, params=params)

# ------------------------------
# Inicialização de schema
# ------------------------------
SCHEMA_SQL = [
    """
    CREATE TABLE IF NOT EXISTS config (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS usuario (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        nome TEXT NOT NULL,
        funcao TEXT,
        telefone TEXT,
        email TEXT
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS fazenda (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        nome TEXT NOT NULL,
        municipio TEXT,
        uf TEXT,
        area_total_ha REAL DEFAULT 0,
        observacoes TEXT
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS pasto (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        fazenda_id INTEGER NOT NULL,
        nome TEXT NOT NULL,
        area_ha REAL DEFAULT 0,
        capacidade_ua REAL DEFAULT 0,
        status TEXT DEFAULT 'ativo',
        FOREIGN KEY (fazenda_id) REFERENCES fazenda(id) ON DELETE CASCADE
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS lote (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        fazenda_id INTEGER NOT NULL,
        nome TEXT NOT NULL,
        categoria TEXT NOT NULL,
        origem TEXT,
        data_criacao TEXT,
        status TEXT DEFAULT 'ativo',
        pasto_id INTEGER,
        FOREIGN KEY (fazenda_id) REFERENCES fazenda(id) ON DELETE CASCADE,
        FOREIGN KEY (pasto_id) REFERENCES pasto(id) ON DELETE SET NULL
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS animal (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        fazenda_id INTEGER NOT NULL,
        lote_id INTEGER,
        brinco TEXT NOT NULL,
        rfid TEXT,
        nome TEXT,
        sexo TEXT CHECK (sexo IN ('M','F')),
        raca TEXT,
        data_nascimento TEXT,
        mae_id INTEGER,
        pai_id INTEGER,
        sisbov TEXT,
        pelagem TEXT,
        status TEXT DEFAULT 'ativo',
        foto TEXT,
        FOREIGN KEY (fazenda_id) REFERENCES fazenda(id) ON DELETE CASCADE,
        FOREIGN KEY (lote_id) REFERENCES lote(id) ON DELETE SET NULL,
        FOREIGN KEY (mae_id) REFERENCES animal(id) ON DELETE SET NULL,
        FOREIGN KEY (pai_id) REFERENCES animal(id) ON DELETE SET NULL
    );
    """,
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_animal_fazenda_brinco ON animal(fazenda_id, brinco);",
    """
    CREATE TABLE IF NOT EXISTS pesagem (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        animal_id INTEGER NOT NULL,
        data TEXT NOT NULL,
        peso_kg REAL NOT NULL,
        condicao_corporal REAL,
        observacoes TEXT,
        FOREIGN KEY (animal_id) REFERENCES animal(id) ON DELETE CASCADE
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS sanidade (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        animal_id INTEGER,
        lote_id INTEGER,
        data TEXT NOT NULL,
        tipo TEXT,
        produto TEXT,
        dose TEXT,
        lote_produto TEXT,
        responsavel TEXT,
        observacoes TEXT,
        FOREIGN KEY (animal_id) REFERENCES animal(id) ON DELETE CASCADE,
        FOREIGN KEY (lote_id) REFERENCES lote(id) ON DELETE CASCADE
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS reproducao (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        femea_id INTEGER NOT NULL,
        macho_id INTEGER,
        semen TEXT,
        metodo TEXT,
        data_evento TEXT NOT NULL,
        tipo_evento TEXT NOT NULL,
        resultado TEXT,
        bezerro_id INTEGER,
        observacoes TEXT,
        FOREIGN KEY (femea_id) REFERENCES animal(id) ON DELETE CASCADE,
        FOREIGN KEY (macho_id) REFERENCES animal(id) ON DELETE SET NULL,
        FOREIGN KEY (bezerro_id) REFERENCES animal(id) ON DELETE SET NULL
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS movimentacao (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        data TEXT NOT NULL,
        lote_id INTEGER NOT NULL,
        pasto_origem_id INTEGER,
        pasto_destino_id INTEGER,
        quantidade INTEGER,
        motivo TEXT,
        responsavel TEXT,
        FOREIGN KEY (lote_id) REFERENCES lote(id) ON DELETE CASCADE,
        FOREIGN KEY (pasto_origem_id) REFERENCES pasto(id) ON DELETE SET NULL,
        FOREIGN KEY (pasto_destino_id) REFERENCES pasto(id) ON DELETE SET NULL
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS compravenda (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        tipo TEXT NOT NULL,
        data TEXT NOT NULL,
        quantidade INTEGER NOT NULL,
        peso_medio_kg REAL NOT NULL,
        preco_por_arroba REAL,
        contraparte TEXT,
        nota_fiscal TEXT,
        frete REAL DEFAULT 0,
        comissao REAL DEFAULT 0,
        taxa REAL DEFAULT 0,
        observacoes TEXT
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS custoreceita (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        tipo TEXT NOT NULL,
        categoria TEXT NOT NULL,
        data TEXT NOT NULL,
        valor_brl REAL NOT NULL,
        fazenda_id INTEGER,
        observacoes TEXT,
        FOREIGN KEY (fazenda_id) REFERENCES fazenda(id) ON DELETE SET NULL
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS tarefa (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        titulo TEXT NOT NULL,
        descricao TEXT,
        data_hora TEXT,
        responsavel TEXT,
        ref_tipo TEXT,
        ref_id INTEGER,
        status TEXT DEFAULT 'pendente'
    );
    """
]

DEFAULT_UA_FACTORS = {
    "bezerros": 0.30,
    "bezerras": 0.30,
    "novilhos": 0.80,
    "novilhas": 0.70,
    "vacas": 1.00,
    "touros": 1.20
}

def init_db(conn):
    for sql in SCHEMA_SQL:
        execute(conn, sql)
    cur = execute(conn, "SELECT value FROM config WHERE key='ua_fatores';")
    row = cur.fetchone()
    if not row:
        execute(conn, "INSERT INTO config(key, value) VALUES (?, ?);",
                ("ua_fatores", json.dumps(DEFAULT_UA_FACTORS)))

def seed_demo(conn):
    cur = execute(conn, "INSERT INTO fazenda (nome, municipio, uf, area_total_ha, observacoes) VALUES (?,?,?,?,?)",
                  ("Fazenda Modelo", "Xanxerê", "SC", 120.0, "Exemplo de dados"))
    faz_id = cur.lastrowid

    execute(conn, "INSERT INTO pasto (fazenda_id, nome, area_ha, capacidade_ua, status) VALUES (?,?,?,?,?)",
            (faz_id, "Pasto 1", 10.0, 8.0, "ativo"))
    execute(conn, "INSERT INTO pasto (fazenda_id, nome, area_ha, capacidade_ua, status) VALUES (?,?,?,?,?)",
            (faz_id, "Pasto 2", 15.0, 12.0, "ativo"))
    pastos = query_df(conn, "SELECT id FROM pasto WHERE fazenda_id=? ORDER BY id;", (faz_id,))["id"].tolist()

    execute(conn, "INSERT INTO lote (fazenda_id, nome, categoria, origem, data_criacao, status, pasto_id) VALUES (?,?,?,?,?,?,?)",
            (faz_id, "Novilhas 2023", "novilhas", "nascido", "2023-01-01", "ativo", pastos[0]))
    execute(conn, "INSERT INTO lote (fazenda_id, nome, categoria, origem, data_criacao, status, pasto_id) VALUES (?,?,?,?,?,?,?)",
            (faz_id, "Vacas Paridas", "vacas", "nascido", "2022-08-01", "ativo", pastos[1]))
    lotes = query_df(conn, "SELECT id, categoria FROM lote WHERE fazenda_id=? ORDER BY id;", (faz_id,))

    for i in range(1,7):
        execute(conn, """INSERT INTO animal (fazenda_id, lote_id, brinco, sexo, raca, data_nascimento, status)
                         VALUES (?,?,?,?,?,?,?)""",
                (faz_id, int(lotes.iloc[0]["id"]), f"N{i:03d}", "F", "Braford", "2023-03-15", "ativo"))
    for i in range(1,5):
        execute(conn, """INSERT INTO animal (fazenda_id, lote_id, brinco, sexo, raca, data_nascimento, status)
                         VALUES (?,?,?,?,?,?,?)""",
                (faz_id, int(lotes.iloc[1]["id"]), f"V{i:03d}", "F", "Angus", "2020-09-10", "ativo"))

    all_animals = query_df(conn, "SELECT id FROM animal WHERE fazenda_id=?;", (faz_id,))["id"].tolist()
    today = date.today()
    for aid in all_animals:
        d1 = today - timedelta(days=90)
        d2 = today - timedelta(days=30)
        execute(conn, "INSERT INTO pesagem (animal_id, data, peso_kg, condicao_corporal) VALUES (?,?,?,?)",
                (aid, d1.isoformat(), 260 + (aid % 40), 3.0))
        execute(conn, "INSERT INTO pesagem (animal_id, data, peso_kg, condicao_corporal) VALUES (?,?,?,?)",
                (aid, d2.isoformat(), 280 + (aid % 40), 3.0))

# ------------------------------
# Funções de negócio / cálculos
# ------------------------------
def get_ua_factors(conn) -> Dict[str, float]:
    df = query_df(conn, "SELECT value FROM config WHERE key='ua_fatores';")
    if df.empty:
        return DEFAULT_UA_FACTORS
    try:
        return json.loads(df.loc[0, "value"])
    except Exception:
        return DEFAULT_UA_FACTORS

def set_ua_factors(conn, factors: Dict[str, float]):
    execute(conn, "INSERT OR REPLACE INTO config(key, value) VALUES(?, ?);",
            ("ua_fatores", json.dumps(factors)))

def calc_gmd_for_animal(conn, animal_id: int) -> Optional[float]:
    df = query_df(conn, "SELECT data, peso_kg FROM pesagem WHERE animal_id=? ORDER BY date(data) DESC LIMIT 2;", (animal_id,))
    if len(df) < 2:
        return None
    p0 = float(df.iloc[1]["peso_kg"])
    p1 = float(df.iloc[0]["peso_kg"])
    d0 = datetime.fromisoformat(df.iloc[1]["data"]).date()
    d1 = datetime.fromisoformat(df.iloc[0]["data"]).date()
    days = (d1 - d0).days or 1
    return (p1 - p0) / days

def kpis_dashboard(conn) -> Dict[str, Any]:
    kpis: Dict[str, Any] = {}
    total = query_df(conn, "SELECT COUNT(*) AS n FROM animal WHERE status='ativo';").loc[0,"n"]
    kpis["Animais ativos"] = int(total)

    df_tot = query_df(conn, "SELECT COUNT(*) AS n FROM animal;")
    df_mort = query_df(conn, "SELECT COUNT(*) AS n FROM animal WHERE status='morto';")
    total_hist = int(df_tot.loc[0,"n"] or 0)
    mortos = int(df_mort.loc[0,"n"] or 0)
    kpis["Mortalidade (%)"] = round((mortos / total_hist * 100) if total_hist else 0.0, 2)

    cutoff = (date.today() - timedelta(days=365)).isoformat()
    df_exp = query_df(conn, """
        SELECT DISTINCT femea_id FROM reproducao
        WHERE tipo_evento IN ('inseminacao','monta') AND date(data_evento) >= date(?);
    """, (cutoff,))
    df_prenhe = query_df(conn, """
        SELECT DISTINCT femea_id FROM reproducao
        WHERE tipo_evento='diagnostico' AND resultado='prenhe' AND date(data_evento) >= date(?);
    """, (cutoff,))
    expostas = set(df_exp["femea_id"].tolist())
    prenhes = set(df_prenhe["femea_id"].tolist())
    taxa_prenhez = (len(prenhes) / len(expostas) * 100) if expostas else 0.0
    kpis["Taxa de prenhez (%)"] = round(taxa_prenhez, 2)

    df_desm = query_df(conn, """
        SELECT COUNT(*) AS n FROM reproducao
        WHERE tipo_evento='desmama' AND date(data_evento) >= date(?);
    """, (cutoff,))
    desm = int(df_desm.loc[0,"n"] or 0)
    kpis["Desmame (n 12m)"] = desm

    ids = query_df(conn, "SELECT id FROM animal WHERE status='ativo';")["id"].tolist()
    gmds = [calc_gmd_for_animal(conn, a) for a in ids]
    gmds = [g for g in gmds if g is not None]
    kpis["GMD médio (kg/dia)"] = round(float(sum(gmds)/len(gmds)) if gmds else 0.0, 3)

    return kpis

def lotacao_por_pasto(conn) -> pd.DataFrame:
    factors = get_ua_factors(conn)
    sql = """
        SELECT p.id as pasto_id, p.nome as pasto, p.area_ha,
               l.id as lote_id, l.categoria
        FROM pasto p
        LEFT JOIN lote l ON l.pasto_id = p.id
        ORDER BY p.id;
    """
    df = query_df(conn, sql)
    if df.empty:
        return pd.DataFrame(columns=["Pasto","Área (ha)","UA","UA/ha"])
    df_anim = query_df(conn, "SELECT lote_id, COUNT(*) as cabeças FROM animal WHERE status='ativo' GROUP BY lote_id;")
    anim_map = {int(r["lote_id"]): int(r["cabeças"]) for _, r in df_anim.iterrows() if pd.notna(r["lote_id"])}

    rows = []
    for pid, g in df.groupby(["pasto_id","pasto","area_ha"], dropna=False):
        ua = 0.0
        for _, row in g.iterrows():
            if pd.isna(row["lote_id"]):
                continue
            categoria = (row["categoria"] or "").lower()
            cabe = anim_map.get(int(row["lote_id"]), 0)
            fator = float(factors.get(categoria, 1.0))
            ua += cabe * fator
        area = float(pid[2] or 0.0)
        rows.append({
            "Pasto": pid[1],
            "Área (ha)": area,
            "UA": round(ua,2),
            "UA/ha": round(ua/area, 3) if area > 0 else 0.0
        })
    return pd.DataFrame(rows)

def arrobas_produzidas_periodo(conn, data_ini: str, data_fim: str) -> float:
    df_v = query_df(conn, """
        SELECT SUM(quantidade * (peso_medio_kg/15.0)) as arrobas
        FROM compravenda
        WHERE tipo='venda' AND date(data) BETWEEN date(?) AND date(?);
    """, (data_ini, data_fim))
    df_c = query_df(conn, """
        SELECT SUM(quantidade * (peso_medio_kg/15.0)) as arrobas
        FROM compravenda
        WHERE tipo='compra' AND date(data) BETWEEN date(?) AND date(?);
    """, (data_ini, data_fim))
    v = float(df_v.loc[0,"arrobas"] or 0.0)
    c = float(df_c.loc[0,"arrobas"] or 0.0)
    return max(v - c, 0.0)

def custo_por_arroba(conn, data_ini: str, data_fim: str) -> float:
    df_custo = query_df(conn, """
        SELECT SUM(valor_brl) as total FROM custoreceita
        WHERE tipo='custo' AND date(data) BETWEEN date(?) AND date(?);
    """, (data_ini, data_fim))
    total = float(df_custo.loc[0,"total"] or 0.0)
    arrobas = arrobas_produzidas_periodo(conn, data_ini, data_fim)
    return (total / arrobas) if arrobas > 0 else 0.0

# ------------------------------
# UI Helpers
# ------------------------------
def date_to_iso(d: date) -> str:
    return d.isoformat()

def iso_to_date(s: str) -> date:
    try:
        return datetime.fromisoformat(s).date()
    except Exception:
        return date.today()

def crud_table(st_obj, df: pd.DataFrame, title: str):
    st_obj.subheader(title)
    st_obj.dataframe(df, use_container_width=True, hide_index=True)

# ------------------------------
# Páginas
# ------------------------------
def page_dashboard(conn):
    st.title("🐂 Gestão de Gado - Dashboard")

    k = kpis_dashboard(conn)
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Animais ativos", k["Animais ativos"])
    c2.metric("Mortalidade (%)", k["Mortalidade (%)"])
    c3.metric("Taxa de prenhez (%)", k["Taxa de prenhez (%)"])
    c4.metric("Desmame (n/12m)", k["Desmame (n 12m)"])
    c5.metric("GMD médio (kg/dia)", k["GMD médio (kg/dia)"])

    st.markdown("### Cabeças por categoria")
    df_cat = query_df(conn, """
        SELECT l.categoria, COUNT(*) as cabecas
        FROM animal a
        LEFT JOIN lote l ON a.lote_id = l.id
        WHERE a.status='ativo'
        GROUP BY l.categoria
        ORDER BY cabecas DESC;
    """)
    if not df_cat.empty:
        df_cat = df_cat.fillna("sem categoria").set_index("categoria")
        st.bar_chart(df_cat)
    else:
        st.info("Sem dados para exibir.")

    st.markdown("### Lotação (UA/ha) por pasto")
    df_lot = lotacao_por_pasto(conn)
    if not df_lot.empty:
        st.dataframe(df_lot, use_container_width=True, hide_index=True)
    else:
        st.info("Cadastre pastos e aloque lotes para ver a lotação.")

    st.markdown("### Financeiro")
    hoje = date.today()
    col_a, col_b, col_c = st.columns(3)
    data_ini = col_a.date_input("Início", date(hoje.year, hoje.month, 1), key="fin_data_ini")
    data_fim = col_b.date_input("Fim", hoje, key="fin_data_fim")
    if col_c.button("Calcular custo por @", key="fin_btn_cpa"):
        cpa = custo_por_arroba(conn, date_to_iso(data_ini), date_to_iso(data_fim))
        st.success(f"Custo por @ no período: R$ {cpa:,.2f}".replace(",", "X").replace(".", ",").replace("X","."))

def page_cadastros(conn):
    st.title("📇 Cadastros")
    tab1, tab2, tab3, tab4 = st.tabs(["Fazendas", "Pastos/Piquetes", "Lotes", "Animais"])

    # Fazendas
    with tab1:
        st.subheader("Fazendas")
        nome = st.text_input("Nome da fazenda", key="faz_nome")
        municipio = st.text_input("Município", key="faz_municipio")
        uf = st.text_input("UF", max_chars=2, key="faz_uf")
        area = st.number_input("Área total (ha)", min_value=0.0, step=0.1, key="faz_area")
        obs = st.text_area("Observações", key="faz_obs")
        if st.button("Salvar fazenda", key="btn_salvar_fazenda"):
            execute(conn, "INSERT INTO fazenda (nome, municipio, uf, area_total_ha, observacoes) VALUES (?,?,?,?,?)",
                    (nome, municipio, uf.upper(), area, obs))
            st.success("Fazenda salva!")
        df = query_df(conn, "SELECT * FROM fazenda ORDER BY id DESC;")
        crud_table(st, df, "Fazendas cadastradas")

    # Pastos
    with tab2:
        st.subheader("Pastos/Piquetes")
        df_faz = query_df(conn, "SELECT id, nome FROM fazenda;")
        faz_map = {r["nome"]: int(r["id"]) for _, r in df_faz.iterrows()}
        faz_sel = st.selectbox("Fazenda", options=list(faz_map.keys()) if faz_map else [], key="faz_pasto")
        nome = st.text_input("Nome do pasto", key="pasto_nome")
        area = st.number_input("Área (ha)", min_value=0.0, step=0.1, key="pasto_area")
        cap = st.number_input("Capacidade (UA)", min_value=0.0, step=0.1, key="pasto_cap")
        status = st.selectbox("Status", ["ativo","inativo"], key="status_pasto")
        if st.button("Salvar pasto", key="btn_salvar_pasto"):
            if not faz_map:
                st.error("Cadastre uma fazenda primeiro.")
            else:
                execute(conn, "INSERT INTO pasto (fazenda_id, nome, area_ha, capacidade_ua, status) VALUES (?,?,?,?,?)",
                        (faz_map[faz_sel], nome, area, cap, status))
                st.success("Pasto salvo!")
        df = query_df(conn, """
            SELECT p.id, f.nome as fazenda, p.nome, p.area_ha, p.capacidade_ua, p.status
            FROM pasto p JOIN fazenda f ON p.fazenda_id = f.id
            ORDER BY p.id DESC;
        """)
        crud_table(st, df, "Pastos cadastrados")

    # Lotes
    with tab3:
        st.subheader("Lotes")
        df_faz = query_df(conn, "SELECT id, nome FROM fazenda;")
        df_pasto = query_df(conn, "SELECT id, nome FROM pasto;")
        faz_map = {r["nome"]: int(r["id"]) for _, r in df_faz.iterrows()}
        pasto_map = {r["nome"]: int(r["id"]) for _, r in df_pasto.iterrows()}
        faz_sel = st.selectbox("Fazenda", options=list(faz_map.keys()) if faz_map else [], key="faz_lote")
        nome = st.text_input("Nome do lote", key="lote_nome")
        categoria = st.selectbox("Categoria", ["bezerros","bezerras","novilhos","novilhas","vacas","touros"], key="lote_categoria")
        origem = st.selectbox("Origem", ["nascido","compra"], key="lote_origem")
        data_criacao = st.date_input("Data criação", date.today(), key="lote_data_criacao")
        pasto_sel = st.selectbox("Pasto atual", options=list(pasto_map.keys()) if pasto_map else [], key="lote_pasto_atual")
        status = st.selectbox("Status", ["ativo","inativo"], key="status_lote")
        if st.button("Salvar lote", key="btn_salvar_lote"):
            if not faz_map:
                st.error("Cadastre uma fazenda primeiro.")
            else:
                execute(conn, """INSERT INTO lote (fazenda_id, nome, categoria, origem, data_criacao, status, pasto_id)
                                 VALUES (?,?,?,?,?,?,?)""",
                        (faz_map[faz_sel], nome, categoria, origem, date_to_iso(data_criacao), status, pasto_map.get(pasto_sel)))
                st.success("Lote salvo!")
        df = query_df(conn, """
            SELECT l.id, f.nome as fazenda, l.nome, l.categoria, l.origem, l.data_criacao, l.status, p.nome as pasto
            FROM lote l
            JOIN fazenda f ON l.fazenda_id = f.id
            LEFT JOIN pasto p ON l.pasto_id = p.id
            ORDER BY l.id DESC;
        """)
        crud_table(st, df, "Lotes cadastrados")

    # Animais
    with tab4:
        st.subheader("Animais")
        df_faz = query_df(conn, "SELECT id, nome FROM fazenda;")
        df_lote = query_df(conn, "SELECT id, nome FROM lote;")
        faz_map = {r["nome"]: int(r["id"]) for _, r in df_faz.iterrows()}
        lote_map = {r["nome"]: int(r["id"]) for _, r in df_lote.iterrows()}
        faz_sel = st.selectbox("Fazenda", options=list(faz_map.keys()) if faz_map else [], key="faz_animal")
        lote_sel = st.selectbox("Lote", options=list(lote_map.keys()) if lote_map else [], key="animal_lote")
        brinco = st.text_input("Brinco", key="animal_brinco")
        sexo = st.selectbox("Sexo", ["M","F"], key="animal_sexo")
        raca = st.text_input("Raça", value="Angus", key="animal_raca")
        data_nasc = st.date_input("Data de nascimento", value=date(2023,1,1), key="animal_data_nasc")
        sisbov = st.text_input("SISBOV (opcional)", key="animal_sisbov")
        pelagem = st.text_input("Pelagem (opcional)", key="animal_pelagem")
        status = st.selectbox("Status", ["ativo","vendido","morto"], key="status_animal")
        if st.button("Salvar animal", key="btn_salvar_animal"):
            if not faz_map:
                st.error("Cadastre uma fazenda primeiro.")
            else:
                try:
                    execute(conn, """INSERT INTO animal (fazenda_id, lote_id, brinco, sexo, raca, data_nascimento, sisbov, pelagem, status)
                                     VALUES (?,?,?,?,?,?,?,?,?)""",
                            (faz_map[faz_sel], lote_map.get(lote_sel), brinco, sexo, raca, date_to_iso(data_nasc), sisbov, pelagem, status))
                    st.success("Animal salvo!")
                except sqlite3.IntegrityError as e:
                    st.error(f"Erro ao salvar (brinco duplicado na fazenda?): {e}")
        df = query_df(conn, """
            SELECT a.id, f.nome as fazenda, l.nome as lote, a.brinco, a.sexo, a.raca, a.data_nascimento, a.status
            FROM animal a
            JOIN fazenda f ON a.fazenda_id = f.id
            LEFT JOIN lote l ON a.lote_id = l.id
            ORDER BY a.id DESC;
        """)
        crud_table(st, df, "Animais cadastrados")

def page_pesagens(conn):
    st.title("⚖️ Pesagens")
    df_anim = query_df(conn, "SELECT id, brinco FROM animal WHERE status='ativo' ORDER BY brinco;")
    anim_map = {r["brinco"]: int(r["id"]) for _, r in df_anim.iterrows()}
    if not anim_map:
        st.info("Cadastre animais ativos para registrar pesagens.")
        return
    brinco = st.selectbox("Animal (brinco)", list(anim_map.keys()), key="pes_brinco")
    data_p = st.date_input("Data", date.today(), key="pes_data")
    peso = st.number_input("Peso (kg)", min_value=0.0, step=1.0, key="pes_peso")
    cc = st.number_input("Condição corporal (1-5)", min_value=1.0, max_value=5.0, step=0.1, key="pes_cc")
    obs = st.text_area("Observações", key="pes_obs")
    if st.button("Salvar pesagem", key="btn_salvar_pesagem"):
        execute(conn, "INSERT INTO pesagem (animal_id, data, peso_kg, condicao_corporal, observacoes) VALUES (?,?,?,?,?)",
                (anim_map[brinco], date_to_iso(data_p), peso, cc, obs))
        st.success("Pesagem salva!")

    st.markdown("### Últimas pesagens")
    df = query_df(conn, """
        SELECT a.brinco, p.data, p.peso_kg, p.condicao_corporal
        FROM pesagem p JOIN animal a ON p.animal_id = a.id
        ORDER BY date(p.data) DESC, a.brinco;
    """)
    crud_table(st, df, "Pesagens")

def page_sanidade(conn):
    st.title("💉 Sanidade")
    modo = st.radio("Lançar para", ["Animal", "Lote"], horizontal=True, key="san_modo")
    df_anim = query_df(conn, "SELECT id, brinco FROM animal WHERE status='ativo' ORDER BY brinco;")
    df_lote = query_df(conn, "SELECT id, nome FROM lote ORDER BY nome;")
    anim_map = {r["brinco"]: int(r["id"]) for _, r in df_anim.iterrows()}
    lote_map = {r["nome"]: int(r["id"]) for _, r in df_lote.iterrows()}
    alvo_id = None
    if modo == "Animal" and anim_map:
        brinco = st.selectbox("Animal (brinco)", list(anim_map.keys()), key="san_brinco")
        alvo_id = anim_map[brinco]
    elif modo == "Lote" and lote_map:
        nome = st.selectbox("Lote", list(lote_map.keys()), key="san_lote")
        alvo_id = lote_map[nome]

    data_s = st.date_input("Data", date.today(), key="san_data")
    tipo = st.selectbox("Tipo", ["vacina","vermifugo","ectoparasita","antibiótico","casco","outro"], key="san_tipo")
    produto = st.text_input("Produto", key="san_produto")
    dose = st.text_input("Dose / volume", key="san_dose")
    lote_prod = st.text_input("Lote do produto", key="san_loteprod")
    resp = st.text_input("Responsável", value="Equipe", key="san_resp")
    obs = st.text_area("Observações", key="san_obs")
    if st.button("Salvar sanidade", key="btn_salvar_sanidade"):
        if modo == "Animal" and alvo_id:
            execute(conn, """INSERT INTO sanidade (animal_id, data, tipo, produto, dose, lote_produto, responsavel, observacoes)
                             VALUES (?,?,?,?,?,?,?,?)""",
                    (alvo_id, date_to_iso(data_s), tipo, produto, dose, lote_prod, resp, obs))
        elif modo == "Lote" and alvo_id:
            execute(conn, """INSERT INTO sanidade (lote_id, data, tipo, produto, dose, lote_produto, responsavel, observacoes)
                             VALUES (?,?,?,?,?,?,?,?)""",
                    (alvo_id, date_to_iso(data_s), tipo, produto, dose, lote_prod, resp, obs))
        st.success("Registro de sanidade salvo!")

    st.markdown("### Registros recentes")
    df = query_df(conn, """
        SELECT s.data, COALESCE(a.brinco, l.nome) AS alvo, s.tipo, s.produto, s.dose, s.responsavel
        FROM sanidade s
        LEFT JOIN animal a ON s.animal_id = a.id
        LEFT JOIN lote l ON s.lote_id = l.id
        ORDER BY date(s.data) DESC;
    """)
    crud_table(st, df, "Sanidade")

def page_reproducao(conn):
    st.title("🐄 Reprodução")
    df_fem = query_df(conn, "SELECT id, brinco FROM animal WHERE sexo='F' AND status='ativo' ORDER BY brinco;")
    fem_map = {r["brinco"]: int(r["id"]) for _, r in df_fem.iterrows()}
    if not fem_map:
        st.info("Cadastre fêmeas ativas para lançar reprodução.")
        return

    femea = st.selectbox("Fêmea (brinco)", list(fem_map.keys()), key="rep_femea")
    tipo_evento = st.selectbox("Tipo de evento", ["cio","protocolo_inicio","inseminacao","monta","diagnostico","parto","aborto","desmama"], key="rep_tipo_evento")
    metodo = st.selectbox("Método", ["","IA","IATF","monta"], key="rep_metodo")
    macho_id = None
    semen = ""
    col1, col2 = st.columns(2)
    if tipo_evento in ("inseminacao","monta"):
        modo_macho = col1.selectbox("Usar", ["Sêmen (código)", "Macho (brinco)"], key="rep_modo_macho")
        if modo_macho == "Sêmen (código)":
            semen = col2.text_input("Código do sêmen", key="rep_semen")
        else:
            df_macho = query_df(conn, "SELECT id, brinco FROM animal WHERE sexo='M' AND status='ativo' ORDER BY brinco;")
            macho_map = {r["brinco"]: int(r["id"]) for _, r in df_macho.iterrows()}
            if macho_map:
                macho_sel = col2.selectbox("Macho (brinco)", list(macho_map.keys()), key="rep_macho_sel")
                macho_id = macho_map[macho_sel]
    resultado = ""
    if tipo_evento == "diagnostico":
        resultado = st.selectbox("Resultado", ["prenhe","nao"], key="rep_resultado")
    data_e = st.date_input("Data do evento", date.today(), key="rep_data_evento")
    obs = st.text_area("Observações", key="rep_obs")

    criar_bezerro = False
    if tipo_evento == "parto":
        criar_bezerro = st.checkbox("Criar bezerro automaticamente", key="rep_criar_bezerro")
    if st.button("Salvar evento", key="btn_salvar_rep"):
        bezerro_id = None
        if tipo_evento == "parto" and criar_bezerro:
            faz_id = query_df(conn, "SELECT fazenda_id FROM animal WHERE id=?;", (fem_map[femea],)).loc[0,"fazenda_id"]
            lote_id = query_df(conn, "SELECT lote_id FROM animal WHERE id=?;", (fem_map[femea],)).loc[0,"lote_id"]
            brinco_bz = f"BZ{int(datetime.now().timestamp())%100000}"
            execute(conn, """INSERT INTO animal (fazenda_id, lote_id, brinco, sexo, raca, data_nascimento, status)
                             VALUES (?,?,?,?,?,?,?)""",
                    (faz_id, lote_id, brinco_bz, "M", "Cruzamento", date_to_iso(date.today()), "ativo"))
            bezerro_id = query_df(conn, "SELECT id FROM animal WHERE brinco=?;", (brinco_bz,)).loc[0,"id"]

        execute(conn, """INSERT INTO reproducao (femea_id, macho_id, semen, metodo, data_evento, tipo_evento, resultado, bezerro_id, observacoes)
                         VALUES (?,?,?,?,?,?,?,?,?)""",
                (fem_map[femea], macho_id, semen, metodo if metodo else None, date_to_iso(data_e), tipo_evento, resultado if resultado else None, bezerro_id, obs))
        st.success("Evento salvo!")

    st.markdown("### Eventos recentes")
    df = query_df(conn, """
        SELECT r.data_evento, af.brinco as femea, COALESCE(am.brinco, r.semen) as macho_ou_semen,
               r.metodo, r.tipo_evento, r.resultado
        FROM reproducao r
        JOIN animal af ON r.femea_id = af.id
        LEFT JOIN animal am ON r.macho_id = am.id
        ORDER BY date(r.data_evento) DESC;
    """)
    crud_table(st, df, "Reprodução")

def page_movimentacao(conn):
    st.title("🔀 Movimentações de Lote")
    df_lote = query_df(conn, "SELECT id, nome, pasto_id FROM lote ORDER BY nome;")
    df_pasto = query_df(conn, "SELECT id, nome FROM pasto ORDER BY nome;")
    if df_lote.empty or df_pasto.empty:
        st.info("Cadastre lotes e pastos para movimentar.")
        return
    lote_map = {r["nome"]: int(r["id"]) for _, r in df_lote.iterrows()}
    pasto_map = {r["nome"]: int(r["id"]) for _, r in df_pasto.iterrows()}
    lote_sel = st.selectbox("Lote", list(lote_map.keys()), key="mov_lote")
    atual = df_lote.set_index("id").loc[lote_map[lote_sel], "pasto_id"]
    atual_nome = df_pasto.set_index("id").loc[atual, "nome"] if pd.notna(atual) else "—"
    st.write(f"Pasto atual: **{atual_nome}**")
    pasto_dest = st.selectbox("Pasto destino", list(pasto_map.keys()), key="mov_pasto_dest")
    data_m = st.date_input("Data", date.today(), key="mov_data")
    qtd = st.number_input("Quantidade (cabeças) [opcional]", min_value=0, step=1, key="mov_qtd")
    motivo = st.text_input("Motivo", value="rotação", key="mov_motivo")
    resp = st.text_input("Responsável", value="Equipe", key="mov_resp")
    if st.button("Mover", key="btn_mover"):
        execute(conn, """INSERT INTO movimentacao (data, lote_id, pasto_origem_id, pasto_destino_id, quantidade, motivo, responsavel)
                         VALUES (?,?,?,?,?,?,?)""",
                (date_to_iso(data_m), lote_map[lote_sel], int(atual) if pd.notna(atual) else None, pasto_map[pasto_dest], int(qtd) if qtd else None, motivo, resp))
        execute(conn, "UPDATE lote SET pasto_id=? WHERE id=?;", (pasto_map[pasto_dest], lote_map[lote_sel]))
        st.success("Movimentação registrada e lote atualizado!")

    st.markdown("### Histórico")
    df = query_df(conn, """
        SELECT m.data, l.nome as lote, po.nome as origem, pd.nome as destino, m.quantidade, m.motivo
        FROM movimentacao m
        JOIN lote l ON m.lote_id = l.id
        LEFT JOIN pasto po ON m.pasto_origem_id = po.id
        LEFT JOIN pasto pd ON m.pasto_destino_id = pd.id
        ORDER BY date(m.data) DESC;
    """)
    crud_table(st, df, "Movimentações")

def page_financeiro(conn):
    st.title("💰 Financeiro")
    tab1, tab2 = st.tabs(["Compras/Vendas", "Custos/Receitas"])
    with tab1:
        tipo = st.selectbox("Tipo", ["compra","venda"], key="fin_cv_tipo")
        data_ = st.date_input("Data", date.today(), key="fin_cv_data")
        qtd = st.number_input("Quantidade (cabeças)", min_value=1, step=1, key="fin_cv_qtd")
        peso_med = st.number_input("Peso médio (kg)", min_value=1.0, step=1.0, key="fin_cv_peso")
        preco_kg = st.number_input("Preço por kg (R$)", min_value=0.0, step=0.1, key="fin_cv_preco")
        contraparte = st.text_input("Comprador/Vendedor", key="fin_cv_contraparte")
        nf = st.text_input("Nota fiscal", key="fin_cv_nf")
        frete = st.number_input("Frete (R$)", min_value=0.0, step=1.0, key="fin_cv_frete")
        comissao = st.number_input("Comissão (R$)", min_value=0.0, step=1.0, key="fin_cv_comissao")
        taxa = st.number_input("Taxa (R$)", min_value=0.0, step=1.0, key="fin_cv_taxa")
        obs = st.text_area("Observações", key="fin_cv_obs")
        if st.button("Salvar compra/venda", key="btn_fin_salvar_cv"):
            execute(conn, """INSERT INTO compravenda (tipo, data, quantidade, peso_medio_kg, preco_por_arroba, contraparte, nota_fiscal, frete, comissao, taxa, observacoes)
                             VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                    (tipo, date_to_iso(data_), int(qtd), peso_med, preco_kg, contraparte, nf, frete, comissao, taxa, obs))
            st.success("Registro salvo!")

        df = query_df(conn, "SELECT * FROM compravenda ORDER BY date(data) DESC;")
        crud_table(st, df, "Compras/Vendas")

    with tab2:
        tipo = st.selectbox("Tipo", ["custo","receita"], key="fin_cr_tipo")
        categoria = st.text_input("Categoria (ração, mineral, vacina, venda gado, etc.)", key="fin_cr_categoria")
        data_ = st.date_input("Data", date.today(), key="fin_cr_data")
        valor = st.number_input("Valor (R$)", min_value=0.0, step=1.0, key="fin_cr_valor")
        df_faz = query_df(conn, "SELECT id, nome FROM fazenda;")
        faz_map = {r["nome"]: int(r["id"]) for _, r in df_faz.iterrows()}
        faz_sel = st.selectbox("Fazenda (opcional)", ["—"] + list(faz_map.keys()), key="fin_cr_fazenda")
        obs = st.text_area("Observações", key="fin_cr_obs")
        if st.button("Salvar lançamento", key="btn_fin_salvar_cr"):
            execute(conn, """INSERT INTO custoreceita (tipo, categoria, data, valor_brl, fazenda_id, observacoes)
                             VALUES (?,?,?,?,?,?)""",
                    (tipo, categoria, date_to_iso(data_), valor, None if faz_sel=="—" else faz_map[faz_sel], obs))
            st.success("Lançamento salvo!")

        df = query_df(conn, """
            SELECT c.id, c.tipo, c.categoria, c.data, c.valor_brl, f.nome as fazenda
            FROM custoreceita c
            LEFT JOIN fazenda f ON c.fazenda_id = f.id
            ORDER BY date(c.data) DESC;
        """)
        crud_table(st, df, "Custos/Receitas")

def page_agenda(conn):
    st.title("🗓️ Agenda e Tarefas")
    titulo = st.text_input("Título", key="agd_titulo")
    desc = st.text_area("Descrição", key="agd_desc")

    # Streamlit não tem datetime_input: usamos date + time e combinamos
    d_part = st.date_input("Data", date.today(), key="agd_data")
    t_part = st.time_input("Hora", datetime.now().time(), key="agd_hora")
    data_h = datetime.combine(d_part, t_part)

    resp = st.text_input("Responsável", value="Equipe", key="agd_resp")
    ref_tipo = st.selectbox("Relacionado a", ["—","animal","lote","fazenda"], key="agd_ref_tipo")
    ref_id = None
    if ref_tipo == "animal":
        df = query_df(conn, "SELECT id, brinco as nome FROM animal ORDER BY brinco;")
    elif ref_tipo == "lote":
        df = query_df(conn, "SELECT id, nome FROM lote ORDER BY nome;")
    elif ref_tipo == "fazenda":
        df = query_df(conn, "SELECT id, nome FROM fazenda ORDER BY nome;")
    else:
        df = pd.DataFrame()
    if not df.empty:
        mapa = {r["nome"]: int(r["id"]) for _, r in df.iterrows()}
        sel = st.selectbox("Referência", list(mapa.keys()), key="agd_ref_sel")
        ref_id = mapa[sel]
    status = st.selectbox("Status", ["pendente","feito"], key="agd_status")
    if st.button("Salvar tarefa", key="btn_agd_salvar"):
        execute(conn, """INSERT INTO tarefa (titulo, descricao, data_hora, responsavel, ref_tipo, ref_id, status)
                         VALUES (?,?,?,?,?,?,?)""",
                (titulo, desc, data_h.isoformat(sep=" ", timespec="minutes"), resp, ref_tipo if ref_tipo!="—" else None, ref_id, status))
        st.success("Tarefa salva!")

    st.markdown("### Próximas tarefas")
    df = query_df(conn, "SELECT * FROM tarefa ORDER BY datetime(data_hora) ASC;")
    crud_table(st, df, "Tarefas")

def page_import_export(conn):
    st.title("⬆️⬇️ Importar / Exportar")
    st.info("Exporte tabelas para CSV ou importe de um arquivo CSV (colunas devem bater).")

    tabelas = ["fazenda","pasto","lote","animal","pesagem","sanidade","reproducao","movimentacao","compravenda","custoreceita","tarefa","usuario","config"]
    exp_tab = st.selectbox("Tabela para exportar", tabelas, key="imp_exp_tab")
    if st.button("Exportar CSV", key="btn_export_csv"):
        df = query_df(conn, f"SELECT * FROM {exp_tab};")
        csv = df.to_csv(index=False).encode("utf-8")
        st.download_button("Baixar CSV", csv, file_name=f"{exp_tab}.csv", mime="text/csv")

    st.divider()
    imp_tab = st.selectbox("Tabela para importar", tabelas, key="imp_tab")
    file = st.file_uploader("Selecione um CSV", type=["csv"], key="imp_file")
    if file is not None:
        df = pd.read_csv(file)
        st.write("Pré-visualização:")
        st.dataframe(df.head(), use_container_width=True, hide_index=True)
        if st.button("Importar (append)", key="btn_import_append"):
            try:
                df.to_sql(imp_tab, get_conn(), if_exists="append", index=False)
                st.success(f"Importado para {imp_tab}!")
            except Exception as e:
                st.error(f"Erro ao importar: {e}")

def page_config(conn):
    st.title("⚙️ Configurações")
    st.subheader("Fatores de UA por categoria")
    factors = get_ua_factors(conn)
    cols = st.columns(3)
    for i, cat in enumerate(["bezerros","bezerras","novilhos","novilhas","vacas","touros"]):
        factors[cat] = cols[i%3].number_input(f"{cat}", value=float(factors.get(cat, 1.0)), step=0.05, key=f"ua_{cat}")
    if st.button("Salvar fatores UA", key="btn_salvar_ua"):
        set_ua_factors(conn, factors)
        st.success("Fatores atualizados!")

    st.subheader("Ferramentas do banco")
    col1, col2 = st.columns(2)
    with col1:
        if st.button("Recriar banco vazio (apaga boi_data.db)", key="btn_recriar_db"):
            try:
                conn.close()
            except:
                pass
            if os.path.exists(DB_PATH):
                os.remove(DB_PATH)
            conn2 = get_conn()
            init_db(conn2)
            st.success("Banco recriado vazio. Recarregue a página (R).")
    with col2:
        if st.button("Carregar dados de exemplo", key="btn_carregar_demo"):
            seed_demo(conn)
            st.success("Dados de exemplo carregados! Abra o Dashboard para visualizar.")

# ------------------------------
# App principal
# ------------------------------
def main():
    st.set_page_config(page_title="Gestão de Gado", page_icon="🐂", layout="wide")
    conn = get_conn()
    init_db(conn)  # sem seed automático

    menu = st.sidebar.radio("Menu", [
        "Dashboard",
        "Cadastros",
        "Pesagens",
        "Sanidade",
        "Reprodução",
        "Movimentações",
        "Financeiro",
        "Agenda",
        "Importar/Exportar",
        "Configurações"
    ], key="menu_radio")

    if menu == "Dashboard":
        page_dashboard(conn)
    elif menu == "Cadastros":
        page_cadastros(conn)
    elif menu == "Pesagens":
        page_pesagens(conn)
    elif menu == "Sanidade":
        page_sanidade(conn)
    elif menu == "Reprodução":
        page_reproducao(conn)
    elif menu == "Movimentações":
        page_movimentacao(conn)
    elif menu == "Financeiro":
        page_financeiro(conn)
    elif menu == "Agenda":
        page_agenda(conn)
    elif menu == "Importar/Exportar":
        page_import_export(conn)
    elif menu == "Configurações":
        page_config(conn)

if __name__ == "__main__":
    main()
