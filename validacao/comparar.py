"""
Validação linha a linha: compara uma tabela do Power BI (extraída por extrair_cache_bi.py
para atual.pkl) com a visão analytics."<view>" do PostgreSQL.

    python validacao/comparar.py <TabelaBI> [view]

As linhas são normalizadas (datas, números com 4 casas, vazios) e comparadas como
multiconjuntos; para cada coluna divergente mostra os valores que só existem em um dos lados.
Conexão: variáveis PGHOST, PGPORT, PGDATABASE, PGUSER, PGPASSWORD (ver .env.example).
"""
import sys, pickle, collections, math
import os
import pandas as pd, psycopg
pd.set_option('display.width', 250); pd.set_option('display.max_columns', 40)
bi_nome = sys.argv[1]; view = sys.argv[2] if len(sys.argv) > 2 else bi_nome
D = pickle.load(open(os.getenv('ATUAL_PKL', 'atual.pkl'), 'rb'))
bi = D[bi_nome]
with psycopg.connect(host=os.getenv("PGHOST", "localhost"), port=os.getenv("PGPORT", "5433"),
                     dbname=os.getenv("PGDATABASE", "tendencia_mercado"),
                     user=os.getenv("PGUSER"), password=os.getenv("PGPASSWORD")) as c:
    cur = c.execute(f'SELECT * FROM analytics."{view}"')
    pg = pd.DataFrame(cur.fetchall(), columns=[d.name for d in cur.description])
falta = [c for c in bi.columns if c not in pg.columns]
sobra = [c for c in pg.columns if c not in bi.columns]
cols = [c for c in bi.columns if c in pg.columns]
print(f"{bi_nome}: BI {len(bi)} linhas | PG {len(pg)} linhas")
print("  colunas só no BI (DAX ou faltando):", falta)
if sobra: print("  colunas só no PG:", sobra)
def norm(v):
    if v is None or (isinstance(v, float) and math.isnan(v)) or v is pd.NA or v is pd.NaT: return ''
    if isinstance(v, (pd.Timestamp,)) or hasattr(v, 'isoformat'):
        s = str(v)[:19]; return s[:10] if s.endswith('00:00:00') or len(s) == 10 else s
    if isinstance(v, (int, float)) or type(v).__name__ in ('Decimal', 'float64', 'int64'):
        f = float(v); return ('%.4f' % f).rstrip('0').rstrip('.')
    try:
        f = float(v); return ('%.4f' % f).rstrip('0').rstrip('.')
    except Exception: return str(v).strip()
def chaves(df):
    return collections.Counter(tuple(norm(v) for v in r) for r in df[cols].astype(object).itertuples(index=False))
a, b = chaves(bi), chaves(pg)
so_bi, so_pg = a - b, b - a
print(f"  linhas idênticas: {sum((a & b).values())}  | só no BI: {sum(so_bi.values())} | só no PG: {sum(so_pg.values())}")
if so_bi or so_pg:
    # por coluna: quantos valores distintos divergem
    for c in cols:
        ca = collections.Counter(norm(v) for v in bi[c].astype(object)); cb = collections.Counter(norm(v) for v in pg[c].astype(object))
        d1, d2 = ca - cb, cb - ca
        if d1 or d2:
            print(f"   [{c}] BI-PG: {list(d1.most_common(4))}  PG-BI: {list(d2.most_common(4))}")
    print("  ex. só BI:", list(so_bi)[:2]); print("  ex. só PG:", list(so_pg)[:2]); print("  cols:", cols)
