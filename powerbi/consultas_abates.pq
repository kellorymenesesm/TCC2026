// =====================================================================================
// Consultas novas para as tabelas de ABATE do "Indicadores Mercado.pbix"
//
// Como usar (Power BI Desktop > Transformar dados):
//   1. Página Inicial > Gerenciar Parâmetros > Novo parâmetro
//        Nome: PastaTCC   Tipo: Texto
//        Valor atual: C:\caminho\para\TCC_2026\Tendencia de Mercado
//   2. Para cada tabela abaixo: clique nela > Página Inicial > Editor Avançado >
//      apague tudo e cole o bloco "let ... in ..." correspondente > Concluído.
//   3. Fechar e Aplicar.
//
// As colunas, nomes e tipos são os mesmos de antes, então medidas, colunas calculadas
// (Chave, Data, Classificação Mercado...) e relacionamentos continuam funcionando.
// As consultas auxiliares antigas (AuxSuinoAbate, refIBGESuino, AuxVacasAbate...) deixam de ser
// usadas e podem ser excluídas depois que tudo atualizar.
// Os arquivos são gerados por Pipeline\coleta\ibge\abates_ibge.py.
// =====================================================================================


// ---------- fAbatesIBGE_UF ----------
let
    Fonte = Excel.Workbook(File.Contents(PastaTCC & "\IBGE\fAbatesIBGE_UF.xlsx"), null, true),
    Dados = Table.PromoteHeaders(Fonte{[Item = "Dados", Kind = "Sheet"]}[Data], [PromoteAllScalars = true]),
    Tipos = Table.TransformColumnTypes(Dados, {
        {"Estado", type text}, {"Escopo", type text}, {"Valor", type number}, {"Trimestre", type text},
        {"Ano", type text}, {"Numero Mês", type text}, {"Classificação", type text},
        {"SubClassificação", type text}, {"Produto", type text}, {"Tipo de Fonte", type text},
        {"Fonte", type text}, {"Natureza", type text}, {"Segmento", type text}})
in
    Tipos


// ---------- fPesoCarcacaIBGE_UF ----------
let
    Fonte = Excel.Workbook(File.Contents(PastaTCC & "\IBGE\fPesoCarcacaIBGE_UF.xlsx"), null, true),
    Dados = Table.PromoteHeaders(Fonte{[Item = "Dados", Kind = "Sheet"]}[Data], [PromoteAllScalars = true]),
    Tipos = Table.TransformColumnTypes(Dados, {
        {"Estado", type text}, {"Escopo", type text}, {"Valor", type number}, {"Trimestre", type text},
        {"Ano", type text}, {"Numero Mês", type text}, {"Classificação", type text},
        {"SubClassificação", type text}, {"Produto", type text}, {"Tipo de Fonte", type text},
        {"Fonte", type text}, {"Natureza", type text}, {"Segmento", type text}})
in
    Tipos


// ---------- fInformantesIBGE ----------
let
    Fonte = Excel.Workbook(File.Contents(PastaTCC & "\IBGE\fInformantesIBGE.xlsx"), null, true),
    Dados = Table.PromoteHeaders(Fonte{[Item = "Dados", Kind = "Sheet"]}[Data], [PromoteAllScalars = true]),
    Tipos = Table.TransformColumnTypes(Dados, {
        {"Estado", type text}, {"Escopo", type text}, {"Valor", type number}, {"Trimestre", type text},
        {"Ano", type text}, {"Numero Mês", type text}, {"Classificação", type text},
        {"SubClassificação", type text}, {"Produto", type text}, {"Tipo de Fonte", type text},
        {"Natureza", type text}, {"Segmento", type text}, {"Fonte", type text}})
in
    Tipos


// ---------- fAbatesIBGEporCateg ----------
let
    Fonte = Excel.Workbook(File.Contents(PastaTCC & "\IBGE\fAbatesIBGEporCateg.xlsx"), null, true),
    Dados = Table.PromoteHeaders(Fonte{[Item = "Dados", Kind = "Sheet"]}[Data], [PromoteAllScalars = true]),
    Tipos = Table.TransformColumnTypes(Dados, {
        {"Trimestre", type text}, {"Ano", type text}, {"Numero Mês", type text}, {"sub_classif", type text},
        {"Estado", type text}, {"Valor", type number}, {"Escopo", type text}, {"Classificação", type text},
        {"SubClassificação", type text}, {"Produto", type text}, {"Tipo de Fonte", type text},
        {"Fonte", type text}, {"Natureza", type text}, {"Segmento", type text}})
in
    Tipos


// ---------- fAbastesGeralIBGE(Prévia) ----------
// (agora vem da tabela final do IBGE, não da prévia; começa no 4º tri/2018 como antes)
let
    Fonte = Excel.Workbook(File.Contents(PastaTCC & "\IBGE\fAbatesGeralIBGE.xlsx"), null, true),
    Dados = Table.PromoteHeaders(Fonte{[Item = "Dados", Kind = "Sheet"]}[Data], [PromoteAllScalars = true]),
    Tipos = Table.TransformColumnTypes(Dados, {
        {"Valor", type number}, {"Numero Mês", type text}, {"Ano", type text}, {"Trimestre", type text},
        {"Classificação", type text}, {"SubClassificação", type text}, {"Produto", type text},
        {"Tipo de Fonte", type text}, {"Fonte", type text}, {"Natureza", type text}, {"Segmento", type text}})
in
    Tipos


// ---------- fPesoGeralCarcacaIBGE ----------
let
    Fonte = Excel.Workbook(File.Contents(PastaTCC & "\IBGE\fPesoGeralCarcacaIBGE.xlsx"), null, true),
    Dados = Table.PromoteHeaders(Fonte{[Item = "Dados", Kind = "Sheet"]}[Data], [PromoteAllScalars = true]),
    Tipos = Table.TransformColumnTypes(Dados, {
        {"Valor", type number}, {"Numero Mês", type text}, {"Ano", type text}, {"Trimestre", type text},
        {"Classificação", type text}})
in
    Tipos


// ---------- fAPI_IBGE_Abate_UF ----------  (antes vinha do SQL Server da empresa)
let
    Fonte = Excel.Workbook(File.Contents(PastaTCC & "\IBGE\fAPI_IBGE_Abate_UF.xlsx"), null, true),
    Dados = Table.PromoteHeaders(Fonte{[Item = "Dados", Kind = "Sheet"]}[Data], [PromoteAllScalars = true]),
    Tipos = Table.TransformColumnTypes(Dados, {
        {"Estado", type text}, {"Escopo", type text}, {"Valor_Cabecas", Int64.Type},
        {"Valor_Peso_Carcaca", Int64.Type}, {"Trimestre", type text}, {"Ano", Int64.Type},
        {"Numero Mês", Int64.Type}, {"Classificação", type text}, {"Chave", Int64.Type},
        {"Classificação Mercado", type text}, {"Data", type date}, {"Caracteres_Unicode", Int64.Type},
        {"Caracteres_UnicodeMês", Int64.Type}, {"SubClassificação", type text}, {"Produto", type text},
        {"Tipo de Fonte", type text}, {"Fonte", type text}, {"Natureza", type text},
        {"Segmento", type text}, {"Nº Trimestre", type text}})
in
    Tipos


// ---------- fAbatesMAPA_SIF ----------
// Só troque a PRIMEIRA linha (Fonte = ...) da consulta atual por esta; o resto fica igual:
//     Fonte = Folder.Files(PastaTCC & "\Noticias Agricolas\Abates MAPA"),
