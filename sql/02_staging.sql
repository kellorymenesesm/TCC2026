-- =====================================================================================
-- Camada STAGING — dados do raw limpos e tipados, um formato por assunto.
--
-- O raw guarda tudo como texto, do jeito que veio de cada planilha (datas em 4 formatos,
-- número com vírgula ou ponto, linhas de cabeçalho no meio dos dados...). Aqui isso é
-- resolvido uma vez só, e o BI e o machine learning leem daqui (ou do analytics).
--
-- Tudo é VIEW: não precisa recarregar nada — rodou o carga_raw, o staging já está atualizado.
-- Rodar no DBeaver conectado ao tendencia_mercado (Alt+X). Pode rodar de novo sem problema.
-- =====================================================================================

CREATE SCHEMA IF NOT EXISTS staging;

-- ------------------------------------------------------------------ funções de limpeza
-- número: aceita "1.234,56", "64,58", "8.95", "-0,12%", "1173944.703"; o resto vira NULL
CREATE OR REPLACE FUNCTION staging.fn_num(t text) RETURNS numeric
LANGUAGE plpgsql IMMUTABLE AS $$
DECLARE s text := replace(replace(btrim(coalesce(t, '')), '%', ''), ' ', '');
BEGIN
    IF s ~ '^[-+]?[0-9]{1,3}(\.[0-9]{3})*,[0-9]+$' OR s ~ '^[-+]?[0-9]+,[0-9]+$' THEN
        RETURN replace(replace(s, '.', ''), ',', '.')::numeric;          -- formato brasileiro
    ELSIF s ~ '^[-+]?[0-9]+(\.[0-9]+)?([eE][-+]?[0-9]+)?$' THEN
        RETURN s::numeric;                                                -- formato do Excel/Python
    END IF;
    RETURN NULL;
END $$;

-- mês por nome/abreviação em português ("Jan", "Março", "dez")
CREATE OR REPLACE FUNCTION staging.fn_mes(t text) RETURNS int
LANGUAGE sql IMMUTABLE AS $$
    SELECT CASE lower(left(translate(btrim(t), 'çÇ', 'cC'), 3))
        WHEN 'jan' THEN 1 WHEN 'fev' THEN 2 WHEN 'mar' THEN 3 WHEN 'abr' THEN 4
        WHEN 'mai' THEN 5 WHEN 'jun' THEN 6 WHEN 'jul' THEN 7 WHEN 'ago' THEN 8
        WHEN 'set' THEN 9 WHEN 'out' THEN 10 WHEN 'nov' THEN 11 WHEN 'dez' THEN 12 END
$$;

-- data: "2024-02-16 00:00:00", "16/02/2024", "16-02-2024", "16/02/24", "02/2024", "Dez/2025", "Outubro/2025"
-- (mês/ano vira o dia 1)
CREATE OR REPLACE FUNCTION staging.fn_data(t text) RETURNS date
LANGUAGE plpgsql IMMUTABLE AS $$
DECLARE s text := btrim(coalesce(t, '')); m text[];
BEGIN
    IF s ~ '^\d{4}-\d{2}-\d{2}' THEN RETURN to_date(left(s, 10), 'YYYY-MM-DD');
    ELSIF s ~ '^\d{1,2}/\d{1,2}/\d{4}$' THEN RETURN to_date(s, 'DD/MM/YYYY');
    ELSIF s ~ '^\d{1,2}-\d{1,2}-\d{4}$' THEN RETURN to_date(s, 'DD-MM-YYYY');
    ELSIF s ~ '^\d+ - \d{1,2}/\d{1,2}/\d{4}$' THEN RETURN to_date(split_part(s, ' - ', 2), 'DD/MM/YYYY');  -- "09 - 13/02/2026" (semana)
    ELSIF s ~ '^\d{1,2}/\d{1,2}/\d{2}$' THEN RETURN to_date(s, 'DD/MM/YY');
    ELSIF s ~ '^\d{1,2}/\d{4}$' THEN RETURN to_date('01/' || s, 'DD/MM/YYYY');
    ELSIF s ~ '^[A-Za-zçÇ]{3,9}/\d{2,4}$' THEN
        m := regexp_match(s, '^([A-Za-zçÇ]+)/(\d+)$');
        IF staging.fn_mes(m[1]) IS NULL THEN RETURN NULL; END IF;
        RETURN make_date(CASE WHEN length(m[2]) = 2 THEN 2000 + m[2]::int ELSE m[2]::int END,
                         staging.fn_mes(m[1]), 1);
    END IF;
    RETURN NULL;
EXCEPTION WHEN others THEN RETURN NULL;
END $$;

-- ------------------------------------------------------------------ UFs
CREATE OR REPLACE VIEW staging.dim_uf AS
SELECT * FROM (VALUES
 ('AC','Acre','Norte'),('AL','Alagoas','Nordeste'),('AP','Amapá','Norte'),('AM','Amazonas','Norte'),
 ('BA','Bahia','Nordeste'),('CE','Ceará','Nordeste'),('DF','Distrito Federal','Centro-Oeste'),
 ('ES','Espírito Santo','Sudeste'),('GO','Goiás','Centro-Oeste'),('MA','Maranhão','Nordeste'),
 ('MT','Mato Grosso','Centro-Oeste'),('MS','Mato Grosso do Sul','Centro-Oeste'),('MG','Minas Gerais','Sudeste'),
 ('PA','Pará','Norte'),('PB','Paraíba','Nordeste'),('PR','Paraná','Sul'),('PE','Pernambuco','Nordeste'),
 ('PI','Piauí','Nordeste'),('RJ','Rio de Janeiro','Sudeste'),('RN','Rio Grande do Norte','Nordeste'),
 ('RS','Rio Grande do Sul','Sul'),('RO','Rondônia','Norte'),('RR','Roraima','Norte'),('SC','Santa Catarina','Sul'),
 ('SP','São Paulo','Sudeste'),('SE','Sergipe','Nordeste'),('TO','Tocantins','Norte')
) AS u(uf, estado, regiao);

-- "SP - posto", "MS Dourados", "SÃO PAULO", "Mato Grosso do Sul" -> sigla
CREATE OR REPLACE FUNCTION staging.fn_uf(t text) RETURNS text
LANGUAGE sql STABLE AS $$
    SELECT coalesce(
        (SELECT u.uf FROM staging.dim_uf u WHERE upper(btrim(t)) ~ ('^' || u.uf || '($|[^A-Z])')),
        (SELECT u.uf FROM staging.dim_uf u WHERE upper(btrim(t)) = upper(u.estado)
                                             OR upper(btrim(t)) LIKE upper(u.estado) || ' %' LIMIT 1))
$$;

-- ================================================================== PREÇOS (todas as fontes)
-- Uma linha por cotação: data, de onde veio, produto, praça/UF, unidade e valor.
CREATE OR REPLACE VIEW staging.cotacoes AS
-- CEPEA (indicadores por produto)
SELECT staging.fn_data(c.data)                                  AS data,
       'CEPEA'::text                                            AS fonte,
       c.fonte                                                  AS serie,
       CASE c.produto WHEN 'Boi' THEN 'Boi Gordo'
                      WHEN 'Suíno' THEN CASE WHEN c.fonte ILIKE '%CARCAÇA%' THEN 'Carcaça Suína' ELSE 'Suíno Vivo' END
                      WHEN 'Frango' THEN CASE WHEN c.fonte ILIKE '%RESFRIADO%' THEN 'Frango Resfriado' ELSE 'Frango Congelado' END
                      ELSE c.produto END                        AS produto,
       CASE c.produto WHEN 'Boi' THEN 'BOVINO' WHEN 'Bezerro' THEN 'BOVINO' WHEN 'Suíno' THEN 'SUÍNO'
                      WHEN 'Frango' THEN 'FRANGO' ELSE upper(c.produto) END AS classificacao,
       coalesce(staging.fn_uf(c.estado),
                CASE WHEN c.fonte ILIKE '%MATO GROSSO DO SUL%' THEN 'MS'
                     WHEN c.fonte ILIKE '%RIO GRANDE DO SUL%' THEN 'RS'
                     WHEN c.fonte ILIKE '%PARAN%' THEN 'PR'
                     WHEN c.fonte ILIKE '%SP%' OR c.fonte ILIKE '%SÃO PAULO%' OR c.produto IN ('Boi','Milho') THEN 'SP' END) AS uf,
       nullif(btrim(c.estado), '')                              AS praca,
       NULL::text                                               AS contrato,
       CASE c.produto WHEN 'Boi' THEN 'R$/@' WHEN 'Bezerro' THEN 'R$/cabeça' WHEN 'Milho' THEN 'R$/sc 60kg'
                      WHEN 'Soja' THEN 'R$/sc 60kg' WHEN 'Trigo' THEN 'R$/t' ELSE 'R$/kg' END AS unidade,
       coalesce(staging.fn_num(c.valor_r), staging.fn_num(c.valor), staging.fn_num(c.valor_r_t)) AS valor_brl,
       coalesce(staging.fn_num(c.valor_us), staging.fn_num(c.valor_us_t)) AS valor_usd,
       c._arquivo
FROM raw.cepea_indicadores c
UNION ALL
-- SCOT: boi gordo, novilha e vaca gorda (praça, à vista e a prazo 30 dias)
SELECT staging.fn_data(s.data), 'SCOT', s.produto || ' ' || p.pagamento, s.produto,
       'BOVINO', staging.fn_uf(s.estado), btrim(s.estado), NULL,
       CASE WHEN s.estado ILIKE '%(kg)%' THEN 'R$/kg' ELSE 'R$/@' END,
       staging.fn_num(p.valor), NULL, s._arquivo
FROM (SELECT *, 'Boi Gordo' AS t FROM raw.scot_boi_gordo
      UNION ALL SELECT *, 'Novilha' FROM raw.scot_novilha
      UNION ALL SELECT *, 'Vaca Gorda' FROM raw.scot_vaca_gorda) s
CROSS JOIN LATERAL (VALUES ('à vista', s.a_vista), ('30 dias', s.c_30d)) p(pagamento, valor)
WHERE staging.fn_num(p.valor) IS NOT NULL
UNION ALL
SELECT staging.fn_data(data), 'SCOT', 'Boi China (preço bruto)', 'Boi China', 'BOVINO',
       staging.fn_uf(estado), btrim(estado), NULL, 'R$/@', staging.fn_num(preco_bruto), NULL, _arquivo
FROM raw.scot_boi_china WHERE staging.fn_num(preco_bruto) IS NOT NULL
UNION ALL
SELECT staging.fn_data(data), 'SCOT', produto || ' (Scot)', produto, upper(produto),
       staging.fn_uf(uf), btrim(cidade), NULL, 'R$/sc 60kg', staging.fn_num(valor), NULL, _arquivo
FROM (SELECT * FROM raw.scot_milho UNION ALL SELECT * FROM raw.scot_soja) g
WHERE staging.fn_num(valor) IS NOT NULL
UNION ALL
SELECT staging.fn_data(data), 'SCOT', 'Atacado (Scot)', btrim(produto), 'BOVINO',
       'SP', NULL, NULL, 'R$/kg', staging.fn_num(valor), NULL, _arquivo
FROM raw.scot_atacado WHERE staging.fn_num(valor) IS NOT NULL
UNION ALL
SELECT staging.fn_data(data_de_coleta), 'SCOT', 'Mercado Futuro (Scot)', produto, 'BOVINO',
       'SP', NULL, btrim(meses_futuros), 'R$/@', staging.fn_num(valor), NULL, _arquivo
FROM raw.scot_mercado_futuro WHERE staging.fn_num(valor) IS NOT NULL
UNION ALL
-- Notícias Agrícolas (cada página tem a sua coluna de preço; aqui vira uma só)
SELECT staging.fn_data(n.data_fechamento), 'Notícias Agrícolas', n.tipo || ' — ' || n.fonte,
       n.tipo,
       CASE n.grupo WHEN 'BoiGordo' THEN 'BOVINO' WHEN 'CongeladoResfriado' THEN 'FRANGO' WHEN 'FrangoVivo' THEN 'FRANGO'
                    WHEN 'Suinos' THEN 'SUÍNO' WHEN 'FareloSoja' THEN 'FARELO SOJA' WHEN 'Ovos' THEN 'OVOS'
                    ELSE upper(n.grupo) END,
       staging.fn_uf(coalesce(n.estado, n.praca, n.regiao_tipo)),
       coalesce(n.praca, n.estado, n.regiao_tipo, n.central_de_abastecimento_tipo),
       n.contrato,
       CASE WHEN n.fechamento_us_bushel IS NOT NULL THEN 'US$/bushel'
            WHEN n.fechamento_us_ton IS NOT NULL THEN 'US$/t'
            WHEN n.fechamento_us_saca_60_kg IS NOT NULL THEN 'US$/sc 60kg'
            WHEN n.cotacao_atual_r_t IS NOT NULL THEN 'R$/t'
            WHEN coalesce(n.preco_r_30_dz, n.r_30_dz) IS NOT NULL THEN 'R$/30 dz'
            WHEN n.preco_r_caixa_de_30_duzias IS NOT NULL THEN 'R$/cx 30 dz'
            WHEN coalesce(n.valor_r_saca_de_60_kg, n.preco_r_sc_60kg, n.fechamento_r_saca_de_60kg, n.preco_r_sc) IS NOT NULL
                 OR n.grupo IN ('Soja') THEN 'R$/sc 60kg'
            WHEN n.grupo = 'BoiGordo' AND n.tipo = 'Bezerro' THEN 'R$/cabeça'
            WHEN n.grupo = 'BoiGordo' THEN 'R$/@'
            ELSE 'R$/kg' END,
       coalesce(staging.fn_num(n.valor), staging.fn_num(n.fechamento), staging.fn_num(n.preco),
                staging.fn_num(n.cotacao_atual_r_t), staging.fn_num(n.valor_r_saca_de_60_kg), staging.fn_num(n.valor_r),
                staging.fn_num(n.preco_r_sc_60kg), staging.fn_num(n.fechamento_r_saca_de_60kg), staging.fn_num(n.preco_r_sc),
                staging.fn_num(n.preco_r_30_dz), staging.fn_num(n.r_30_dz), staging.fn_num(n.preco_r_caixa_de_30_duzias),
                staging.fn_num(n.r_kg)),
       coalesce(staging.fn_num(n.fechamento_us_bushel), staging.fn_num(n.fechamento_us_ton), staging.fn_num(n.fechamento_us_saca_60_kg)),
       n._arquivo
FROM raw.noticias_agricolas n;

-- ================================================================== CÂMBIO E INFLAÇÃO
CREATE OR REPLACE VIEW staging.cambio_dolar AS
SELECT staging.fn_data(data) AS data, staging.fn_num(valor) AS dolar_brl
FROM raw.cotacao_dolar WHERE staging.fn_num(valor) IS NOT NULL;

CREATE OR REPLACE VIEW staging.inflacao AS
SELECT staging.fn_data(data) AS mes, 'IPCA'::text AS indice,
       staging.fn_num(variacao_em_pct) AS variacao_mes_pct, staging.fn_num(variacao_no_ano) AS acumulado_ano_pct,
       staging.fn_num(acumulado_12_meses) AS acumulado_12m_pct
FROM raw.ipca
UNION ALL
SELECT staging.fn_data(data), 'IPCA Alimentos', NULL, NULL, staging.fn_num(valor) FROM raw.inflacao_alimentos
UNION ALL
SELECT staging.fn_data(data), 'Inflação Mensal', staging.fn_num(inflacao_mensal), NULL, NULL FROM raw.inflacao_mensal;

-- ================================================================== COMÉRCIO EXTERIOR (Comex Stat)
-- Importação pela base bruta do MDIC (coleta/comex/baixar_importacao_mdic.py): entra SÓ nos meses que
-- não vieram do Comex Stat, no mesmo formato da raw.comex_importacao. Cada NCM vai para a(s) categoria(s)
-- em que já aparecia nos arquivos do Comex Stat (assim os filtros e somas continuam iguais aos meses vizinhos).
CREATE TABLE IF NOT EXISTS raw.comex_importacao_mdic (
    ano int, mes int, co_ncm text, no_ncm text,
    co_isic text, no_isic text, co_cgce text, no_cgce text, co_cuci text, no_cuci text,
    no_pais text, no_uf text, no_via text, no_urf text,
    kg_liquido numeric, vl_fob numeric, vl_frete numeric, vl_seguro numeric,
    _arquivo text, _carregado_em timestamptz DEFAULT now());

CREATE OR REPLACE VIEW staging.importacao_mdic_complemento AS
WITH meses_cs AS (
    SELECT DISTINCT ano::int AS ano, left(mes, 2)::int AS mes
    FROM raw.comex_importacao WHERE mes ~ '^\d{2}\.' AND ano ~ '^\d{4}$'
), cat AS (   -- categoria (pasta do download) de cada NCM
    SELECT DISTINCT lpad(codigo_ncm, 8, '0') AS ncm, categoria FROM raw.comex_importacao WHERE codigo_ncm ~ '^\d+$'
    UNION
    SELECT lpad(d.cod, 8, '0'),
           CASE WHEN d.classificacao = 'BOVINO' THEN 'Bovino' WHEN d.classificacao = 'SUÍNO' THEN 'Suíno'
                WHEN d.classificacao IN ('FRANGO', 'PATO', 'PERU') THEN 'Frango' ELSE 'graos' END
    FROM raw.dim_classificacao_comex d
    WHERE d.cod ~ '^\d+$'
      AND NOT EXISTS (SELECT 1 FROM raw.comex_importacao i WHERE lpad(i.codigo_ncm, 8, '0') = lpad(d.cod, 8, '0'))
)
SELECT lpad(m.mes::text, 2, '0') || '. ' ||
         (ARRAY['Janeiro','Fevereiro','Março','Abril','Maio','Junho','Julho','Agosto','Setembro','Outubro','Novembro','Dezembro'])[m.mes] AS mes,
       m.co_isic AS codigo_isic_classe, m.no_isic AS descricao_isic_classe,
       m.co_cgce AS codigo_cgce_nivel_3, m.no_cgce AS descricao_cgce_nivel_3,
       m.co_cuci AS codigo_cuci_item, m.no_cuci AS descricao_cuci_item,
       m.no_pais AS paises, m.no_uf AS uf_do_produto, m.no_via AS via,
       CASE WHEN m.no_urf LIKE '% - %' THEN m.no_urf ELSE '0000000 - ' || m.no_urf END AS urf,
       m.co_ncm AS codigo_ncm, m.no_ncm AS descricao_ncm,
       m.vl_fob::text AS valor_us_fob, m.vl_frete::text AS us_frete, m.vl_seguro::text AS us_seguro,
       (coalesce(m.vl_fob, 0) + coalesce(m.vl_frete, 0) + coalesce(m.vl_seguro, 0))::text AS valor_us_cif,
       m.kg_liquido::text AS quilograma_liquido, m.ano::text AS ano, c.categoria, m._arquivo
FROM raw.comex_importacao_mdic m
JOIN cat c ON c.ncm = m.co_ncm
WHERE NOT EXISTS (SELECT 1 FROM meses_cs x WHERE x.ano = m.ano AND x.mes = m.mes);

CREATE OR REPLACE VIEW staging.comex AS
SELECT fluxo,
       make_date(ano::int, left(mes, 2)::int, 1)    AS mes,
       categoria,
       lpad(codigo_ncm, 8, '0')                     AS ncm,
       descricao_ncm,
       paises                                        AS pais,
       uf_do_produto                                 AS estado_produtor,
       (SELECT u.uf FROM staging.dim_uf u WHERE u.estado = uf_do_produto) AS uf,
       via, urf,
       descricao_isic_classe AS isic_classe, descricao_cgce_nivel_3 AS cgce_nivel3, descricao_cuci_item AS cuci_item,
       staging.fn_num(valor_us_fob)                  AS valor_fob_usd,
       staging.fn_num(quilograma_liquido)            AS kg_liquido,
       _arquivo
FROM (SELECT 'Exportação'::text AS fluxo, mes, codigo_isic_classe, descricao_isic_classe, codigo_cgce_nivel_3,
             descricao_cgce_nivel_3, codigo_cuci_item, descricao_cuci_item, paises, uf_do_produto, via, urf,
             codigo_ncm, descricao_ncm, valor_us_fob, quilograma_liquido, ano, categoria, _arquivo
      FROM raw.comex_exportacao
      UNION ALL
      SELECT 'Importação', mes, codigo_isic_classe, descricao_isic_classe, codigo_cgce_nivel_3,
             descricao_cgce_nivel_3, codigo_cuci_item, descricao_cuci_item, paises, uf_do_produto, via, urf,
             codigo_ncm, descricao_ncm, valor_us_fob, quilograma_liquido, ano, categoria, _arquivo
      FROM raw.comex_importacao
      UNION ALL
      SELECT 'Importação', mes, codigo_isic_classe, descricao_isic_classe, codigo_cgce_nivel_3,
             descricao_cgce_nivel_3, codigo_cuci_item, descricao_cuci_item, paises, uf_do_produto, via, urf,
             codigo_ncm, descricao_ncm, valor_us_fob, quilograma_liquido, ano, categoria, _arquivo
      FROM staging.importacao_mdic_complemento) x
WHERE mes ~ '^\d{2}\.' AND ano ~ '^\d{4}$';

CREATE OR REPLACE VIEW staging.dim_ncm AS
SELECT DISTINCT ON (lpad(cod, 8, '0')) lpad(cod, 8, '0') AS ncm, ncm AS descricao, classificacao, subclassificacao, fonte
FROM raw.dim_classificacao_comex WHERE cod ~ '^\d+$'
ORDER BY lpad(cod, 8, '0');

-- Balança comercial semanal (MDIC) — exportação por produto, acumulado do mês até a semana
CREATE OR REPLACE VIEW staging.balanca_semanal AS
SELECT b.referencia,
       staging.fn_num(b.semana)::int                                          AS semana,
       staging.fn_data(b.periodo_atual)                                       AS mes,
       LEAST(make_date(extract(year FROM staging.fn_data(b.periodo_atual))::int,
                       extract(month FROM staging.fn_data(b.periodo_atual))::int, 1)
             + ((staging.fn_num(b.semana)::int - 1) * 7),
             (date_trunc('month', staging.fn_data(b.periodo_atual)) + interval '1 month - 1 day')::date) AS data_coleta,
       b.secao, b.nivel, btrim(b.descricao)                                   AS descricao,
       staging.fn_num(b.valor_usd_mil_atual)        AS valor_usd_mil,
       staging.fn_num(b.valor_usd_mil_anterior)     AS valor_usd_mil_ano_anterior,
       staging.fn_num(b.toneladas_atual)            AS toneladas,
       staging.fn_num(b.toneladas_anterior)         AS toneladas_ano_anterior,
       staging.fn_num(b.toneladas_media_diaria_atual)    AS toneladas_media_diaria,
       staging.fn_num(b.toneladas_media_diaria_anterior) AS toneladas_media_diaria_ano_anterior,
       staging.fn_num(b.preco_usd_ton_atual)        AS preco_usd_t,
       staging.fn_num(b.preco_usd_ton_anterior)     AS preco_usd_t_ano_anterior,
       b._arquivo
FROM raw.balanca_exportacao b;

-- ================================================================== ABATES
-- MAPA/SIGSIF: animais abatidos sob inspeção federal, por mês, UF e espécie
CREATE OR REPLACE VIEW staging.abates_mapa AS
SELECT staging.fn_data(mes_ano) AS mes, btrim(uf) AS uf, btrim(especie_animal) AS especie,
       staging.fn_num(quantidade_de_animais) AS animais
FROM raw.abates_mapa
WHERE staging.fn_data(mes_ano) IS NOT NULL;

-- IBGE (Pesquisa Trimestral do Abate). "Numero Mês" é o mês dentro do trimestre (1º, 2º, 3º).
CREATE OR REPLACE FUNCTION staging.fn_mes_ibge(ano text, tri text, n text) RETURNS date
LANGUAGE sql IMMUTABLE AS $$
    SELECT make_date(staging.fn_num(ano)::int,
                     (staging.fn_num(regexp_replace(tri, '\D', '', 'g'))::int - 1) * 3
                     + staging.fn_num(regexp_replace(n, '\D', '', 'g'))::int, 1)
$$;

CREATE OR REPLACE VIEW staging.abates_ibge AS
SELECT 'Animais abatidos'::text AS medida, 'cabeças'::text AS unidade,
       staging.fn_mes_ibge(ano, trimestre, numero_mes) AS mes, (SELECT uf FROM staging.dim_uf WHERE estado = a.estado) AS uf,
       estado, escopo AS inspecao, classificacao, produto, staging.fn_num(valor) AS valor
FROM raw.ibge_abates_uf a
UNION ALL
SELECT 'Peso das carcaças', 'kg', staging.fn_mes_ibge(ano, trimestre, numero_mes),
       (SELECT uf FROM staging.dim_uf WHERE estado = p.estado), estado, escopo, classificacao, produto, staging.fn_num(valor)
FROM raw.ibge_peso_carcaca_uf p
UNION ALL
SELECT 'Informantes', 'estabelecimentos', staging.fn_mes_ibge(ano, trimestre, numero_mes),
       (SELECT uf FROM staging.dim_uf WHERE estado = i.estado), estado, escopo, classificacao, produto, staging.fn_num(valor)
FROM raw.ibge_informantes i;

-- Brasil (total de todas as inspeções), como no BI
CREATE OR REPLACE VIEW staging.abates_ibge_brasil AS
SELECT staging.fn_mes_ibge(a.ano, a.trimestre, a.numero_mes) AS mes, a.classificacao, a.produto,
       staging.fn_num(a.valor) AS animais_abatidos, staging.fn_num(p.valor) AS peso_carcacas_kg
FROM raw.ibge_abates_brasil a
LEFT JOIN raw.ibge_peso_carcaca_brasil p
       ON p.ano = a.ano AND p.trimestre = a.trimestre AND p.numero_mes = a.numero_mes AND p.classificacao = a.classificacao;

-- ================================================================== PRODUÇÃO
CREATE OR REPLACE VIEW staging.producao_mapa AS
SELECT staging.fn_data(m.mes_ano) AS mes, btrim(m.uf) AS uf, m.area_do_produto AS area, m.categoria_do_produto AS categoria,
       btrim(m.produto) AS produto, d.classificacao, m.un_medida AS unidade, staging.fn_num(m.total_produzido) AS quantidade
FROM raw.producao_mapa m
LEFT JOIN raw.dim_classificacao_producao d ON d.produto = btrim(m.produto)
WHERE staging.fn_data(m.mes_ano) IS NOT NULL;

CREATE OR REPLACE VIEW staging.producao_brasil AS
SELECT make_date(staging.fn_num(ano)::int, staging.fn_mes(mes), 1) AS mes, produto, btrim(estado_uf) AS uf,
       staging.fn_num(quantidade_produzida_ton) AS toneladas, staging.fn_num(valor_de_producao_r) AS valor_producao_brl,
       staging.fn_num(pct_participacao_dos_estados) AS participacao_pct
FROM raw.producao_brasil
WHERE staging.fn_mes(mes) IS NOT NULL AND staging.fn_num(ano) IS NOT NULL;

-- ================================================================== PROJEÇÕES (planilhas de projeção futura)
CREATE OR REPLACE VIEW staging.projecoes AS
-- (na planilha de preços o mês vem só pelo nome; o ano é o da data de captura)
SELECT 'Preço'::text AS tipo, staging.fn_data(data_captura) AS data_captura,
       make_date(extract(year FROM staging.fn_data(data_captura))::int, staging.fn_mes(mes), 1) AS mes,
       produto, classificacao, subclassificacao, uf, staging.fn_num(preco) AS valor, fonte
FROM raw.projecao_precos
UNION ALL
SELECT t.tipo, staging.fn_data(t.data_captura),
       coalesce(staging.fn_data(t.mes), make_date(staging.fn_num(t.ano)::int, coalesce(staging.fn_mes(t.mes), staging.fn_num(t.mes)::int), 1)),
       t.produto, t.classificacao, t.subclassificacao, NULL, staging.fn_num(t.volume), t.fonte
FROM (SELECT 'Produção' AS tipo, data_captura, ano, mes, produto, classificacao, subclassificacao, volume, fonte FROM raw.projecao_producao
      UNION ALL SELECT 'Exportação', data_captura, ano, mes, produto, classificacao, subclassificacao, volume, fonte FROM raw.projecao_exportacao
      UNION ALL SELECT 'Importação', data_captura, ano, mes, produto, classificacao, subclassificacao, volume, fonte FROM raw.projecao_importacao
      UNION ALL SELECT 'Disponibilidade Interna', data_captura, ano, mes, produto, classificacao, subclassificacao, volume, fonte FROM raw.projecao_disp_interna) t;

-- Conferência rápida:
-- SELECT fonte, produto, unidade, count(*), min(data), max(data), round(avg(valor_brl),2) FROM staging.cotacoes GROUP BY 1,2,3 ORDER BY 1,2;
