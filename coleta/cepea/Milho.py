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

def main():
    # Caminho onde a planilha será salva
    caminho_planilha = _os.path.join(TM_PASTA, r"CEPEA\Milho\Milho.xlsx")

    # Verifica se o diretório existe e cria se necessário
    diretorio = os.path.dirname(caminho_planilha)
    if not os.path.exists(diretorio):
        try:
            os.makedirs(diretorio)
        except Exception as e:
            print(f"Erro ao criar o diretório: {e}")
            # Salvar localmente se o diretório de rede não estiver acessível
            caminho_planilha = r"C:\Users\kellory.meneses\Documents\CEPEA\Milho.xlsx"
            print(f"Salvando localmente em: {caminho_planilha}")

    diretorio = os.path.dirname(caminho_planilha)
    if not os.path.exists(diretorio):
        os.makedirs(diretorio)

    # ========================================== #
    # CONFIGURAÇÃO UNDETECTED CHROME DRIVER      #
    # ========================================== #
    options = uc.ChromeOptions()
    options.add_argument("--start-maximized")
    
    # Se precisar usar seu perfil real para evitar captchas:
    # options.add_argument("--profile-directory=Profile 1")

    driver = None
    try:
        print("Iniciando navegador indetectável para Milho (v144)...")
        driver = uc.Chrome(options=options, version_main=CHROME_VERSAO)
        
        url = "https://www.cepea.esalq.usp.br/br/indicador/milho.aspx"
        print("Acessando CEPEA e aguardando Cloudflare...")
        driver.get(url)

        # Tempo para o Cloudflare processar
        time.sleep(20) 
        page_source = driver.page_source
        print("Página carregada com sucesso.")
        
    except Exception as e:
        print(f"Erro ao inicializar ou acessar site: {e}")
        return
    finally:
        if driver:
            try:
                driver.quit()
            except:
                pass

    # ========================================== #
    # PARSEAMENTO DOS DADOS (BS4)                #
    # ========================================== #
    soup = BeautifulSoup(page_source, 'html.parser')

    fontes = []
    datas = []
    valores_reais = []

    # Extraindo os dados da tabela "INDICADOR DO MILHO ESALQ/BM&FBOVESPA"
    try:
        tabela_div = soup.find('div', class_='imagenet-col-8 imagenet-sm-12 imagenet-table-titulo', string='INDICADOR DO MILHO ESALQ/BM&FBOVESPA')
        if tabela_div:
            tabela_indicador = tabela_div.find_next('table')
            for row in tabela_indicador.find_all('tr')[1:]:
                cols = row.find_all('td')
                if len(cols) >= 2:
                    fontes.append("INDICADOR DO MILHO ESALQ/BM&FBOVESPA")
                    datas.append(cols[0].text.strip())
                    valores_reais.append(cols[1].text.strip())
        else:
            print("Tabela do Milho não encontrada.")
            return
    except Exception as e:
        print(f"Erro ao extrair dados da tabela: {e}")
        return

    # Criando um DataFrame com os dados extraídos
    novos_dados = pd.DataFrame({
        'Fonte': fontes,
        'Data': datas,
        'Valor R$': valores_reais
    })

    # ========================================== #
    # ATUALIZAÇÃO DO EXCEL                       #
    # ========================================== #
    if os.path.exists(caminho_planilha):
        df_existente = pd.read_excel(caminho_planilha, sheet_name='Cotações_Milho')
        
        # Filtra novas datas
        novas_datas = novos_dados[~novos_dados['Data'].isin(df_existente['Data'])]
        df_final = pd.concat([df_existente, novas_datas], ignore_index=True)
    else:
        df_final = novos_dados

    # Ordenando por data
    df_final = df_final.sort_values('Data', ascending=True)

    # Salvando
    df_final.to_excel(caminho_planilha, sheet_name='Cotações_Milho', index=False)

    print(f"✔ Planilha de Milho atualizada com sucesso em: {caminho_planilha}")

if __name__ == "__main__":
    main()