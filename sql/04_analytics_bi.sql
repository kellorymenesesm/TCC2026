-- =====================================================================================
-- analytics.<tabela do BI> — as tabelas do Power BI, prontas, no Postgres
--
-- Uma VIEW por tabela do painel, com os MESMOS nomes de colunas e o mesmo conteúdo que as
-- consultas do Power Query produziam a partir das planilhas (conferido linha a linha com os
-- dados do BI em 29/11/2026). O Power BI passa a ler daqui: PostgreSQL -> analytics.<tabela>.
--
-- São views (não guardam dados): depois de cada carga do raw já mostram o dado novo,
-- não precisa de REFRESH. Requer o 02_staging.sql (funções staging.fn_*).
-- Rodar no DBeaver (Alt+X) ou: psql -f 04_analytics_bi.sql
--
-- Diferenças intencionais em relação às consultas antigas do BI:
--   * fSCOT."DataNegociação" (mercado futuro): o BI punha o ano corrente em "08/Mai";
--     aqui o ano é o da coleta (ou o anterior, se o mês for depois do mês da coleta).
--   * fProducao_MAPA: o BI lia a planilha DUAS vezes (a aba e o intervalo do filtro automático
--     "_FilterDatabase"), duplicando quase todas as linhas. Aqui cada linha entra uma vez.
--     "Quilogramas" continua texto (como no BI), com vírgula decimal e sem arredondar.
--   * fImportacaoComex: fica com os NCMs classificados (bovino, suíno, frango, grãos). A consulta
--     antiga mantinha só os NÃO classificados.
-- =====================================================================================

CREATE SCHEMA IF NOT EXISTS analytics;

DROP VIEW IF EXISTS analytics."AuxAlojamentoFrango" CASCADE;
DROP VIEW IF EXISTS analytics."AuxInflacao" CASCADE;
DROP VIEW IF EXISTS analytics."AuxInflacaoMensal" CASCADE;
DROP VIEW IF EXISTS analytics."AuxProduto_UF" CASCADE;
DROP VIEW IF EXISTS analytics."AuxfCotacaoDolar" CASCADE;
DROP VIEW IF EXISTS analytics."dClassificacao_Export" CASCADE;
DROP VIEW IF EXISTS analytics."dClassificacao_Producao" CASCADE;
DROP VIEW IF EXISTS analytics."fAPI_IBGE_Abate_UF" CASCADE;
DROP VIEW IF EXISTS analytics."fAbastesGeralIBGE(Prévia)" CASCADE;
DROP VIEW IF EXISTS analytics."fAbatesIBGE_UF" CASCADE;
DROP VIEW IF EXISTS analytics."fAbatesIBGEporCateg" CASCADE;
DROP VIEW IF EXISTS analytics."fAbatesMAPA_SIF" CASCADE;
DROP VIEW IF EXISTS analytics."fCepea" CASCADE;
DROP VIEW IF EXISTS analytics."fExportacaoComex" CASCADE;
DROP VIEW IF EXISTS analytics."fExportacao_MDIC" CASCADE;
DROP VIEW IF EXISTS analytics."fImportacaoComex" CASCADE;
DROP VIEW IF EXISTS analytics."fProducaoIBGE" CASCADE;
DROP VIEW IF EXISTS analytics."fInformantesIBGE" CASCADE;
DROP VIEW IF EXISTS analytics."fNoticAgricolasCarnes" CASCADE;
DROP VIEW IF EXISTS analytics."fNoticAgricolasGraos" CASCADE;
DROP VIEW IF EXISTS analytics."fPesoCarcacaIBGE_UF" CASCADE;
DROP VIEW IF EXISTS analytics."fPesoGeralCarcacaIBGE" CASCADE;
DROP VIEW IF EXISTS analytics."fProducaoABPA" CASCADE;
DROP VIEW IF EXISTS analytics."fProducao_MAPA" CASCADE;
DROP VIEW IF EXISTS analytics."fProj_Precos" CASCADE;
DROP VIEW IF EXISTS analytics."fProjecao_DispInterna" CASCADE;
DROP VIEW IF EXISTS analytics."fProjecao_Exportacao" CASCADE;
DROP VIEW IF EXISTS analytics."fProjecao_Importacao" CASCADE;
DROP VIEW IF EXISTS analytics."fProjecao_Producao" CASCADE;
DROP VIEW IF EXISTS analytics."fSCOT" CASCADE;

-- Auxiliares (dólar, inflação, alojamento) --------------------------------------------
CREATE OR REPLACE VIEW analytics."AuxfCotacaoDolar" AS
SELECT staging.fn_data(data)::timestamp AS "Data", staging.fn_num(replace(valor, '.', ','))::float8 AS "Valor"
FROM raw.cotacao_dolar;

CREATE OR REPLACE VIEW analytics."AuxInflacao" AS
SELECT staging.fn_data(data) AS "Data", staging.fn_num(acumulado_12_meses)::float8 AS "Acumulado 12 meses", 'IPCA'::text AS "Tipo"
FROM raw.ipca
UNION ALL
SELECT staging.fn_data(data), staging.fn_num(valor)::float8, 'Inflação Alimentos' FROM raw.inflacao_alimentos;

CREATE OR REPLACE VIEW analytics."AuxInflacaoMensal" AS
SELECT staging.fn_data(data) AS "Data", staging.fn_num(inflacao_mensal)::float8 AS "Inflação Mensal"
FROM raw.inflacao_mensal;

CREATE OR REPLACE VIEW analytics."AuxAlojamentoFrango" AS
SELECT ano AS "Ano", mes AS "Mês", estado AS "Estado", quantidade AS "Quantidade", fatores_relevantes
FROM raw.alojamento_matrizes_aves
WHERE _arquivo = 'Alojamento/alojamento_matrizes_aves_2020_2025-projecoes.xlsx';

-- fCepea ------------------------------------------------------------------------------
CREATE OR REPLACE VIEW analytics."fCepea" AS
WITH r AS (
    SELECT produto AS pasta, fonte, staging.fn_data(data) AS data,
           staging.fn_num(coalesce(valor_r, valor_r_t, CASE WHEN produto <> 'Bezerro' THEN valor END)) AS vr,
           staging.fn_num(coalesce(valor_us, valor_us_t, CASE WHEN produto = 'Bezerro' THEN valor END)) AS vu,  -- 'Valor $' do bezerro é US$
           staging.fn_num(peso) AS peso, estado
    FROM raw.cepea_indicadores
), x AS (
    SELECT data, 'Boi Gordo' AS produto, 'BOVINO' AS classif, '@' AS um, 'SP' AS uf, NULL::text AS nivel,
           vr, NULL::numeric AS peso, vu, '15' AS conv,
           CASE WHEN fonte LIKE '%Média a Prazo%' THEN 'CEPEA - Prazo' ELSE 'CEPEA/ESALQ' END AS tipo,
           'VIVO' AS sub, 'Vivo' AS nat
    FROM r WHERE pasta = 'Boi'
    UNION ALL
    SELECT data, split_part(initcap(fonte), ' ', 2), 'FRANGO', 'KG',
           array_to_string((string_to_array(fonte, ' '))[6:], ' '), NULL, vr, NULL, NULL, '1',
           'CEPEA/ESALQ', 'CORTES', 'Acabado'
    FROM r WHERE pasta = 'Frango'
    UNION ALL
    SELECT data, 'Milho', 'MILHO', '60 KG', 'SP', NULL, vr, NULL, NULL, '60',
           CASE WHEN position('ESALQ' IN fonte) > 0 THEN substr(fonte, position('ESALQ' IN fonte)) END,
           'GRÃOS', 'Grãos'
    FROM r WHERE pasta = 'Milho'
    UNION ALL
    SELECT data, 'Soja', 'SOJA', '60 KG', 'PR', NULL, vr, NULL, vu, '60',
           CASE WHEN position('CEPEA' IN fonte) > 0 THEN substr(fonte, position('CEPEA' IN fonte)) END,
           'GRÃOS', 'Grãos'
    FROM r WHERE pasta = 'Soja'
    UNION ALL
    SELECT data, CASE WHEN fonte ILIKE '%Suíno Vivo%' THEN 'Suíno Vivo' ELSE 'Carcaça Suína' END, 'SUÍNO', 'KG',
           coalesce(nullif(split_part(estado, ' -', 1), ''), 'SP'),
           CASE WHEN fonte ILIKE '%vivo%' THEN 'Produtor' ELSE 'Atacado' END, vr, NULL, NULL, '1',
           'CEPEA/ESALQ', CASE WHEN fonte ILIKE '%Suíno Vivo%' THEN 'VIVO' ELSE 'CARCAÇA' END, 'Vivo'
    FROM r WHERE pasta = 'Suíno'
    UNION ALL
    SELECT data, 'Trigo', 'TRIGO', 'T', CASE WHEN fonte ILIKE '%Paraná%' THEN 'PR' ELSE 'RS' END, NULL,
           vr, NULL, vu, '1000',
           CASE WHEN position('CEPEA' IN fonte) > 0 THEN substr(fonte, position('CEPEA' IN fonte)) END,
           'GRÃOS', 'Grãos'
    FROM r WHERE pasta = 'Trigo'
    UNION ALL
    SELECT data, split_part(initcap(fonte), ' ', 3), 'BOVINO', 'UN', 'MS', NULL, vr, peso, vu, '1',
           'CEPEA/ESALQ', 'VIVO', 'Vivo'
    FROM r WHERE pasta = 'Bezerro'
)
SELECT data AS "Data", produto AS "Produto", classif AS "Classificação", um AS "UM", uf AS "UF",
       'CEPEA'::text AS "Fonte", nivel AS "Nível de comercialização",
       vr::float8 AS "Valor R$", peso::float8 AS "Peso", vu::float8 AS "Valor US$", conv AS "Conversor",
       tipo AS "Tipo de Fonte", sub AS "SubClassificação", nat AS "Natureza", 'Cotação Preço'::text AS "Segmento"
FROM x;

-- fSCOT -------------------------------------------------------------------------------
CREATE OR REPLACE VIEW analytics."fSCOT" AS
WITH uf_txt AS (   -- boi, vaca e novilha: 1ª palavra do "Estado" ("MG Triângulo" -> MG)
    SELECT 'boi' AS t, produto, data, estado, a_vista, c_30d FROM raw.scot_boi_gordo
     WHERE a_vista IS DISTINCT FROM '30 D'
    UNION ALL SELECT 'vaca', produto, data, estado, a_vista, c_30d FROM raw.scot_vaca_gorda
    UNION ALL SELECT 'novilha', produto, data, estado, a_vista, c_30d FROM raw.scot_novilha
), x AS (
    SELECT produto, staging.fn_data(data) AS data, staging.fn_num(a_vista) AS valor, staging.fn_num(c_30d) AS prazo,
           replace(replace(split_part(estado, ' ', 1), 'Alagoas', 'AL'), 'Acre', 'AC') AS uf,
           NULL::text AS um, 'BOVINO' AS classif, NULL::date AS meses_fut, NULL::date AS dt_neg, NULL::text AS cidade,
           15 AS conv, NULL::text AS comerc,
           CASE t WHEN 'novilha' THEN 'INTEIRO' ELSE 'VIVO' END AS sub, 'Diário Consolidado' AS tipo, 'Vivo' AS nat
    FROM uf_txt
    UNION ALL
    SELECT produto, staging.fn_data(data), staging.fn_num(preco_livre_de_impostos), staging.fn_num(preco_bruto),
           CASE WHEN lower(estado) LIKE '%são paulo%' THEN 'SP' WHEN lower(estado) LIKE '%rio de janeiro%' THEN 'RJ'
                WHEN lower(estado) LIKE '%minas gerais%' THEN 'MG' WHEN lower(estado) LIKE '%bahia%' THEN 'BA'
                WHEN lower(estado) LIKE '%mato grosso do sul%' THEN 'MS' WHEN lower(estado) LIKE '%mato grosso%' THEN 'MT'
                WHEN lower(estado) LIKE '%goiás%' THEN 'GO' WHEN lower(estado) LIKE '%pará%' THEN 'PA'
                WHEN lower(estado) LIKE '%rondônia%' THEN 'RO' WHEN lower(estado) LIKE '%espírito santo%' THEN 'ES'
                WHEN lower(estado) LIKE '%tocantins%' THEN 'TO' WHEN lower(estado) LIKE '%paraná%' THEN 'PR' END,
           '@', 'BOVINO', NULL, NULL, NULL, 15, NULL, 'VIVO', 'Diário Consolidado', 'Vivo'
    FROM raw.scot_boi_china WHERE estado IS DISTINCT FROM 'UF'
    UNION ALL
    SELECT produto, staging.fn_data(data), staging.fn_num(valor), NULL, NULL, 'KG', 'BOVINO', NULL, NULL, NULL, 1, 'Atacado',
           CASE WHEN produto LIKE '%Vaca casada%' OR produto LIKE '%Boi casado%' OR produto LIKE '%Novilha casada%'
                THEN 'INTEIRO' ELSE 'CORTES' END, 'Diário Consolidado', 'Acabado'
    FROM raw.scot_atacado
    UNION ALL
    -- Mercado futuro: "Jun/25" = mês do contrato; "08/Mai" = dia da negociação (ano = o da coleta,
    -- ou o anterior se o mês for depois do mês da coleta). O Power BI punha o ano corrente.
    SELECT produto, staging.fn_data(data_de_coleta), staging.fn_num(valor), NULL, NULL, '@', 'BOVINO',
           make_date(2000 + split_part(meses_futuros, '/', 2)::int, staging.fn_mes(split_part(meses_futuros, '/', 1)), 1),
           (SELECT make_date(extract(year FROM c)::int - CASE WHEN m > extract(month FROM c) THEN 1 ELSE 0 END, m, d)
              FROM (SELECT staging.fn_data(data_de_coleta) c, staging.fn_mes(split_part(negociacao, '/', 2)) m,
                           split_part(negociacao, '/', 1)::int d) z),
           NULL, 15, 'Mercado Futuro', 'VIVO', 'Mercado Futuro', 'Vivo'
    FROM raw.scot_mercado_futuro WHERE negociacao IS DISTINCT FROM 'C. Abertos'
    UNION ALL
    SELECT produto, staging.fn_data(data), staging.fn_num(valor), NULL, uf, um,
           CASE WHEN _arquivo ILIKE '%Milho%' THEN 'MILHO' ELSE 'SOJA' END, NULL, NULL, cidade, 60, NULL,
           'GRÃOS', 'Diário Consolidado', 'Grãos'
    FROM (SELECT _arquivo, produto, data, valor, uf, um, cidade FROM raw.scot_milho
          UNION ALL SELECT _arquivo, produto, data, valor, uf, um, cidade FROM raw.scot_soja) g
)
SELECT produto AS "Produto", data AS "Data", valor::float8 AS "Valor", prazo::float8 AS "Valor à prazo", uf AS "UF",
       coalesce(um, CASE WHEN uf = 'RS' THEN 'KG' ELSE '@' END) AS "UM", classif AS "Classificação",
       meses_fut AS "Meses Futuros", dt_neg AS "DataNegociação", cidade AS "Cidade", conv::float8 AS "Conversor",
       comerc AS "Comercialização", sub AS "SubClassificação", tipo AS "Tipo de Fonte",
       'Scot Consultoria'::text AS "Fonte", nat AS "Natureza", 'Cotação Preço'::text AS "Segmento"
FROM x;

-- fNoticAgricolasCarnes ----------------------------------------------------------------
CREATE OR REPLACE VIEW analytics."fNoticAgricolasCarnes" AS
WITH n AS (
    SELECT regexp_replace(_arquivo, '^.*/|\.xlsx$', '', 'g') AS arq, * FROM raw.noticias_agricolas
), x AS (
    SELECT data_fechamento AS dt, valor AS v, tipo_pagamento AS pag, 'BOVINO' AS classif,
           CASE WHEN tipo LIKE '%Bezerro%' THEN 'UN' WHEN tipo LIKE '%Boi Gordo%' THEN '15 KG' END AS um,
           CASE WHEN tipo LIKE '%Bezerro%' THEN 1 WHEN tipo LIKE '%Boi Gordo%' THEN 15 END AS conv,
           CASE WHEN fonte = 'Cepea/Esalq' OR fonte LIKE '%Cepea/Esalq B3%' OR fonte = 'Cepea/Esalq Média SP' THEN 'São Paulo'
                WHEN fonte = 'Cepea/Esalq Bovespa - MS' THEN 'Mato Grosso do Sul' END AS estado,
           NULL::text AS contrato, tipo AS produto, fonte AS tipo_fonte, 'VIVO' AS sub, 'Vivo' AS nat
    FROM n WHERE arq = 'BoiGordo'
    UNION ALL
    SELECT data_fechamento, fechamento, NULL, 'BOVINO', CASE WHEN tipo LIKE '%Boi Gordo%' THEN '15 KG' END, 15,
           'São Paulo', contrato, tipo, left(fonte, 2), 'VIVO', 'Vivo'
    FROM n WHERE arq = 'BoiGordoPregao' AND contrato LIKE '%/%'   -- "GO RD"/"CA MP" não têm vencimento
    UNION ALL
    -- (a consulta do BI descarta os passos intermediários: Produto fica "Congelado"/"Resfriado")
    SELECT data_fechamento, preco, NULL, 'FRANGO', 'KG', 1, 'São Paulo', NULL, tipo,
           (SELECT f.fonte FROM n f WHERE f.arq = n.arq AND f._linha <= n._linha AND f.fonte IS NOT NULL
             ORDER BY f._linha DESC LIMIT 1), 'CORTES', 'Acabado'
    FROM n WHERE arq = 'CongeladoResfriado'
    UNION ALL
    SELECT data_fechamento, preco, NULL, 'FRANGO', CASE WHEN tipo ILIKE '%Frango Vivo%' THEN 'KG' END, 1, estado, NULL, tipo,
           fonte, 'VIVO', 'Vivo'
    FROM n WHERE arq = 'FrangoVivo'
    UNION ALL
    SELECT data_fechamento, preco, NULL, 'SUÍNO', 'KG', 1, estado, NULL, 'Suíno Vivo',
           split_part(fonte, ' |', 1), 'VIVO', 'Vivo'
    FROM n WHERE arq = 'SuinoBolsaValores'
    UNION ALL
    SELECT data_fechamento, r_kg, NULL, 'SUÍNO', 'KG', 1,
           CASE estado WHEN 'SP - posto' THEN 'São Paulo' WHEN 'MG - posto' THEN 'Minas Gerais'
                       WHEN 'PR - a retirar' THEN 'Paraná' WHEN 'RS - a retirar' THEN 'Rio Grande do Sul'
                       WHEN 'SC - a retirar' THEN 'Santa Catarina' ELSE estado END,
           NULL, 'Suíno Vivo', right(fonte, 11), 'VIVO', 'Vivo'
    FROM n WHERE arq = 'SuinoVivo'
)
SELECT staging.fn_data(dt) AS "Data Fechamento", staging.fn_num(v)::float8 AS "Valor", 'Notícias Agrícolas'::text AS "Fonte",
       pag AS "Tipo Pagamento", classif AS "Classificação", um AS "UM", conv::float8 AS "Conversor", estado AS "Estado",
       CASE estado WHEN 'Mato Grosso do Sul' THEN 'MS' WHEN 'São Paulo' THEN 'SP' WHEN 'Paraná' THEN 'PR'
                   WHEN 'Santa Catarina' THEN 'SC' WHEN 'Mato Grosso' THEN 'MT' WHEN 'Minas Gerais' THEN 'MG'
                   WHEN 'Rio Grande do Sul' THEN 'RS' END AS "UF",
       staging.fn_data(contrato) AS "Contrato", produto AS "Produto", tipo_fonte AS "Tipo de Fonte",
       sub AS "SubClassificação", nat AS "Natureza", 'Cotação Preço'::text AS "Segmento"
FROM x WHERE staging.fn_num(v) > 0;

-- fNoticAgricolasGraos -----------------------------------------------------------------
-- Igual à consulta do BI. Observação: Milho/Trigo Bolsa de Chicago NÃO entram — no Power BI o
-- cruzamento com o dólar comparava data com data/hora e nunca achava par, então essas linhas
-- (US$/bushel x dólar) sempre ficaram de fora. Mantido assim para não mudar os números do painel.
CREATE OR REPLACE VIEW analytics."fNoticAgricolasGraos" AS
WITH n AS (
    SELECT regexp_replace(_arquivo, '^.*/|\.xlsx$', '', 'g') AS arq, * FROM raw.noticias_agricolas
), x AS (
    SELECT staging.fn_num(cotacao_atual_r_t) AS v, staging.fn_data(data_fechamento) AS dt, 'FARELO SOJA' AS classif,
           CASE WHEN tipo ILIKE '%Soja%' THEN 'T' END AS um, 1000 AS conv,
           CASE WHEN praca ILIKE '%Rio Grande do Sul%' THEN 'Rio Grande do Sul' WHEN praca ILIKE '%MT%' THEN 'Mato Grosso' END AS estado,
           NULL::text AS contrato, NULL::float8 AS dolar, NULL::numeric AS usd,
           'Soja' AS produto, 'Diário Consolidado Farelo Soja' AS tipo_fonte
    FROM n WHERE arq = 'FareloSojaBrasil'
    UNION ALL
    SELECT staging.fn_num(valor_r_saca_de_60_kg), staging.fn_data(data_fechamento), 'MILHO', '60 KG', 60,
           CASE WHEN fonte = 'Cepea' THEN 'São Paulo' END, NULL, NULL, NULL, 'Milho',
           substr(tipo, position(' ' IN tipo) + 1)
    FROM n WHERE arq = 'MilhoEsalqB3'
    UNION ALL
    SELECT staging.fn_num(lower(preco_r_sc_60kg)), staging.fn_data(data_fechamento), 'MILHO', '60 KG', 60,
           CASE WHEN praca LIKE '%RS%' THEN 'Rio Grande do Sul' WHEN praca LIKE '%PR%' OR praca LIKE '%Paranaguá%' THEN 'Paraná'
                WHEN praca LIKE '%SC%' THEN 'Santa Catarina' WHEN praca LIKE '%MT%' THEN 'Mato Grosso'
                WHEN praca LIKE '%GO%' THEN 'Goiás' WHEN praca LIKE '%MS%' THEN 'Mato Grosso do Sul'
                WHEN praca LIKE '%BA%' THEN 'Bahia' WHEN praca LIKE '%SP%' THEN 'São Paulo'
                WHEN praca LIKE '%DF%' THEN 'Distrito Federal' WHEN praca LIKE '%MG%' THEN 'Minas Gerais'
                ELSE 'a definir estado' END,
           NULL, NULL, NULL, 'Milho', tipo
    FROM n WHERE arq = 'MilhoMercadoFisico'
    UNION ALL
    SELECT staging.fn_num(fechamento_r_saca_de_60kg), staging.fn_data(data_fechamento), 'MILHO', '60 KG', 60,
           CASE WHEN fonte LIKE '%B3%' THEN 'São Paulo' END, contrato, NULL, NULL, tipo, fonte
    FROM n WHERE arq = 'MilhoPregaoRegular' AND contrato LIKE '%/%'
    UNION ALL
    SELECT staging.fn_num(preco_r_sc), staging.fn_data(data), 'TRIGO', '60 KG', 60, 'Paraná', NULL, NULL, NULL, 'Trigo',
           replace(substr(trim(tipo), position(' ' IN trim(tipo)) + 1), 'Atacado', 'Trigo Atacado')
    FROM n WHERE arq = 'TrigoAtacado'
    UNION ALL
    SELECT staging.fn_num(replace(preco_r_sc, 's/ cotação', '0')), staging.fn_data(data_fechamento), 'TRIGO', '60 KG', 60,
           CASE WHEN praca ILIKE '%PR%' THEN 'Paraná' WHEN praca ILIKE '%SC%' THEN 'Santa Catarina'
                WHEN praca ILIKE '%RS%' THEN 'Rio Grande do Sul' END,
           NULL, NULL, NULL, 'Trigo', tipo
    FROM n WHERE arq = 'TrigoMercadoFisico'
)
SELECT round(v, 4)::numeric(19,4) AS "Valor", 'Notícias Agrícolas'::text AS "Fonte", dt AS "Data Fechamento",
       classif AS "Classificação", um AS "UM", conv::float8 AS "Conversor", estado AS "Estado",
       CASE estado WHEN 'Rio Grande do Sul' THEN 'RS' WHEN 'Paraná' THEN 'PR' WHEN 'Santa Catarina' THEN 'SC'
                   WHEN 'Mato Grosso' THEN 'MT' WHEN 'Goiás' THEN 'GO' WHEN 'Mato Grosso do Sul' THEN 'MS'
                   WHEN 'Bahia' THEN 'BA' WHEN 'São Paulo' THEN 'SP' WHEN 'Distrito Federal' THEN 'DF'
                   WHEN 'Minas Gerais' THEN 'MG' WHEN 'Chicago' THEN 'EUA' END AS "UF",
       staging.fn_data(contrato) AS "Contrato", dolar AS "CotacaoDolar", usd::float8 AS "Valor US$",
       'GRÃOS'::text AS "SubClassificação", produto AS "Produto", tipo_fonte AS "Tipo de Fonte",
       'Grãos'::text AS "Natureza", 'Cotação Preço'::text AS "Segmento"
FROM x WHERE round(v, 4) > 0;

-- dClassificacao_Export / fExportacaoComex / fImportacaoComex -------------------------
CREATE OR REPLACE VIEW analytics."dClassificacao_Export" AS
SELECT cod AS "Código NCM", ncm AS "NCM", fonte AS "Fonte", classificacao AS "Classificação", subclassificacao AS "SubClassificação"
FROM raw.dim_classificacao_comex;

-- "Valor Dolar" fica vazio, como no BI (lá o cruzamento data x data/hora nunca encontra par).
CREATE OR REPLACE VIEW analytics."fExportacaoComex" AS
SELECT substr(e.mes, position('.' IN e.mes) + 1) AS "Mês",          -- "05. Maio" -> " Maio" (igual ao BI)
       e.codigo_isic_classe AS "Código ISIC Classe", e.descricao_isic_classe AS "Descrição ISIC Classe",
       e.codigo_cgce_nivel_3 AS "Código CGCE Nível 3", e.descricao_cgce_nivel_3 AS "Descrição CGCE Nível 3",
       e.codigo_cuci_item AS "Código CUCI Item", e.descricao_cuci_item AS "Descrição CUCI Item",
       e.paises AS "País", e.uf_do_produto AS "UF", e.via AS "Via",
       CASE WHEN position('- ' IN e.urf) > 0 THEN substr(e.urf, position('- ' IN e.urf) + 2) END AS "UROrigem",
       e.codigo_ncm AS "Código NCM", e.descricao_ncm AS "Descrição NCM",
       staging.fn_num(e.valor_us_fob)::float8 AS "Valor US$ FOB", staging.fn_num(e.quilograma_liquido)::float8 AS "Quilograma Líquido",
       e.ano AS "Ano", make_date(e.ano::int, staging.fn_mes(trim(substr(e.mes, position('.' IN e.mes) + 1))), 1) AS "Data", NULL::float8 AS "Valor Dolar",
       d.classificacao AS "Classificação",
       CASE WHEN e.categoria = 'Grãos' THEN 'Grãos' ELSE 'Acabado' END AS "Natureza", 'Exportação'::text AS "Segmento",
       d.subclassificacao AS "SubClassificação", d.fonte AS "Fonte",
       upper(left(d.subclassificacao, 1)) || lower(substr(d.subclassificacao, 2)) AS "Produto", 'Comex'::text AS "Tipo de Fonte"
FROM raw.comex_exportacao e
LEFT JOIN raw.dim_classificacao_comex d ON d.cod = e.codigo_ncm
WHERE e.mes IS DISTINCT FROM 'Mês';

-- Importação: mesmos filtros de NCM por categoria da consulta antiga do BI, mas agora fica com os NCMs que
-- ESTÃO na dClassificação (ligação pelo código, como na exportação). A consulta antiga mantinha só os
-- NCMs sem classificação (filtro Produto = null), o que deixava bovino/suíno/frango/grãos de fora.
CREATE OR REPLACE VIEW analytics."fImportacaoComex" AS
WITH fonte AS (   -- Comex Stat + meses completados pela base bruta do MDIC (staging.importacao_mdic_complemento)
    SELECT mes, codigo_isic_classe, descricao_isic_classe, codigo_cgce_nivel_3, descricao_cgce_nivel_3,
           codigo_cuci_item, descricao_cuci_item, paises, uf_do_produto, via, urf, codigo_ncm, descricao_ncm,
           valor_us_fob, us_frete, us_seguro, valor_us_cif, quilograma_liquido, ano, categoria
    FROM raw.comex_importacao
    UNION ALL
    SELECT mes, codigo_isic_classe, descricao_isic_classe, codigo_cgce_nivel_3, descricao_cgce_nivel_3,
           codigo_cuci_item, descricao_cuci_item, paises, uf_do_produto, via, urf, codigo_ncm, descricao_ncm,
           valor_us_fob, us_frete, us_seguro, valor_us_cif, quilograma_liquido, ano, categoria
    FROM staging.importacao_mdic_complemento
), i AS (
    SELECT * FROM fonte
    WHERE mes IS DISTINCT FROM 'Mês'
      AND NOT (categoria = 'Frango' AND (codigo_cgce_nivel_3 NOT IN ('210', '220', '324') OR codigo_ncm IN (
            '15011000','15012000','21069010','21069021','21069029','21069040','21069050','21069060','01051200','01051300',
            '01051400','01061100','01061200','01061300','01061900','01062000','01063100','01063200','01063310','01063390',
            '01064100','01064900','01069000','02071200','02074100','02074400','02075200','02075500','02109100','02109300',
            '02109900','02109919','02109920','02109940','02109990')))
      AND NOT (categoria = 'Suíno' AND ltrim(codigo_ncm, '0') IN (
            '2091029','4100000','4101000','5040011','5040012','5040019','5040090','15019000','15163000','21061000',
            '21069010','21069021','21069029','21069030','21069050','21069060','21069090','1039100'))
      AND NOT (categoria = 'Bovino' AND ltrim(codigo_ncm, '0') IN (
            '41015010','41015020','41019010','41019020','41019030','5040012','5040013','5040019','5040090'))
      AND NOT (lower(categoria) = 'graos' AND codigo_ncm IN (
            '10019100','10079000','10081010','10085010','10085090','10089010','12089000','23012090','23023090',
            '23063090','23064900','23069010','23099040','23099050','23099060'))
)
SELECT substr(i.mes, position('. ' IN i.mes) + 2) AS "Mês",
       staging.fn_num(i.codigo_isic_classe)::float8 AS "Código ISIC Classe", i.descricao_isic_classe AS "Descrição ISIC Classe",
       staging.fn_num(i.codigo_cgce_nivel_3)::float8 AS "Código CGCE Nível 3", i.descricao_cgce_nivel_3 AS "Descrição CGCE Nível 3",
       staging.fn_num(i.codigo_cuci_item)::float8 AS "Código CUCI Item", i.descricao_cuci_item AS "Descrição CUCI Item",
       i.paises AS "Países", i.uf_do_produto AS "UF do Produto", i.via AS "Via",
       CASE WHEN position('- ' IN i.urf) > 0 THEN substr(i.urf, position('- ' IN i.urf) + 2) END AS "URF",
       staging.fn_num(i.codigo_ncm)::float8 AS "Código NCM", i.descricao_ncm AS "Descrição NCM",
       staging.fn_num(i.valor_us_fob)::float8 AS "Valor US$ FOB", staging.fn_num(i.us_frete)::float8 AS "US$ Frete",
       staging.fn_num(i.us_seguro)::float8 AS "US$ Seguro", staging.fn_num(i.valor_us_cif)::float8 AS "Valor US$ CIF",
       staging.fn_num(i.quilograma_liquido)::float8 AS "Quilograma Líquido",
       i.ano AS "Ano", make_date(i.ano::int, staging.fn_mes(trim(substr(i.mes, position('.' IN i.mes) + 1))), 1) AS "Data ", NULL::float8 AS "Valor Dolar",
       d.classificacao AS "Classificação", 'Acabado'::text AS "Natureza", 'Importação'::text AS "Segmento",
       d.subclassificacao AS "SubClassificação", d.fonte AS "Fonte",
       upper(left(d.subclassificacao, 1)) || lower(substr(d.subclassificacao, 2)) AS "Produto", 'Comex'::text AS "Tipo de Fonte"
FROM i JOIN raw.dim_classificacao_comex d ON d.cod = i.codigo_ncm;

-- fExportacao_MDIC (Balança comercial semanal) -----------------------------------------
CREATE OR REPLACE VIEW analytics."fExportacao_MDIC" AS
WITH b AS (
    SELECT regexp_replace(_arquivo, '^.*/|\.xlsx$', '', 'g') AS nome, descricao AS produto, *
    FROM raw.balanca_exportacao
    WHERE descricao IN ('Carne bovina fresca, refrigerada ou congelada', 'Carne suína fresca, refrigerada ou congelada',
        'Carnes de aves e suas miudezas comestíveis, frescas, refrigeradas ou congeladas',
        'Farelos de soja e outros alimentos para animais (excluídos cereais não moídos), farinhas de carnes e outros animais',
        'Milho não moído, exceto milho doce', 'Soja', 'Trigo e centeio, não moídos')
), p AS (
    SELECT split_part(nome, 'º', 1) AS semana,
           split_part(split_part(nome, ' ', 4), '-', 1) AS mes,
           split_part(nome, '-', 2) AS ano, produto, u.atributo, staging.fn_num(u.valor) AS valor
    FROM b CROSS JOIN LATERAL (VALUES
        (1, 'Toneladas', toneladas_atual), (2, 'Toneladas ano passado', toneladas_anterior),
        (3, 'Toneladas por Média Diária', toneladas_media_diaria_atual),
        (4, 'Toneladas por Média Diária ano passado', toneladas_media_diaria_anterior),
        (5, 'Preço (US$/Tonelada)', preco_usd_ton_atual), (6, 'Preço (US$/Tonelada) ano passado', preco_usd_ton_anterior)
    ) u(ord, atributo, valor)
    WHERE u.valor IS NOT NULL
), c AS (
    SELECT p.*, CASE WHEN produto ILIKE '%milho%' THEN 'MILHO'
                     WHEN produto ILIKE '%farelo%' AND produto ILIKE '%soja%' THEN 'FARELO SOJA'
                     WHEN produto ILIKE '%soja%' THEN 'SOJA' WHEN produto ILIKE '%trigo%' THEN 'TRIGO'
                     WHEN produto ILIKE '%bovina%' THEN 'BOVINO' WHEN produto ILIKE '%aves%' THEN 'FRANGO'
                     WHEN produto ILIKE '%suína%' THEN 'SUÍNO' ELSE 'Sem Classificação' END AS classif,
           make_date(ano::int, staging.fn_mes(mes), 1) AS mes_ref
    FROM p
)
SELECT classif AS "Classificação", semana AS "Semana", mes AS "Mês", produto AS "Produto", ano AS "Ano",
       atributo AS "Atributo", valor::float8 AS "Valor",
       CASE WHEN classif IN ('SOJA', 'FARELO SOJA', 'MILHO', 'TRIGO') THEN 'GRÃOS'
            WHEN classif IN ('BOVINO', 'SUÍNO', 'FRANGO') THEN 'CARNE' END AS "SubClassificação",
       CASE WHEN classif IN ('SOJA', 'FARELO SOJA', 'MILHO', 'TRIGO') THEN 'Grãos'
            WHEN classif IN ('BOVINO', 'SUÍNO', 'FRANGO') THEN 'Acabado' END AS "Natureza",
       'Semanal Consolidado'::text AS "Tipo de Fonte", 'MDIC'::text AS "Fonte", 'Exportação'::text AS "Segmento",
       (mes_ref + least(1 + (semana::int - 1) * 7,
                        extract(day FROM mes_ref + interval '1 month' - interval '1 day')::int) - 1) AS "Data de Coleta",
       mes_ref AS "Data Mês Referencia"
FROM c;

-- Tabelas do IBGE: as planilhas já vêm no formato do BI; aqui só os tipos ----------------
CREATE OR REPLACE VIEW analytics."fAPI_IBGE_Abate_UF" AS
SELECT
       estado::text AS "Estado",
       escopo::text AS "Escopo",
       round(staging.fn_num(valor_cabecas))::bigint AS "Valor_Cabecas",
       round(staging.fn_num(valor_peso_carcaca))::bigint AS "Valor_Peso_Carcaca",
       trimestre::text AS "Trimestre",
       round(staging.fn_num(ano))::bigint AS "Ano",
       round(staging.fn_num(numero_mes))::bigint AS "Numero Mês",
       classificacao::text AS "Classificação",
       round(staging.fn_num(chave))::bigint AS "Chave",
       classificacao_mercado::text AS "Classificação Mercado",
       staging.fn_data(data) AS "Data",
       round(staging.fn_num(caracteres_unicode))::bigint AS "Caracteres_Unicode",
       round(staging.fn_num(caracteres_unicodemes))::bigint AS "Caracteres_UnicodeMês",
       subclassificacao::text AS "SubClassificação",
       produto::text AS "Produto",
       tipo_de_fonte::text AS "Tipo de Fonte",
       fonte::text AS "Fonte",
       natureza::text AS "Natureza",
       segmento::text AS "Segmento",
       no_trimestre::text AS "Nº Trimestre"
FROM raw.ibge_abates_uf_total;

CREATE OR REPLACE VIEW analytics."fAbastesGeralIBGE(Prévia)" AS
SELECT
       staging.fn_num(valor)::float8 AS "Valor",
       numero_mes::text AS "Numero Mês",
       ano::text AS "Ano",
       trimestre::text AS "Trimestre",
       classificacao::text AS "Classificação",
       subclassificacao::text AS "SubClassificação",
       produto::text AS "Produto",
       tipo_de_fonte::text AS "Tipo de Fonte",
       fonte::text AS "Fonte",
       natureza::text AS "Natureza",
       segmento::text AS "Segmento"
FROM raw.ibge_abates_brasil;

CREATE OR REPLACE VIEW analytics."fAbatesIBGE_UF" AS
SELECT
       estado::text AS "Estado",
       escopo::text AS "Escopo",
       staging.fn_num(valor)::float8 AS "Valor",
       trimestre::text AS "Trimestre",
       ano::text AS "Ano",
       numero_mes::text AS "Numero Mês",
       classificacao::text AS "Classificação",
       subclassificacao::text AS "SubClassificação",
       produto::text AS "Produto",
       tipo_de_fonte::text AS "Tipo de Fonte",
       fonte::text AS "Fonte",
       natureza::text AS "Natureza",
       segmento::text AS "Segmento"
FROM raw.ibge_abates_uf;

CREATE OR REPLACE VIEW analytics."fAbatesIBGEporCateg" AS
SELECT
       trimestre::text AS "Trimestre",
       ano::text AS "Ano",
       numero_mes::text AS "Numero Mês",
       sub_classif::text AS "sub_classif",
       estado::text AS "Estado",
       staging.fn_num(valor)::float8 AS "Valor",
       escopo::text AS "Escopo",
       classificacao::text AS "Classificação",
       subclassificacao::text AS "SubClassificação",
       produto::text AS "Produto",
       tipo_de_fonte::text AS "Tipo de Fonte",
       fonte::text AS "Fonte",
       natureza::text AS "Natureza",
       segmento::text AS "Segmento"
FROM raw.ibge_abates_categoria;

CREATE OR REPLACE VIEW analytics."fInformantesIBGE" AS
SELECT
       estado::text AS "Estado",
       escopo::text AS "Escopo",
       staging.fn_num(valor)::float8 AS "Valor",
       trimestre::text AS "Trimestre",
       ano::text AS "Ano",
       numero_mes::text AS "Numero Mês",
       classificacao::text AS "Classificação",
       subclassificacao::text AS "SubClassificação",
       produto::text AS "Produto",
       tipo_de_fonte::text AS "Tipo de Fonte",
       natureza::text AS "Natureza",
       segmento::text AS "Segmento",
       fonte::text AS "Fonte"
FROM raw.ibge_informantes;

CREATE OR REPLACE VIEW analytics."fPesoCarcacaIBGE_UF" AS
SELECT
       estado::text AS "Estado",
       escopo::text AS "Escopo",
       staging.fn_num(valor)::float8 AS "Valor",
       trimestre::text AS "Trimestre",
       ano::text AS "Ano",
       numero_mes::text AS "Numero Mês",
       classificacao::text AS "Classificação",
       subclassificacao::text AS "SubClassificação",
       produto::text AS "Produto",
       tipo_de_fonte::text AS "Tipo de Fonte",
       fonte::text AS "Fonte",
       natureza::text AS "Natureza",
       segmento::text AS "Segmento"
FROM raw.ibge_peso_carcaca_uf;

CREATE OR REPLACE VIEW analytics."fPesoGeralCarcacaIBGE" AS
SELECT
       staging.fn_num(valor)::float8 AS "Valor",
       numero_mes::text AS "Numero Mês",
       ano::text AS "Ano",
       trimestre::text AS "Trimestre",
       classificacao::text AS "Classificação"
FROM raw.ibge_peso_carcaca_brasil;

-- MAPA: abates (SIF) e produção --------------------------------------------------------
CREATE OR REPLACE VIEW analytics."fAbatesMAPA_SIF" AS
SELECT staging.fn_data(mes_ano) AS "Mês/Ano", uf AS "UF", staging.fn_num(quantidade_de_animais)::float8 AS "Quantidade de Animais",
       c.classif AS "Classificação", 'ABATE'::text AS "SubClassificação",
       CASE c.classif WHEN 'BOVINO' THEN 'Boi Gordo' WHEN 'FRANGO' THEN 'Frango' WHEN 'SUÍNO' THEN 'Suíno' END AS "Produto",
       'Mensal Consolidado'::text AS "Tipo de Fonte", 'MAPA'::text AS "Fonte", 'Vivo'::text AS "Natureza", 'Abate Vivo'::text AS "Segmento"
FROM raw.abates_mapa a
CROSS JOIN LATERAL (SELECT CASE WHEN especie_animal IN ('Galinha', 'Galo', 'Frango', 'Aves') THEN 'FRANGO'
                                WHEN especie_animal = 'Bovino' THEN 'BOVINO' ELSE 'SUÍNO' END AS classif) c
WHERE especie_animal IN ('Aves', 'Bovino', 'Frango', 'Galinha', 'Galo', 'Suíno');

CREATE OR REPLACE VIEW analytics."dClassificacao_Producao" AS
SELECT produto AS "Produto", classificacao AS "Classificação" FROM raw.dim_classificacao_producao;

-- (o BI lê só o arquivo 01_2019_03_2025.xlsx)
CREATE OR REPLACE VIEW analytics."fProducao_MAPA" AS
SELECT split_part(p.mes_ano, '/', 1)::bigint AS "Mês", split_part(p.mes_ano, '/', 2)::bigint AS "Ano", p.uf AS "UF",
       p.area_do_produto AS "Área do Produto", p.categoria_do_produto AS "Categoria do Produto", p.produto AS "Produto",
       replace(p.total_produzido, '.', ',') AS "Quilogramas", d.classificacao AS "Classificação"
FROM raw.producao_mapa p
JOIN raw.dim_classificacao_producao d ON d.produto = p.produto
WHERE p._arquivo = 'Producao_MAPA/01_2019_03_2025.xlsx' AND d.classificacao IS NOT NULL
  AND split_part(p.mes_ano, '/', 1) <> 'Mês';

-- Produção (Producao_Brasil.xlsx) e projeção de preços ---------------------------------
CREATE OR REPLACE VIEW analytics."fProducaoABPA" AS
SELECT p.ano AS "Ano", p.mes AS "Mês", staging.fn_num(p.valor_de_producao_r)::float8 AS "Valor de Produção (R$)",
       staging.fn_num(p.quantidade_produzida_ton)::float8 AS "Quantidade Produzida (ton)", p.produto AS "Produto",
       p.estado_uf AS "Estado (UF)", staging.fn_num(p.pct_participacao_dos_estados)::float8 AS "% Participação dos estados",
       staging.fn_mes(p.mes)::float8 AS "NumMês", make_date(p.ano::int, staging.fn_mes(p.mes), 1) AS "Data",
       CASE p._aba WHEN 'Frango' THEN 'FRANGO' WHEN 'Suíno' THEN 'SUÍNO' ELSE 'BOVINO' END AS "Classificação",
       CASE p._aba WHEN 'Frango' THEN 'Projeção' ELSE 'Anual Consolidado' END AS "Tipo de Fonte",
       'CARNE'::text AS "SubClassificação", 'Abpa'::text AS "Fonte", 'Acabado'::text AS "Natureza",
       'Produção Acabado'::text AS "Segmento",
       -- ano com todos os estados: a soma das participações estaduais no mês fecha em 100% (ou 1, conforme a aba).
       -- Em 2024 a aba Bovino traz só 10 UFs (88% da produção); esse ano não serve de referência nem de total nacional.
       coalesce(cob.completo, false) AS "Ano Completo"
FROM raw.producao_brasil p
LEFT JOIN (
    SELECT _aba, ano,
           bool_and(abs(s - 100) <= 1 OR abs(s - 1) <= 0.01) AS completo
    FROM (SELECT _aba, ano, mes, sum(staging.fn_num(pct_participacao_dos_estados)) AS s
          FROM raw.producao_brasil GROUP BY 1, 2, 3) m
    GROUP BY 1, 2
) cob ON cob._aba = p._aba AND cob.ano = p.ano;

CREATE OR REPLACE VIEW analytics."fProj_Precos" AS
SELECT staging.fn_data(data_captura) AS "Data Captura", mes AS "Mês", uf AS "UF", produto AS "Produto",
       (CASE WHEN _aba = 'Boi Gordo' THEN round(staging.fn_num(preco)::float8) ELSE staging.fn_num(preco)::float8 END) AS "Preço",  -- Int64 do BI arredonda .5 para o par,
       classificacao AS "Classificação",
       make_date(extract(year FROM staging.fn_data(data_captura))::int, staging.fn_mes(mes), 1) AS "Data",
       fonte AS "Fonte", subclassificacao AS "SubClassificação", 'Projeção'::text AS "Tipo de Fonte",
       CASE WHEN _aba = 'ResfriadoCongelado' THEN 'Acabado' ELSE 'Vivo' END AS "Natureza", 'Cotação Preço'::text AS "Segmento"
FROM raw.projecao_precos
WHERE _aba IN ('Frango Vivo', 'ResfriadoCongelado', 'Suíno Vivo', 'Boi Gordo');

CREATE OR REPLACE VIEW analytics."AuxProduto_UF" AS
SELECT DISTINCT "UF", "Produto",
       CASE WHEN "Produto" IN ('Congelado', 'Resfriado') AND "UF" = 'SP' THEN 'Projeção e Real'
            WHEN "Produto" = 'Boi Gordo' AND "UF" = 'SP' THEN 'Projeção e Real'
            WHEN "Produto" = 'Suíno Vivo' AND "UF" IN ('MG', 'PR', 'RS', 'SC', 'SP', 'MT') THEN 'Projeção e Real'
            WHEN "Produto" = 'Frango Vivo' AND "UF" IN ('PR', 'SC') THEN 'Projeção e Real'
            ELSE 'Projeção' END AS "Tipo de Fonte"
FROM (SELECT "UF", "Produto" FROM analytics."fProj_Precos"
      UNION SELECT "UF", "Produto" FROM analytics."fNoticAgricolasCarnes") u
WHERE "UF" IS NOT NULL AND "Produto" IS DISTINCT FROM 'Bezerro';

-- Projeções (Projeção_Futura/*.xlsx, abas Frango / Suíno / Bovino) ------------------------
CREATE OR REPLACE VIEW analytics."fProjecao_DispInterna" AS
SELECT
       staging.fn_data(data_captura) AS "Data Captura",
       round(staging.fn_num(ano))::bigint AS "Ano",
       mes AS "Mês",
       produto AS "Produto",
       staging.fn_num(volume)::float8 AS "Volume",
       fonte AS "Fonte",
       classificacao AS "Classificação",
       subclassificacao AS "SubClassificação",
       motivo AS "Motivo",
       staging.fn_mes(mes)::text AS "NumMês",
       make_date(round(staging.fn_num(ano))::int, staging.fn_mes(mes), 1) AS "Data",
       'Projeção'::text AS "Tipo de Fonte",
       'Acabado'::text AS "Natureza",
       'Disponibilidade Interna'::text AS "Segmento"
FROM raw.projecao_disp_interna
WHERE _aba IN ('Frango', 'Suíno', 'Bovino');

CREATE OR REPLACE VIEW analytics."fProjecao_Exportacao" AS
SELECT
       staging.fn_data(data_captura) AS "Data Captura",
       round(staging.fn_num(ano))::bigint AS "Ano",
       mes AS "Mês",
       produto AS "Produto",
       staging.fn_num(volume)::float8 AS "Volume",
       fonte AS "Fonte",
       classificacao AS "Classificação",
       subclassificacao AS "SubClassificação",
       motivos AS "Motivos",
       staging.fn_mes(mes)::text AS "NumMês",
       make_date(round(staging.fn_num(ano))::int, staging.fn_mes(mes), 1) AS "Data",
       'Projeção'::text AS "Tipo de Fonte",
       motivo AS "Motivo",
       'Acabado'::text AS "Natureza",
       'Exportação'::text AS "Segmento"
FROM raw.projecao_exportacao
WHERE _aba IN ('Frango', 'Suíno', 'Bovino');

CREATE OR REPLACE VIEW analytics."fProjecao_Importacao" AS
SELECT
       staging.fn_data(data_captura) AS "Data Captura",
       round(staging.fn_num(ano))::bigint AS "Ano",
       mes AS "Mês",
       produto AS "Produto",
       staging.fn_num(volume)::float8 AS "Volume",
       fonte AS "Fonte",
       classificacao AS "Classificação",
       subclassificacao AS "SubClassificação",
       staging.fn_mes(mes)::text AS "NumMês",
       make_date(round(staging.fn_num(ano))::int, staging.fn_mes(mes), 1) AS "Data",
       'Projeção'::text AS "Tipo de Fonte",
       'Acabado'::text AS "Natureza",
       'Importação'::text AS "Segmento"
FROM raw.projecao_importacao
WHERE _aba IN ('Frango', 'Suíno', 'Bovino');

CREATE OR REPLACE VIEW analytics."fProjecao_Producao" AS
SELECT
       round(staging.fn_num(ano))::bigint AS "Ano",
       mes AS "Mês",
       produto AS "Produto",
       staging.fn_mes(mes)::text AS "NumMês",
       make_date(round(staging.fn_num(ano))::int, staging.fn_mes(mes), 1) AS "Data",
       classificacao AS "Classificação",
       'Projeção'::text AS "Tipo de Fonte",
       subclassificacao AS "SubClassificação",
       fonte AS "Fonte",
       'Acabado'::text AS "Natureza",
       'Produção Acabado'::text AS "Segmento",
       staging.fn_data(data_captura) AS "Data Captura",
       staging.fn_num(volume)::float8 AS "Volume",
       CASE WHEN _aba = 'Frango' THEN NULL ELSE motivo END AS "Motivo"  -- o BI remove a coluna na aba Frango
FROM raw.projecao_producao
WHERE _aba IN ('Frango', 'Suíno', 'Bovino');

-- Produção de carne pelo IBGE (Pesquisa Trimestral do Abate — peso das carcaças, mês a mês) -------------
-- Usada no BI para a disponibilidade interna nos meses em que a ABPA não tem dado (2025 em diante).
-- "Fator ABPA/IBGE" = razão entre as duas fontes no último ano COMPLETO em que ambas existem (compatibiliza o nível:
-- a ABPA estima a produção total; o IBGE mede o abate sob inspeção). "Produção Ajustada (kg)" = IBGE x fator.
CREATE OR REPLACE VIEW analytics."fProducaoIBGE" AS
WITH abpa AS (
    SELECT "Classificação" AS classificacao, extract(year FROM "Data")::int AS ano, sum("Quantidade Produzida (ton)") * 1000 AS kg
    FROM analytics."fProducaoABPA" WHERE "Ano Completo" GROUP BY 1, 2   -- só anos com todos os estados
), ibge AS (
    SELECT classificacao, extract(year FROM mes)::int AS ano, sum(peso_carcacas_kg) AS kg, count(*) AS meses
    FROM staging.abates_ibge_brasil GROUP BY 1, 2
), fator AS (
    SELECT DISTINCT ON (a.classificacao) a.classificacao, a.ano AS ano_base, a.kg / nullif(i.kg, 0) AS fator
    FROM abpa a JOIN ibge i ON i.classificacao = a.classificacao AND i.ano = a.ano AND i.meses = 12
    ORDER BY a.classificacao, a.ano DESC
)
SELECT b.mes AS "Data", b.classificacao AS "Classificação", b.produto AS "Produto",
       b.peso_carcacas_kg::float8 AS "Peso Carcaças (kg)", b.animais_abatidos::float8 AS "Animais Abatidos",
       f.fator::float8 AS "Fator ABPA/IBGE", f.ano_base AS "Ano Base do Fator",
       (b.peso_carcacas_kg * coalesce(f.fator, 1))::float8 AS "Produção Ajustada (kg)",
       'IBGE - Pesquisa Trimestral do Abate'::text AS "Fonte"
FROM staging.abates_ibge_brasil b
LEFT JOIN fator f ON f.classificacao = b.classificacao;

