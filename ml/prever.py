"""
Previsões mensais das séries de analytics.serie_mensal (preços, câmbio, comércio exterior, abates).

Para cada série com histórico suficiente, a série é dividida em três partes:

  treino ............................ | bloco de seleção | bloco de teste (últimos T meses)

  1. SELEÇÃO: cada modelo é avaliado com origem rolante dentro da parte anterior ao teste.
     Em cada origem o modelo é treinado com os dados até ali e prevê os HORIZONTE meses seguintes
     COMPLETOS (nenhuma origem tem o horizonte truncado). Escolhe-se o modelo de menor sMAPE.
  2. TESTE: o modelo escolhido e o ingênuo (último valor) são avaliados no bloco final, que não
     participou da escolha, também com origem rolante e horizonte completo. Daí saem o erro
     fora da amostra por horizonte (1 a HORIZONTE meses), o MASE e o ganho sobre o ingênuo.
  3. PREVISÃO: o escolhido é reajustado com todo o histórico e prevê os próximos HORIZONTE meses,
     com faixa de ~80% calculada a partir dos erros relativos de cada horizonte.

Grava no Postgres (schema ml) e o Power BI lê pela view analytics."fPrevisoes".

Uso:   python ml\\prever.py                 (todas as séries elegíveis)
       python ml\\prever.py --horizonte 12  (prevê 12 meses)
       python ml\\prever.py --serie "%Boi Gordo%"  (só séries que casam com o padrão)
Requer: pip install pandas numpy statsmodels scikit-learn psycopg[binary]
Conexão: mesmas variáveis do carga_raw.py (PGHOST, PGPORT, PGDATABASE, PGUSER, PGPASSWORD).
"""
from __future__ import annotations

import argparse
import os
import time
import warnings
from datetime import date

import numpy as np
import pandas as pd
import psycopg

warnings.filterwarnings("ignore")  # statsmodels avisa muito em séries curtas
os.environ.setdefault("PYTHONWARNINGS", "ignore")

CONEXAO = dict(
    host=os.getenv("PGHOST", "localhost"),
    port=int(os.getenv("PGPORT", "5433")),
    dbname=os.getenv("PGDATABASE", "tendencia_mercado"),
    user=os.getenv("PGUSER", "admin"),
    password=os.getenv("PGPASSWORD"),
)

GRUPOS = ["Preço", "Câmbio", "Exportação", "Importação", "Abate", "Produção"]
GRUPOS_SOMA = {"Exportação", "Importação", "Abate", "Produção"}  # mês corrente fica de fora (incompleto)
MIN_MESES = 24          # histórico contínuo mínimo para entrar
MAX_ATRASO_MESES = 4    # série cujo último mês é mais antigo que isso (em relação ao mês atual) não é prevista
MAX_BURACO = 2          # meses faltando no meio da série que podem ser interpolados
Z80 = 1.2816            # faixa de ~80%


# --------------------------------------------------------------------------------------
# Modelos: cada um recebe a série (np.array, mensal) e devolve h previsões
# --------------------------------------------------------------------------------------

def m_ingenuo(y, h):
    return np.repeat(y[-1], h)


def m_sazonal_ingenuo(y, h):
    return np.array([y[len(y) - 12 + (i % 12)] for i in range(h)])


def m_drift(y, h):
    inc = (y[-1] - y[0]) / (len(y) - 1)
    return y[-1] + inc * np.arange(1, h + 1)


def m_holt(y, h):
    from statsmodels.tsa.holtwinters import ExponentialSmoothing
    return ExponentialSmoothing(y, trend="add", damped_trend=True,
                                initialization_method="estimated").fit().forecast(h)


def m_holt_winters(y, h):
    from statsmodels.tsa.holtwinters import ExponentialSmoothing
    return ExponentialSmoothing(y, trend="add", damped_trend=True, seasonal="add", seasonal_periods=12,
                                initialization_method="estimated").fit().forecast(h)


def _arima(ordem, sazonal=(0, 0, 0, 0)):
    def f(y, h):
        from statsmodels.tsa.statespace.sarimax import SARIMAX
        return SARIMAX(y, order=ordem, seasonal_order=sazonal,
                       enforce_stationarity=False, enforce_invertibility=False).fit(disp=False).forecast(h)
    return f


def m_random_forest(y, h, lags=3):
    """Random Forest sobre as variações mensais (para conseguir seguir tendência), previsão recursiva."""
    from sklearn.ensemble import RandomForestRegressor
    d = np.diff(y)
    X, alvo = [], []
    for t in range(lags, len(d)):
        X.append(d[t - lags:t]); alvo.append(d[t])
    rf = RandomForestRegressor(n_estimators=200, min_samples_leaf=2, random_state=42)
    rf.fit(np.array(X), np.array(alvo))
    hist, nivel, out = list(d), y[-1], []
    for _ in range(h):
        passo = rf.predict(np.array(hist[-lags:]).reshape(1, -1))[0]
        nivel += passo; hist.append(passo); out.append(nivel)
    return np.array(out)


def modelos_para(n):
    m = {"Ingênuo (último valor)": m_ingenuo, "Tendência linear (drift)": m_drift,
         "Holt amortecido (ETS)": m_holt, "ARIMA(0,1,1)": _arima((0, 1, 1)),
         "ARIMA(1,1,1)": _arima((1, 1, 1)), "Random Forest (variações)": m_random_forest}
    if n >= 24:
        m["Sazonal ingênuo (mesmo mês ano anterior)"] = m_sazonal_ingenuo
    if n >= 36:
        m["Holt-Winters sazonal (ETS)"] = m_holt_winters
    if n >= 48:
        m["SARIMA(0,1,1)(0,1,1)12"] = _arima((0, 1, 1), (0, 1, 1, 12))
    return m


# --------------------------------------------------------------------------------------

def smape(real, prev):
    real, prev = np.asarray(real, float), np.asarray(prev, float)
    den = (np.abs(real) + np.abs(prev)) / 2
    return float(np.mean(np.where(den == 0, 0, np.abs(real - prev) / den)) * 100)


def trecho_continuo(s: pd.Series) -> pd.Series:
    """Maior trecho de meses consecutivos que termina no último mês da série.
    Buracos de até MAX_BURACO meses são preenchidos por interpolação linear (ex.: um mês sem arquivo)."""
    s = s.dropna().sort_index()
    if len(s) > 1:
        s = s.reindex(pd.date_range(s.index[0], s.index[-1], freq="MS"))
        s = s.interpolate(limit=MAX_BURACO, limit_area="inside").dropna()
    meses = s.index.to_period("M")
    quebra = np.where(np.diff(meses.astype(int)) != 1)[0]
    return s.iloc[quebra[-1] + 1:] if len(quebra) else s


def sem_avisos(f):
    """statsmodels liga os próprios avisos ao ajustar; aqui eles são silenciados."""
    def g(*a, **k):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            return f(*a, **k)
    return g


def blocos(n, h):
    """Tamanho do bloco de teste e número de origens de seleção conforme o histórico."""
    if n >= 72:
        return 12, 12          # >= 6 anos: 12 meses de teste, 12 origens de seleção
    if n >= 48:
        return 12, 6
    return 6, 4                # séries curtas (24 a 47 meses): avaliação mais limitada


FATOR_EXPLOSAO = 3.0   # previsão acima de 3x o maior valor já observado é considerada divergente


def prever_seguro(f, y, h):
    """Aplica o modelo com uma trava de sanidade, igual na seleção, no teste e na previsão final:
    se o ajuste divergir (valor infinito, negativo numa série sem negativos ou maior que
    FATOR_EXPLOSAO vezes o máximo do histórico), usa-se o ingênuo naquela origem.
    Devolve (previsão, True se a trava foi acionada)."""
    p = np.asarray(f(y, h), float)
    nao_neg = np.all(y >= 0)
    teto = FATOR_EXPLOSAO * np.max(np.abs(y))
    ruim = (len(p) != h or not np.all(np.isfinite(p)) or np.any(np.abs(p) > teto)
            or (nao_neg and np.any(p < -0.5 * np.max(np.abs(y)))))
    if ruim:
        return m_ingenuo(y, h), True
    return (np.maximum(p, 0) if nao_neg else p), False


@sem_avisos
def avaliar(y, f, h, origens):
    """Origem rolante com horizonte completo. Devolve os pares (horizonte, real, previsto)."""
    pts = []
    for o in origens:
        p, _ = prever_seguro(f, y[:o], h)
        pts += [(k + 1, y[o + k], p[k]) for k in range(h)]
    return pts


def resumo(pts, h):
    a = np.array(pts, float)
    por_h = {k: smape(a[a[:, 0] == k, 1], a[a[:, 0] == k, 2]) for k in range(1, h + 1)}
    mae_h = {k: float(np.mean(np.abs(a[a[:, 0] == k, 1] - a[a[:, 0] == k, 2]))) for k in range(1, h + 1)}
    rel = {k: list((a[a[:, 0] == k, 1] - a[a[:, 0] == k, 2]) / np.where(a[a[:, 0] == k, 1] == 0, np.nan,
                                                                           a[a[:, 0] == k, 1])) for k in range(1, h + 1)}
    rel = {k: [v for v in vs if np.isfinite(v)] for k, vs in rel.items()}
    return dict(smape=smape(a[:, 1], a[:, 2]), mae=float(np.mean(np.abs(a[:, 1] - a[:, 2]))), n=len(a),
                por_h=por_h, mae_h=mae_h, rel=rel)


def validar(y, modelos, h):
    """Seleção (antes do bloco de teste) para todos os modelos; teste só para o escolhido e o ingênuo."""
    n = len(y)
    T, n_orig = blocos(n, h)
    fim_sel = n - T                                   # a seleção só enxerga y[:fim_sel]
    orig_sel = list(range(fim_sel - h - n_orig + 1, fim_sel - h + 1))
    orig_teste = list(range(fim_sel, n - h + 1))      # T - h + 1 origens, todas com horizonte completo
    sel = {}
    for nome, f in modelos.items():
        try:
            sel[nome] = resumo(avaliar(y[:fim_sel], f, h, orig_sel), h)
        except Exception as e:  # modelo que não converge nessa série fica de fora
            sel[nome] = dict(smape=np.inf, mae=np.inf, n=0, por_h={}, mae_h={}, rel={}, erro=str(e)[:200])
    melhor = min(sel, key=lambda k: sel[k]["smape"])
    teste = {}
    if np.isfinite(sel[melhor]["smape"]):
        for nome in {melhor, "Ingênuo (último valor)"}:
            try:
                teste[nome] = resumo(avaliar(y, modelos[nome], h, orig_teste), h)
            except Exception as e:
                teste[nome] = None
    # escala do MASE: erro médio do ingênuo de 1 passo dentro do treino (Hyndman e Koehler, 2006)
    escala = float(np.mean(np.abs(np.diff(y[:fim_sel])))) or np.nan
    return sel, teste, melhor, dict(T=T, n_orig=n_orig, inicio_teste=fim_sel, escala=escala)


def faixa_relativa(rel, h):
    """Desvio relativo (raiz do erro quadrático médio) de cada horizonte; se faltar, usa o anterior."""
    out = []
    for k in range(1, h + 1):
        v = rel.get(k, [])
        out.append(float(np.sqrt(np.mean(np.square(v)))) if v else (out[-1] if out else 0.0))
    return np.maximum.accumulate(np.array(out))     # incerteza não diminui com o horizonte


DDL = """
CREATE SCHEMA IF NOT EXISTS ml;
CREATE TABLE IF NOT EXISTS ml.rodadas (
    rodada_id serial PRIMARY KEY, executada_em timestamptz NOT NULL DEFAULT now(),
    horizonte int, n_series int, duracao_s numeric);
CREATE TABLE IF NOT EXISTS ml.avaliacao (
    rodada_id int REFERENCES ml.rodadas ON DELETE CASCADE, serie text, modelo text,
    smape numeric, mae numeric, n_pontos int, escolhido boolean, meses_treino int,
    inicio_treino date, fim_treino date, obs text);
CREATE TABLE IF NOT EXISTS ml.previsoes (
    rodada_id int REFERENCES ml.rodadas ON DELETE CASCADE, serie text, mes date, horizonte int,
    valor numeric, limite_inferior numeric, limite_superior numeric, modelo text);
CREATE INDEX IF NOT EXISTS ix_previsoes_rodada ON ml.previsoes (rodada_id, serie, mes);
-- colunas do bloco de teste (fora da amostra) — só preenchidas para o modelo escolhido e o ingênuo
ALTER TABLE ml.avaliacao ADD COLUMN IF NOT EXISTS smape_teste numeric;
ALTER TABLE ml.avaliacao ADD COLUMN IF NOT EXISTS mae_teste numeric;
ALTER TABLE ml.avaliacao ADD COLUMN IF NOT EXISTS mase_teste numeric;
ALTER TABLE ml.avaliacao ADD COLUMN IF NOT EXISTS n_pontos_teste int;
ALTER TABLE ml.avaliacao ADD COLUMN IF NOT EXISTS inicio_teste date;
ALTER TABLE ml.avaliacao ADD COLUMN IF NOT EXISTS origens_selecao int;
-- erro por horizonte (1 a H meses à frente), na seleção e no teste
CREATE TABLE IF NOT EXISTS ml.avaliacao_horizonte (
    rodada_id int REFERENCES ml.rodadas ON DELETE CASCADE, serie text, modelo text, fase text,
    horizonte int, smape numeric, mae numeric, n_pontos int);

-- Views do Power BI: recriadas a cada rodada (assim mudanças de colunas não dão erro)
DROP VIEW IF EXISTS analytics."fPrevisoes", analytics."fAvaliacaoModelos", analytics."dSeriePrevisao",
    analytics."fErroHorizonte";

-- Para o Power BI: histórico real + previsão da última rodada, numa tabela só
CREATE OR REPLACE VIEW analytics."fPrevisoes" AS
WITH ult AS (SELECT max(rodada_id) AS id FROM ml.rodadas WHERE n_series > 0),
esc AS (SELECT a.* FROM ml.avaliacao a, ult WHERE a.rodada_id = ult.id AND a.escolhido),
cat AS (SELECT DISTINCT serie, grupo, classificacao, produto, unidade, fonte FROM analytics.serie_mensal)
SELECT s.mes AS "Data", s.serie AS "Série", s.grupo AS "Grupo", s.classificacao AS "Classificação",
       s.produto AS "Produto", s.unidade AS "Unidade", s.fonte AS "Fonte", 'Real'::text AS "Tipo",
       s.valor::float8 AS "Valor", NULL::float8 AS "Limite Inferior", NULL::float8 AS "Limite Superior",
       NULL::int AS "Horizonte", e.modelo AS "Modelo", coalesce(e.smape_teste, e.smape)::float8 AS "Erro Validação (%)"
FROM analytics.serie_mensal s JOIN esc e ON e.serie = s.serie
WHERE s.mes <= e.fim_treino
UNION ALL
SELECT p.mes, p.serie, c.grupo, c.classificacao, c.produto, c.unidade, c.fonte, 'Previsão',
       p.valor::float8, p.limite_inferior::float8, p.limite_superior::float8, p.horizonte,
       p.modelo, coalesce(e.smape_teste, e.smape)::float8
FROM ml.previsoes p JOIN ult ON p.rodada_id = ult.id
JOIN esc e ON e.serie = p.serie
JOIN cat c ON c.serie = p.serie;

-- Uma linha por série prevista (para os filtros do Power BI ligarem previsões e avaliação)
CREATE OR REPLACE VIEW analytics."dSeriePrevisao" AS
WITH ult AS (SELECT max(rodada_id) AS id FROM ml.rodadas WHERE n_series > 0),
ing AS (SELECT a.serie, a.smape_teste, a.mae_teste FROM ml.avaliacao a, ult
        WHERE a.rodada_id = ult.id AND a.modelo = 'Ingênuo (último valor)')
SELECT DISTINCT ON (a.serie)
       a.serie AS "Série", c.grupo AS "Grupo", c.classificacao AS "Classificação", c.produto AS "Produto",
       c.unidade AS "Unidade", c.fonte AS "Fonte", a.modelo AS "Modelo Escolhido",
       coalesce(a.smape_teste, a.smape)::float8 AS "Erro Validação (%)",
       a.smape::float8 AS "Erro Seleção (%)", a.mase_teste::float8 AS "MASE",
       i.smape_teste::float8 AS "Erro Ingênuo (%)",
       (100 * (1 - a.mae_teste / nullif(i.mae_teste, 0)))::float8 AS "Ganho sobre Ingênuo (%)",
       a.meses_treino AS "Meses de Histórico", a.fim_treino AS "Último Mês Real",
       CASE WHEN coalesce(a.smape_teste, a.smape) <= 10 THEN 'Boa (até 10%)'
            WHEN coalesce(a.smape_teste, a.smape) <= 25 THEN 'Razoável (10% a 25%)'
            ELSE 'Fraca (acima de 25%)' END AS "Confiabilidade"
FROM ml.avaliacao a
JOIN ult ON a.rodada_id = ult.id
LEFT JOIN ing i ON i.serie = a.serie
JOIN (SELECT DISTINCT serie, grupo, classificacao, produto, unidade, fonte FROM analytics.serie_mensal) c ON c.serie = a.serie
WHERE a.escolhido
ORDER BY a.serie;

-- Erro por horizonte (1 a H meses) do escolhido e do ingênuo, no bloco de teste e na seleção
CREATE OR REPLACE VIEW analytics."fErroHorizonte" AS
SELECT h.serie AS "Série", h.modelo AS "Modelo", h.fase AS "Fase", h.horizonte AS "Horizonte (meses)",
       h.smape::float8 AS "sMAPE (%)", h.mae::float8 AS "MAE", h.n_pontos AS "Pontos"
FROM ml.avaliacao_horizonte h
WHERE h.rodada_id = (SELECT max(rodada_id) FROM ml.rodadas WHERE n_series > 0);

-- Comparação dos modelos da última rodada (bom para o texto do TCC)
CREATE OR REPLACE VIEW analytics."fAvaliacaoModelos" AS
SELECT a.serie AS "Série", c.grupo AS "Grupo", c.classificacao AS "Classificação", a.modelo AS "Modelo",
       a.smape::float8 AS "sMAPE (%)", a.mae::float8 AS "MAE", a.n_pontos AS "Pontos Validados",
       a.smape_teste::float8 AS "sMAPE Teste (%)", a.mase_teste::float8 AS "MASE Teste",
       a.n_pontos_teste AS "Pontos Teste", a.inicio_teste AS "Início Teste",
       a.escolhido AS "Escolhido", a.meses_treino AS "Meses de Histórico",
       a.inicio_treino AS "Início Histórico", a.fim_treino AS "Fim Histórico", r.executada_em::timestamp AS "Rodada"
FROM ml.avaliacao a
JOIN ml.rodadas r ON r.rodada_id = a.rodada_id
JOIN (SELECT DISTINCT serie, grupo, classificacao FROM analytics.serie_mensal) c ON c.serie = a.serie
WHERE a.rodada_id = (SELECT max(rodada_id) FROM ml.rodadas WHERE n_series > 0);
"""


def carregar(conn, filtro):
    sql = "SELECT mes, grupo, serie, valor FROM analytics.serie_mensal WHERE grupo = ANY(%s)"
    params = [GRUPOS]
    if filtro:
        sql += " AND serie ILIKE %s"; params.append(filtro)
    df = pd.DataFrame(conn.execute(sql, params).fetchall(), columns=["mes", "grupo", "serie", "valor"])
    df["mes"] = pd.to_datetime(df["mes"]); df["valor"] = df["valor"].astype(float)
    return df


def main():
    ap = argparse.ArgumentParser(description="Previsões mensais (ML) a partir de analytics.serie_mensal")
    ap.add_argument("--horizonte", type=int, default=6, help="meses à frente (padrão 6)")
    ap.add_argument("--serie", help="só séries que casam com este padrão (ILIKE), ex. '%%Boi%%'")
    args = ap.parse_args()
    H = args.horizonte
    inicio = time.time()
    mes_atual = pd.Timestamp(date.today().replace(day=1))

    with psycopg.connect(**CONEXAO) as conn:
        conn.execute(DDL)
        df = carregar(conn, args.serie)

        selecionadas = []
        for (grupo, serie), g in df.groupby(["grupo", "serie"]):
            s = g.set_index("mes")["valor"]
            if grupo in GRUPOS_SOMA:
                s = s[s.index < mes_atual]            # mês corrente ainda incompleto
            s = trecho_continuo(s)
            atraso = (mes_atual.to_period("M") - s.index[-1].to_period("M")).n if len(s) else 99
            if len(s) >= MIN_MESES and atraso <= MAX_ATRASO_MESES and s.nunique() > 1:
                selecionadas.append((grupo, serie, s))
        print(f"Previsão — {len(selecionadas)} séries elegíveis (≥{MIN_MESES} meses contínuos), horizonte {H} meses")

        rid = conn.execute("INSERT INTO ml.rodadas (horizonte, n_series) VALUES (%s, 0) RETURNING rodada_id",
                           (H,)).fetchone()[0]
        n_ok = 0
        for i, (grupo, serie, s) in enumerate(selecionadas, 1):
            y = s.values.astype(float)
            T, n_orig = blocos(len(y), H)
            treino_min = len(y) - T - H - n_orig + 1      # menor treino usado na seleção
            modelos = modelos_para(treino_min)
            modelos.setdefault("Ingênuo (último valor)", m_ingenuo)
            sel, teste, melhor, info = validar(y, modelos, H)
            if not np.isfinite(sel[melhor]["smape"]):
                print(f"  [{i}] {serie[:70]}: nenhum modelo funcionou"); continue
            try:
                prev, travou = sem_avisos(prever_seguro)(modelos[melhor], y, H)
                if travou:
                    print(f"  [{i}] {serie[:70]}: ajuste final divergiu; usado o ingênuo")
            except Exception as e:
                print(f"  [{i}] {serie[:70]}: falhou no ajuste final ({e})"); continue
            if grupo != "Câmbio" and np.all(y >= 0):
                prev = np.maximum(prev, 0)               # volume/preço não fica negativo
            # faixa: erros relativos de cada horizonte, juntando seleção e teste do escolhido
            rel = {k: sel[melhor]["rel"].get(k, []) + ((teste.get(melhor) or {}).get("rel", {}).get(k, []))
                   for k in range(1, H + 1)}
            desvio = faixa_relativa(rel, H)
            meses = pd.date_range(s.index[-1] + pd.offsets.MonthBegin(1), periods=H, freq="MS")
            inicio_teste = s.index[info["inicio_teste"]].date()

            def col_teste(nome):
                t = teste.get(nome)
                if not t:
                    return None, None, None, None
                return (round(t["smape"], 4), t["mae"],
                        t["mae"] / info["escala"] if np.isfinite(info["escala"]) and info["escala"] else None, t["n"])

            with conn.cursor() as cur:
                cur.executemany(
                    """INSERT INTO ml.avaliacao (rodada_id, serie, modelo, smape, mae, n_pontos, escolhido,
                           meses_treino, inicio_treino, fim_treino, obs, smape_teste, mae_teste, mase_teste,
                           n_pontos_teste, inicio_teste, origens_selecao)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                    [(rid, serie, nome, None if not np.isfinite(r["smape"]) else round(r["smape"], 4),
                      None if not np.isfinite(r["mae"]) else r["mae"], r["n"], nome == melhor, len(y),
                      s.index[0].date(), s.index[-1].date(), r.get("erro"), *col_teste(nome),
                      inicio_teste, n_orig) for nome, r in sel.items()])
                linhas_h = []
                for nome in {melhor, "Ingênuo (último valor)"}:
                    for fase, fonte in (("Seleção", sel.get(nome)), ("Teste", teste.get(nome))):
                        if fonte and fonte.get("por_h"):
                            n_por_h = fonte["n"] // H
                            linhas_h += [(rid, serie, nome, fase, k, round(fonte["por_h"][k], 4),
                                          fonte["mae_h"][k], n_por_h) for k in range(1, H + 1)]
                cur.executemany("INSERT INTO ml.avaliacao_horizonte VALUES (%s,%s,%s,%s,%s,%s,%s,%s)", linhas_h)
                cur.executemany(
                    "INSERT INTO ml.previsoes VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                    [(rid, serie, m.date(), k + 1, float(prev[k]),
                      float(max(prev[k] * (1 - Z80 * desvio[k]), 0) if np.all(y >= 0) else prev[k] * (1 - Z80 * desvio[k])),
                      float(prev[k] * (1 + Z80 * desvio[k])), melhor) for k, m in enumerate(meses)])
            n_ok += 1
            t_m, t_i = teste.get(melhor), teste.get("Ingênuo (último valor)")
            txt_t = (f"teste {t_m['smape']:6.2f}%  ingênuo {t_i['smape']:6.2f}%  MASE {t_m['mae'] / info['escala']:5.2f}"
                     if t_m and t_i and info["escala"] else "teste —")
            print(f"  [{i:>2}/{len(selecionadas)}] {serie[:60]:<60} {melhor:<34} seleção {sel[melhor]['smape']:6.2f}%  {txt_t}")

        dur = round(time.time() - inicio, 1)
        conn.execute("UPDATE ml.rodadas SET n_series = %s, duracao_s = %s WHERE rodada_id = %s", (n_ok, dur, rid))
    print(f"\nRodada {rid}: {n_ok} séries previstas em {dur}s. No Power BI: analytics.\"fPrevisoes\".")


if __name__ == "__main__":
    main()
