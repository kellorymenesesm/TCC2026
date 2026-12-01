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
import re

def extrair_cotacoes_milho():
    # URL do site
    url = "https://www.scotconsultoria.com.br/cotacoes/graos/"
    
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
    
    # Encontrar o cabeçalho da tabela que contém a data do milho
    tabela_header = soup.find('th', text=lambda t: t and 'MILHO -' in t)
    if not tabela_header:
        print("Não foi possível encontrar o cabeçalho da tabela de milho")
        return None
    
    # Extrair a data da cotação
    data_text = tabela_header.text.strip()
    # A data está no formato "MILHO - DD/MM/AAAA"
    match = re.search(r'MILHO - (\d{2}/\d{2}/\d{4})', data_text)
    if match:
        data = match.group(1)
    else:
        print("Não foi possível extrair a data da cotação")
        data = datetime.now().strftime("%d/%m/%Y")
    
    # Encontrar a tabela principal
    tabela = tabela_header.find_parent('table')
    if not tabela:
        print("Não foi possível encontrar a tabela completa")
        return None
    
    # Encontrar todas as linhas da tabela com a classe 'conteudo'
    rows = tabela.find_all('tr', class_='conteudo')
    
    # Lista para armazenar os dados
    dados = []
    
    # Processar cada linha da tabela
    for row in rows:
        cols = row.find_all('td')
        if len(cols) >= 3:  # Verificar se há colunas suficientes
            uf = cols[0].text.strip()
            cidade = cols[1].text.strip()
            valor = cols[2].text.strip()
            
            # Se a UF estiver vazia, significa que é uma cidade do mesmo estado da linha anterior
            if uf == "":
                # Pegar o último UF registrado
                if dados:
                    uf = dados[-1]['UF']
            
            dados.append({
                'Data': data,
                'Produto': 'Milho',
                'UF': uf,
                'Cidade': cidade,
                'Valor': valor,
                'UM': '60 KG'
            })
    
    return dados

def salvar_excel_com_historico(dados, caminho_arquivo=_os.path.join(TM_PASTA, r"SCOT\Cotação_Scot_Milho.xlsx")):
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
    print("Iniciando extração de cotações do Milho...")
    dados = extrair_cotacoes_milho()
    if dados:
        df = salvar_excel_com_historico(dados)
        if df is not None:
            print(f"Foram extraídas {len(dados)} cotações.")
            print(df.head())
    else:
        print("Não foi possível extrair os dados.")

if __name__ == "__main__":
    main()
