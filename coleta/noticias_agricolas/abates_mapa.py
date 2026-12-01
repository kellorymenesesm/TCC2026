"""
Abate mensal por espécie e UF (MAPA / SIGSIF) — de 01/2021 até o mês atual.

Versão local do Automação\\NoticiasAgric_Abate\\AbatesMapa.py. Mudanças:
- percorre todos os meses desde 01/2021, como o histórico que estava no BI (antes: só os 3 últimos);
- pula meses que já têm arquivo, menos os 2 mais recentes (o MAPA ainda revisa esses);
- o download vai direto para a pasta, sem a janela "Salvar como" (antes usava pyautogui);
- converte para .xlsx, para o carga_raw.py conseguir ler.
Arquivos: Tendencia de Mercado\\Noticias Agricolas\\Abates MAPA\\abate_MM.AAAA.xlsx

Uso:  python abates_mapa.py              (ou --desde 2025-01 / --refazer)
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys
import tempfile
import time
from datetime import date

import pandas as pd
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

TM_PASTA = os.environ.get("TM_PASTA") or os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "Tendencia de Mercado")
DESTINO = os.path.normpath(os.path.join(TM_PASTA, "Noticias Agricolas", "Abates MAPA"))
SITE = ("https://sistemas.agricultura.gov.br/pga_sigsif/pages/view/sigsif/"
        "abatemensalespecieporuf/indexAbateMensalEspeciePorUf.xhtml")


def meses(desde: date, ate: date):
    a, m = desde.year, desde.month
    while (a, m) <= (ate.year, ate.month):
        yield a, m
        m += 1
        if m == 13:
            a, m = a + 1, 1


def para_xlsx(origem: str, destino: str) -> int:
    """O 'Exportar XLS' do MAPA às vezes é .xls de verdade, às vezes HTML disfarçado."""
    try:
        df = pd.read_excel(origem)
    except Exception:  # noqa: BLE001
        df = pd.read_html(origem, decimal=",", thousands=".")[0]
    df.to_excel(destino, index=False)
    return len(df)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--desde", default="2021-01", help="AAAA-MM (o BI tinha desde 01/2021)")
    ap.add_argument("--refazer", action="store_true")
    a = ap.parse_args()
    ano, mes = map(int, a.desde.split("-"))
    hoje = date.today()
    lista = list(meses(date(ano, mes, 1), hoje))
    recentes = set(lista[-2:])
    os.makedirs(DESTINO, exist_ok=True)
    pendentes = [(y, m) for y, m in lista
                 if a.refazer or (y, m) in recentes
                 or not os.path.exists(os.path.join(DESTINO, f"abate_{m:02d}.{y}.xlsx"))]
    if not pendentes:
        print("Abates MAPA já estão atualizados.")
        return 0

    pasta_dl = tempfile.mkdtemp(prefix="abates_mapa_")
    opts = webdriver.ChromeOptions()
    opts.add_experimental_option("prefs", {
        "download.default_directory": pasta_dl,
        "download.prompt_for_download": False,
        "download.directory_upgrade": True,
    })
    opts.add_argument("--start-maximized")
    driver = webdriver.Chrome(options=opts)
    wait = WebDriverWait(driver, 60)
    erros = 0
    try:
        driver.get(SITE)
        for y, m in pendentes:
            mes_ano = f"{m:02d}/{y}"
            final = os.path.join(DESTINO, f"abate_{m:02d}.{y}.xlsx")
            try:
                campo = wait.until(EC.presence_of_element_located((By.ID, "frmPesquisar:mesAno:mesAno")))
                # campo com máscara: limpa e digita caractere a caractere
                campo.click()
                for _ in range(10):
                    campo.send_keys("\b")
                for ch in mes_ano:
                    campo.send_keys(ch)
                    time.sleep(0.05)
                driver.find_element(By.ID, "frmPesquisar:btnConsultar").click()

                # espera a tabela do mês pedido (ou a mensagem de "nenhum registro")
                fim = time.time() + 60
                while time.time() < fim:
                    tab = driver.find_elements(By.CSS_SELECTOR, "[id='frmPesquisar:dtbPesquisar'] tbody")
                    txt = tab[0].text if tab else ""
                    if mes_ano in txt or "Nenhum" in txt or "nenhum" in txt:
                        break
                    time.sleep(1)
                if mes_ano not in txt:
                    print(f"{mes_ano}: sem dados publicados ainda.")
                    continue

                antes = set(os.listdir(pasta_dl))
                botao = driver.find_element(By.XPATH, "//button[contains(., 'Exportar XLS')]")
                driver.execute_script("arguments[0].click();", botao)
                baixado = None
                for _ in range(90):
                    time.sleep(1)
                    novos = set(os.listdir(pasta_dl)) - antes
                    if novos and not any(n.endswith((".crdownload", ".tmp", ".part")) for n in novos):
                        baixado = os.path.join(pasta_dl, sorted(novos)[0])
                        break
                if not baixado:
                    raise TimeoutError("download não terminou em 90s")
                n = para_xlsx(baixado, final)
                os.remove(baixado)
                print(f"{mes_ano}: {n} linhas -> {final}")
            except Exception as e:  # noqa: BLE001
                erros += 1
                print(f"Erro em {mes_ano}: {type(e).__name__}: {e}")
                driver.get(SITE)
    finally:
        driver.quit()
        shutil.rmtree(pasta_dl, ignore_errors=True)
    return 1 if erros else 0


if __name__ == "__main__":
    sys.exit(main())
