-- =====================================================================================
-- analytics."dCalendario" — substitui a dCalendario do SQL Server da empresa
--
-- Mesmas colunas, nomes, tipos e formatos de texto da tabela original ("Jan/15", "T1/15",
-- "S01/15", "Quinta-Feira", "Ano Atual"...). É uma VIEW: as colunas relativas ("Dias até Agora",
-- "Mês Relativo", "Ano Relativo"...) são calculadas com a data de hoje toda vez que o Power BI
-- atualiza. (Na tabela antiga elas estavam congeladas em 13/11/2023.)
--
-- Período: 01/01/2015 a 31/12/2030 (a original ia até 2028; estendi por causa das previsões).
-- As colunas calculadas em DAX no modelo (ContagemSemana, Período Fechado,
-- Filtro Análise (2022-Atual), DT Formatada, AnoInt) continuam no Power BI e não estão aqui.
-- "Semana do Mês" era criada no Power Query; agora já vem pronta. "AnoSemana" = AAAASS (semana ISO).
--
-- Rodar no DBeaver, conectado ao banco tendencia_mercado (Alt+X).
-- =====================================================================================

CREATE SCHEMA IF NOT EXISTS analytics;

CREATE OR REPLACE VIEW analytics."dCalendario" AS
WITH params AS (
    SELECT CURRENT_DATE AS hoje,
           DATE '2014-01-01' AS base            -- a numeração original começava em 2014
),
dias AS (
    SELECT d::date AS data
    FROM generate_series(DATE '2015-01-01', DATE '2030-12-31', INTERVAL '1 day') AS d
),
c AS (
    SELECT
        d.data,
        p.hoje,
        p.base,
        EXTRACT(ISODOW  FROM d.data)::int  AS dia_semana,         -- 1 = segunda ... 7 = domingo
        EXTRACT(WEEK    FROM d.data)::int  AS semana_iso,
        EXTRACT(ISOYEAR FROM d.data)::int  AS ano_iso,
        EXTRACT(MONTH   FROM d.data)::int  AS mes,
        EXTRACT(QUARTER FROM d.data)::int  AS tri,
        EXTRACT(YEAR    FROM d.data)::int  AS ano,
        (d.data - (EXTRACT(ISODOW FROM d.data)::int - 1))::date AS ini_semana
    FROM dias d CROSS JOIN params p
)
SELECT
    (c.data - c.base + 1)::bigint                                                  AS "Índice",
    c.data                                                                         AS "Data",
    EXTRACT(DAY FROM c.data)::bigint                                               AS "Dia do Mês",
    EXTRACT(DOY FROM c.data)::bigint                                               AS "Dia do Ano",
    (c.data - c.hoje)::bigint                                                      AS "Dias até Agora",
    c.dia_semana::bigint                                                           AS "Dia da Semana",
    (ARRAY['Segunda-Feira','Terça-Feira','Quarta-Feira','Quinta-Feira','Sexta-Feira','Sábado','Domingo'])[c.dia_semana]
                                                                                   AS "Nome do Dia da Semana",
    (ARRAY['Seg','Ter','Qua','Qui','Sex','Sáb','Dom'])[c.dia_semana]               AS "Nome Curto do Dia da Semana",
    (ARRAY['S','T','Q','Q','S','S','D'])[c.dia_semana]                             AS "Iniciais do Nome do Dia da Semana",
    c.semana_iso::bigint                                                           AS "Semana",
    c.ini_semana                                                                   AS "Início da Semana",
    (c.ini_semana + 6)                                                             AS "Fim da Semana",
    ((c.ini_semana - (c.hoje - (EXTRACT(ISODOW FROM c.hoje)::int - 1))) / 7)::bigint AS "Semanas até Agora",
    ((c.ini_semana - DATE '2013-12-30') / 7 + 1)::bigint                           AS "Índice da Semana",
    'S' || LPAD(c.semana_iso::text, 2, '0') || '/' || LPAD((c.ano_iso % 100)::text, 2, '0')
                                                                                   AS "Ano Semana",
    c.mes::bigint                                                                  AS "Mês",
    (ARRAY['Janeiro','Fevereiro','Março','Abril','Maio','Junho','Julho','Agosto',
           'Setembro','Outubro','Novembro','Dezembro'])[c.mes]                     AS "Nome do Mês",
    (ARRAY['Jan','Fev','Mar','Abr','Mai','Jun','Jul','Ago','Set','Out','Nov','Dez'])[c.mes]
                                                                                   AS "Nome Curto do Mês",
    (ARRAY['J','F','M','A','M','J','J','A','S','O','N','D'])[c.mes]                AS "Iniciais do Nome do Mês",
    (ARRAY['Jan','Fev','Mar','Abr','Mai','Jun','Jul','Ago','Set','Out','Nov','Dez'])[c.mes]
        || '/' || LPAD((c.ano % 100)::text, 2, '0')                                AS "Mês Ano",
    DATE_TRUNC('month', c.data)::date                                              AS "Início do Mês",
    (DATE_TRUNC('month', c.data) + INTERVAL '1 month - 1 day')::date               AS "Fim do Mês",
    ((c.ano - 2014) * 12 + c.mes)::bigint                                          AS "Índice do Mês",
    ((c.ano - EXTRACT(YEAR FROM c.hoje)::int) * 12 + c.mes - EXTRACT(MONTH FROM c.hoje)::int)::bigint
                                                                                   AS "Meses até Agora",
    c.tri::bigint                                                                  AS "Trimestre",
    'T' || c.tri                                                                   AS "Nome do Trimestre",
    'T' || c.tri || '/' || LPAD((c.ano % 100)::text, 2, '0')                       AS "Trimestre Ano",
    DATE_TRUNC('quarter', c.data)::date                                            AS "Início do Trimestre",
    (DATE_TRUNC('quarter', c.data) + INTERVAL '3 month - 1 day')::date             AS "Final do Trimestre",
    ((c.ano - 2014) * 4 + c.tri)::bigint                                           AS "Índice do Trimestre",
    ((c.ano - EXTRACT(YEAR FROM c.hoje)::int) * 4 + c.tri - EXTRACT(QUARTER FROM c.hoje)::int)::bigint
                                                                                   AS "Trimestres até Agora",
    c.ano::bigint                                                                  AS "Ano",
    c.ano_iso::bigint                                                              AS "Ano ISO",
    c.ano::text                                                                    AS "Ano Decrescente",
    c.ano::bigint                                                                  AS "Ano Fiscal",
    DATE_TRUNC('year', c.data)::date                                               AS "Início do Ano",
    (DATE_TRUNC('year', c.data) + INTERVAL '1 year - 1 day')::date                 AS "Fim do Ano",
    (c.ano - 2014 + 1)::bigint                                                     AS "Índice do Ano",
    (c.ano - EXTRACT(YEAR FROM c.hoje)::int)::bigint                               AS "Anos até Agora",
    CASE WHEN EXTRACT(DAY FROM c.data) <= 15 THEN 1 ELSE 2 END::bigint             AS "Quinzena do Mês",
    CASE WHEN c.mes <= 6 THEN 1 ELSE 2 END::bigint                                 AS "Semestre do Ano",
    NULL::double precision                                                         AS "Feriado",
    CASE WHEN c.dia_semana <= 5 THEN 1 ELSE 0 END::bigint                          AS "É Dia Útil",
    CASE WHEN c.dia_semana <= 5 THEN 'Dia Útil' ELSE 'Dia Não Útil' END            AS "Rótulo Dia Útil",
    CASE c.ano - EXTRACT(YEAR FROM c.hoje)::int
         WHEN 0 THEN 'Ano Atual' WHEN -1 THEN 'Ano Anterior' ELSE c.ano::text END  AS "Ano Relativo",
    CASE (c.ano * 4 + c.tri) - (EXTRACT(YEAR FROM c.hoje)::int * 4 + EXTRACT(QUARTER FROM c.hoje)::int)
         WHEN 0 THEN 'Trimestre Atual' WHEN -1 THEN 'Trimestre Anterior'
         ELSE 'T' || c.tri || '/' || LPAD((c.ano % 100)::text, 2, '0') END         AS "Trimestre Relativo",
    CASE (c.ano * 12 + c.mes) - (EXTRACT(YEAR FROM c.hoje)::int * 12 + EXTRACT(MONTH FROM c.hoje)::int)
         WHEN 0 THEN 'Mês Atual' WHEN -1 THEN 'Mês Anterior'
         ELSE (ARRAY['Jan','Fev','Mar','Abr','Mai','Jun','Jul','Ago','Set','Out','Nov','Dez'])[c.mes]
              || '/' || LPAD((c.ano % 100)::text, 2, '0') END                      AS "Mês Relativo",
    CASE (c.ini_semana - (c.hoje - (EXTRACT(ISODOW FROM c.hoje)::int - 1))) / 7
         WHEN 0 THEN 'Semana Atual' WHEN -1 THEN 'Semana Anterior'
         ELSE 'S' || LPAD(c.semana_iso::text, 2, '0') || '/' || LPAD((c.ano_iso % 100)::text, 2, '0') END
                                                                                   AS "Semana Relativa",
    CASE c.data - c.hoje
         WHEN 0 THEN 'Dia Atual' WHEN -1 THEN 'Dia Anterior'
         ELSE TO_CHAR(c.data, 'DD/MM/YYYY') END                                    AS "Dia Relativo",
    -- semana do mês contando de domingo, como o Date.WeekOfMonth do Power Query
    ((EXTRACT(DAY FROM c.data)::int + EXTRACT(DOW FROM DATE_TRUNC('month', c.data))::int - 1) / 7 + 1)::bigint
                                                                                   AS "Semana do Mês",
    (c.ano_iso * 100 + c.semana_iso)::text                                         AS "AnoSemana"
FROM c;

-- Conferência rápida:
-- SELECT * FROM analytics."dCalendario" WHERE "Data" IN ('2015-01-01','2016-01-01', CURRENT_DATE);
