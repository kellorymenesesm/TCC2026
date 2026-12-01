# Aplica a limpeza do Indicadores Mercado (.pbip) e organiza a pasta EXP_Balanca.
# FECHE o Power BI antes de rodar. Uso: powershell -ExecutionPolicy Bypass -File aplicar_limpeza.ps1
$ErrorActionPreference = "Stop"
$proj = "C:\caminho\para\TCC_2026\Indicadores Mercado"
if (Get-Process PBIDesktop -ErrorAction SilentlyContinue) { Write-Host "Feche o Power BI Desktop e rode de novo." -ForegroundColor Yellow; exit 1 }
$apagar = @(
    "Indicadores Mercado.SemanticModel\definition\tables\Template_Noticias_DBO.tmdl",
    "Indicadores Mercado.SemanticModel\definition\tables\dFornecedores.tmdl",
    "Indicadores Mercado.SemanticModel\definition\tables\dMateriais.tmdl",
    "Indicadores Mercado.SemanticModel\definition\tables\fAPI_Embrapa_Suino_Aves.tmdl",
    "Indicadores Mercado.SemanticModel\definition\tables\fAPI_IBGE_RebanhoTotal.tmdl",
    "Indicadores Mercado.SemanticModel\definition\tables\fComp_Precos.tmdl",
    "Indicadores Mercado.SemanticModel\definition\tables\fPedidos.tmdl",
    "Indicadores Mercado.SemanticModel\definition\tables\fRebanho_bovino(ABIEC).tmdl",
    "Indicadores Mercado.SemanticModel\definition\tables\LocalDateTable_d95a4e3d-e2d6-4bd4-836c-91b669e621ad.tmdl",
    "Indicadores Mercado.SemanticModel\definition\tables\LocalDateTable_de3812f3-16b3-4c94-b980-54da9d971c83.tmdl",
    "Indicadores Mercado.SemanticModel\definition\tables\LocalDateTable_28392028-38ce-4368-b482-fedc60698415.tmdl",
    "Indicadores Mercado.SemanticModel\definition\tables\LocalDateTable_6233480e-67f8-4a2e-828f-b1ded6a4dcec.tmdl",
    "Indicadores Mercado.SemanticModel\definition\tables\dAno.tmdl",
    "Indicadores Mercado.Report\definition\pages\1d2cbe76e2b957db8b3d\visuals\e617f42963c7ee4e4849",
    "Indicadores Mercado.Report\definition\pages\1d2cbe76e2b957db8b3d\visuals\fb50cc82f62fc384ffe3",
    "Indicadores Mercado.Report\definition\pages\2c9d2fb2b3b8447f3e86\visuals\214068a305664e47b936",
    "Indicadores Mercado.Report\definition\pages\2c9d2fb2b3b8447f3e86\visuals\50660eb6fef77aacfd02",
    "Indicadores Mercado.Report\definition\pages\2c9d2fb2b3b8447f3e86\visuals\e1a7fdbdb3b6c2748b92",
    "Indicadores Mercado.Report\definition\pages\2d29f4c6de9d7c8f5281\visuals\84d9b38d870871adbd59",
    "Indicadores Mercado.Report\definition\pages\2d29f4c6de9d7c8f5281\visuals\8d14f5bea01edf83cd04",
    "Indicadores Mercado.Report\definition\pages\2d29f4c6de9d7c8f5281\visuals\e95266a3153a18630ae7",
    "Indicadores Mercado.Report\definition\pages\2d29f4c6de9d7c8f5281\visuals\eff54dad7497e6ed14fb",
    "Indicadores Mercado.Report\definition\pages\425eab9e0d1dc6e31ae2\visuals\071173e6b581737eada2",
    "Indicadores Mercado.Report\definition\pages\425eab9e0d1dc6e31ae2\visuals\16718e0921464fcb2710",
    "Indicadores Mercado.Report\definition\pages\425eab9e0d1dc6e31ae2\visuals\1ac89e151315b5b58f60",
    "Indicadores Mercado.Report\definition\pages\425eab9e0d1dc6e31ae2\visuals\29774435e98da36b186f",
    "Indicadores Mercado.Report\definition\pages\425eab9e0d1dc6e31ae2\visuals\2fd8b9452bcaf2af3af9",
    "Indicadores Mercado.Report\definition\pages\425eab9e0d1dc6e31ae2\visuals\34c69220b8fe5a9eabd2",
    "Indicadores Mercado.Report\definition\pages\425eab9e0d1dc6e31ae2\visuals\3d6d67c01bb24caccd7d",
    "Indicadores Mercado.Report\definition\pages\425eab9e0d1dc6e31ae2\visuals\49daafd11e431ec0ef18",
    "Indicadores Mercado.Report\definition\pages\425eab9e0d1dc6e31ae2\visuals\76d7b56e3192214effd0",
    "Indicadores Mercado.Report\definition\pages\425eab9e0d1dc6e31ae2\visuals\879c31662181e930f305",
    "Indicadores Mercado.Report\definition\pages\425eab9e0d1dc6e31ae2\visuals\b21395df2f97aaa02377",
    "Indicadores Mercado.Report\definition\pages\425eab9e0d1dc6e31ae2\visuals\c6a0857759df525b22d0",
    "Indicadores Mercado.Report\definition\pages\425eab9e0d1dc6e31ae2\visuals\d37845d6476e4c3f2709",
    "Indicadores Mercado.Report\definition\pages\46ed9e333c95b6b818cb\visuals\606e71856c418001a0a4",
    "Indicadores Mercado.Report\definition\pages\46ed9e333c95b6b818cb\visuals\b0901c4871880756eb84",
    "Indicadores Mercado.Report\definition\pages\5d40b89e4783210468d2\visuals\6e233dd7a91611bfe181",
    "Indicadores Mercado.Report\definition\pages\5d40b89e4783210468d2\visuals\715938a38720546812f5",
    "Indicadores Mercado.Report\definition\pages\83de6cf4fe13bdde660b\visuals\26006e7f9aa39cb02ab9",
    "Indicadores Mercado.Report\definition\pages\83de6cf4fe13bdde660b\visuals\62b1d34e553dd410b773",
    "Indicadores Mercado.Report\definition\pages\921c4e862904d259f210\visuals\0eb6fc6524d002d8729e",
    "Indicadores Mercado.Report\definition\pages\921c4e862904d259f210\visuals\0ee8d39b29e6cc76b377",
    "Indicadores Mercado.Report\definition\pages\921c4e862904d259f210\visuals\10dbd556afda6c451713",
    "Indicadores Mercado.Report\definition\pages\921c4e862904d259f210\visuals\12426d94e49789a9a189",
    "Indicadores Mercado.Report\definition\pages\921c4e862904d259f210\visuals\23f503304147c754f162",
    "Indicadores Mercado.Report\definition\pages\921c4e862904d259f210\visuals\36d77f45e964700eb5e7",
    "Indicadores Mercado.Report\definition\pages\921c4e862904d259f210\visuals\3a8221e06ba185db7a14",
    "Indicadores Mercado.Report\definition\pages\921c4e862904d259f210\visuals\469da06e2c091dfa42a8",
    "Indicadores Mercado.Report\definition\pages\921c4e862904d259f210\visuals\4f033d76e3ce489e1cfd",
    "Indicadores Mercado.Report\definition\pages\921c4e862904d259f210\visuals\653bc27940d003152c32",
    "Indicadores Mercado.Report\definition\pages\921c4e862904d259f210\visuals\7473dc1f617a47f8289a",
    "Indicadores Mercado.Report\definition\pages\921c4e862904d259f210\visuals\88ee98f8a49d92af1405",
    "Indicadores Mercado.Report\definition\pages\921c4e862904d259f210\visuals\93002e67146bd6213e6f",
    "Indicadores Mercado.Report\definition\pages\921c4e862904d259f210\visuals\af35cd92b6676176d2f1",
    "Indicadores Mercado.Report\definition\pages\921c4e862904d259f210\visuals\b2ee6fd78716e6804f1b",
    "Indicadores Mercado.Report\definition\pages\921c4e862904d259f210\visuals\babe0e52c94d287115bc",
    "Indicadores Mercado.Report\definition\pages\921c4e862904d259f210\visuals\bd54d0fe899dd974551b",
    "Indicadores Mercado.Report\definition\pages\921c4e862904d259f210\visuals\d319fe256079b077bcd4",
    "Indicadores Mercado.Report\definition\pages\921c4e862904d259f210\visuals\d96be63328a95e2e706b",
    "Indicadores Mercado.Report\definition\pages\921c4e862904d259f210\visuals\df2959e141d8608248ed",
    "Indicadores Mercado.Report\definition\pages\921c4e862904d259f210\visuals\f74207fba091d50062cb",
    "Indicadores Mercado.Report\definition\pages\b7ecced1061a1e8636dc\visuals\92a58541701e12303011",
    "Indicadores Mercado.Report\definition\pages\db1c41161877021dbc4f\visuals\46320574445c57ec956f",
    "Indicadores Mercado.Report\definition\pages\db1c41161877021dbc4f\visuals\a3ecb6ccdc13b60024b0",
    "Indicadores Mercado.Report\definition\pages\db1c41161877021dbc4f\visuals\e14e5ffb65ef8d7c5aeb",
    "Indicadores Mercado.Report\definition\pages\db1c41161877021dbc4f\visuals\eff2a76cec6bb24c2b1c",
    "Indicadores Mercado.Report\definition\pages\ec7fdc3683924b0a94b3\visuals\05b0fd9cd8356d5d1561"
)
$n = 0
foreach ($p in $apagar) { $c = Join-Path $proj $p; if (Test-Path -LiteralPath $c) { Remove-Item -LiteralPath $c -Recurse -Force; $n++ } }
Write-Host "Power BI: $n itens removidos (tabelas e visuais)." -ForegroundColor Green

# --- Balança: só os "Nº Semana de Mês-Ano.xlsx" ficam em EXP_Balanca (o fExportacao_MDIC lê a pasta inteira)
$bal = "C:\caminho\para\TCC_2026\Tendencia de Mercado\EXP_Balanca"
$out = "C:\caminho\para\TCC_2026\Tendencia de Mercado\EXP_Balanca_Outros"
New-Item -ItemType Directory -Force -Path $out | Out-Null
$m = 0
Get-ChildItem -LiteralPath $bal -Filter *.xlsx | Where-Object { $_.Name -notmatch "^\d+º Semana de " } | ForEach-Object {
    Move-Item -LiteralPath $_.FullName -Destination (Join-Path $out $_.Name) -Force; Write-Host "  movido: $($_.Name)"; $m++ }
Write-Host "Balança: $m arquivo(s) movidos para EXP_Balanca_Outros." -ForegroundColor Green
