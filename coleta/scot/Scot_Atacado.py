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
import os
from datetime import datetime
import re

def extrair_atacado():
    url = "https://www.scotconsultoria.com.br/cotacoes/atacado/"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko)"
    }
    try:
        response = requests.get(url, headers=headers)
        response.raise_for_status()
    except requests.RequestException as e:
        print(f"Erro ao acessar a página: {e}")
        return None

    soup = BeautifulSoup(response.content, 'html.parser')
    # Encontrar a tabela que contém a tabela de Atacado
    # Geralmente, a tabela tem um título ou cabeçalho com a data
    header = soup.find('th', string=re.compile(r'ATACADO', re.I))
    if not header:
        print("Cabeçalho de ATACADO não encontrado.")
        return None

    # Extrair a data da tabela
    data_text = header.get_text(strip=True)
    match = re.search(r'(\d{2}/\d{2}/\d{4})', data_text)
    if match:
        data_coleta = match.group(1)
    else:
        data_coleta = datetime.now().strftime("%d/%m/%Y")

    # Encontrar a tabela pai do cabeçalho
    table = header.find_parent('table')
    if not table:
        print("Tabela de ATACADO não encontrada.")
        return None

    # Extrair as linhas de interesse (normalmente, linhas com classe 'conteudo' ou similares)
    rows = table.find_all('tr', class_='conteudo')
    if not rows:
        # Caso não tenha classe, pegar todas as linhas que tenham 'td'
        rows = table.find_all('tr')
        # Filtrar linhas que tenham pelo menos 2 colunas
        rows = [r for r in rows if len(r.find_all('td')) >= 2]

    dados = []
    for row in rows:
        cols = row.find_all('td')
        if len(cols) >= 2:
            produto = cols[0].get_text(strip=True)
            valor = cols[1].get_text(strip=True)
            # Limpar valor, remover vírgulas e converter para float se necessário
            valor_num = valor.replace(',', '.')
            try:
                valor_float = float(valor_num)
            except:
                valor_float = valor
            dados.append({
                'Produto': produto,
                'Valor': valor_float,
                'Data': data_coleta
            })

    return dados

def salvar_com_historico(dados, caminho_arquivo):
    # Se o arquivo já existe, ler e acrescentar
    if os.path.exists(caminho_arquivo):
        df_existente = pd.read_excel(caminho_arquivo)
        df_novo = pd.DataFrame(dados)
        # Concatenar sem duplicar registros de mesma data e produto
        df_final = pd.concat([df_existente, df_novo], ignore_index=True)
        # Opcional: remover duplicados de produto e data
        df_final.drop_duplicates(subset=['Produto', 'Data'], keep='last', inplace=True)
    else:
        df_final = pd.DataFrame(dados)

    # Salvar
    df_final.to_excel(caminho_arquivo, index=False, engine='openpyxl')
    print(f"Dados salvos em {caminho_arquivo}")

def main():
    caminho = _os.path.join(TM_PASTA, r"SCOT\Cotacao_Atacado.xlsx")
    dados = extrair_atacado()
    if dados:
        salvar_com_historico(dados, caminho)

if __name__ == "__main__":
    main()
