"""
Pesquisa Trimestral do Abate de Animais (IBGE/SIDRA) — histórico completo (1997 até o último
trimestre publicado), por UF, tipo de inspeção e tipo de rebanho.

Tabelas SIDRA: 1092 (bovinos), 1093 (suínos), 1094 (frangos)
Variáveis:     151 informantes | 284 animais abatidos (cabeças) | 285 peso das carcaças (kg)

Gera, em Tendencia de Mercado\\IBGE, um arquivo por tabela do Power BI, já com as MESMAS colunas
e valores de texto que o modelo usa (as planilhas antigas e a tabela do SQL da empresa não
existem mais):
    fAbatesIBGE_UF.xlsx        fPesoCarcacaIBGE_UF.xlsx   fInformantesIBGE.xlsx
    fAbatesIBGEporCateg.xlsx   fAbatesGeralIBGE.xlsx      fPesoGeralCarcacaIBGE.xlsx
    fAPI_IBGE_Abate_UF.xlsx
Se existir IBGE\\historico_bi\\ (dados exportados do .pbix), compara os períodos em comum e
mostra quanto bate — o IBGE revisa números, então pequenas diferenças são normais.

Uso:  python abates_ibge.py
"""
from __future__ import annotations

import os
import sys
import time

import pandas as pd
import requests

try:  # usa os certificados do Windows, como o navegador
    import truststore
    truststore.inject_into_ssl()
except ImportError:
    pass

TM_PASTA = os.environ.get("TM_PASTA") or os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "Tendencia de Mercado")
DESTINO = os.path.normpath(os.path.join(TM_PASTA, "IBGE"))
API = "https://servicodados.ibge.gov.br/api/v3/agregados"
GERAL_DESDE = (2018, 4)   # as tabelas "Geral" do BI começavam no 4º tri/2018

TABELAS = {1092: "BOVINO", 1093: "SUÍNO", 1094: "FRANGO"}
MESES = {"115233": 1, "115234": 2, "115235": 3}                       # classificação 12716
INSPECAO = {"111737": "Federal", "111738": "Estadual", "118225": "Total"}  # classificação 12529
REBANHO = {"55": "Bois", "56": "Vacas", "111734": "Novilhos", "111735": "Novilhas",
           "57": "Vitelos e vitelas", "992": "Total"}                 # classificação 18 (só 1092)
VARIAVEIS = {"151": "informantes", "284": "cabecas", "285": "peso_kg"}

_s = requests.Session()
_s.headers["User-Agent"] = "Mozilla/5.0 (TCC - coleta IBGE)"


def periodos(tabela: int) -> list[str]:
    r = _s.get(f"{API}/{tabela}/periodos", timeout=60)
    r.raise_for_status()
    return [p["id"] for p in r.json()]


def consultar(tabela: int, pers: list[str], nivel: str, inspecao: list[str], rebanho: list[str]):
    cls = f"12716[{','.join(MESES)}]|12529[{','.join(inspecao)}]"
    if tabela == 1092:
        cls += f"|18[{','.join(rebanho)}]"
    url = (f"{API}/{tabela}/periodos/{'|'.join(pers)}/variaveis/{'|'.join(VARIAVEIS)}"
           f"?localidades={nivel}[all]&classificacao={cls}")
    for tentativa in range(4):
        try:
            r = _s.get(url, timeout=180)
            r.raise_for_status()
            return r.json()
        except requests.RequestException as e:
            if tentativa == 3:
                raise
            print(f"   nova tentativa ({type(e).__name__})...")
            time.sleep(5 * (tentativa + 1))


def baixar(tabela: int, nivel: str, inspecao: list[str], rebanho: list[str], bloco=8) -> pd.DataFrame:
    pers = periodos(tabela)
    linhas = []
    for i in range(0, len(pers), bloco):
        parte = pers[i:i + bloco]
        for var in consultar(tabela, parte, nivel, inspecao, rebanho):
            for res in var["resultados"]:
                cat = {c["id"]: next(iter(c["categoria"])) for c in res["classificacoes"]}
                for serie in res["series"]:
                    for per, valor in serie["serie"].items():
                        try:
                            v = float(valor)
                        except (TypeError, ValueError):   # "-", "...", "X": sem dado / sigilo
                            continue
                        linhas.append({
                            "ano": int(per[:4]), "tri": int(per[4:]), "mes": MESES[cat["12716"]],
                            "especie": TABELAS[tabela], "inspecao": INSPECAO[cat["12529"]],
                            "rebanho": REBANHO.get(cat.get("18", "992"), "Total"),
                            "estado": serie["localidade"]["nome"], "variavel": VARIAVEIS[var["id"]],
                            "valor": v,
                        })
        print(f"   tabela {tabela} {nivel}: {min(i + bloco, len(pers))}/{len(pers)} trimestres")
    return pd.DataFrame(linhas)


def ordinal(n: int) -> str:
    return f"{n}º"


def comuns(df: pd.DataFrame, produto, sub, natureza="Vivo", segmento="Abate Vivo") -> pd.DataFrame:
    return pd.DataFrame({
        "Estado": df["estado"], "Escopo": df["inspecao"], "Valor": df["valor"],
        "Trimestre": df["tri"].map(ordinal), "Ano": df["ano"].astype(str),
        "Numero Mês": df["mes"].map(ordinal), "Classificação": df["especie"],
        "SubClassificação": sub, "Produto": produto, "Tipo de Fonte": "Mensal Consolidado",
        "Fonte": "IBGE", "Natureza": natureza, "Segmento": segmento,
    })


def montar(uf: pd.DataFrame, br: pd.DataFrame) -> dict[str, pd.DataFrame]:
    out = {}
    fe = uf[uf["inspecao"].isin(["Federal", "Estadual"])]
    # No BI: bois + vacas viravam "Vaca"; novilhos + novilhas viravam "Novilho" (mantido igual)
    prod_uf = {"Bois": "Vaca", "Vacas": "Vaca", "Novilhos": "Novilho", "Novilhas": "Novilho"}
    base = fe[(fe["especie"] != "BOVINO") | fe["rebanho"].isin(prod_uf)]
    produto = base.apply(lambda r: prod_uf[r["rebanho"]] if r["especie"] == "BOVINO"
                         else ("Suíno" if r["especie"] == "SUÍNO" else "Frango"), axis=1)
    for nome, var, sub, nat, seg in [
        ("fAbatesIBGE_UF", "cabecas", "ABATE", "Vivo", "Abate Vivo"),
        ("fPesoCarcacaIBGE_UF", "peso_kg", "CARCAÇA", "Vivo", "Abate Vivo"),
        ("fInformantesIBGE", "informantes", "INFORMANTES", "Estabelecimentos", "Estabelecimentos"),
    ]:
        m = base["variavel"] == var
        out[nome] = comuns(base[m], produto[m], sub, nat, seg)
    out["fInformantesIBGE"] = out["fInformantesIBGE"][
        ["Estado", "Escopo", "Valor", "Trimestre", "Ano", "Numero Mês", "Classificação",
         "SubClassificação", "Produto", "Tipo de Fonte", "Natureza", "Segmento", "Fonte"]]

    bv = fe[(fe["especie"] == "BOVINO") & fe["rebanho"].isin(["Bois", "Vacas"]) & (fe["variavel"] == "cabecas")]
    c = comuns(bv, bv["rebanho"].map({"Bois": "Boi Gordo", "Vacas": "Vaca"}), "ABATE")
    c.insert(3, "sub_classif", bv["rebanho"].values)
    out["fAbatesIBGEporCateg"] = c[["Trimestre", "Ano", "Numero Mês", "sub_classif", "Estado", "Valor",
                                    "Escopo", "Classificação", "SubClassificação", "Produto",
                                    "Tipo de Fonte", "Fonte", "Natureza", "Segmento"]]

    g = br[(br["inspecao"] == "Total") & (br["rebanho"] == "Total")]
    g = g[(g["ano"] * 10 + g["tri"]) >= GERAL_DESDE[0] * 10 + GERAL_DESDE[1]]
    for nome, var in [("fAbatesGeralIBGE", "cabecas"), ("fPesoGeralCarcacaIBGE", "peso_kg")]:
        x = g[g["variavel"] == var]
        d = pd.DataFrame({"Valor": x["valor"], "Numero Mês": x["mes"].astype(str), "Ano": x["ano"].astype(str),
                          "Trimestre": x["tri"].map(ordinal), "Classificação": x["especie"]})
        if nome == "fAbatesGeralIBGE":
            d["SubClassificação"] = "ABATE"
            d["Produto"] = d["Classificação"].map({"BOVINO": "Boi Gordo", "FRANGO": "Frango", "SUÍNO": "Suíno"})
            d["Tipo de Fonte"], d["Fonte"], d["Natureza"], d["Segmento"] = (
                "Mensal Consolidado", "IBGE", "Vivo", "Abate Vivo")
        out[nome] = d

    # fAPI_IBGE_Abate_UF: inspeção Total, cabeças e peso lado a lado (era a tabela do SQL da empresa)
    t = uf[(uf["inspecao"] == "Total") & (uf["variavel"].isin(["cabecas", "peso_kg"]))
           & ((uf["especie"] != "BOVINO") | (uf["rebanho"] != "Total"))]
    p = t.pivot_table(index=["estado", "ano", "tri", "mes", "especie", "rebanho"],
                      columns="variavel", values="valor", aggfunc="sum").reset_index()
    prod_api = {"Bois": "Boi Gordo", "Vacas": "Vaca", "Novilhos": "Novilho", "Novilhas": "Novilha",
                "Vitelos e vitelas": "Bezerro"}
    api = pd.DataFrame({
        "Estado": p["estado"], "Escopo": "Total",
        "Valor_Cabecas": p.get("cabecas").round().astype("Int64"),
        "Valor_Peso_Carcaca": p.get("peso_kg").round().astype("Int64"),
        "Trimestre": p["tri"].map(ordinal), "Ano": p["ano"], "Numero Mês": p["mes"],
        "Classificação": p["especie"], "Chave": p["ano"] * 100 + p["tri"] * 10 + p["mes"],
        "Classificação Mercado": p["especie"].map({"BOVINO": "Bovino", "FRANGO": "Frango", "SUÍNO": "Suíno"}),
        "Data": pd.to_datetime(dict(year=p["ano"], month=(p["tri"] - 1) * 3 + p["mes"], day=1)),
        "Caracteres_Unicode": p["tri"], "Caracteres_UnicodeMês": p["mes"], "SubClassificação": "ABATE",
        "Produto": [prod_api[r] if e == "BOVINO" else ("Suíno" if e == "SUÍNO" else "Frango")
                    for e, r in zip(p["especie"], p["rebanho"])],
        "Tipo de Fonte": "Mensal Consolidado", "Fonte": "IBGE", "Natureza": "Vivo", "Segmento": "Abate Vivo",
        "Nº Trimestre": p["tri"].map(ordinal),
    })
    out["fAPI_IBGE_Abate_UF"] = api[api["Valor_Cabecas"].notna() | api["Valor_Peso_Carcaca"].notna()]
    return out


def conferir(nome: str, novo: pd.DataFrame):
    """Compara com o que estava no .pbix (IBGE\\historico_bi), nos períodos em comum."""
    arq = os.path.join(DESTINO, "historico_bi", f"{nome}.xlsx")
    if nome == "fAbatesGeralIBGE":
        arq = os.path.join(DESTINO, "historico_bi", "fAbastesGeralIBGE(Prévia).xlsx")
    if not os.path.exists(arq):
        return
    velho = pd.read_excel(arq, dtype=str)
    valor = "Valor_Cabecas" if nome == "fAPI_IBGE_Abate_UF" else "Valor"
    chave = [c for c in ["Estado", "Escopo", "Ano", "Trimestre", "Numero Mês", "Classificação", "Produto",
                         "sub_classif"] if c in velho.columns and c in novo.columns]
    a = velho.groupby(chave)[valor].apply(lambda s: pd.to_numeric(s).sum())
    b = novo.astype({c: str for c in chave}).groupby(chave)[valor].sum()
    j = pd.concat([a.rename("bi"), b.rename("ibge")], axis=1, join="inner").dropna()
    if j.empty:
        print(f"   {nome}: sem períodos em comum para conferir")
        return
    bate = ((j["bi"] - j["ibge"]).abs() <= j["bi"].abs() * 0.005 + 1).mean()
    print(f"   {nome}: {len(j)} pontos em comum com o BI, {bate:.1%} iguais (±0,5%)")


def main() -> int:
    os.makedirs(DESTINO, exist_ok=True)
    print("Baixando Pesquisa Trimestral do Abate (IBGE/SIDRA)...")
    uf_partes, br_partes = [], []
    for t in TABELAS:
        uf_partes.append(baixar(t, "N3", list(INSPECAO), ["55", "56", "111734", "111735", "57", "992"]))
        br_partes.append(baixar(t, "N1", ["118225"], ["992"], bloco=40))
    uf, br = pd.concat(uf_partes, ignore_index=True), pd.concat(br_partes, ignore_index=True)
    ultimo = uf[["ano", "tri"]].drop_duplicates().max()
    print(f"Último trimestre publicado: {ultimo['tri']}º/{ultimo['ano']}")

    for nome, df in montar(uf, br).items():
        caminho = os.path.join(DESTINO, f"{nome}.xlsx")
        df.to_excel(caminho, index=False, sheet_name="Dados")
        print(f"✅ {nome}: {len(df):,} linhas -> {caminho}")
        conferir(nome, df)
    return 0


if __name__ == "__main__":
    sys.exit(main())
