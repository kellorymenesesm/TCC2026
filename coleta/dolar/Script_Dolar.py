# --- versão local (TCC_2026) do Automação\Script_Dolar.py ----------------------
# O original pegava só a cotação do momento. Esta versão completa os dias que
# faltam desde a última data da planilha até hoje (uma cotação por dia útil).
# Fonte principal: Banco Central (SGS, série 1 - dólar comercial venda).
# Se o BCB não responder, usa a AwesomeAPI (mesma API do script original).
# ------------------------------------------------------------------------------
import os
from datetime import date, datetime, timedelta

import pandas as pd
import requests

TM_PASTA = os.environ.get("TM_PASTA") or os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "Tendencia de Mercado")
CAMINHO = os.path.normpath(os.path.join(TM_PASTA, "Cotacao_Dolar", "Cotacao_Dolar.xlsx"))
FORMATO = "%d-%m-%Y"  # mesmo formato que o script original gravava


def para_data(v):
    if isinstance(v, (datetime, pd.Timestamp)):
        return v.date()
    if isinstance(v, date):
        return v
    s = str(v).strip()
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    return None


def buscar_bcb(inicio: date, fim: date) -> dict:
    url = ("https://api.bcb.gov.br/dados/serie/bcdata.sgs.1/dados"
           f"?formato=json&dataInicial={inicio:%d/%m/%Y}&dataFinal={fim:%d/%m/%Y}")
    r = requests.get(url, timeout=30)
    r.raise_for_status()
    return {datetime.strptime(i["data"], "%d/%m/%Y").date(): float(i["valor"]) for i in r.json()}


def buscar_awesome(inicio: date, fim: date) -> dict:
    url = ("https://economia.awesomeapi.com.br/json/daily/USD-BRL/360"
           f"?start_date={inicio:%Y%m%d}&end_date={fim:%Y%m%d}")
    r = requests.get(url, timeout=30)
    r.raise_for_status()
    saida = {}
    for i in r.json():
        d = datetime.fromtimestamp(int(i["timestamp"])).date()
        if inicio <= d <= fim:
            saida.setdefault(d, float(i["bid"]))
    return saida


def main():
    if os.path.exists(CAMINHO):
        df = pd.read_excel(CAMINHO)
        datas = {d for d in (para_data(v) for v in df["Data"]) if d}
        ultima = max(datas) if datas else date(2015, 1, 1)
    else:
        df = pd.DataFrame(columns=["Data", "Valor"])
        datas, ultima = set(), date(2015, 1, 1)

    hoje = date.today()
    inicio = ultima + timedelta(days=1)
    if inicio > hoje:
        print(f"Dólar já está atualizado (última data {ultima:%d/%m/%Y}).")
        return

    print(f"Buscando dólar de {inicio:%d/%m/%Y} até {hoje:%d/%m/%Y}...")
    try:
        cotacoes = buscar_bcb(inicio, hoje)
        fonte = "Banco Central (SGS 1)"
    except Exception as e:
        print(f"BCB falhou ({e}); tentando AwesomeAPI...")
        cotacoes = buscar_awesome(inicio, hoje)
        fonte = "AwesomeAPI"

    novos = [{"Data": d.strftime(FORMATO), "Valor": v}
             for d, v in sorted(cotacoes.items()) if d not in datas]
    if not novos:
        print("Nenhuma cotação nova disponível.")
        return

    df_final = pd.concat([df, pd.DataFrame(novos)], ignore_index=True)
    os.makedirs(os.path.dirname(CAMINHO), exist_ok=True)
    df_final.to_excel(CAMINHO, index=False)
    print(f"{len(novos)} dia(s) adicionados ({fonte}): {novos[0]['Data']} a {novos[-1]['Data']}")
    print(f"Arquivo: {CAMINHO}")


if __name__ == "__main__":
    main()
