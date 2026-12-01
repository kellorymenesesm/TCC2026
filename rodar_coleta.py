"""
Roda as automações de coleta (pasta coleta\\) e, no fim, a carga para o banco.

    python rodar_coleta.py                     # tudo + carga no raw
    python rodar_coleta.py --grupo dolar scot  # só alguns grupos
    python rodar_coleta.py --sem-carga         # só coleta, sem subir pro banco
    python rodar_coleta.py --listar

Grupos: dolar, scot, cepea, comex_exportacao, comex_importacao, balanca, noticias_agricolas, ibge
Cada script roda isolado: se um falhar, os outros continuam. Tudo vai para
logs\\coleta_AAAA-MM-DD_HHMM.log.
"""

from __future__ import annotations

import argparse
import datetime as dt
import os
import subprocess
import sys
import time
from pathlib import Path

PIPELINE = Path(__file__).resolve().parent
COLETA = PIPELINE / "coleta"
TM_PASTA = PIPELINE.parent / "Tendencia de Mercado"

# Ordem: primeiro o que é rápido e só usa requests, depois o que abre o Chrome.
GRUPOS: dict[str, list[str]] = {
    "dolar": ["Script_Dolar.py"],
    "scot": ["Scot_Atacado.py", "Scot_BoiChina.py", "Scot_BoiGordo.py", "Scot_MercadoFuturo.py",
             "Scot_Milho.py", "Scot_Novilha.py", "Scot_Soja.py", "Scot_VacaGorda.py"],
    "cepea": ["Bezerro.py", "BoiGordo.py", "Frango.py", "Milho.py", "Soja.py", "Suino.py", "Trigo.py"],
    "comex_exportacao": ["Bovino_comex.py", "Frango_comex.py", "Graos_comex.py", "Suino_comex.py"],
    "comex_importacao": ["Bovino_comex.py", "Frango_comex.py", "Graos_comex.py", "Suino_comex.py"],
    "balanca": ["automacao_exportacao_Balanca.py"],
    "noticias_agricolas": ["noticias_agricolas.py", "abates_mapa.py"],
    "ibge": ["abates_ibge.py"],
}
TIMEOUT_SEG = 15 * 60
TIMEOUT_LONGO = {"noticias_agricolas.py": 4 * 60 * 60}  # 1ª carga desde 2025 é demorada
MARCAS_ERRO = ("erro", "error", "traceback", "❌", "tempo limite", "não foi possível",
               "nao foi possivel", "não há dados", "tabela '", "tabela com id")  # 'Tabela ... não encontrada' (CEPEA)
PAUSA_ENTRE_CHROME = 5  # o CEPEA tem Cloudflare; espaçar ajuda


def rodar(script: Path, log) -> tuple[bool, float, str]:
    env = dict(os.environ, TM_PASTA=str(TM_PASTA), PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
    inicio = time.time()
    problema = ""
    ultima = ""
    try:
        proc = subprocess.Popen(
            [sys.executable, "-u", script.name], cwd=script.parent, env=env,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            encoding="utf-8", errors="replace")
        for linha in proc.stdout:
            linha = linha.rstrip()
            print("     " + linha)
            log.write(linha + "\n")
            if not problema and linha.strip().lower().startswith(MARCAS_ERRO):
                problema = linha.strip()
            if linha.strip():
                ultima = linha.strip()
            if time.time() - inicio > TIMEOUT_LONGO.get(script.name, TIMEOUT_SEG):
                proc.kill()
                return False, time.time() - inicio, "tempo limite"
        proc.wait()
    except Exception as e:  # noqa: BLE001
        return False, time.time() - inicio, f"{type(e).__name__}: {e}"

    # Vários scripts originais capturam o erro e só imprimem, terminando "com sucesso";
    # por isso, além do código de saída, procuro linhas de erro na saída.
    if problema.lower().startswith("traceback"):
        problema = ultima  # a última linha do traceback diz qual foi o erro
    if proc.returncode != 0 and not problema:
        problema = f"saiu com código {proc.returncode}"
    return not problema, time.time() - inicio, problema


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--grupo", nargs="*", choices=list(GRUPOS), help="rodar só estes grupos")
    ap.add_argument("--sem-carga", action="store_true", help="não roda o carga_raw.py no fim")
    ap.add_argument("--listar", action="store_true")
    args = ap.parse_args()

    grupos = args.grupo or list(GRUPOS)
    if args.listar:
        for g in grupos:
            print(f"{g:<18} {', '.join(GRUPOS[g])}")
        return 0
    if not TM_PASTA.is_dir():
        print(f"Pasta de dados não encontrada: {TM_PASTA}")
        return 2

    (PIPELINE / "logs").mkdir(exist_ok=True)
    log_path = PIPELINE / "logs" / f"coleta_{dt.datetime.now():%Y-%m-%d_%H%M}.log"
    resultados = []
    with open(log_path, "w", encoding="utf-8") as log:
        for g in grupos:
            for nome in GRUPOS[g]:
                script = COLETA / g / nome
                print(f"\n▶ {g}/{nome}")
                log.write(f"\n===== {g}/{nome} — {dt.datetime.now():%H:%M:%S}\n")
                ok, seg, msg = rodar(script, log)
                resultados.append((g, nome, ok, seg, msg))
                log.write(f"----- {'OK' if ok else 'FALHOU'} em {seg:.0f}s\n")
                if g in ("cepea", "comex_exportacao", "comex_importacao", "balanca", "noticias_agricolas"):
                    time.sleep(PAUSA_ENTRE_CHROME)

        print("\n" + "=" * 70 + "\nResumo da coleta")
        log.write("\nResumo\n")
        for g, nome, ok, seg, msg in resultados:
            linha = f"  {'OK    ' if ok else 'FALHOU'} {g + '/' + nome:<45} {seg:>5.0f}s"
            if not ok:
                linha += f"  → {msg[:120]}"
            print(linha)
            log.write(linha + "\n")
    falhas = sum(1 for r in resultados if not r[2])
    print(f"\n{len(resultados) - falhas} ok, {falhas} com problema. Log: {log_path}")

    if not args.sem_carga:
        print("\n" + "=" * 70 + "\nCarga para o banco (raw)\n")
        r = subprocess.run([sys.executable, "carga_raw.py", "--pasta", str(TM_PASTA)], cwd=PIPELINE)
        if r.returncode != 0:
            falhas += 1
    return 1 if falhas else 0


if __name__ == "__main__":
    sys.exit(main())
