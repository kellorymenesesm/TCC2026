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
import undetected_chromedriver as uc # Importação da biblioteca de bypass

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
import random

def main():
    # Caminho onde a planilha será salva
    caminho_planilha = _os.path.join(TM_PASTA, r"CEPEA\Bezerro\Bezerro.xlsx")
    
    diretorio = os.path.dirname(caminho_planilha)
    if not os.path.exists(diretorio):
        try:
            os.makedirs(diretorio)
        except Exception:
            caminho_planilha = r"C:\Users\kellory.meneses\Documents\CEPEA\Bezerro.xlsx"
            os.makedirs(os.path.dirname(caminho_planilha), exist_ok=True)

    # ========================================== #
    # CONFIGURAÇÃO UNDETECTED CHROME DRIVER      #
    # ========================================== #
    options = uc.ChromeOptions()
    options.add_argument("--start-maximized")
    
    driver = None  # Inicializa como None para evitar erro no finally
    
    try:
        print(f"Iniciando navegador para Chrome v144...")
        
        # O parâmetro version_main resolve o conflito com a v145
        driver = uc.Chrome(options=options, version_main=CHROME_VERSAO)
        
        url = "https://www.cepea.esalq.usp.br/br/indicador/bezerro.aspx"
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

    # 1. Extração da Tabela de Preços (Indicador 1)
    df_precos = pd.DataFrame()
    tabela_precos = soup.find('table', id='imagenet-indicador1')
    
    if tabela_precos:
        dados_p = []
        for row in tabela_precos.find('tbody').find_all('tr'):
            cols = row.find_all('td')
            if len(cols) >= 5:
                dados_p.append({
                    'Data': cols[0].get_text(strip=True),
                    'Valor R$': cols[1].get_text(strip=True),
                    'Valor $': cols[4].get_text(strip=True)
                })
        df_precos = pd.DataFrame(dados_p)
    else:
        print("Tabela de indicadores (Preço) não encontrada.")

    # 2. Extração da Tabela de Peso (Indicador 2)
    df_peso = pd.DataFrame()
    tabela_peso = soup.find('table', id='imagenet-indicador2')
    
    if tabela_peso:
        dados_w = []
        for row in tabela_peso.find('tbody').find_all('tr'):
            cols = row.find_all('td')
            if len(cols) >= 2:
                dados_w.append({
                    'Data': cols[0].get_text(strip=True),
                    'Peso': cols[1].get_text(strip=True)
                })
        df_peso = pd.DataFrame(dados_w)
    else:
        print("Tabela de Peso Médio não encontrada.")

    # ========================================== #
    # LIMPEZA E MERGE                            #
    # ========================================== #
    if not df_precos.empty:
        # Limpeza Preços
        df_precos['Data'] = pd.to_datetime(df_precos['Data'], format='%d/%m/%Y', errors='coerce')
        df_precos['Valor R$'] = df_precos['Valor R$'].str.replace('.', '', regex=False).str.replace(',', '.', regex=False).astype(float)
        df_precos['Valor $'] = df_precos['Valor $'].str.replace('.', '', regex=False).str.replace(',', '.', regex=False).astype(float)
        df_precos['Fonte'] = 'INDICADOR DO BEZERRO'

        # Limpeza Peso e Merge
        if not df_peso.empty:
            df_peso['Data'] = pd.to_datetime(df_peso['Data'], format='%d/%m/%Y', errors='coerce')
            df_peso['Peso'] = df_peso['Peso'].str.replace('.', '', regex=False).str.replace(',', '.', regex=False).astype(float)
            
            # O pulo do gato: Merge exato pela Data
            novos_dados = pd.merge(df_precos, df_peso, on='Data', how='left')
        else:
            novos_dados = df_precos
            novos_dados['Peso'] = None

        novos_dados = novos_dados.sort_values('Data', ascending=True)

        # ATUALIZAÇÃO DO EXCEL (Mesma lógica anterior)
        if os.path.exists(caminho_planilha):
            try:
                df_existente = pd.read_excel(caminho_planilha, sheet_name='Cotações_Bezerro')
                df_existente['Data'] = pd.to_datetime(df_existente['Data'])
                # Filtra apenas o que não existe no arquivo atual
                novas_linhas = novos_dados[~novos_dados['Data'].isin(df_existente['Data'])]
                df_final = pd.concat([df_existente, novas_linhas], ignore_index=True)
            except Exception as e:
                print(f"Erro ao ler arquivo existente: {e}. Criando novo.")
                df_final = novos_dados
        else:
            df_final = novos_dados

        df_final.to_excel(caminho_planilha, sheet_name='Cotações_Bezerro', index=False)
        print(f"Planilha atualizada e salva com sucesso!")
    else:
        print("Nenhum dado novo para processar.")

if __name__ == "__main__":
    main()