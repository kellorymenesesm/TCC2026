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
import undetected_chromedriver as uc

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
    file_path = _os.path.join(TM_PASTA, r"CEPEA\Soja\Soja.xlsx")

    # Verifica se o diretório existe e cria se necessário
    diretorio = os.path.dirname(file_path)
    if not os.path.exists(diretorio):
        try:
            os.makedirs(diretorio)
        except Exception as e:
            print(f"Erro ao acessar caminho de rede: {e}")
            file_path = r"C:\Users\kellory.meneses\Documents\CEPEA\Soja.xlsx"
            os.makedirs(os.path.dirname(file_path), exist_ok=True)
            print(f"Salvando localmente em: {file_path}")

    # ========================================== #
    # CONFIGURAÇÃO UNDETECTED CHROME DRIVER      #
    # ========================================== #
    options = uc.ChromeOptions()
    options.add_argument("--start-maximized")
    
    driver = None
    try:
        print("Iniciando navegador (v144) com bypass Cloudflare para Soja...")
        # version_main=144 para manter compatibilidade estável
        driver = uc.Chrome(options=options, version_main=CHROME_VERSAO)
        
        url = "https://www.cepea.esalq.usp.br/br/indicador/soja.aspx"
        driver.get(url)

        # Tempo necessário para o Cloudflare validar a conexão
        print("Aguardando processamento do Cloudflare (20s)...")
        time.sleep(20) 
        
        page_source = driver.page_source
        print("Página carregada com sucesso.")
        
    except Exception as e:
        print(f"Erro ao inicializar navegador: {e}")
        return
    finally:
        if driver:
            try:
                driver.quit()
            except:
                pass

    # ========================================== #
    # PROCESSAMENTO DOS DADOS (BS4)              #
    # ========================================== #
    soup = BeautifulSoup(page_source, 'html.parser')

    def extract_table_data(soup, table_id, table_name):
        table = soup.find('table', id=table_id)
        if table is None:
            print(f"Tabela com ID '{table_id}' não encontrada.")
            return []
        
        # Coleta as linhas ignorando o cabeçalho
        rows = table.find('tbody').find_all('tr') if table.find('tbody') else table.find_all('tr')[1:]
        data = []
        for row in rows:
            cols = row.find_all('td')
            if len(cols) >= 5:
                date = cols[0].get_text(strip=True)
                valor_rs = cols[1].get_text(strip=True)
                valor_us = cols[4].get_text(strip=True)
                data.append([table_name, date, valor_rs, valor_us])
        return data

    # Extraindo dados de Paranaguá (Indicador 1) e Paraná (Indicador 2)
    table1_data = extract_table_data(soup, 'imagenet-indicador1', 'INDICADOR DA SOJA CEPEA/ESALQ - PARANAGUÁ')
    table2_data = extract_table_data(soup, 'imagenet-indicador2', 'INDICADOR DA SOJA CEPEA/ESALQ - PARANÁ')

    combined_data = table1_data + table2_data

    if not combined_data:
        print("Nenhum dado extraído das tabelas.")
        return

    # Criar DataFrame com os novos dados
    df_novos = pd.DataFrame(combined_data, columns=['Fonte', 'Data', 'Valor R$', 'Valor US$'])

    # ========================================== #
    # ATUALIZAÇÃO DO EXCEL                       #
    # ========================================== #
    if os.path.exists(file_path):
        try:
            existing_df = pd.read_excel(file_path)
            # Concatena e remove duplicatas baseadas no conjunto completo de dados
            df_final = pd.concat([existing_df, df_novos]).drop_duplicates(
                subset=['Fonte', 'Data', 'Valor R$', 'Valor US$'], 
                keep='last'
            )
        except Exception as e:
            print(f"Erro ao ler arquivo existente: {e}")
            df_final = df_novos
    else:
        df_final = df_novos

    # Salvar o DataFrame em Excel
    df_final.to_excel(file_path, sheet_name='Cotações_Soja', index=False)
    print(f"✔ Planilha de Soja atualizada com sucesso em: {file_path}")

if __name__ == "__main__":
    main()