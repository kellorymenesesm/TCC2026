"""
Importação brasileira pela BASE DE DADOS BRUTA do MDIC (mesmos dados do Comex Stat).

Uso quando o site/API do Comex Stat está fora. Baixa do MDIC:
  - IMP_<ano>.csv  (uma linha por ano/mês/NCM/país/UF/via/URF, com KG_LIQUIDO e VL_FOB)
  - tabelas auxiliares (nomes de NCM, país, UF, via, URF, ISIC, CGCE, CUCI)
fica só com as NCMs da dClassificação (as do painel) e grava em raw.comex_importacao_mdic.
As views do staging/analytics usam esses dados nos meses que não vieram do Comex Stat.

Uso:   python coleta\\comex\\baixar_importacao_mdic.py                 (anos 2025 e o atual)
       python coleta\\comex\\baixar_importacao_mdic.py --anos 2024 2025
       python coleta\\comex\\baixar_importacao_mdic.py --ver-colunas   (só mostra os cabeçalhos)
Fonte: https://www.gov.br/mdic/pt-br/assuntos/comercio-exterior/estatisticas/base-de-dados-bruta
Conexão: mesmas variáveis do carga_raw.py (PGHOST, PGPORT, PGDATABASE, PGUSER, PGPASSWORD).
"""
from __future__ import annotations

import argparse
import csv
import io
import os
import ssl
import sys
import time
import urllib.request
from datetime import date
from pathlib import Path

import psycopg

BASE = "https://balanca.mdic.gov.br/balanca/bd"
TABELAS = ["NCM", "NCM_ISIC", "NCM_CGCE", "NCM_CUCI", "PAIS", "UF", "VIA", "URF"]
PASTA = Path(__file__).resolve().parents[2] / "dados_mdic"     # Pipeline\dados_mdic (cache dos downloads)
CONEXAO = dict(host=os.getenv("PGHOST", "localhost"), port=int(os.getenv("PGPORT", "5433")),
               dbname=os.getenv("PGDATABASE", "tendencia_mercado"), user=os.getenv("PGUSER", "admin"),
               password=os.getenv("PGPASSWORD"))
MESES = ["Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho", "Julho", "Agosto", "Setembro",
         "Outubro", "Novembro", "Dezembro"]

DDL = """
CREATE SCHEMA IF NOT EXISTS raw;
CREATE TABLE IF NOT EXISTS raw.comex_importacao_mdic (
    ano int, mes int, co_ncm text, no_ncm text,
    co_isic text, no_isic text, co_cgce text, no_cgce text, co_cuci text, no_cuci text,
    no_pais text, no_uf text, no_via text, no_urf text,
    kg_liquido numeric, vl_fob numeric, vl_frete numeric, vl_seguro numeric,
    _arquivo text, _carregado_em timestamptz DEFAULT now());
CREATE INDEX IF NOT EXISTS ix_comex_importacao_mdic ON raw.comex_importacao_mdic (ano, mes, co_ncm);
"""


def baixar(url: str, destino: Path, max_idade_h: float, inseguro: bool) -> Path:
    if destino.exists() and (time.time() - destino.stat().st_mtime) < max_idade_h * 3600:
        return destino
    ctx = ssl._create_unverified_context() if inseguro else None
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (TCC tendencia de mercado)"})
    print(f"  baixando {url} ...", flush=True)
    tmp = destino.with_suffix(destino.suffix + ".parcial")
    with urllib.request.urlopen(req, context=ctx, timeout=120) as r, open(tmp, "wb") as f:
        total = 0
        while True:
            bloco = r.read(1 << 20)
            if not bloco:
                break
            f.write(bloco); total += len(bloco)
            if total % (50 << 20) < (1 << 20):
                print(f"    {total / 1e6:,.0f} MB", flush=True)
    tmp.replace(destino)
    return destino


def abrir_csv(caminho: Path):
    """Lê o CSv do MDIC (';'), detectando a codificação (UTF-8 com/sem BOM ou Latin-1)."""
    cru = caminho.open("rb").read(200_000)
    enc = "utf-8-sig"
    try:
        cru.decode("utf-8")
    except UnicodeDecodeError:
        enc = "latin-1"
    f = caminho.open("r", encoding=enc, newline="")
    leitor = csv.reader(f, delimiter=";", quotechar='"')
    cab = [c.strip().strip('"').upper() for c in next(leitor)]
    return f, leitor, cab


def coluna(cab, *nomes, obrig=True):
    for n in nomes:
        if n in cab:
            return cab.index(n)
    for n in nomes:  # aceita prefixo (ex.: NO_NCM_POR)
        for i, c in enumerate(cab):
            if c.startswith(n):
                return i
    if obrig:
        raise SystemExit(f"Coluna {nomes} não encontrada. Cabeçalho do arquivo: {cab}")
    return None


def tabela_dict(caminho: Path, chave, valor) -> dict:
    f, leitor, cab = abrir_csv(caminho)
    ik, iv = coluna(cab, *chave), coluna(cab, *valor)
    with f:
        return {r[ik].strip(): r[iv].strip() for r in leitor if len(r) > max(ik, iv)}


def num(v: str):
    v = (v or "").strip()
    if not v:
        return None
    return float(v.replace(",", ".")) if v.count(",") == 1 and "." not in v else float(v)


def main():
    ap = argparse.ArgumentParser(description="Importação (base bruta do MDIC) -> raw.comex_importacao_mdic")
    ap.add_argument("--anos", type=int, nargs="*", default=[2025, date.today().year])
    ap.add_argument("--ver-colunas", action="store_true", help="só baixa e mostra os cabeçalhos")
    ap.add_argument("--rebaixar", action="store_true", help="ignora o cache e baixa de novo")
    ap.add_argument("--sem-verificar-ssl", action="store_true",
                    help="use só se o download falhar por certificado do site do governo")
    args = ap.parse_args()
    PASTA.mkdir(exist_ok=True)
    idade = 0 if args.rebaixar else 24 * 7

    print("Tabelas auxiliares")
    arqs = {t: baixar(f"{BASE}/tabelas/{t}.csv", PASTA / f"{t}.csv", idade, args.sem_verificar_ssl) for t in TABELAS}
    anos = sorted(set(args.anos))
    dados = {a: baixar(f"{BASE}/comexstat-bd/ncm/IMP_{a}.csv", PASTA / f"IMP_{a}.csv",
                       0 if a == date.today().year and args.rebaixar else (24 if a == date.today().year else idade),
                       args.sem_verificar_ssl) for a in anos}
    if args.ver_colunas:
        for nome, p in list(arqs.items()) + [(f"IMP_{a}", p) for a, p in dados.items()]:
            f, _, cab = abrir_csv(p); f.close(); print(f"  {nome}: {cab}")
        return

    # --- dicionários de nomes
    f, leitor, cab = abrir_csv(arqs["NCM"])
    i_ncm, i_nome = coluna(cab, "CO_NCM"), coluna(cab, "NO_NCM_POR", "NO_NCM")
    i_isic, i_cgce, i_cuci = coluna(cab, "CO_ISIC_CLASSE"), coluna(cab, "CO_CGCE_N3"), coluna(cab, "CO_CUCI_ITEM")
    ncm = {}
    with f:
        for r in leitor:
            if len(r) > max(i_ncm, i_nome, i_isic, i_cgce, i_cuci):
                ncm[r[i_ncm].strip().zfill(8)] = (r[i_nome].strip(), r[i_isic].strip(), r[i_cgce].strip(), r[i_cuci].strip())
    isic = tabela_dict(arqs["NCM_ISIC"], ("CO_ISIC_CLASSE",), ("NO_ISIC_CLASSE",))
    cgce = tabela_dict(arqs["NCM_CGCE"], ("CO_CGCE_N3",), ("NO_CGCE_N3",))
    cuci = tabela_dict(arqs["NCM_CUCI"], ("CO_CUCI_ITEM",), ("NO_CUCI_ITEM",))
    pais = tabela_dict(arqs["PAIS"], ("CO_PAIS",), ("NO_PAIS",))
    uf = tabela_dict(arqs["UF"], ("SG_UF",), ("NO_UF",))
    via = tabela_dict(arqs["VIA"], ("CO_VIA",), ("NO_VIA",))
    urf = tabela_dict(arqs["URF"], ("CO_URF",), ("NO_URF",))

    with psycopg.connect(**CONEXAO) as conn:
        conn.execute(DDL)
        alvo = {r[0].strip().zfill(8) for r in conn.execute("SELECT cod FROM raw.dim_classificacao_comex WHERE cod ~ '^[0-9]+$'")}
        print(f"NCMs do painel (dClassificação): {len(alvo)}")
        for ano, p in dados.items():
            f, leitor, cab = abrir_csv(p)
            ix = {k: coluna(cab, k) for k in ["CO_ANO", "CO_MES", "CO_NCM", "CO_PAIS", "SG_UF_NCM", "CO_VIA", "CO_URF",
                                             "KG_LIQUIDO", "VL_FOB"]}
            ix["VL_FRETE"], ix["VL_SEGURO"] = coluna(cab, "VL_FRETE", obrig=False), coluna(cab, "VL_SEGURO", obrig=False)
            linhas, lidas = [], 0
            with f:
                for r in leitor:
                    lidas += 1
                    if len(r) < len(cab):
                        continue
                    co = r[ix["CO_NCM"]].strip().zfill(8)
                    if co not in alvo:
                        continue
                    nome, c_isic, c_cgce, c_cuci = ncm.get(co, (None, None, None, None))
                    linhas.append((int(r[ix["CO_ANO"]]), int(r[ix["CO_MES"]]), co, nome,
                                   c_isic, isic.get(c_isic), c_cgce, cgce.get(c_cgce), c_cuci, cuci.get(c_cuci),
                                   pais.get(r[ix["CO_PAIS"]].strip(), r[ix["CO_PAIS"]].strip()),
                                   uf.get(r[ix["SG_UF_NCM"]].strip(), r[ix["SG_UF_NCM"]].strip()),
                                   via.get(r[ix["CO_VIA"]].strip(), r[ix["CO_VIA"]].strip()),
                                   urf.get(r[ix["CO_URF"]].strip(), r[ix["CO_URF"]].strip()),
                                   num(r[ix["KG_LIQUIDO"]]), num(r[ix["VL_FOB"]]),
                                   num(r[ix["VL_FRETE"]]) if ix["VL_FRETE"] is not None else None,
                                   num(r[ix["VL_SEGURO"]]) if ix["VL_SEGURO"] is not None else None, p.name))
            with conn.transaction():
                conn.execute("DELETE FROM raw.comex_importacao_mdic WHERE ano = %s", (ano,))
                with conn.cursor().copy(
                        "COPY raw.comex_importacao_mdic (ano, mes, co_ncm, no_ncm, co_isic, no_isic, co_cgce, no_cgce, "
                        "co_cuci, no_cuci, no_pais, no_uf, no_via, no_urf, kg_liquido, vl_fob, vl_frete, vl_seguro, _arquivo) "
                        "FROM STDIN") as cp:
                    for l in linhas:
                        cp.write_row(l)
            meses = sorted({l[1] for l in linhas})
            print(f"  {ano}: {lidas:,} linhas no arquivo, {len(linhas):,} das NCMs do painel, meses {meses[0] if meses else '-'}–{meses[-1] if meses else '-'}")
        if conn.execute("SELECT to_regclass('analytics.serie_mensal') IS NOT NULL").fetchone()[0]:
            conn.execute("REFRESH MATERIALIZED VIEW analytics.serie_mensal")
            print("  analytics.serie_mensal atualizada")
    print("Pronto.")


if __name__ == "__main__":
    try:
        main()
    except urllib.error.URLError as e:
        sys.exit(f"Falha no download: {e}\nSe for erro de certificado (SSL), rode de novo com --sem-verificar-ssl")
