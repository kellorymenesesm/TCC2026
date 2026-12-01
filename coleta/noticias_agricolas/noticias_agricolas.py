"""
Cotações do Notícias Agrícolas — histórico desde 01/01/2025 e atualização diária.

Substitui os 14 scripts de Automação\\NoticiasAgric_Abate (BoiGordo.py, noticiasAgricolasSoja.py...):
- usa as mesmas páginas, os mesmos nomes de coluna e as mesmas colunas extras (Tipo, Fonte...);
- não abre o Chrome: as páginas por data (…/AAAA-MM-DD) vêm prontas no HTML, então usa requests;
- grava em Tendencia de Mercado\\Noticias Agricolas\\<pasta>\\<arquivo>.xlsx;
- na primeira vez busca cada dia útil desde 01/01/2025; nas próximas, só os dias que faltam.
  Dias sem cotação (feriado, série semanal) ficam anotados em _dias_sem_dados.json para não
  serem buscados de novo.

Uso:
    python noticias_agricolas.py                    # completa tudo até hoje
    python noticias_agricolas.py --serie MilhoB3    # só uma série (ver --listar)
    python noticias_agricolas.py --desde 2025-06-01 # outro início
    python noticias_agricolas.py --refazer          # ignora o que já existe e busca tudo de novo
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta

import pandas as pd
import requests
from bs4 import BeautifulSoup

TM_PASTA = os.environ.get("TM_PASTA") or os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "Tendencia de Mercado")
DESTINO = os.path.normpath(os.path.join(TM_PASTA, "Noticias Agricolas"))
BASE = "https://www.noticiasagricolas.com.br/cotacoes/"
INICIO_PADRAO = date(2025, 1, 1)
THREADS = 4          # requisições em paralelo por série (educado com o site)
PAUSA = 0.3          # segundos entre requisições de cada thread
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/130.0 Safari/537.36")

# Mesmas páginas, colunas e campos extras dos scripts originais.
# 'colunas' = nomes dados às colunas da tabela do site (na ordem em que aparecem).
# Se a tabela não tem a data, entra a coluna 'Data Fechamento' com a data do fechamento (AAAA-MM-DD),
# como os originais faziam.
SERIES = [
    # --- Boi gordo (BoiGordo.py / BoiGordoPregao.py)
    dict(nome="BoiGordoIndicador", pasta="BoiGordo", arquivo="BoiGordo.xlsx",
         url="boi-gordo/boi-gordo-indicador-esalq-bmf/", colunas=["Data Fechamento", "Valor", "Variacao"],
         extras={"Tipo": "Boi Gordo", "Fonte": "Cepea/Esalq B3", "Tipo Pagamento": "à Vista"}),
    dict(nome="BoiGordoMediaSP", pasta="BoiGordo", arquivo="BoiGordo.xlsx",
         url="boi-gordo/boi-gordo-media-sp-a-prazo/", colunas=["Data Fechamento", "Valor", "Variacao"],
         extras={"Tipo": "Boi Gordo", "Fonte": "Cepea/Esalq Média SP", "Tipo Pagamento": "a Prazo"}),
    dict(nome="BezerroMS", pasta="BoiGordo", arquivo="BoiGordo.xlsx",
         url="boi-gordo/indicador-bezerro-esalq-bmf-bovespa-ms/", colunas=["Data Fechamento", "Valor", "Variacao"],
         extras={"Tipo": "Bezerro", "Fonte": "Cepea/Esalq Bovespa - MS", "Tipo Pagamento": "à Vista"}),
    dict(nome="BoiGordoPregao", pasta="BoiGordo", arquivo="BoiGordoPregao.xlsx",
         url="boi-gordo/boi-gordo-b3-prego-regular/", colunas=["Contrato", "Fechamento", "Variacao"],
         extras={"Tipo": "Boi Gordo", "Fonte": "B3 (Pregão Regular)"}),
    # --- Frango
    dict(nome="FrangoCongelado", pasta="CongeladoResfriado", arquivo="CongeladoResfriado.xlsx",
         url="frango/precos-do-frango-congelado-cepea-esalq/", colunas=["Data Fechamento", "Preco", "Variacao"],
         extras={"Tipo": "Congelado", "Fonte": "Cepea/Esalq"}),
    dict(nome="FrangoResfriado", pasta="CongeladoResfriado", arquivo="CongeladoResfriado.xlsx",
         url="frango/precos-do-frango-resfriado-cepea-esalq/", colunas=["Data Fechamento", "Preco", "Variacao"],
         extras={"Tipo": "Resfriado", "Fonte": "Cepea/Esalq"}),
    dict(nome="FrangoVivo", pasta="FrangoVivo", arquivo="FrangoVivo.xlsx",
         url="frango/frango-vivo-estados/", colunas=["Estado", "Preco", "Variacao"],
         extras={"Fonte": "IEA, DERAL/DEB - SEAB/PR, Epagri/Cepa", "Tipo": "Frango Vivo"}),
    # --- Farelo de soja
    dict(nome="FareloSojaChicago", pasta="FareloSoja", arquivo="FareloSojaChicago.xlsx",
         url="soja/farelo-de-soja-chicago-cbot/",
         colunas=["Contrato", "Fechamento (US$/ton)", "Variação (cents/US$)", "Variação (%)"],
         extras={"Tipo": "Farelo de Soja Bolsa Chicago", "Fonte": "CME Group"}),
    dict(nome="FareloSojaBrasil", pasta="FareloSoja", arquivo="FareloSojaBrasil.xlsx",
         url="soja/farelo-de-soja/", colunas=["Praça", "Cotação Atual (R$/t)", "Variação (%)"],
         extras={"Tipo": "Farelo de Soja Mercado Físico", "Fonte": "Clicmercado / BCSP"}),
    # --- Milho
    dict(nome="MilhoEsalqB3", pasta="Milho", arquivo="MilhoEsalqB3.xlsx",
         url="milho/indicador-cepea-esalq-milho/",
         colunas=["Data Fechamento", "Valor R$/ Saca de 60 kg", "Variação (%)"],
         extras={"Tipo": "Milho Esalq/B3", "Fonte": "Cepea"}),
    dict(nome="MilhoPregaoRegular", pasta="Milho", arquivo="MilhoPregaoRegular.xlsx",
         url="milho/milho-b3-prego-regular/",
         colunas=["Contrato", "Fechamento (R$/ Saca de 60kg)", "Variação (%)"],
         extras={"Tipo": "Milho Pregão Regular", "Fonte": "B3"}),
    dict(nome="MilhoBolsaChicago", pasta="Milho", arquivo="MilhoBolsaChicago.xlsx",
         url="milho/milho-bolsa-de-chicago-cme-group/",
         colunas=["Contrato", "Fechamento (US$ / Bushel)", "Variação (cents/US$)", "Variação (%)"],
         extras={"Tipo": "Milho Bolsa Chicago", "Fonte": "CME Group"}),
    dict(nome="MilhoMercadoFisico", pasta="Milho", arquivo="MilhoMercadoFisico.xlsx",
         url="milho/milho-mercado-fisico-sindicatos-e-cooperativas/",
         colunas=["Praça", "Preço (R$/sc 60kg)", "Variação (%)"],
         extras={"Tipo": "Milho Mercado Físico", "Fonte": "Notícias Agrícolas"}),
    # --- Ovos
    dict(nome="OvosBastos", pasta="Ovos", arquivo="OvosBastos.xlsx",
         url="ovos/precos-de-ovos-cepea-produto-a-retirar-bastos/",
         colunas=["Data", "Região/Tipo", "R$/30 dz", "Variação/Semana (%)"],
         extras={"Tipo": "Ovo", "Fonte": "Cepea/Esalq | Produto a Retirar em Bastos (SP)"}),
    dict(nome="OvosCeasa", pasta="Ovos", arquivo="OvosCeasa.xlsx", url="ovos/ovos-extras-ceasas/",
         colunas=["Central de Abastecimento/Tipo", "Preço - R$ / Caixa de 30 dúzias", "Variação (%)"],
         extras={"Tipo": "Ovo Ceasa", "Fonte": "Ceasa Campinas/SP - Ceasa Belo Horizonte/MG - Ceagesp/SP"}),
    dict(nome="OvoProdutor", pasta="Ovos", arquivo="OvoProdutor.xlsx", url="ovos/preco-medio-ovos-ao-produtor/",
         colunas=["Estado", "Preço (R$/30 dz)", "Variação (%)"],
         extras={"Tipo": "Ovo Branco Produtor", "Fonte": "CONAB"}),
    # --- Soja
    dict(nome="SojaParanagua", pasta="Soja", arquivo="SojaParanagua.xlsx",
         url="soja/soja-indicador-cepea-esalq-porto-paranagua/",
         colunas=["Data Fechamento", "Valor R$", "Variação (%)"],
         extras={"Tipo": "Soja Esalq/B3 Paranagua", "Fonte": "Cepea/Esalq"}),
    dict(nome="SojaParana", pasta="Soja", arquivo="SojaParaná.xlsx",
         url="soja/indicador-cepea-esalq-soja-parana/",
         colunas=["Data Fechamento", "Valor R$/ Saca de 60 kg", "Variação (%)"],
         extras={"Tipo": "Soja Esalq/B3 Paraná", "Fonte": "Cepea/Esalq"}),
    dict(nome="SojaPregaoRegular", pasta="Soja", arquivo="SojaPregaoRegular.xlsx",
         url="soja/soja-b3-pregao-regular/",
         colunas=["Contrato", "Fechamento (US$ / saca 60 kg)", "Variação (%)"],
         extras={"Tipo": "Soja Pregão Regular", "Fonte": "B3"}),
    dict(nome="SojaBolsaChicago", pasta="Soja", arquivo="SojaBolsaChicago.xlsx",
         url="soja/soja-bolsa-de-chicago-cme-group/",
         colunas=["Contrato", "Fechamento (US$ / Bushel)", "Variação (cents/US$)", "Variação (%)"],
         extras={"Tipo": "Soja Bolsa Chicago", "Fonte": "CME Group"}),
    dict(nome="SojaMercadoFisico", pasta="Soja", arquivo="SojaMercadoFisico.xlsx",
         url="soja/soja-mercado-fisico-sindicatos-e-cooperativas/",
         colunas=["Praça", "Preço (R$/sc 60kg)", "Variação (%)"],
         extras={"Tipo": "Soja Mercado Físico", "Fonte": "Notícias Agrícolas"}),
    # --- Sorgo
    dict(nome="SorgoMercadoFisico", pasta="Sorgo", arquivo="SorgoMercadoFisico.xlsx",
         url="sorgo/sorgo-mercado-fisico-media/", colunas=["Praça", "Preço (R$/sc)", "Variação (%)"],
         extras={"Tipo": "Sorgo Mercado Físico", "Fonte": "Notícias Agrícolas"}),
    dict(nome="SorgoMercadoFisicoMS", pasta="Sorgo", arquivo="SorgoMercadoFisicoMS.xlsx",
         url="sorgo/sorgo-mercado-fisico-ms/", colunas=["Praça", "Preço (R$/sc)", "Variação (%)"],
         extras={"Tipo": "Sorgo Mercado Físico MS", "Fonte": "Granos Corretora"}),
    # --- Suínos
    dict(nome="SuinoBolsaValores", pasta="Suinos", arquivo="SuinoBolsaValores.xlsx",
         url="suinos/suinos-bolsas-e-associaces/", colunas=["Estado", "Preco", "Variacao"],
         extras={"Fonte": "APCS; ACSURS; ACCS; ACRISMAT; ASEMG | Suínos - Bolsas e Associações",
                 "Tipo": "Suino Vivo"}),
    dict(nome="SuinoVivo", pasta="Suinos", arquivo="SuinoVivo.xlsx",
         url="suinos/indicador-do-suino-vivo-cepea-esalq/",
         colunas=["Data Fechamento", "Estado", "R$/kg", "Variacao"],
         extras={"Fonte": "Suíno Vivo Cepea/Esalq", "Tipo": "Suino Vivo"}),
    # --- Trigo
    dict(nome="TrigoChicago", pasta="Trigo", arquivo="TrigoChicago.xlsx",
         url="trigo/trigo-bolsa-de-chicago-cme-group/",
         colunas=["Contrato", "Fechamento (US$ / Bushel)", "Variação (cents/US$)", "Variação (%)"],
         extras={"Tipo": "Trigo Bolsa Chicago", "Fonte": "CME Group"}),
    dict(nome="TrigoMercadoFisico", pasta="Trigo", arquivo="TrigoMercadoFisico.xlsx",
         url="trigo/trigo-mercado-fisico/", colunas=["Praça", "Preço (R$/sc)", "Variação (%)"],
         extras={"Tipo": "Trigo Mercado Fisico", "Fonte": "Notícias Agrícolas"}),
    dict(nome="TrigoAtacado", pasta="Trigo", arquivo="TrigoAtacado.xlsx",
         url="trigo/trigo-atacado-media-pr/", colunas=["Data", "Preço (R$/sc)", "Variação (%)"],
         extras={"Tipo": "Trigo Atacado", "Fonte": "DERAL/DEB - SEAB/PR"}),
]

_sessao = requests.Session()
_sessao.headers.update({"User-Agent": UA, "Accept-Language": "pt-BR,pt;q=0.9"})


def buscar_dia(serie: dict, dia: date):
    """Devolve (data_fechamento, linhas) ou (None, []) se o dia não tem cotação."""
    url = f"{BASE}{serie['url']}{dia:%Y-%m-%d}"
    for tentativa in range(3):
        try:
            r = _sessao.get(url, timeout=30)
            if r.status_code == 404:
                return None, []
            r.raise_for_status()
            break
        except requests.RequestException:
            if tentativa == 2:
                raise
            time.sleep(3 * (tentativa + 1))
    time.sleep(PAUSA)

    soup = BeautifulSoup(r.text, "html.parser")
    bloco = soup.select_one("div.cotacao")
    tabela = bloco.select_one("table") if bloco else None
    if tabela is None:
        return None, []
    fech = bloco.select_one(".fechamento")
    m = re.search(r"(\d{2})/(\d{2})/(\d{4})", fech.get_text() if fech else "")
    data_fech = date(int(m.group(3)), int(m.group(2)), int(m.group(1))) if m else dia

    linhas = []
    for tr in tabela.select("tr")[1:]:  # 1ª linha = cabeçalho, como nos originais
        celulas = [td.get_text(" ", strip=True) for td in tr.find_all("td")]
        if not celulas:
            continue
        reg = {}
        for i, valor in enumerate(celulas):
            nome = serie["colunas"][i] if i < len(serie["colunas"]) else f"Coluna {i + 1}"
            reg[nome] = valor
        linhas.append(reg)
    return data_fech, linhas


def caminho(serie):
    return os.path.join(DESTINO, serie["pasta"], serie["arquivo"])


def chave_data(v) -> date | None:
    if isinstance(v, (datetime, pd.Timestamp)):
        return v.date()
    s = str(v).strip()[:10]
    for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    return None


def dias_uteis(inicio: date, fim: date):
    d = inicio
    while d <= fim:
        if d.weekday() < 5:
            yield d
        d += timedelta(days=1)


def carregar_controle():
    p = os.path.join(DESTINO, "_dias_sem_dados.json")
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def salvar_controle(ctrl):
    os.makedirs(DESTINO, exist_ok=True)
    with open(os.path.join(DESTINO, "_dias_sem_dados.json"), "w", encoding="utf-8") as f:
        json.dump(ctrl, f, ensure_ascii=False, indent=0)


def processar(serie: dict, inicio: date, fim: date, ctrl: dict, refazer: bool) -> tuple[int, int, int]:
    arq = caminho(serie)
    existente = pd.read_excel(arq, dtype=str) if os.path.exists(arq) else pd.DataFrame()
    # linhas desta série dentro do arquivo (vários sites dividem o mesmo arquivo, ex. BoiGordo.xlsx)
    filtro = pd.Series(True, index=existente.index)
    for k, v in serie["extras"].items():
        if k in existente.columns:
            filtro &= existente[k] == v
    da_serie = existente[filtro] if not existente.empty else existente

    feitos = set()
    if not refazer and not da_serie.empty:
        col = "Data Fechamento" if "Data Fechamento" in da_serie.columns else None
        if col:
            feitos = {d for d in (chave_data(v) for v in da_serie[col]) if d}
    sem_dados = set() if refazer else set(ctrl.get(serie["nome"], []))
    hoje = date.today()
    pendentes = [d for d in dias_uteis(inicio, fim)
                 if d not in feitos and (d.isoformat() not in sem_dados or (hoje - d).days <= 7)]
    if not pendentes:
        return 0, 0, 0

    novos, vazios, erros = [], [], 0
    with ThreadPoolExecutor(THREADS) as ex:
        futuros = {d: ex.submit(buscar_dia, serie, d) for d in pendentes}
        for i, (d, fut) in enumerate(futuros.items(), 1):
            try:
                data_fech, linhas = fut.result()
            except Exception as e:  # noqa: BLE001
                erros += 1
                print(f"     Erro em {d:%d/%m/%Y}: {type(e).__name__}: {e}")
                continue
            if not linhas or data_fech != d:   # sem cotação nesse dia (feriado / série semanal)
                vazios.append(d.isoformat())
                continue
            for reg in linhas:
                if "Data Fechamento" not in serie["colunas"]:
                    reg["Data Fechamento"] = data_fech.isoformat()   # mesmo formato dos originais
                reg.update(serie["extras"])
                novos.append(reg)
            if i % 50 == 0:
                print(f"     {i}/{len(pendentes)} dias consultados...")

    ctrl[serie["nome"]] = sorted(sem_dados | set(vazios))
    if novos:
        df_novos = pd.DataFrame(novos)
        df = pd.concat([df_novos, existente], ignore_index=True)
        df = df.drop_duplicates(keep="first")
        df["_ord"] = df["Data Fechamento"].map(lambda v: chave_data(v) or date.min)
        df = df.sort_values("_ord", ascending=False, kind="stable").drop(columns="_ord")  # mais recente no topo
        os.makedirs(os.path.dirname(arq), exist_ok=True)
        df.to_excel(arq, index=False, engine="openpyxl")
    return len({r["Data Fechamento"] for r in novos}), len(vazios), erros


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--desde", type=lambda s: datetime.strptime(s, "%Y-%m-%d").date(), default=INICIO_PADRAO)
    ap.add_argument("--ate", type=lambda s: datetime.strptime(s, "%Y-%m-%d").date(), default=date.today())
    ap.add_argument("--serie", nargs="*", help="nomes das séries (ver --listar)")
    ap.add_argument("--refazer", action="store_true")
    ap.add_argument("--listar", action="store_true")
    a = ap.parse_args()

    series = [s for s in SERIES if not a.serie or s["nome"] in a.serie]
    if a.listar or not series:
        for s in SERIES:
            print(f"{s['nome']:<22} -> {s['pasta']}\\{s['arquivo']}")
        return 0 if a.listar else 2

    print(f"Notícias Agrícolas: {a.desde:%d/%m/%Y} a {a.ate:%d/%m/%Y} -> {DESTINO}")
    ctrl = carregar_controle()
    total_erros = 0
    for s in series:
        print(f"  {s['nome']}...")
        try:
            n, v, e = processar(s, a.desde, a.ate, ctrl, a.refazer)
        except Exception as ex:  # noqa: BLE001
            print(f"     Erro na série {s['nome']}: {type(ex).__name__}: {ex}")
            total_erros += 1
            continue
        finally:
            salvar_controle(ctrl)
        total_erros += e
        print(f"     {n} dia(s) novos, {v} sem cotação" + (f", {e} com erro" if e else ""))
    print("Concluído." if not total_erros else f"Concluído com {total_erros} erro(s) — rode de novo para completar.")
    return 1 if total_erros else 0


if __name__ == "__main__":
    sys.exit(main())
