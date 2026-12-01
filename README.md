# Inteligência de mercado no agronegócio com engenharia de dados e aprendizado de máquina

Código do Trabalho de Conclusão de Curso de Engenharia da Computação (IFCE), *Inteligência de mercado no agronegócio com engenharia de dados e aprendizado de máquina: estudo de caso em uma indústria de embutidos* (2026).

O repositório reúne a **segunda versão** da solução descrita no TCC:
- as automações de coleta de dados públicos;
- a carga incremental em PostgreSQL com camadas `raw`, `staging` e `analytics`;
- as visões SQL que alimentam o painel;
- os scripts de validação da migração do Power BI;
- o modelo de previsão;
- o projeto do painel em formato PBIP.

Não há dados da empresa estudada, senhas nem as planilhas coletadas.

## Primeira e segunda versões

| | Primeira versão | Segunda versão (este repositório) |
|---|---|---|
| Período | nov/2024 a ago/2026, na empresa | set a nov/2026, ambiente local |
| Coleta | scripts Python de web scraping | os mesmos scripts, com ajustes de caminho e de leiaute |
| Armazenamento | planilhas em pastas de rede | PostgreSQL em camadas (`raw` → `staging` → `analytics`) |
| Tratamento | Power Query dentro do painel | funções e visões SQL, validadas linha a linha contra o painel |
| Projeção | script Python, entregue em planilha | competição entre nove modelos com validação de origem rolante (`ml/prever.py`) |
| Uso em decisões de compra | sim | não |

**Origem dos scripts de coleta.** Os scripts em `coleta/` são os da primeira versão, escritos pela autora na empresa. Na segunda versão foram ajustados só para gravar numa pasta local em vez das pastas de rede (variável `TM_PASTA`) e para detectar a versão do Chrome. Nos comentários eles aparecem como "scripts originais".

**Anonimização.** O nome da empresa foi retirado de todo o código, a pedido dela. As tabelas internas da primeira versão foram removidas do modelo semântico: pedidos, fornecedores, materiais e comparação de preços pagos.

## Estrutura

```
coleta/                 automações de coleta (Python): CEPEA, Scot, Notícias Agrícolas, Comex/MDIC,
                        balança semanal, IBGE (SIDRA), MAPA, câmbio (BCB)
  comex/baixar_importacao_mdic.py   importações pela base bruta do MDIC (cap. 12.1)
rodar_coleta.py         executa os coletores por grupo e, no fim, a carga no banco
carga_raw.py            carga incremental das planilhas na camada raw (assinatura por arquivo)
sql/
  01_dcalendario.sql      dimensão calendário (analytics."dCalendario")
  02_staging.sql          funções PL/pgSQL de padronização (fn_num, fn_data, fn_uf...) e visões staging
  03_analytics_series.sql série mensal unificada para o aprendizado de máquina
  04_analytics_bi.sql     as 29 visões consumidas pelo Power BI + fProducaoIBGE (cap. 12.2)
ml/prever.py            modelo de previsão: seleção por série entre nove métodos, faixa de 80%,
                        gravação no esquema ml e visões fPrevisoes / fAvaliacaoModelos
validacao/
  extrair_cache_bi.py     lê o cache do modelo do Power BI (cache.abf) e salva as tabelas exibidas
  comparar.py             compara cada tabela do painel com a visão SQL correspondente, linha a linha
powerbi/
  Indicadores Mercado.pbip  projeto do painel (modelo semântico TMDL + relatório PBIR)
  consultas_abates.pq       consultas Power Query usadas na transição
  aplicar_limpeza.ps1       limpeza do modelo herdado (tabelas, medidas e visuais sem uso)
docker-compose.yml      PostgreSQL 16 (contêiner pg_tendencia, porta 5433)
```

## Como executar

Pré-requisitos: Python 3.11 ou superior, Docker, Google Chrome (alguns coletores usam Selenium) e Power BI Desktop, para abrir o PBIP.

1. **Ambiente**
   ```bash
   cp .env.example .env          # defina PGPASSWORD
   docker compose up -d
   pip install -r requirements.txt
   ```
   Os scripts leem `PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER` e `PGPASSWORD` do ambiente. Carregue o `.env` no terminal ou exporte as variáveis.

2. **Coleta e carga na camada raw**
   ```bash
   python rodar_coleta.py                 # todos os grupos + carga
   python rodar_coleta.py --grupo cepea   # só um grupo
   ```

3. **Camadas staging e analytics**, na ordem abaixo:
   ```bash
   docker exec -i pg_tendencia psql -U "$PGUSER" -d tendencia_mercado -f /sql/02_staging.sql
   python coleta/comex/baixar_importacao_mdic.py      # importações pela base bruta do MDIC
   docker exec -i pg_tendencia psql -U "$PGUSER" -d tendencia_mercado -f /sql/03_analytics_series.sql
   docker exec -i pg_tendencia psql -U "$PGUSER" -d tendencia_mercado -f /sql/04_analytics_bi.sql
   docker exec -i pg_tendencia psql -U "$PGUSER" -d tendencia_mercado -f /sql/01_dcalendario.sql
   ```

4. **Previsões.** Rode sempre depois do `03`, porque ele recria a série mensal e derruba as visões do esquema `ml`.
   ```bash
   python ml/prever.py                    # todas as séries elegíveis, horizonte de 6 meses
   python ml/prever.py --serie "%Boi Gordo%"    # só as séries cujo nome casa com o padrão (ILIKE)
   ```

5. **Painel.** Abra `powerbi/Indicadores Mercado.pbip` no Power BI Desktop e atualize. As tabelas leem o banco `localhost:5433`.

6. **Validação da migração (opcional).** Ela reproduz a comparação do capítulo 10:
   ```bash
   python validacao/extrair_cache_bi.py "powerbi/Indicadores Mercado.SemanticModel/.pbi/cache.abf"
   python validacao/comparar.py fCepea
   ```

## Correspondência com o texto do TCC

| Capítulo | Arquivos |
|---|---|
| 9. Arquitetura da solução | `coleta/`, `rodar_coleta.py`, `carga_raw.py`, `sql/02_staging.sql` |
| 10. Migração do painel e validação | `sql/04_analytics_bi.sql`, `validacao/`, `powerbi/` |
| 11. Modelo de previsão | `sql/03_analytics_series.sql`, `ml/prever.py` |
| 12. Complementação da importação e da produção | `coleta/comex/baixar_importacao_mdic.py`, `sql/02_staging.sql`, `fProducaoIBGE` em `sql/04_analytics_bi.sql` |

## Fontes de dados

Os dados vêm de fontes públicas e não são redistribuídos aqui:
- CEPEA/ESALQ-USP
- Scot Consultoria
- Notícias Agrícolas
- Comex Stat e base de dados bruta do MDIC
- IBGE (SIDRA)
- MAPA/SIF
- Banco Central (SGS)
- ABPA e ABIEC

Respeite os termos de uso de cada fonte ao executar os coletores.
