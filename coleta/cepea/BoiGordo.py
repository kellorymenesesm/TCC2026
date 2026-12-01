# --- ajustado para rodar na máquina local (TCC_2026) ---------------------------
# Original em TCC_2026\Automação. Só mudou onde os arquivos são salvos
# (antes: pastas de rede da empresa) e, no CEPEA, a versão fixa do Chrome.
import os as _os
TM_PASTA = _os.environ.get("TM_PASTA") or _os.path.join(
    _os.path.dirname(_os.path.abspath(__file__)), "..", "..", "..", "Tendencia de Mercado")
TM_PASTA = _os.path.normpath(TM_PASTA)
_cv = _os.environ.get("CHROME_VERSAO", "").strip()
CHROME_VERSAO = int(_cv) if _cv.isdigit() else None  # None = detecta a versão instalada
# ------------------------------------------------------------------------------

import os
import pandas as pd
import undetected_chromedriver as uc  # Certifique-se de ter instalado: pip install undetected-chromedriver

# O undetected_chromedriver tenta fechar o Chrome de novo quando o script termina e,
# no Windows, isso gera "OSError: [WinError 6] Identificador inválido" mesmo com tudo
# salvo. Esse erro é inofensivo; aqui ele é ignorado.
_del_original = uc.Chrome.__del__
def _del_seguro(self):
    try:
        _del_original(self)
    except OSError:
        pass
uc.Chrome.__del__ = _del_seguro
from bs4 import BeautifulSoup
import time

def main():
    # Caminho onde a planilha será salva
    caminho_planilha = _os.path.join(TM_PASTA, r"CEPEA\Boi\BoiGordo.xlsx")

    # Verifica se o diretório existe e cria se necessário
    diretorio = os.path.dirname(caminho_planilha)
    if not os.path.exists(diretorio):
        try:
            os.makedirs(diretorio)
        except:
            caminho_planilha = r"C:\Users\kellory.meneses\Documents\CEPEA\BoiGordo.xlsx"
            print(f"Salvando localmente em: {caminho_planilha}")

    # ========================================== #
    # CONFIGURAÇÃO UNDETECTED CHROME DRIVER      #
    # ========================================== #
    options = uc.ChromeOptions()
    options.add_argument("--start-maximized")
    
    driver = None  # Inicializa como None para evitar erro no finally
    
    try:
        print(f"Iniciando navegador para Chrome v144...")
        
        # O parâmetro version_main resolve o conflito com a v145 detectada anteriormente
        driver = uc.Chrome(options=options, version_main=CHROME_VERSAO)
        
        # Nota: URL ajustada para Boi Gordo conforme o caminho da sua planilha
        url = "https://www.cepea.esalq.usp.br/br/indicador/boi-gordo.aspx"
        print("Acessando o site e aguardando processamento do Cloudflare...")
        
        driver.get(url)

        # O Cloudflare Turnstile costuma levar de 5 a 15 segundos
        time.sleep(20) 
        
        page_source = driver.page_source
        print("Página carregada com sucesso.")
        
    except Exception as e:
        print(f"Erro durante a execução do Selenium: {e}")
        return
    finally:
        if driver:
            try:
                driver.quit()
            except:
                pass # Ignora erros ao fechar se o processo já tiver morrido

    # ========================================== #
    # PROCESSAMENTO DOS DADOS (BS4 & PANDAS)     #
    # ========================================== #
    soup = BeautifulSoup(page_source, 'html.parser')

    # Listas para armazenar os dados
    fontes = []
    datas = []
    valores_reais = []
    valores_dolar = []

    # -------------------------------
    # TABELA 1 — INDICADOR DO BOI GORDO
    # -------------------------------
    tabela_indicador = soup.find(
        'div',
        class_='imagenet-col-8 imagenet-sm-12 imagenet-table-titulo',
        string='INDICADOR DO BOI GORDO CEPEA/ESALQ'
    )

    if tabela_indicador:
        tabela_indicador = tabela_indicador.find_next('table')
        for row in tabela_indicador.find_all('tr')[1:]:
            cols = row.find_all('td')
            if len(cols) >= 5:
                fontes.append("INDICADOR DO BOI GORDO CEPEA/ESALQ")
                datas.append(cols[0].text.strip())
                valores_reais.append(cols[1].text.strip())
                valores_dolar.append(cols[4].text.strip())
    else:
        print("Tabela 'INDICADOR DO BOI GORDO CEPEA/ESALQ' não encontrada.")

    # -------------------------------
    # TABELA 2 — MÉDIA A PRAZO SP
    # -------------------------------
    tabela_media_prazo = soup.find(
        'div',
        class_='imagenet-col-8 imagenet-sm-12 imagenet-table-titulo',
        string='Boi Gordo - Média a Prazo Estado de São Paulo'
    )

    if tabela_media_prazo:
        tabela_media_prazo = tabela_media_prazo.find_next('table')
        for row in tabela_media_prazo.find_all('tr')[1:]:
            cols = row.find_all('td')
            if len(cols) >= 2:
                fontes.append("Boi Gordo - Média a Prazo Estado de São Paulo")
                datas.append(cols[0].text.strip())
                valores_reais.append(cols[1].text.strip())
                valores_dolar.append(None)
    else:
        print("Tabela 'Boi Gordo - Média a Prazo Estado de São Paulo' não encontrada.")

    # Verifica se listas têm mesmo tamanho
    if not (len(fontes) == len(datas) == len(valores_reais) == len(valores_dolar)):
        print("Erro: listas com tamanhos diferentes.")
        return

    # -------------------------------
    # CRIAÇÃO DO DATAFRAME
    # -------------------------------
    novos_dados = pd.DataFrame({
        'Fonte': fontes,
        'Data': datas,
        'Valor R$': valores_reais,
        'Valor US$': valores_dolar
    })

    # -------------------------------
    # SALVAR / ATUALIZAR PLANILHA
    # -------------------------------
    if os.path.exists(caminho_planilha):
        df_existente = pd.read_excel(caminho_planilha, sheet_name='Cotações_Boi')
        # Filtra apenas o que não está presente na planilha existente
        novas_linhas = novos_dados[~novos_dados["Data"].isin(df_existente["Data"])]
        df_final = pd.concat([df_existente, novas_linhas], ignore_index=True)
    else:
        df_final = novos_dados

    df_final.to_excel(caminho_planilha, sheet_name="Cotações_Boi", index=False)

    print("✔ Planilha atualizada com sucesso!")
    print("Arquivo salvo em:", caminho_planilha)

if __name__ == "__main__":
    main()