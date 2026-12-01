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

import requests
from bs4 import BeautifulSoup
import pandas as pd
import os.path
from datetime import datetime

def extrair_cotacoes_boi_gordo():
    # URL do site
    url = "https://www.scotconsultoria.com.br/cotacoes/boi-gordo/"
    
    # Fazer requisição para o site
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36"
    }
    
    try:
        response = requests.get(url, headers=headers)
        response.raise_for_status()
    except requests.exceptions.RequestException as e:
        print(f"Erro ao acessar o site: {e}")
        return None
    
    # Parsear o HTML
    soup = BeautifulSoup(response.content, 'html.parser')
    
    # Encontrar especificamente a tabela "Mercado Físico"
    mercado_fisico_header = soup.find('th', text=lambda t: t and 'Mercado Físico' in t)
    if not mercado_fisico_header:
        print("Não foi possível encontrar a tabela 'Mercado Físico'")
        return None
    
    # Extrair a data da cotação
    data_text = mercado_fisico_header.text.strip()
    data = data_text.replace('Mercado Físico - ', '')
    
    # Produto fixo
    produto = "Boi Gordo"
    
    # Encontrar a tabela que contém o cabeçalho "Mercado Físico"
    tabela_mercado_fisico = mercado_fisico_header.find_parent('table')
    if not tabela_mercado_fisico:
        print("Não foi possível encontrar a tabela completa do 'Mercado Físico'")
        return None
    
    # Encontrar as linhas da tabela que contêm os dados (após a linha BOI GORDO)
    boi_gordo_row = tabela_mercado_fisico.find('td', text='BOI GORDO')
    if not boi_gordo_row:
        print("Não foi possível encontrar a seção 'BOI GORDO' na tabela")
        return None
    
    # Encontrar a linha pai do BOI GORDO e depois todas as linhas seguintes
    boi_gordo_tr = boi_gordo_row.find_parent('tr')
    if not boi_gordo_tr:
        print("Estrutura da tabela não é a esperada")
        return None
    
    # Obter todas as linhas após a linha BOI GORDO
    rows = boi_gordo_tr.find_next_siblings('tr')
    
    # Lista para armazenar os dados
    dados = []
    
    # Processar cada linha da tabela
    for row in rows:
        cols = row.find_all('td')
        if len(cols) >= 3:  # Verificar se há colunas suficientes
            estado = cols[0].text.strip()
            valor_avista = cols[1].text.strip()
            valor_30d = cols[2].text.strip()
            
            dados.append({
                'Produto': produto,
                'Data': data,
                'Estado': estado,
                'À vista': valor_avista,
                '30D': valor_30d
            })
    
    return dados

def salvar_excel_com_historico(dados, caminho_arquivo=_os.path.join(TM_PASTA, r"SCOT\Cotação_Scot_Boi.xlsx")):
    if not dados:
        print("Não há dados para salvar")
        return
    
    # Verificar se o diretório existe, se não, criar
    diretorio = os.path.dirname(caminho_arquivo)
    if not os.path.exists(diretorio):
        try:
            os.makedirs(diretorio)
            print(f"Diretório criado: {diretorio}")
        except Exception as e:
            print(f"Erro ao criar diretório: {e}")
            return
    
    # Criar DataFrame com os novos dados
    df_novos = pd.DataFrame(dados)
    
    # Verificar se o arquivo já existe
    if os.path.exists(caminho_arquivo):
        try:
            # Ler o arquivo existente
            df_existente = pd.read_excel(caminho_arquivo)
            
            # Obter a data dos novos dados
            data_atual = df_novos['Data'].iloc[0] if not df_novos.empty else None
            
            # Remover registros da mesma data (se existirem)
            df_existente = df_existente[df_existente['Data'] != data_atual]
            
            # Concatenar os DataFrames (histórico + novos dados)
            df_final = pd.concat([df_existente, df_novos], ignore_index=True)
            
            print(f"Atualizando dados para a data {data_atual}")
        except Exception as e:
            print(f"Erro ao ler arquivo existente: {e}")
            df_final = df_novos
    else:
        # Se o arquivo não existir, usar apenas os novos dados
        df_final = df_novos
        print("Criando novo arquivo de cotações")
    
    # Salvar em Excel
    try:
        df_final.to_excel(caminho_arquivo, index=False, engine='openpyxl')
        print(f"Arquivo salvo com sucesso em: {caminho_arquivo}")
    except Exception as e:
        print(f"Erro ao salvar arquivo: {e}")
        return None
    
    return df_final

def main():
    print("Iniciando extração de cotações do Boi Gordo...")
    dados = extrair_cotacoes_boi_gordo()
    if dados:
        df = salvar_excel_com_historico(dados)
        if df is not None:
            print(f"Foram extraídas {len(dados)} cotações.")
            print(df.head())
    else:
        print("Não foi possível extrair os dados.")

if __name__ == "__main__":
    main()
