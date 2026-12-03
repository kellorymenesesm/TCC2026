"""
Carga do HISTÓRICO LONGO dos indicadores do CEPEA na camada raw (raw.cepea_indicadores).

As automações diárias (BoiGordo.py, Frango.py ...) só trazem os anos recentes. Este script lê as
planilhas exportadas pela "Consulta ao banco de dados do site" do CEPEA
(https://www.cepea.org.br/br/consultas-ao-banco-de-dados-do-site.aspx, arquivos cepea-consulta-*.xls)
e grava apenas as datas ANTERIORES à primeira data que as automações já carregaram para cada série,
de modo que as duas origens não se sobrepõem. Rodar de novo é seguro: as linhas de carga anterior
deste script (_arquivo começando com 'CEPEA/Historico/') são apagadas antes.

Uso:   python coleta\\cepea\\carga_historico_cepea.py "C:\\caminho\\historico preços cepea"
Depois: rodar sql\\03_analytics_series.sql (atualiza a série mensal) e ml\\prever.py.
Conexão: variáveis PGHOST, PGPORT, PGDATABASE, PGUSER, PGPASSWORD.
"""
from __future__ import annotations

import glob
import os
import sys

import psycopg
import xlrd

CONEXAO = dict(host=os.getenv("PGHOST", "localhost"), port=int(os.getenv("PGPORT", "5433")),
               dbname=os.getenv("PGDATABASE", "tendencia_mercado"), user=os.getenv("PGUSER", "admin"),
               password=os.getenv("PGPASSWORD"))

# título da planilha (depois do "Produto | ") -> (produto, nome da série como as automações gravam, praça)
# Séries que as automações não coletam (ex.: Bezerro - Média SP) são ignoradas: não seriam atualizadas.
MAPA_ORIG = {
    "INDICADOR DO BEZERRO CEPEA/ESALQ - MATO GROSSO DO SUL":
        ("Bezerro", "INDICADOR DO BEZERRO CEPEA/ESALQ - MATO GROSSO DO SUL", None),
    "INDICADOR DO BOI GORDO CEPEA/ESALQ": ("Boi", "INDICADOR DO BOI GORDO CEPEA/ESALQ", None),
    "BOI GORDO - MÉDIA A PRAZO ESTADO DE SÃO PAULO":
        ("Boi", "Boi Gordo - Média a Prazo Estado de São Paulo", None),
    "PREÇOS DO FRANGO CONGELADO CEPEA/ESALQ - ESTADO SP":
        ("Frango", "FRANGO CONGELADO CEPEA/ESALQ - ESTADO SP", None),
    "PREÇOS DO FRANGO RESFRIADO CEPEA/ESALQ - ESTADO SP":
        ("Frango", "FRANGO RESFRIADO CEPEA/ESALQ - ESTADO SP", None),
    "INDICADOR DO MILHO ESALQ/BM&FBOVESPA": ("Milho", "INDICADOR DO MILHO ESALQ/BM&FBOVESPA", None),
    "INDICADOR DA SOJA CEPEA/ESALQ - PARANAGUÁ": ("Soja", "INDICADOR DA SOJA CEPEA/ESALQ - PARANAGUÁ", None),
    "INDICADOR DA SOJA CEPEA/ESALQ - PARANÁ": ("Soja", "INDICADOR DA SOJA CEPEA/ESALQ - PARANÁ", None),
    "INDICADOR DO SUÍNO VIVO CEPEA/ESALQ (R$/KG) - SP": ("Suíno", "INDICADOR DO SUÍNO VIVO CEPEA/ESALQ (R$/kg)", "SP"),
    "PREÇOS DA CARCAÇA SUÍNA ESPECIAL (R$/KG)": ("Suíno", "PREÇOS DA CARCAÇA SUÍNA ESPECIAL (R$/kg)", None),
    "PREÇO MÉDIO DO TRIGO CEPEA/ESALQ - PARANÁ": ("Trigo", "PREÇO MÉDIO DO TRIGO CEPEA/ESALQ - PARANÁ", None),
    "PREÇO MÉDIO DO TRIGO CEPEA/ESALQ - RIO GRANDE DO SUL":
        ("Trigo", "PREÇO MÉDIO DO TRIGO CEPEA/ESALQ - RIO GRANDE DO SUL", None),
}
MAPA = {" ".join(k.split()): v for k, v in MAPA_ORIG.items()}


def ler(caminho):
    """Devolve (titulo, [(data 'dd/mm/aaaa', valor R$, valor US$)])."""
    livro = xlrd.open_workbook(caminho, ignore_workbook_corruption=True, logfile=open(os.devnull, "w"))
    aba = livro.sheet_by_index(0)
    linhas = [aba.row_values(i) for i in range(aba.nrows)]
    titulo = str(linhas[0][0]).split("|", 1)[-1].strip()
    i_cab = next(i for i, l in enumerate(linhas) if str(l[0]).strip().lower() == "data")
    dados = []
    for l in linhas[i_cab + 1:]:
        if not str(l[0]).strip():
            continue
        brl = str(l[1]).strip() if len(l) > 1 else ""
        usd = str(l[2]).strip() if len(l) > 2 else ""
        dados.append((str(l[0]).strip(), brl, usd))
    return titulo, dados


def main(pasta):
    arquivos = sorted(glob.glob(os.path.join(pasta, "*.xls")) + glob.glob(os.path.join(pasta, "*.xlsx")))
    if not arquivos:
        sys.exit(f"Nenhuma planilha em {pasta}")
    with psycopg.connect(**CONEXAO) as conn:
        apagadas = conn.execute("DELETE FROM raw.cepea_indicadores WHERE _arquivo LIKE 'CEPEA/Historico/%'").rowcount
        print(f"{apagadas} linhas de carga anterior do histórico removidas")
        vistos = set()
        total = 0
        for arq in arquivos:
            titulo, dados = ler(arq)
            chave = " ".join(titulo.upper().split())
            if chave not in MAPA:
                print(f"  ignorado (série não coletada pelas automações): {titulo}")
                continue
            produto, serie, praca = MAPA[chave]
            if (serie, praca) in vistos:
                print(f"  ignorado (repetido): {os.path.basename(arq)} — {titulo}")
                continue
            vistos.add((serie, praca))
            # primeira data que as automações já carregaram para a série (e a praça, se houver)
            sql_min = """SELECT min(staging.fn_data(data)) FROM raw.cepea_indicadores
                         WHERE produto = %s AND fonte = %s AND _arquivo NOT LIKE 'CEPEA/Historico/%%'"""
            params = [produto, serie]
            if praca:
                sql_min += " AND staging.fn_uf(estado) = %s"
                params.append(praca)
            corte = conn.execute(sql_min, params).fetchone()[0]
            nome = "CEPEA/Historico/" + os.path.basename(arq)
            linhas = [(nome, "historico", n, serie, d, brl or None, usd or None, produto, praca)
                      for n, (d, brl, usd) in enumerate(dados, 1)]
            with conn.cursor() as cur:
                cur.executemany(
                    """INSERT INTO raw.cepea_indicadores (_arquivo, _aba, _linha, fonte, data, valor_r, valor_us,
                                                         produto, estado)
                       SELECT %s, %s, %s, %s, %s, %s, %s, %s, %s
                       WHERE %s::date IS NULL OR staging.fn_data(%s) < %s::date""",
                    [l + (corte, l[4], corte) for l in linhas])
                novas = conn.execute("SELECT count(*), min(staging.fn_data(data)), max(staging.fn_data(data)) "
                                     "FROM raw.cepea_indicadores WHERE _arquivo = %s", (nome,)).fetchone()
            total += novas[0]
            print(f"  {serie[:60]:<60} {novas[0]:>5} dias ({novas[1]} a {novas[2]}); automações a partir de {corte}")
    print(f"\n{total} linhas de histórico carregadas. Agora rode sql\\03_analytics_series.sql e ml\\prever.py.")


if __name__ == "__main__":
    padrao = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "historico preços cepea")
    main(os.path.normpath(sys.argv[1] if len(sys.argv) > 1 else padrao))
