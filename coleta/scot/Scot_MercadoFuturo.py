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

def extrair_cotacoes_mercado_futuro():
    # URL do site
    url = "https://www.scotconsultoria.com.br/cotacoes/mercado-futuro/"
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

    # Encontrar o cabeçalho da tabela principal para extrair a data
    tabela_header = soup.find('th', text=lambda t: t and 'MERCADO FUTURO DO BOI GORDO' in t)
    if not tabela_header:
        print("Não foi possível encontrar o cabeçalho da tabela")
        return None

    # Extrair a data da cotação
    data_text = tabela_header.text.strip()
    match = re.search(r'\d{2}/\d{2}/\d{4}', data_text)
    if match:
        data_coleta = match.group(0)
    else:
        print("Não foi possível extrair a data da cotação")
        data_coleta = datetime.now().strftime("%d/%m/%Y")

    # Produto fixo
    produto = "Boi Gordo"

    # Encontrar a tabela principal
    tabela = tabela_header.find_parent('table')
    if not tabela:
        print("Não foi possível encontrar a tabela completa")
        return None

    # Encontrar a linha que contém "Futuros" para identificar a coluna de datas
    header_row = None
    for row in tabela.find_all('tr'):
        if row.find(text=lambda t: t and 'Futuros' in t):
            header_row = row
            break

    if not header_row:
        print("Não foi possível encontrar o cabeçalho com as datas")
        return None

    # Extrair apenas as datas de negociação (ignorando C.Abertos, Variação, etc.)
    date_cells = header_row.find_all('td')

    # Capturar apenas as duas primeiras datas de negociação (após a célula "Futuros")
    datas_negociacao = []
    for cell in date_cells[1:3]:  # Pegar apenas as duas primeiras datas
        texto = cell.text.strip()
        if texto and not any(x in texto for x in ["C.Abertos", "Variação", "Câmbio", "US$"]):
            datas_negociacao.append(texto)

    if len(datas_negociacao) < 2:
        print(f"Não foi possível extrair as duas datas de negociação. Encontradas: {datas_negociacao}")
        return None

    # Encontrar as linhas com os dados dos meses futuros
    data_rows = []

    # Procurar por linhas que contêm meses futuros (formato: Xxx/YY)
    for row in tabela.find_all('tr'):
        cells = row.find_all('td')
        if len(cells) >= 3:
            if cells[0].text.strip() and re.match(r'^[A-Za-z]{3}/\d{2}$', cells[0].text.strip()):
                data_rows.append(cells)

    # Lista para armazenar os dados
    dados = []

    # Processar cada linha da tabela
    for cells in data_rows:
        mes_futuro = cells[0].text.strip()
        
        # Para cada data de negociação, criar uma entrada
        for i, data_neg in enumerate(datas_negociacao):
            if i+1 < len(cells):  # Verificar se há valor para esta data
                valor = cells[i+1].text.strip()
                if valor:  # Verificar se o valor não está vazio
                    dados.append({
                        'Produto': produto,
                        'Meses Futuros': mes_futuro,
                        'Negociação': data_neg,
                        'Data de coleta': data_coleta,
                        'Valor': valor
                    })

    return dados

def salvar_excel_com_historico(dados, caminho_arquivo=_os.path.join(TM_PASTA, r"SCOT\Cotação_Scot_MercadoFuturo.xlsx")):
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
            data_atual = df_novos['Data de coleta'].iloc[0] if not df_novos.empty else None
            
            # Remover registros da mesma data (se existirem)
            df_existente = df_existente[df_existente['Data de coleta'] != data_atual]
            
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
    print("Iniciando extração de cotações do Mercado Futuro do Boi Gordo...")
    dados = extrair_cotacoes_mercado_futuro()
    if dados:
        df = salvar_excel_com_historico(dados)
        if df is not None:
            print(f"Foram extraídas {len(dados)} cotações.")
            print(df.head())
    else:
        print("Não foi possível extrair os dados.")

if __name__ == "__main__":
    main()
