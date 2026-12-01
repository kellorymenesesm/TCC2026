"""
Carga das planilhas de "Tendencia de Mercado" para o schema RAW do Postgres.

- Cada fonte (lista FONTES abaixo) vira uma tabela em raw.<tabela>.
- Tudo entra como TEXT, do jeito que veio na planilha (tipagem e limpeza ficam no staging).
- Colunas de controle em todas as tabelas: _arquivo, _aba, _linha, _carregado_em.
- raw._controle_carga guarda o hash de cada arquivo: se o arquivo não mudou, é pulado;
  se mudou, as linhas antigas dele são apagadas e ele é recarregado inteiro
  (as automações reescrevem o histórico completo a cada execução, então isso evita duplicar).

Uso:
    python carga_raw.py                      # carrega o que mudou
    python carga_raw.py --forcar             # recarrega tudo
    python carga_raw.py --fonte cepea_consolidado scot_boi_gordo
    python carga_raw.py --listar             # mostra as fontes e quantos arquivos cada uma acha

Conexão (variáveis de ambiente, com padrão do container pg_tendencia):
    PGHOST=localhost PGPORT=5433 PGDATABASE=tendencia_mercado PGUSER=<usuario> PGPASSWORD=<senha>   (ver .env.example)
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import os
import re
import sys
import unicodedata
from pathlib import Path

import openpyxl
import psycopg

# --------------------------------------------------------------------------------------
# Configuração
# --------------------------------------------------------------------------------------

PASTA_PADRAO = Path(__file__).resolve().parent.parent / "Tendencia de Mercado"
SCHEMA = "raw"

CONEXAO = dict(
    host=os.getenv("PGHOST", "localhost"),
    port=int(os.getenv("PGPORT", "5433")),
    dbname=os.getenv("PGDATABASE", "tendencia_mercado"),
    user=os.getenv("PGUSER", "admin"),
    password=os.getenv("PGPASSWORD"),
)

# Cada fonte:
#   tabela          nome da tabela em raw
#   padrao          glob relativo à pasta "Tendencia de Mercado"
#   abas            lista de abas a ler (None = todas)
#   linha_cabecalho linha do cabeçalho (0 = primeira)
#   coluna_pasta    se informado, cria essa coluna com o nome da subpasta do arquivo
#   prefixo_ano     colunas "2025 - Valor US$ FOB" viram "valor_us_fob" + coluna "ano"
#   parser          "tabela" (padrão) ou "balanca" (relatório do MDIC com cabeçalho em 3 linhas)
FONTES: list[dict] = [
    # Preços CEPEA
    dict(tabela="cepea_consolidado", padrao="CEPEA/CEPEA.xlsx"),
    dict(tabela="cepea_indicadores", padrao="CEPEA/*/*.xlsx", coluna_pasta="produto"),
    # Preços Scot Consultoria
    dict(tabela="scot_atacado", padrao="SCOT/Cotacao_Atacado.xlsx"),
    dict(tabela="scot_boi_gordo", padrao="SCOT/Cotação_Scot_Boi.xlsx"),
    dict(tabela="scot_boi_china", padrao="SCOT/Cotação_Scot_BoiChina.xlsx"),
    dict(tabela="scot_mercado_futuro", padrao="SCOT/Cotação_Scot_MercadoFuturo.xlsx"),
    dict(tabela="scot_milho", padrao="SCOT/Cotação_Scot_Milho.xlsx"),
    dict(tabela="scot_soja", padrao="SCOT/Cotação_Scot_Soja.xlsx"),
    dict(tabela="scot_novilha", padrao="SCOT/Cotação_Scot_Novilha.xlsx"),
    dict(tabela="scot_vaca_gorda", padrao="SCOT/Cotação_Scot_VacaGorda.xlsx"),
    # Macro
    dict(tabela="cotacao_dolar", padrao="Cotacao_Dolar/Cotacao_Dolar.xlsx"),
    dict(tabela="ipca", padrao="Inflação/IPCA_Dados.xlsx"),
    dict(tabela="inflacao_alimentos", padrao="Inflação/Inflacao_Alimentos.xlsx"),
    dict(tabela="inflacao_mensal", padrao="Inflação/Inflacao_Mensal.xlsx"),
    # Comércio exterior (Comex Stat) — um arquivo por categoria/ano
    dict(tabela="comex_exportacao", padrao="Exportação/*/H_EXPORTACAO_GERAL_????.xlsx",
         abas=["Resultado"], coluna_pasta="categoria", prefixo_ano=True),
    dict(tabela="comex_importacao", padrao="Importação_Comex/*/H_IMPORTACAO_GERAL_????.xlsx",
         abas=["Resultado"], coluna_pasta="categoria", prefixo_ano=True),
    dict(tabela="dim_classificacao_comex", padrao="Exportação/dClassificação Exportação-Importação.xlsx"),
    # Balança comercial semanal (MDIC)
    # EXP_Balanca fica só com os "Nº Semana de Mês-Ano.xlsx" (é a pasta que o Power BI lê inteira)
    dict(tabela="balanca_exportacao", padrao="EXP_Balanca/*.xlsx", parser="balanca"),
    # Os outros relatórios do MDIC ficam em EXP_Balanca_Outros (cada parser só aceita o seu layout)
    dict(tabela="balanca_exportacao_mensal", padrao="EXP_Balanca_Outros/*.xlsx", parser="balanca"),
    dict(tabela="balanca_totais_semanais", padrao="EXP_Balanca_Outros/*.xlsx", parser="totais_semanais"),
    dict(tabela="balanca_totais_mensal", padrao="EXP_Balanca_Outros/TOTAIS_MENSAL*.xlsx", parser="cabecalho_duplo"),
    dict(tabela="balanca_exp_setor_mensal", padrao="EXP_Balanca_Outros/EXP_ISIC_MENSAL*.xlsx", parser="cabecalho_duplo"),
    # Produção
    dict(tabela="producao_mapa", padrao="Producao_MAPA/[0-9]*.xlsx"),
    dict(tabela="dim_classificacao_producao", padrao="Producao_MAPA/dclassificacao_Producao.xlsx"),
    dict(tabela="producao_brasil", padrao="Producao_Perplexity/Producao_Brasil.xlsx"),
    # Projeções
    dict(tabela="projecao_precos", padrao="Projeção_Futura/projecao_Precos_Fut.xlsx"),
    dict(tabela="projecao_producao", padrao="Projeção_Futura/projecao_Prod_Fut.xlsx"),
    dict(tabela="projecao_exportacao", padrao="Projeção_Futura/projecao_Export_Fut.xlsx"),
    dict(tabela="projecao_importacao", padrao="Projeção_Futura/projecao_Import_Fut.xlsx"),
    dict(tabela="projecao_disp_interna", padrao="Projeção_Futura/projecao_DispInt_Fut.xlsx"),
    # Rebanho / alojamento
    dict(tabela="alojamento_matrizes_aves", padrao="Alojamento/alojamento_matrizes_aves_*.xlsx",
         abas=["Dados Completos"]),
    dict(tabela="alojamento_matrizes_suinas", padrao="Alojamento/alojamento_matrizes_suinas_*.xlsx",
         abas=["Dados Formato Longo"]),
    dict(tabela="rebanho_bovino_matrizes", padrao="Alojamento/rebanho_bovino_matrizes_*.xlsx",
         abas=["Dados Mensais"]),
    # Custo de produção
    dict(tabela="custo_producao_bovino", padrao="Custo Produção/Bovino/Custos_Bovinos/Custo_Bovinos_*.xlsx"),
    # Notícias Agrícolas (todas as cotações numa tabela; a coluna 'grupo' diz a pasta: Milho, Soja...)
    # [!A]* = todas as subpastas menos "Abates MAPA", que tem tabela própria
    dict(tabela="noticias_agricolas", padrao="Noticias Agricolas/[!A]*/*.xlsx", coluna_pasta="grupo"),
    dict(tabela="abates_mapa", padrao="Noticias Agricolas/Abates MAPA/abate_*.xlsx"),
    # IBGE - Pesquisa Trimestral do Abate (arquivos no formato das tabelas do Power BI)
    dict(tabela="ibge_abates_uf", padrao="IBGE/fAbatesIBGE_UF.xlsx"),
    dict(tabela="ibge_peso_carcaca_uf", padrao="IBGE/fPesoCarcacaIBGE_UF.xlsx"),
    dict(tabela="ibge_informantes", padrao="IBGE/fInformantesIBGE.xlsx"),
    dict(tabela="ibge_abates_categoria", padrao="IBGE/fAbatesIBGEporCateg.xlsx"),
    dict(tabela="ibge_abates_brasil", padrao="IBGE/fAbatesGeralIBGE.xlsx"),
    dict(tabela="ibge_peso_carcaca_brasil", padrao="IBGE/fPesoGeralCarcacaIBGE.xlsx"),
    dict(tabela="ibge_abates_uf_total", padrao="IBGE/fAPI_IBGE_Abate_UF.xlsx"),
]

COLUNAS_CONTROLE = ["_arquivo", "_aba", "_linha"]


# --------------------------------------------------------------------------------------
# Utilitários
# --------------------------------------------------------------------------------------

def normalizar_nome(nome: str) -> str:
    """'Valor US$ FOB' -> 'valor_us_fob'; 'Mês/Ano' -> 'mes_ano'."""
    s = unicodedata.normalize("NFKD", str(nome)).encode("ascii", "ignore").decode()
    s = s.lower().replace("%", " pct ").replace("$", " ")
    s = re.sub(r"[^a-z0-9]+", "_", s).strip("_")
    if not s:
        return ""
    if s[0].isdigit():
        s = "c_" + s
    return s[:60]


def nomes_unicos(nomes: list[str]) -> list[str]:
    vistos: dict[str, int] = {}
    saida = []
    for i, n in enumerate(nomes):
        n = n or f"col_{i + 1}"
        if n.startswith("_"):
            n = "c" + n
        if n in vistos:
            vistos[n] += 1
            n = f"{n}_{vistos[n]}"
        else:
            vistos[n] = 1
        saida.append(n)
    return saida


def texto(v) -> str | None:
    """Converte o valor da célula para texto, sem perder informação."""
    if v is None:
        return None
    if isinstance(v, dt.datetime):
        return v.isoformat(sep=" ")
    if isinstance(v, dt.date):
        return v.isoformat()
    if isinstance(v, float):
        if v.is_integer() and abs(v) < 1e15:
            return str(int(v))
        return repr(v)
    s = str(v).strip()
    return s or None


def eh_cabecalho_repetido(linha: list, cabecalho: list) -> bool:
    """Linha que repete o cabeçalho (mesma 1ª coluna e a maioria das outras iguais)."""
    if not linha or linha[0] is None or linha[0] != cabecalho[0]:
        return False
    preenchidos = [c for c in cabecalho if c is not None]
    iguais = sum(1 for a, b in zip(linha, cabecalho) if b is not None and a == b)
    return iguais >= max(2, 0.6 * len(preenchidos)) if len(preenchidos) > 1 else True


def hash_arquivo(caminho: Path) -> str:
    h = hashlib.md5()
    with open(caminho, "rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def listar_arquivos(pasta: Path, padrao: str) -> list[Path]:
    return sorted(p for p in pasta.glob(padrao) if p.is_file() and not p.name.startswith("~$"))


# --------------------------------------------------------------------------------------
# Parsers: devolvem (colunas, linhas) — linhas já com _aba e _linha no início
# --------------------------------------------------------------------------------------

def ler_tabela(caminho: Path, fonte: dict) -> tuple[list[str], list[list]]:
    wb = openpyxl.load_workbook(caminho, read_only=True, data_only=True)
    abas = fonte.get("abas")
    planilhas = [wb[a] for a in abas if a in wb.sheetnames] if abas else wb.worksheets
    if abas and not planilhas:
        wb.close()
        raise ValueError(f"nenhuma das abas {abas} existe (abas do arquivo: {wb.sheetnames})")

    colunas_finais: list[str] = []
    linhas_finais: list[dict] = []
    for ws in planilhas:
        ws.reset_dimensions()
        cab_idx = fonte.get("linha_cabecalho", 0)
        cabecalho = None
        bruto: list[tuple[int, list]] = []
        for i, row in enumerate(ws.iter_rows(values_only=True)):
            if i < cab_idx:
                continue
            if i == cab_idx:
                cabecalho = [texto(v) for v in row]
                continue
            valores = [texto(v) for v in row]
            if all(v is None for v in valores):
                continue
            bruto.append((i + 1, valores))  # _linha = número da linha no Excel
        if cabecalho is None:
            continue

        # Tira colunas sem cabeçalho e sem nenhum valor (sobras de formatação)
        n = max([len(cabecalho)] + [len(v) for _, v in bruto])
        cabecalho += [None] * (n - len(cabecalho))
        manter = [
            j for j in range(n)
            if cabecalho[j] is not None or any(j < len(v) and v[j] is not None for _, v in bruto)
        ]

        nomes = []
        anos = set()
        for j in manter:
            nome = cabecalho[j] or ""
            if fonte.get("prefixo_ano"):
                m = re.match(r"^\s*(\d{4})\s*-\s*(.+)$", nome)
                if m:
                    anos.add(m.group(1))
                    nome = m.group(2)
            nomes.append(normalizar_nome(nome))
        nomes = nomes_unicos(nomes)

        cab_ref = [cabecalho[j] for j in manter]
        for num, valores in bruto:
            valores += [None] * (n - len(valores))
            linha = [valores[j] for j in manter]
            # cabeçalho repetido no meio da planilha (ex.: custo por estado) -> ignora
            if eh_cabecalho_repetido(linha, cab_ref):
                continue
            reg = dict(zip(nomes, linha))
            reg["_aba"] = ws.title
            reg["_linha"] = num
            if fonte.get("prefixo_ano"):
                reg["ano"] = ",".join(sorted(anos)) or None
            linhas_finais.append(reg)
        for c in nomes + (["ano"] if fonte.get("prefixo_ano") else []):
            if c not in colunas_finais:
                colunas_finais.append(c)
    wb.close()

    if fonte.get("coluna_pasta"):
        colunas_finais.append(fonte["coluna_pasta"])
        for reg in linhas_finais:
            reg[fonte["coluna_pasta"]] = caminho.parent.name

    colunas = ["_aba", "_linha"] + colunas_finais
    return colunas, [[reg.get(c) for c in colunas] for reg in linhas_finais]


COLUNAS_BALANCA = [
    "descricao",
    "valor_usd_mil_atual", "valor_usd_mil_anterior",
    "valor_usd_mil_media_diaria_atual", "valor_usd_mil_media_diaria_anterior",
    "toneladas_atual", "toneladas_anterior",
    "toneladas_media_diaria_atual", "toneladas_media_diaria_anterior",
    "preco_usd_ton_atual", "preco_usd_ton_anterior",
    "var_pct_valor", "var_pct_toneladas", "var_pct_preco",
]


class ArquivoDeOutroTipo(Exception):
    """O arquivo está na pasta da fonte, mas é de outro relatório: é pulado sem erro."""


def ler_linhas(caminho: Path) -> tuple[str, list[list]]:
    wb = openpyxl.load_workbook(caminho, read_only=True, data_only=True)
    ws = wb.worksheets[0]
    ws.reset_dimensions()  # alguns arquivos do MDIC dizem ter só 1 linha no modo read_only
    rows = [[texto(v) for v in r] for r in ws.iter_rows(values_only=True)]
    wb.close()
    return ws.title, rows


def ler_balanca(caminho: Path, fonte: dict) -> tuple[list[str], list[list]]:
    """Relatório 'Exportação brasileira por produto' do MDIC: cabeçalho em 3 linhas."""
    titulo_aba, rows = ler_linhas(caminho)

    class _ws:  # só para manter o nome da aba
        title = titulo_aba
    ws = _ws

    idx = next((i for i, r in enumerate(rows) if r and r[0] == "Descrição"), None)
    if idx is None:
        raise ArquivoDeOutroTipo("não é o relatório de Setores e Produtos")
    periodos = (rows[idx + 2] + [None] * 14)[:14] if idx + 2 < len(rows) else [None] * 14
    # alguns arquivos gravam o cabeçalho com menos células (as finais vazias são omitidas)
    if max(len(r) for r in rows[idx:idx + 3]) < 14 or not periodos[1]:
        raise ValueError("layout diferente do esperado (14 colunas, períodos na 3ª linha do cabeçalho)")

    m = re.match(r"^\s*(\d)\s*[º°]", caminho.stem)
    semana = m.group(1) if m else None
    secao = None
    linhas = []
    for i in range(idx + 3, len(rows)):
        r = (rows[i] + [None] * 14)[:14]
        desc = r[0]
        if desc is None or all(v is None for v in r):
            continue
        if desc.startswith("Fonte"):
            break
        nivel = "secao" if re.match(r"^[A-Z] - ", desc) else "produto"
        if nivel == "secao":
            secao = desc
        linhas.append([ws.title, i + 1, caminho.stem, semana, periodos[1], periodos[2], secao, nivel] + r)

    colunas = ["_aba", "_linha", "referencia", "semana", "periodo_atual", "periodo_anterior",
               "secao", "nivel"] + COLUNAS_BALANCA
    return colunas, linhas


def ler_totais_semanais(caminho: Path, fonte: dict) -> tuple[list[str], list[list]]:
    """'Totais Semanais' do MDIC: exportação, importação, corrente e saldo por semana do mês."""
    aba, rows = ler_linhas(caminho)
    if not any(r and r[0] == "Totais Semanais" for r in rows[:8]):
        raise ArquivoDeOutroTipo("não é o relatório Totais Semanais")
    idx = next(i for i, r in enumerate(rows) if r and r[0] == "Período")
    nomes = nomes_unicos([normalizar_nome(c or "") for c in rows[idx]])
    mes = None
    linhas = []
    for i in range(idx + 1, len(rows)):
        r = rows[i]
        if not r or r[0] is None:
            continue
        if r[0].startswith("Fonte"):
            break
        if "/" in r[0]:  # linha do mês acumulado, ex.: "Novembro/2026 ( até a 3ª semana)"
            mes = r[0].split("(")[0].strip()
        r = (r + [None] * len(nomes))[:len(nomes)]
        linhas.append([aba, i + 1, caminho.stem, mes] + r)
    return ["_aba", "_linha", "referencia", "mes"] + nomes, linhas


def ler_cabecalho_duplo(caminho: Path, fonte: dict) -> tuple[list[str], list[list]]:
    """Séries mensais do MDIC com cabeçalho em 2 linhas (grupo 'Valor' / 'Var. (%)' / 'Part.')."""
    aba, rows = ler_linhas(caminho)
    idx = next((i for i in range(len(rows) - 1)
                if rows[i] and rows[i][0] == "Data" and rows[i + 1] and rows[i + 1][0] == "Data"), None)
    if idx is None:
        raise ArquivoDeOutroTipo("não tem o cabeçalho duplo 'Data'")
    titulo = next((r[0] for r in reversed(rows[:idx]) if r and r[0]), None)  # título logo acima
    grupos, grupo = [], ""
    for c in rows[idx]:
        if c and not c.isdigit() and c != "Data":
            grupo = ("valor" if c.lower().startswith("valor") else
                     "var_pct" if c.lower().startswith("var") else
                     "part_pct" if c.lower().startswith("part") else normalizar_nome(c))
        grupos.append(grupo)
    nomes = ["data"] + [f"{g}_{normalizar_nome(n or '')}" for g, n in zip(grupos[1:], rows[idx + 1][1:])]
    manter = [j for j, n in enumerate(rows[idx + 1]) if n]
    nomes = nomes_unicos([nomes[j] for j in manter])
    linhas = []
    for i in range(idx + 2, len(rows)):
        r = rows[i]
        if not r or not r[0] or not re.match(r"^\d{2}/\d{4}$", r[0]):
            continue
        r = r + [None] * len(rows[idx + 1])
        linhas.append([aba, i + 1, titulo] + [r[j] for j in manter])
    return ["_aba", "_linha", "titulo"] + nomes, linhas


PARSERS = {"tabela": ler_tabela, "balanca": ler_balanca,
           "totais_semanais": ler_totais_semanais, "cabecalho_duplo": ler_cabecalho_duplo}


# --------------------------------------------------------------------------------------
# Banco
# --------------------------------------------------------------------------------------

def preparar_controle(cur) -> None:
    cur.execute(f"""
        CREATE TABLE IF NOT EXISTS {SCHEMA}._controle_carga (
            tabela        text        NOT NULL,
            arquivo       text        NOT NULL,
            hash_md5      text        NOT NULL,
            tamanho_bytes bigint,
            modificado_em timestamptz,
            linhas        integer,
            carregado_em  timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (tabela, arquivo)
        )""")


def garantir_tabela(cur, tabela: str, colunas_dados: list[str]) -> None:
    cur.execute(f"""
        CREATE TABLE IF NOT EXISTS {SCHEMA}.{tabela} (
            _arquivo     text NOT NULL,
            _aba         text,
            _linha       integer,
            _carregado_em timestamptz NOT NULL DEFAULT now()
        )""")
    for c in colunas_dados:
        cur.execute(f'ALTER TABLE {SCHEMA}.{tabela} ADD COLUMN IF NOT EXISTS "{c}" text')
    cur.execute(f"CREATE INDEX IF NOT EXISTS ix_{tabela}__arquivo ON {SCHEMA}.{tabela} (_arquivo)")


def carregar_arquivo(conn, fonte: dict, caminho: Path, rel: str, h: str) -> int:
    parser = PARSERS[fonte.get("parser", "tabela")]
    colunas, linhas = parser(caminho, fonte)  # lê antes de abrir a transação
    tabela = fonte["tabela"]
    dados = [c for c in colunas if c not in ("_aba", "_linha")]

    with conn.transaction():
        cur = conn.cursor()
        garantir_tabela(cur, tabela, dados)
        cur.execute(f"DELETE FROM {SCHEMA}.{tabela} WHERE _arquivo = %s", (rel,))
        cols_sql = ", ".join(f'"{c}"' for c in ["_arquivo"] + colunas)
        with cur.copy(f"COPY {SCHEMA}.{tabela} ({cols_sql}) FROM STDIN") as cp:
            for linha in linhas:
                cp.write_row([rel] + linha)
        st = caminho.stat()
        cur.execute(f"""
            INSERT INTO {SCHEMA}._controle_carga
                (tabela, arquivo, hash_md5, tamanho_bytes, modificado_em, linhas, carregado_em)
            VALUES (%s, %s, %s, %s, to_timestamp(%s), %s, now())
            ON CONFLICT (tabela, arquivo) DO UPDATE SET
                hash_md5 = EXCLUDED.hash_md5, tamanho_bytes = EXCLUDED.tamanho_bytes,
                modificado_em = EXCLUDED.modificado_em, linhas = EXCLUDED.linhas,
                carregado_em = now()""",
            (tabela, rel, h, st.st_size, st.st_mtime, len(linhas)))
    return len(linhas)


# --------------------------------------------------------------------------------------
# Execução
# --------------------------------------------------------------------------------------

def main() -> int:
    ap = argparse.ArgumentParser(description="Carga das planilhas para o schema raw")
    ap.add_argument("--pasta", type=Path, default=Path(os.getenv("TM_PASTA", PASTA_PADRAO)),
                    help="pasta 'Tendencia de Mercado'")
    ap.add_argument("--fonte", nargs="*", help="carregar só estas tabelas")
    ap.add_argument("--forcar", action="store_true", help="recarrega mesmo sem mudança")
    ap.add_argument("--listar", action="store_true", help="só lista fontes e arquivos")
    args = ap.parse_args()

    pasta: Path = args.pasta
    if not pasta.is_dir():
        print(f"Pasta não encontrada: {pasta}")
        return 2

    fontes = [f for f in FONTES if not args.fonte or f["tabela"] in args.fonte]
    if args.fonte:
        desconhecidas = set(args.fonte) - {f["tabela"] for f in FONTES}
        if desconhecidas:
            print(f"Fontes desconhecidas: {', '.join(sorted(desconhecidas))}")
            return 2

    if args.listar:
        for f in fontes:
            arqs = listar_arquivos(pasta, f["padrao"])
            print(f"{f['tabela']:<30} {len(arqs):>3} arquivo(s)   {f['padrao']}")
        return 0

    inicio = dt.datetime.now()
    print(f"Carga raw — {inicio:%d/%m/%Y %H:%M}  pasta: {pasta}")
    resumo = {"carregados": 0, "pulados": 0, "erros": 0, "linhas": 0, "outro_tipo": 0}
    erros: list[str] = []

    with psycopg.connect(**CONEXAO, autocommit=True) as conn:
        preparar_controle(conn.cursor())
        controle = {
            (t, a): h for t, a, h in
            conn.execute(f"SELECT tabela, arquivo, hash_md5 FROM {SCHEMA}._controle_carga").fetchall()
        }

        for fonte in fontes:
            tabela = fonte["tabela"]
            arquivos = listar_arquivos(pasta, fonte["padrao"])
            if not arquivos:
                print(f"  [aviso] {tabela}: nenhum arquivo em {fonte['padrao']}")
                continue
            for caminho in arquivos:
                rel = caminho.relative_to(pasta).as_posix()
                try:
                    h = hash_arquivo(caminho)
                    if not args.forcar and controle.get((tabela, rel)) == h:
                        resumo["pulados"] += 1
                        continue
                    n = carregar_arquivo(conn, fonte, caminho, rel, h)
                    resumo["carregados"] += 1
                    resumo["linhas"] += n
                    print(f"  ok   {tabela:<28} {n:>8} linhas  {rel}")
                except ArquivoDeOutroTipo:
                    resumo["outro_tipo"] += 1  # outro relatório na mesma pasta: é de outra tabela
                except Exception as e:  # um arquivo com problema não derruba a carga toda
                    resumo["erros"] += 1
                    erros.append(f"{tabela} | {rel} | {type(e).__name__}: {e}")
                    print(f"  ERRO {tabela:<28} {rel}: {type(e).__name__}: {e}")

            # arquivos que estão no controle mas saíram da pasta (apagados ou movidos):
            # tira as linhas deles do raw, senão ficariam duplicadas/órfãs
            presentes = {c.relative_to(pasta).as_posix() for c in arquivos}
            sumidos = [a for (t, a) in controle if t == tabela and a not in presentes]
            for a in sumidos:
                with conn.transaction():
                    cur = conn.cursor()
                    cur.execute(f"DELETE FROM {SCHEMA}.{tabela} WHERE _arquivo = %s", (a,))
                    n = cur.rowcount
                    cur.execute(f"DELETE FROM {SCHEMA}._controle_carga WHERE tabela = %s AND arquivo = %s",
                                (tabela, a))
                print(f"  limpo {tabela:<28} {n:>8} linhas  {a} (não está mais na pasta)")

        # atualiza a base mensal do ML (analytics.serie_mensal), se ela já foi criada (03_analytics_series.sql)
        if resumo["carregados"] and conn.execute(
                "SELECT to_regclass('analytics.serie_mensal') IS NOT NULL").fetchone()[0]:
            try:
                conn.execute("REFRESH MATERIALIZED VIEW analytics.serie_mensal")
                print("  ok   analytics.serie_mensal atualizada")
            except Exception as e:  # noqa: BLE001
                erros.append(f"analytics.serie_mensal | REFRESH | {type(e).__name__}: {e}")

    dur = (dt.datetime.now() - inicio).total_seconds()
    print(f"\nFim em {dur:.0f}s — {resumo['carregados']} arquivo(s) carregado(s), "
          f"{resumo['pulados']} sem mudança, {resumo['erros']} erro(s), {resumo['linhas']} linhas.")
    if erros:
        print("Erros:")
        for e in erros:
            print("  - " + e)
    return 1 if erros else 0


if __name__ == "__main__":
    sys.exit(main())
