"""
Previsões mensais das séries de analytics.serie_mensal (preços, câmbio, comércio exterior, abates).

Para cada série com histórico suficiente:
  1. testa vários modelos em validação "rolante" (treina até o mês t, prevê os meses seguintes,
     compara com o que aconteceu) nos últimos meses conhecidos;
  2. escolhe o de menor erro (sMAPE);
  3. treina o escolhido com todo o histórico e prevê os próximos HORIZONTE meses,
     com faixa de ~80% calculada a partir dos erros da validação.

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


@sem_avisos
def validar(y, modelos, h, n_origens):
    """Validação rolante: para cada origem nos últimos n_origens meses, prevê até h meses à frente."""
    n = len(y)
    res = {}
    for nome, f in modelos.items():
        erros, reais, prevs, rel = [], [], [], {k: [] for k in range(1, h + 1)}
        try:
            for o in range(n - n_origens, n):
                passos = min(h, n - o)
                p = np.asarray(f(y[:o], passos), float)
                if not np.all(np.isfinite(p)):
                    raise ValueError("previsão inválida")
                reais += list(y[o:o + passos]); prevs += list(p)
                for k in range(passos):
                    if y[o + k] != 0:
                        rel[k + 1].append((y[o + k] - p[k]) / y[o + k])
            res[nome] = dict(smape=smape(reais, prevs), mae=float(np.mean(np.abs(np.subtract(reais, prevs)))),
                             n=len(reais), rel=rel)
        except Exception as e:  # modelo que não converge nessa série fica de fora
            res[nome] = dict(smape=np.inf, mae=np.inf, n=0, rel={}, erro=str(e)[:200])
    return res


def faixa_relativa(rel, h):
    """Desvio relativo por horizonte, juntando os erros de validação até aquele horizonte."""
    out, acum = [], []
    for k in range(1, h + 1):
        acum += rel.get(k, [])
        out.append(float(np.sqrt(np.mean(np.square(acum)))) if acum else (out[-1] if out else 0.0))
    return np.array(out)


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

-- Views do Power BI: recriadas a cada rodada (assim mudanças de colunas não dão erro)
DROP VIEW IF EXISTS analytics."fPrevisoes", analytics."fAvaliacaoModelos", analytics."dSeriePrevisao";

-- Para o Power BI: histórico real + previsão da última rodada, numa tabela só
CREATE OR REPLACE VIEW analytics."fPrevisoes" AS
WITH ult AS (SELECT max(rodada_id) AS id FROM ml.rodadas WHERE n_series > 0),
esc AS (SELECT a.* FROM ml.avaliacao a, ult WHERE a.rodada_id = ult.id AND a.escolhido),
cat AS (SELECT DISTINCT serie, grupo, classificacao, produto, unidade, fonte FROM analytics.serie_mensal)
SELECT s.mes AS "Data", s.serie AS "Série", s.grupo AS "Grupo", s.classificacao AS "Classificação",
       s.produto AS "Produto", s.unidade AS "Unidade", s.fonte AS "Fonte", 'Real'::text AS "Tipo",
       s.valor::float8 AS "Valor", NULL::float8 AS "Limite Inferior", NULL::float8 AS "Limite Superior",
       NULL::int AS "Horizonte", e.modelo AS "Modelo", e.smape::float8 AS "Erro Validação (%)"
FROM analytics.serie_mensal s JOIN esc e ON e.serie = s.serie
WHERE s.mes <= e.fim_treino
UNION ALL
SELECT p.mes, p.serie, c.grupo, c.classificacao, c.produto, c.unidade, c.fonte, 'Previsão',
       p.valor::float8, p.limite_inferior::float8, p.limite_superior::float8, p.horizonte,
       p.modelo, e.smape::float8
FROM ml.previsoes p JOIN ult ON p.rodada_id = ult.id
JOIN esc e ON e.serie = p.serie
JOIN cat c ON c.serie = p.serie;

-- Uma linha por série prevista (para os filtros do Power BI ligarem previsões e avaliação)
CREATE OR REPLACE VIEW analytics."dSeriePrevisao" AS
SELECT DISTINCT ON (a.serie)
       a.serie AS "Série", c.grupo AS "Grupo", c.classificacao AS "Classificação", c.produto AS "Produto",
       c.unidade AS "Unidade", c.fonte AS "Fonte", a.modelo AS "Modelo Escolhido",
       a.smape::float8 AS "Erro Validação (%)", a.meses_treino AS "Meses de Histórico",
       a.fim_treino AS "Último Mês Real",
       CASE WHEN a.smape <= 10 THEN 'Boa (até 10%)' WHEN a.smape <= 25 THEN 'Razoável (10% a 25%)'
            ELSE 'Fraca (acima de 25%)' END AS "Confiabilidade"
FROM ml.avaliacao a
JOIN (SELECT DISTINCT serie, grupo, classificacao, produto, unidade, fonte FROM analytics.serie_mensal) c ON c.serie = a.serie
WHERE a.escolhido AND a.rodada_id = (SELECT max(rodada_id) FROM ml.rodadas WHERE n_series > 0)
ORDER BY a.serie;

-- Comparação dos modelos da última rodada (bom para o texto do TCC)
CREATE OR REPLACE VIEW analytics."fAvaliacaoModelos" AS
SELECT a.serie AS "Série", c.grupo AS "Grupo", c.classificacao AS "Classificação", a.modelo AS "Modelo",
       a.smape::float8 AS "sMAPE (%)", a.mae::float8 AS "MAE", a.n_pontos AS "Pontos Validados",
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
            modelos = modelos_para(len(y))
            n_origens = 12 if len(y) >= 48 else 6
            res = validar(y, modelos, H, n_origens)
            melhor = min(res, key=lambda k: res[k]["smape"])
            if not np.isfinite(res[melhor]["smape"]):
                print(f"  [{i}] {serie[:70]}: nenhum modelo funcionou"); continue
            try:
                prev = np.asarray(sem_avisos(modelos[melhor])(y, H), float)
            except Exception as e:
                print(f"  [{i}] {serie[:70]}: falhou no ajuste final ({e})"); continue
            if grupo != "Câmbio" and np.all(y >= 0):
                prev = np.maximum(prev, 0)               # volume/preço não fica negativo
            desvio = faixa_relativa(res[melhor]["rel"], H)
            meses = pd.date_range(s.index[-1] + pd.offsets.MonthBegin(1), periods=H, freq="MS")

            with conn.cursor() as cur:
                cur.executemany(
                    "INSERT INTO ml.avaliacao VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    [(rid, serie, nome, None if not np.isfinite(r["smape"]) else round(r["smape"], 4),
                      None if not np.isfinite(r["mae"]) else r["mae"], r["n"], nome == melhor, len(y),
                      s.index[0].date(), s.index[-1].date(), r.get("erro")) for nome, r in res.items()])
                cur.executemany(
                    "INSERT INTO ml.previsoes VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                    [(rid, serie, m.date(), k + 1, float(prev[k]),
                      float(max(prev[k] * (1 - Z80 * desvio[k]), 0) if np.all(y >= 0) else prev[k] * (1 - Z80 * desvio[k])),
                      float(prev[k] * (1 + Z80 * desvio[k])), melhor) for k, m in enumerate(meses)])
            n_ok += 1
            print(f"  [{i:>2}/{len(selecionadas)}] {serie[:72]:<72} {melhor:<38} sMAPE {res[melhor]['smape']:6.2f}%")

        dur = round(time.time() - inicio, 1)
        conn.execute("UPDATE ml.rodadas SET n_series = %s, duracao_s = %s WHERE rodada_id = %s", (n_ok, dur, rid))
    print(f"\nRodada {rid}: {n_ok} séries previstas em {dur}s. No Power BI: analytics.\"fPrevisoes\".")


if __name__ == "__main__":
    main()
