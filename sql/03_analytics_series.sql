-- =====================================================================================
-- analytics.serie_mensal — base para o machine learning
--
-- Uma linha por (mês, série). Todas as fontes no mesmo formato, já agregadas por mês:
--   preços (média do mês), câmbio, inflação, exportação/importação (soma), abates (soma),
--   produção (soma). É daqui que os modelos de previsão leem.
--
-- MATERIALIZED VIEW: guarda o resultado (as views do staging fazem bastante conta).
-- Depois de cada carga:  REFRESH MATERIALIZED VIEW analytics.serie_mensal;
-- (o carga_raw.py já faz isso no final, se a view existir)
-- Requer o 02_staging.sql. Rodar no DBeaver (Alt+X).
-- =====================================================================================

CREATE SCHEMA IF NOT EXISTS analytics;
DROP MATERIALIZED VIEW IF EXISTS analytics.serie_mensal CASCADE;

CREATE MATERIALIZED VIEW analytics.serie_mensal AS
WITH precos AS (            -- preços: média mensal por série (sem contratos futuros)
    SELECT date_trunc('month', data)::date AS mes, 'Preço'::text AS grupo,
           fonte || ' | ' || serie || CASE WHEN position(produto IN serie) = 0 THEN ' | ' || produto ELSE '' END
                 || ' (' || unidade || ')' AS serie, classificacao, produto, unidade,
           avg(coalesce(valor_brl, valor_usd)) AS valor, count(*) AS n_obs, fonte
    FROM (SELECT c.data, c.fonte, c.classificacao, c.produto, c.unidade, c.valor_brl, c.valor_usd, c.contrato, c.uf,
                 -- o CEPEA passou a chamar o bezerro de MS só de "INDICADOR DO BEZERRO" em 2026: mesma série
                 CASE WHEN c.fonte = 'CEPEA' AND c.serie = 'INDICADOR DO BEZERRO'
                      THEN 'INDICADOR DO BEZERRO CEPEA/ESALQ - MATO GROSSO DO SUL' ELSE c.serie END AS serie
          FROM staging.cotacoes c) cot
    WHERE contrato IS NULL AND data IS NOT NULL AND coalesce(valor_brl, valor_usd) > 0
      -- suíno vivo: o indicador é publicado por praça; a série mensal usa a de SP (a do histórico longo),
      -- em vez da média de praças que entram e saem da coleta
      AND NOT (fonte = 'CEPEA' AND produto = 'Suíno Vivo' AND coalesce(uf, '') <> 'SP')
    GROUP BY 1, 3, 4, 5, 6, 9
),
cambio AS (
    SELECT date_trunc('month', data)::date, 'Câmbio', 'Dólar comercial (venda)', 'MACRO', 'Dólar', 'R$/US$',
           avg(dolar_brl), count(*), 'Banco Central'
    FROM staging.cambio_dolar GROUP BY 1
),
inflacao AS (
    SELECT mes, 'Inflação', indice || CASE WHEN variacao_mes_pct IS NOT NULL THEN ' (mês)' ELSE ' (12 meses)' END,
           'MACRO', indice, '%', coalesce(variacao_mes_pct, acumulado_12m_pct), 1, 'IBGE'
    FROM staging.inflacao WHERE mes IS NOT NULL
),
comex AS (                  -- comércio exterior por classificação do NCM (BOVINO, SUÍNO, FRANGO, SOJA...)
    SELECT c.mes, c.fluxo, c.fluxo || ' | ' || coalesce(d.classificacao, upper(c.categoria)) || ' | ' || m.medida,
           coalesce(d.classificacao, upper(c.categoria)), coalesce(d.classificacao, upper(c.categoria)), m.unidade,
           sum(CASE m.medida WHEN 'Volume' THEN c.kg_liquido / 1000 ELSE c.valor_fob_usd END), count(*), 'Comex Stat'
    FROM staging.comex c
    LEFT JOIN staging.dim_ncm d ON d.ncm = c.ncm
    CROSS JOIN (VALUES ('Volume', 't'), ('Valor', 'US$ FOB')) m(medida, unidade)
    GROUP BY c.mes, c.fluxo, 3, 4, m.unidade
),
abates_mapa AS (
    SELECT mes, 'Abate', 'Abate SIF (MAPA) | ' || especie,
           CASE especie WHEN 'Bovino' THEN 'BOVINO' WHEN 'Suíno' THEN 'SUÍNO'
                        WHEN 'Frango' THEN 'FRANGO' WHEN 'Galinha' THEN 'FRANGO' WHEN 'Aves' THEN 'FRANGO' ELSE upper(especie) END,
           especie, 'cabeças', sum(animais), count(*), 'MAPA/SIGSIF'
    FROM staging.abates_mapa
    WHERE especie IN ('Bovino', 'Suíno', 'Frango', 'Galinha', 'Aves', 'Bubalino', 'Ovino', 'Caprino')
    GROUP BY 1, 3, 4, 5
),
abates_ibge AS (
    SELECT mes, 'Abate', 'Abate IBGE (Brasil) | ' || produto || ' | ' || m.medida, classificacao, produto, m.unidade,
           CASE m.medida WHEN 'Cabeças' THEN animais_abatidos ELSE peso_carcacas_kg / 1000 END, 1, 'IBGE'
    FROM staging.abates_ibge_brasil
    CROSS JOIN (VALUES ('Cabeças', 'cabeças'), ('Peso carcaças', 't')) m(medida, unidade)
),
producao AS (
    SELECT mes, 'Produção', 'Produção SIF (MAPA) | ' || classificacao, classificacao, classificacao, 't',
           sum(quantidade) / 1000, count(*), 'MAPA'
    FROM staging.producao_mapa
    WHERE classificacao IS NOT NULL AND unidade ILIKE 'quilo%'
    GROUP BY 1, 3, 4
)
SELECT * FROM precos
UNION ALL SELECT * FROM cambio
UNION ALL SELECT * FROM inflacao
UNION ALL SELECT * FROM comex
UNION ALL SELECT * FROM abates_mapa
UNION ALL SELECT * FROM abates_ibge
UNION ALL SELECT * FROM producao;

CREATE INDEX ON analytics.serie_mensal (serie, mes);

COMMENT ON MATERIALIZED VIEW analytics.serie_mensal IS
  'Séries mensais (preços, câmbio, inflação, comércio exterior, abates, produção) para o ML. REFRESH depois de cada carga.';

-- Catálogo das séries (quantos meses cada uma tem) — bom para escolher o que entra no modelo
CREATE OR REPLACE VIEW analytics.catalogo_series AS
SELECT grupo, serie, classificacao, unidade, fonte, min(mes) AS inicio, max(mes) AS fim, count(*) AS meses
FROM analytics.serie_mensal GROUP BY 1, 2, 3, 4, 5;

-- Exemplo:
-- SELECT * FROM analytics.catalogo_series WHERE meses >= 18 ORDER BY grupo, serie;
