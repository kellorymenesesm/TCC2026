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
    file_path = _os.path.join(TM_PASTA, r"CEPEA\Trigo\Trigo.xlsx")

    # Verifica se o diretório existe e cria se necessário
    diretorio = os.path.dirname(file_path)
    if not os.path.exists(diretorio):
        try:
            os.makedirs(diretorio)
        except Exception as e:
            print(f"Erro ao acessar rede: {e}")
            file_path = r"C:\Users\kellory.meneses\Documents\CEPEA\Trigo.xlsx"
            os.makedirs(os.path.dirname(file_path), exist_ok=True)
            print(f"Salvando localmente em: {file_path}")

    # ========================================== #
    # CONFIGURAÇÃO UNDETECTED CHROME DRIVER      #
    # ========================================== #
    options = uc.ChromeOptions()
    options.add_argument("--start-maximized")
    
    driver = None
    try:
        print("Iniciando navegador (v144) para Trigo...")
        # version_main=144 resolve o conflito de compatibilidade com versões mais novas do Chrome
        driver = uc.Chrome(options=options, version_main=CHROME_VERSAO)
        
        url = "https://www.cepea.esalq.usp.br/br/indicador/trigo.aspx"
        driver.get(url)

        # O Cloudflare Turnstile requer esse tempo para validar o acesso
        print("Aguardando processamento do Cloudflare (20s)...")
        time.sleep(20) 
        
        page_source = driver.page_source
        print("Página carregada com sucesso.")
        
    except Exception as e:
        print(f"Erro no Selenium: {e}")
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
        
        # Coleta as linhas do corpo da tabela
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

    # Extração das tabelas do Paraná (Indicador 1) e Rio Grande do Sul (Indicador 2)
    table1_data = extract_table_data(soup, 'imagenet-indicador1', 'PREÇO MÉDIO DO TRIGO CEPEA/ESALQ - PARANÁ')
    table2_data = extract_table_data(soup, 'imagenet-indicador2', 'PREÇO MÉDIO DO TRIGO CEPEA/ESALQ - RIO GRANDE DO SUL')

    combined_data = table1_data + table2_data

    if not combined_data:
        print("Nenhum dado extraído das tabelas.")
        return

    # Criar DataFrame
    df_novos = pd.DataFrame(combined_data, columns=['Fonte', 'Data', 'Valor R$/t*', 'Valor US$/t*'])

    # ========================================== #
    # ATUALIZAÇÃO DO EXCEL                       #
    # ========================================== #
    if os.path.exists(file_path):
        try:
            existing_df = pd.read_excel(file_path)
            # Concatena e remove duplicatas baseadas nas colunas principais
            df_final = pd.concat([existing_df, df_novos]).drop_duplicates(
                subset=['Fonte', 'Data', 'Valor R$/t*', 'Valor US$/t*'], 
                keep='last'
            )
        except Exception as e:
            print(f"Erro ao ler arquivo existente: {e}")
            df_final = df_novos
    else:
        df_final = df_novos

    # Ordenação por data (opcional, ajustado para manter histórico coerente)
    # Nota: Como a data é string no formato DD/MM/AAAA, a ordenação simples pode não ser cronológica
    # mas mantemos o padrão do seu script original.

    # Salvar o DataFrame em Excel
    df_final.to_excel(file_path, sheet_name='Cotações_Trigo', index=False)
    print(f"✔ Dados salvos com sucesso em: {file_path}")

if __name__ == "__main__":
    main()