# --- ajustado para rodar na máquina local (TCC_2026) ---------------------------
# Original em TCC_2026\Automação. Só mudou onde os arquivos são salvos
# (antes: pastas de rede da empresa) e, no CEPEA, a versão fixa do Chrome.
import os as _os
TM_PASTA = _os.environ.get("TM_PASTA") or _os.path.join(
    _os.path.dirname(_os.path.abspath(__file__)), "..", "..", "..", "Tendencia de Mercado")
TM_PASTA = _os.path.normpath(TM_PASTA)
_cv = _os.environ.get("CHROME_VERSAO", "").strip()
CHROME_VERSAO = int(_cv) if _cv.isdigit() else None  # None = detecta a versão instalada
# ------------------------------------------------------------------------------

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
import time
import os
import shutil

# Função para rolar até o elemento antes de clicar (scroll normal)
def scroll_to_element(driver, element):
    driver.execute_script("arguments[0].scrollIntoView(true);", element)
    time.sleep(0.5)

# Função para esperar até que o arquivo esteja liberado para uso
def esperar_liberacao_arquivo(path, timeout=120):
    inicio = time.time()
    while True:
        try:
            with open(path, 'a'):
                break
        except PermissionError:
            if (time.time() - inicio) > timeout:
                raise TimeoutError(f"O arquivo {path} ficou bloqueado por mais de {timeout}s")
            time.sleep(1)

# Configurar opções do Chrome para salvar diretamente no diretório desejado
destino = _os.path.join(TM_PASTA, r"Exportação\Frango")
_os.makedirs(destino, exist_ok=True)
options = webdriver.ChromeOptions()
options.add_experimental_option("prefs", {
    "download.default_directory": destino,
    "download.prompt_for_download": False,
    "download.directory_upgrade": True,
    "safebrowsing.enabled": True
})

# Inicializar o driver
driver = webdriver.Chrome(options=options)
driver.maximize_window()
driver.get("https://comexstat.mdic.gov.br/pt/geral")

# Lista de NCMs (Frango)
ncms = [
    "01051110","01051190","01063900","15019000","16021000","16023210","16023220","16023230","16023290",
    "02071100","02071200","02071400","02076000","21042000","21069090","02109911","02071210","02071220",
    "02071300","02109919","02071429","02071419","16023200","16023900","02072400","02072500","02072600",
    "02072700","16023100","02074100","02074300","02074400","02075100","02075200","02075300","02075400",
    "02075500","02074200","02074500","02073500","02073400","02073200","02073300","02073600","02071411",
    "02071412","02071413","02071421","02071422","02071423","02071424","02071431","02071432","02071433",
    "02071434","02071439","21061000","02109900","21069030"
]

# Lista de detalhamentos
detalhamentos = ["ISIC Classe", "CGCE Nível", "CUCI Item", "País", "UF do Produto", "Via", "URF", "NCM"]

download_concluido = False
arquivo_baixado = None

try:
    wait = WebDriverWait(driver, 20)

    # Marcar detalhar por mês
    month_checkbox = wait.until(EC.element_to_be_clickable((By.XPATH,
        "//div[contains(@class, 'ui-chkbox-box')]")))
    month_checkbox.click()

    # Filtro NCM
    ncm_filter = wait.until(EC.element_to_be_clickable((By.XPATH,
        "//div[contains(@class, 'selectize-input')]/input[@placeholder='Selecione os filtros da consulta']")))
    ncm_filter.click()
    ncm_filter.send_keys("NCM")
    time.sleep(1)
    ncm_filter.send_keys(Keys.ENTER)

    # Aguardar campo de entrada NCM
    ncm_input_container = wait.until(EC.element_to_be_clickable((By.XPATH, "//div[contains(@class, 'selectize-input')]")))
    ncm_input_container.click()
    time.sleep(0.5)
    ncm_input = wait.until(EC.element_to_be_clickable((By.XPATH, 
        "//div[contains(@class, 'selectize-input')]/input[@placeholder='Digite o código ou descrição da NCM']")))

    for i, ncm in enumerate(ncms):
        if i > 0:
            ncm_input.clear()
        ncm_input.send_keys(ncm)
        time.sleep(0.5)
        ncm_input.send_keys(Keys.ENTER)
        time.sleep(1)
        print(f"NCM {ncm} inserido com sucesso")

    # Inserindo detalhamentos
    detailing_input = wait.until(EC.presence_of_element_located((By.XPATH,
        "//div[contains(@class, 'selectize-input')]/input[@placeholder='Selecione as colunas que serão exibidas no resultado']")))
    scroll_to_element(driver, detailing_input)
    driver.execute_script("arguments[0].click();", detailing_input)
    detailing_input.clear()
    detailing_input.send_keys(Keys.CONTROL + "a")
    detailing_input.send_keys(Keys.DELETE)
    time.sleep(0.5)
    for detalhamento in detalhamentos:
        detailing_input.send_keys(detalhamento)
        time.sleep(0.5)
        detailing_input.send_keys(Keys.ENTER)
        time.sleep(1)

    # Selecionar Quilograma Líquido
    quilograma_liquido = wait.until(EC.presence_of_element_located((By.XPATH,
        "//label[contains(@class, 'ui-chkbox-label') and text()='Quilograma Liquido']")))
    scroll_to_element(driver, quilograma_liquido)
    driver.execute_script("arguments[0].click();", quilograma_liquido)

    # Botão Consultar com clique seguro
    consultar_button = wait.until(EC.element_to_be_clickable((By.ID, "btnConsultar")))
    driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", consultar_button)
    time.sleep(0.5)
    driver.execute_script("arguments[0].click();", consultar_button)
    print("Consulta enviada!")

    time.sleep(3)  # Aguarda carregamento inicial

    arquivos_antes = set(os.listdir(destino))

    # Botão de exportar Excel com clique seguro
    excel_button = wait.until(EC.presence_of_element_located((By.XPATH,
        "//i[contains(@class, 'fa-file-excel-o')]")))
    driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", excel_button)
    time.sleep(0.5)
    driver.execute_script("arguments[0].click();", excel_button)
    print("Exportação iniciada!")

    # Monitorar até download terminar
    print("Aguardando download...")
    max_wait_time = 120
    elapsed_time = 0
    while elapsed_time < max_wait_time and not download_concluido:
        time.sleep(1)
        elapsed_time += 1
        arquivos_atuais = set(os.listdir(destino))
        arquivos_temp = [f for f in arquivos_atuais if f.endswith(('.part', '.crdownload', '.tmp'))]
        novos_arquivos = arquivos_atuais - arquivos_antes
        if novos_arquivos and not arquivos_temp:
            arquivo_baixado = list(novos_arquivos)[0]
            download_concluido = True
            print(f"Download detectado: {arquivo_baixado}")

    if not download_concluido:
        print("Tempo limite de download excedido!")
    else:
        caminho_original = os.path.join(destino, arquivo_baixado)
        esperar_liberacao_arquivo(caminho_original)  # Garante que o arquivo foi liberado
        novo_nome = "H_EXPORTACAO_GERAL_2026.xlsx"
        caminho_novo = os.path.join(destino, novo_nome)
        if os.path.exists(caminho_novo):
            os.remove(caminho_novo)
        shutil.move(caminho_original, caminho_novo)
        print(f"Arquivo renomeado e salvo em: {caminho_novo}")

    print("Automação concluída com sucesso!")

except Exception as e:
    print(f"Erro durante a automação: {e}")

finally:
    driver.quit()
