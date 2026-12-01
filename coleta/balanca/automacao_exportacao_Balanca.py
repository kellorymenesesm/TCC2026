# --- versão local (TCC_2026) do Automação\automacao_exportacao_Balanca.py --------
# O site mudou de endereço (balanca.economia.gov.br -> balanca.mdic.gov.br; o antigo
# está com certificado vencido). Esta versão não abre mais o Chrome: lê o título da
# semana na página e baixa direto o Setores_Produtos.xlsx. O arquivo final continua
# igual ao de antes: "<Nº Semana de Mês-Ano>.xlsx" em Tendencia de Mercado\EXP_Balanca,
# regravado pelo pandas como o script original fazia.
# ------------------------------------------------------------------------------
import io
import os
import re
import sys

# O servidor do MDIC não envia a cadeia completa do certificado. O Chrome se vira, mas o
# Python não ("unable to get local issuer certificate"). O truststore faz o Python usar o
# repositório de certificados do Windows, como o navegador — a verificação continua ligada.
try:
    import truststore
    truststore.inject_into_ssl()
except ImportError:
    print("Aviso: instale o truststore (pip install truststore) se der erro de certificado.")

import pandas as pd
import requests

TM_PASTA = os.environ.get("TM_PASTA") or os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "Tendencia de Mercado")
PASTA = os.path.normpath(os.path.join(TM_PASTA, "EXP_Balanca"))
# fechamento do mês ("Fevereiro/2026") não tem nº da semana e quebraria o fExportacao_MDIC
PASTA_OUTROS = os.path.normpath(os.path.join(TM_PASTA, "EXP_Balanca_Outros"))
SITES = ["https://balanca.mdic.gov.br", "https://balanca.economia.gov.br"]
PAGINA = "/balanca/pg_principal_bc/principais_resultados.html"
ARQUIVO = "/balanca/semanal/Setores_Produtos.xlsx"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/130.0 Safari/537.36"}


def main() -> int:
    os.makedirs(PASTA, exist_ok=True)
    ultimo_erro = None
    for base in SITES:
        try:
            html = requests.get(base + PAGINA, headers=UA, timeout=60)
            html.raise_for_status()
            html.encoding = "utf-8"
            # título do período, ex.: "3º Semana de Novembro/2026" (ou "Fevereiro/2026" no fechamento do mês)
            m = re.search(r"<h2[^>]*>\s*(?:<p[^>]*>)?\s*([^<]*?/\d{4})\s*<", html.text)
            if not m:
                raise ValueError("não achei o título da semana na página")
            periodo = re.sub(r"\s+", " ", m.group(1)).strip()
            nome = periodo.replace("°", "º").replace("ª", "º")  # o Power BI corta no "º"
            for c in '/\\:*?"<>|':
                nome = nome.replace(c, "-")
            semanal = re.match(r"\d+º Semana de ", nome) is not None
            pasta = PASTA if semanal else PASTA_OUTROS
            os.makedirs(pasta, exist_ok=True)
            destino = os.path.join(pasta, nome + ".xlsx")

            arq = requests.get(base + ARQUIVO, headers=UA, timeout=120)
            arq.raise_for_status()
            df = pd.read_excel(io.BytesIO(arq.content))
            df.to_excel(destino, index=False)  # mesmo formato que o script original gravava
            print(f"✅ {periodo}: {len(df)} linhas salvas em {destino}")
            return 0
        except Exception as e:  # noqa: BLE001
            ultimo_erro = e
            print(f"Aviso: {base} falhou ({type(e).__name__}: {e})")
    print(f"❌ Erro ao baixar a Balança: {ultimo_erro}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
