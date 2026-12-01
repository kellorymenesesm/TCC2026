"""
Extrai os dados que o Power BI está exibindo, direto do cache do modelo semântico
(Indicadores Mercado.SemanticModel/.pbi/cache.abf), e grava em atual.pkl.

É o "lado Power BI" da validação linha a linha descrita no TCC (capítulo 10):
o comparar.py confronta cada tabela deste arquivo com a visão correspondente
no esquema analytics do PostgreSQL.

    python validacao/extrair_cache_bi.py "<pasta do PBIP>/Indicadores Mercado.SemanticModel/.pbi/cache.abf"

Requer: pip install pbixray pandas
Observação: o cache.abf só existe na máquina onde o PBIP foi aberto e atualizado;
ele não é versionado no repositório (contém os dados importados).
"""
import pickle
import sys

from pbixray import PBIXRay


def main(caminho_abf: str, saida: str = "atual.pkl") -> None:
    modelo = PBIXRay(caminho_abf)  # o pbixray lê tanto .pbix quanto o .abf cru
    tabelas = {}
    for nome in modelo.tables:
        if nome.startswith(("LocalDateTable_", "DateTableTemplate_")):
            continue  # tabelas de data automáticas do Power BI
        try:
            tabelas[nome] = modelo.get_table(nome)
            print(f"{nome:40s} {len(tabelas[nome]):>9,} linhas")
        except Exception as erro:  # tabelas calculadas/vazias podem não ter dados no cache
            print(f"{nome:40s} ignorada ({erro.__class__.__name__})")
    with open(saida, "wb") as f:
        pickle.dump(tabelas, f)
    print(f"\n{len(tabelas)} tabelas gravadas em {saida}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(*sys.argv[1:3])
