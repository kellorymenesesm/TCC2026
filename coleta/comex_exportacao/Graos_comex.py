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

# Função para esperar até que o arquivo esteja liberado pelo Chrome
def esperar_liberacao_arquivo(path, timeout=120):
    inicio = time.time()
    while True:
        try:
            with open(path, 'a'):
                break
        except PermissionError:
            if (time.time() - inicio) > timeout:
                raise TimeoutError(f"Arquivo {path} bloqueado por mais de {timeout}s")
            time.sleep(1)

# Função de scroll (true = topo, center=True = centraliza)
def scroll_to_element(driver, element, center=False):
    if center:
        driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", element)
    else:
        driver.execute_script("arguments[0].scrollIntoView(true);", element)
    time.sleep(0.5)

# Configurar opções do Chrome para salvar diretamente no diretório desejado
destino = _os.path.join(TM_PASTA, r"Exportação\Grãos")
_os.makedirs(destino, exist_ok=True)
options = webdriver.ChromeOptions()
options.add_experimental_option("prefs", {
    "download.default_directory": destino,
    "download.prompt_for_download": False,
    "download.directory_upgrade": True,
    "safebrowsing.enabled": True
})

# Inicializar o driver com as opções configuradas
driver = webdriver.Chrome(options=options)
driver.maximize_window()
driver.get("https://comexstat.mdic.gov.br/pt/geral")

# Lista de NCMs
ncms = [
    "10019900","10051000","10059010","10059090","10071000","10081090","10089090","11010010","11010020","11022000",
    "11029000","11031100","11031300","11032000","12011000","12019000",
    "12081000","23011010","23011090","23012010","23021000","23023010","23024000","23025000","23040010","23040090",
    "23063010","23064100","23069090","23091000","23099010","23099020","23099030","23099090"
]

# Lista de detalhamentos
detalhamentos = ["ISIC Classe", "CGCE Nível", "CUCI Item", "País", "UF do Produto", "Via", "URF", "NCM"]

download_concluido = False
arquivo_baixado = None

try:
    wait = WebDriverWait(driver, 20)

    # Marcar a caixa para detalhar por mês
    month_checkbox = wait.until(EC.element_to_be_clickable((By.XPATH,
        "//div[contains(@class, 'ui-chkbox-box')]")))
    month_checkbox.click()

    # Clicar no seletor de filtro NCM
    ncm_filter = wait.until(EC.element_to_be_clickable((By.XPATH,
        "//div[contains(@class, 'selectize-input')]/input[@placeholder='Selecione os filtros da consulta']")))
    ncm_filter.click()
    ncm_filter.send_keys("NCM")
    time.sleep(1)
    ncm_filter.send_keys(Keys.ENTER)

    # Aguardar e focar no campo de entrada de NCM
    ncm_input_container = wait.until(EC.element_to_be_clickable((By.XPATH,
        "//div[contains(@class, 'selectize-input')]")))
    ncm_input_container.click()
    time.sleep(0.5)
    
    ncm_input = wait.until(EC.element_to_be_clickable((By.XPATH, 
        "//div[contains(@class, 'selectize-input')]/input[@placeholder='Digite o código ou descrição da NCM']")))

    # Inserir todos os NCMs
    for i, ncm in enumerate(ncms):
        if i > 0:
            ncm_input.clear()
        ncm_input.send_keys(ncm)
        time.sleep(0.5)
        ncm_input.send_keys(Keys.ENTER)
        time.sleep(1)
        print(f"NCM {ncm} inserido com sucesso")

    # Inserir detalhamentos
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
    print("Detalhamentos inseridos com sucesso!")

    # Ativar Quilograma Líquido
    quilograma_liquido = wait.until(EC.presence_of_element_located((By.XPATH,
        "//label[contains(@class, 'ui-chkbox-label') and text()='Quilograma Liquido']")))
    scroll_to_element(driver, quilograma_liquido)
    driver.execute_script("arguments[0].click();", quilograma_liquido)
    print("Opção 'Quilograma Líquido' ativada com sucesso!")

    # Botão Consultar - clique seguro
    consultar_button = wait.until(EC.element_to_be_clickable((By.ID, "btnConsultar")))
    scroll_to_element(driver, consultar_button, center=True)
    driver.execute_script("arguments[0].click();", consultar_button)
    print("Consulta enviada!")

    time.sleep(3)  # aguardar carregamento inicial

    arquivos_antes = set(os.listdir(destino))

    # Botão Excel - clique seguro
    excel_button = wait.until(EC.presence_of_element_located((By.XPATH,
        "//i[contains(@class, 'fa-file-excel-o')]")))
    scroll_to_element(driver, excel_button, center=True)
    driver.execute_script("arguments[0].click();", excel_button)
    print("Exportação iniciada!")

    # Aguardar download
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
        # Garantir que o arquivo foi liberado pelo Chrome
        caminho_original = os.path.join(destino, arquivo_baixado)
        esperar_liberacao_arquivo(caminho_original)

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