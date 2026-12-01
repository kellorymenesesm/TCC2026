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
    caminho_planilha = _os.path.join(TM_PASTA, r"CEPEA\Frango\Frango.xlsx")

    # Verifica se o diretório existe e cria se necessário
    diretorio = os.path.dirname(caminho_planilha)
    if not os.path.exists(diretorio):
        try:
            os.makedirs(diretorio)
        except Exception as e:
            caminho_planilha = r"C:\Users\kellory.meneses\Documents\CEPEA\Frango.xlsx"
            os.makedirs(os.path.dirname(caminho_planilha), exist_ok=True)
            print(f"Salvando localmente devido a erro de acesso: {caminho_planilha}")

    # ========================================== #
    # CONFIGURAÇÃO UNDETECTED CHROME DRIVER      #
    # ========================================== #
    options = uc.ChromeOptions()
    options.add_argument("--start-maximized")
    
    # Se precisar usar seu perfil real para evitar captchas:
    # options.add_argument("--profile-directory=Profile 1")

    driver = None
    try:
        print("Iniciando navegador indetectável para Frango (v144)...")
        driver = uc.Chrome(options=options, version_main=CHROME_VERSAO)
        
        url = "https://www.cepea.org.br/br/indicador/frango.aspx"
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
    # PROCESSAMENTO DOS DADOS (BS4 & PANDAS)     #
    # ========================================== #
    soup = BeautifulSoup(page_source, 'html.parser')
    fontes, datas, valores_reais = [], [], []

    # O CEPEA costuma usar IDs para as tabelas. 
    # Frango Congelado (Geralmente Indicador 1) e Resfriado (Indicador 2)
    
    def extrair_tabela(id_tabela, nome_fonte):
        tabela = soup.find('table', id=id_tabela)
        if tabela:
            linhas = tabela.find('tbody').find_all('tr') if tabela.find('tbody') else tabela.find_all('tr')[1:]
            for row in linhas:
                cols = row.find_all('td')
                if len(cols) >= 2:
                    fontes.append(nome_fonte)
                    datas.append(cols[0].get_text(strip=True))
                    valores_reais.append(cols[1].get_text(strip=True))
        else:
            print(f"Aviso: Tabela {id_tabela} ({nome_fonte}) não encontrada.")

    # Extraindo as duas tabelas principais de frango
    extrair_tabela('imagenet-indicador1', "FRANGO CONGELADO CEPEA/ESALQ - ESTADO SP")
    extrair_tabela('imagenet-indicador2', "FRANGO RESFRIADO CEPEA/ESALQ - ESTADO SP")

    if not datas:
        print("Erro: Nenhum dado foi extraído das tabelas.")
        return

    # Criando o DataFrame
    novos_dados = pd.DataFrame({
        'Fonte': fontes,
        'Data': datas,
        'Valor R$': valores_reais
    })

    # Limpeza de dados (conversão de tipos)
    novos_dados['Data'] = pd.to_datetime(novos_dados['Data'], format='%d/%m/%Y', errors='coerce')
    novos_dados['Valor R$'] = novos_dados['Valor R$'].str.replace(',', '.', regex=False).astype(float)

    # ========================================== #
    # ATUALIZAÇÃO DO EXCEL                       #
    # ========================================== #
    nome_aba = 'Cotações_Frango'
    
    if os.path.exists(caminho_planilha):
        try:
            df_existente = pd.read_excel(caminho_planilha, sheet_name=nome_aba)
            df_existente['Data'] = pd.to_datetime(df_existente['Data'])
            
            # Filtra apenas o que não existe (combinação de Data e Fonte para evitar duplicar tipos de frango)
            # Criamos uma chave temporária para comparação
            novos_dados['chave'] = novos_dados['Data'].dt.strftime('%Y-%m-%d') + novos_dados['Fonte']
            df_existente['chave'] = df_existente['Data'].dt.strftime('%Y-%m-%d') + df_existente['Fonte']
            
            novas_linhas = novos_dados[~novos_dados['chave'].isin(df_existente['chave'])].drop(columns=['chave'])
            df_final = pd.concat([df_existente.drop(columns=['chave'], errors='ignore'), novas_linhas], ignore_index=True)
        except Exception as e:
            print(f"Erro ao ler planilha: {e}. Criando uma nova.")
            df_final = novos_dados
    else:
        df_final = novos_dados

    # Ordenar por data (mais recente no topo)
    df_final = df_final.sort_values(by=['Data', 'Fonte'], ascending=[False, True])

    # Salvando
    df_final.to_excel(caminho_planilha, sheet_name=nome_aba, index=False)
    print(f"✔ Planilha de Frango atualizada com sucesso em: {caminho_planilha}")

if __name__ == "__main__":
    main()