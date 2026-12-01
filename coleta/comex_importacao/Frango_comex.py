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
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
import time
import os
import shutil

# Função para rolar até o elemento antes de clicar
def scroll_to_element(driver, element):
    driver.execute_script("arguments[0].scrollIntoView(true);", element)
    time.sleep(0.5) # Pequena pausa após a rolagem

# Configurar opções do Chrome para salvar diretamente no diretório desejado
destino = _os.path.join(TM_PASTA, r"Importação_Comex\Frango")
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
    "01051110","01051190","01063900","15019000","16021000","16023210","16023220","16023230","16023290","02071100","02071200","02071400","02076000","21042000","21069090","02109911",
    "02071210","02071220","02071300","02109919","02071429","02071419","16023200","16023900","02072400","02072500","02072600","02072700","16023100","02074100","02074300","02074400",
    "02075100","02075200","02075300","02075400","02075500","02074200","02074500","02073500","02073400","02073200","02073300","02073600","02071411","02071412","02071413","02071421",
    "02071422","02071423","02071424","02071431","02071432","02071433","02071434","02071439","21061000","02109900","21069030"
]

# Lista de detalhamentos
detalhamentos = [
    "ISIC Classe", "CGCE Nível", "CUCI Item", "País",
    "UF do Produto", "Via", "URF", "NCM"
]

download_concluido = False
arquivo_baixado = None

try:
    # Aguardar carregamento da página
    wait = WebDriverWait(driver, 20)
    
    # Selecionar o radio button "Importação"
    import_label = wait.until(EC.element_to_be_clickable((By.XPATH, "//label[contains(text(), 'Importação')]")))
    import_label.click()
    print("Opção 'Importação' selecionada!")
    time.sleep(1)  # Pequena pausa para garantir que a seleção foi registrada


    

    # Marcar a caixa para detalhar por mês
    month_checkbox = wait.until(EC.element_to_be_clickable((By.XPATH,
    "//div[contains(@class, 'ui-chkbox-box ui-widget ui-corner-all ui-state-default')]")))
    month_checkbox.click()

    # Clicar no seletor de filtro NCM
    ncm_filter = wait.until(EC.element_to_be_clickable((By.XPATH,
    "//div[contains(@class, 'selectize-input')]/input[@placeholder='Selecione os filtros da consulta']")))
    ncm_filter.click()
    ncm_filter.send_keys("NCM")
    time.sleep(1)
    ncm_filter.send_keys(Keys.ENTER)

    # Aguardar o campo de entrada de NCM aparecer
    ncm_input = wait.until(EC.element_to_be_clickable((By.XPATH,
    "//div[contains(@class, 'selectize-input')]/input[@placeholder='Digite o código ou descrição da NCM']")))

    # Clicar explicitamente no container antes de tentar inserir o primeiro NCM
    ncm_input_container = wait.until(EC.element_to_be_clickable((By.XPATH, "//div[contains(@class, 'selectize-input')]")))
    ncm_input_container.click()
    time.sleep(0.5)
    
    # Agora localizar o input dentro do container
    ncm_input = wait.until(EC.element_to_be_clickable((By.XPATH, 
    "//div[contains(@class, 'selectize-input')]/input[@placeholder='Digite o código ou descrição da NCM']")))

    # Inserir cada NCM da lista
    for i, ncm in enumerate(ncms):
        # Se não for o primeiro NCM, limpar o campo
        if i > 0:
            ncm_input.clear()
        
        ncm_input.send_keys(ncm)
        time.sleep(0.5)
        ncm_input.send_keys(Keys.ENTER)
        time.sleep(1)  # Aguardar processamento após cada NCM
        print(f"NCM {ncm} inserido com sucesso")

    # Clicar no elemento de detalhamento usando JavaScript
    detailing_input = wait.until(EC.presence_of_element_located((By.XPATH,
    "//div[contains(@class, 'selectize-input')]/input[@placeholder='Selecione as colunas que serão exibidas no resultado']")))
    scroll_to_element(driver, detailing_input)
    driver.execute_script("arguments[0].click();", detailing_input)

    # Limpar o campo de detalhamento antes de inserir novos valores
    detailing_input.clear()
    detailing_input.send_keys(Keys.CONTROL + "a")
    detailing_input.send_keys(Keys.DELETE)
    time.sleep(0.5) # Pequena pausa para garantir que o campo foi limpo

    # Inserir cada detalhamento e pressionar Enter
    for detalhamento in detalhamentos:
        detailing_input.send_keys(detalhamento)
        time.sleep(0.5) # Pequena pausa para o sistema reconhecer a entrada
        detailing_input.send_keys(Keys.ENTER)
        time.sleep(1) # Pausa para processar cada entrada

    print("Detalhamentos inseridos com sucesso!")

    # Clicar no elemento para ativar Quilograma Líquido
    quilograma_liquido = wait.until(EC.presence_of_element_located((By.XPATH,
    "//label[contains(@class, 'ui-chkbox-label') and text()='Quilograma Liquido']")))
    scroll_to_element(driver, quilograma_liquido)
    driver.execute_script("arguments[0].click();", quilograma_liquido)

    print("Opção 'Quilograma Líquido' ativada com sucesso!")

    # Clicar no botão Consultar
    consultar_button = wait.until(EC.element_to_be_clickable((By.ID, "btnConsultar")))
    # clique via JavaScript: um elemento fixo do topo da página interceptava o clique normal
    driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", consultar_button)
    time.sleep(0.5)
    driver.execute_script("arguments[0].click();", consultar_button)
    print("Botão 'Consultar' clicado com sucesso!")

    # Aguardar 3 segundos para carregamento completo
    print("Aguardando carregamento dos resultados...")
    time.sleep(3)

    # Obter lista de arquivos antes do download
    arquivos_antes = set(os.listdir(destino))

    # Clicar no botão Excel para exportar
    excel_button = wait.until(EC.presence_of_element_located((By.XPATH,
    "//i[contains(@class, 'fa-file-excel-o')]")))
    scroll_to_element(driver, excel_button)
    driver.execute_script("arguments[0].click();", excel_button)
    print("Botão 'Excel' clicado com sucesso!")

    # Aguardar o download começar e terminar
    print("Aguardando download do arquivo Excel...")
    max_wait_time = 40 # segundos (aumentado para garantir que arquivos maiores sejam baixados)
    wait_interval = 1 # segundos
    elapsed_time = 0

    while elapsed_time < max_wait_time and not download_concluido:
        time.sleep(wait_interval)
        elapsed_time += wait_interval

        # Verificar arquivos atuais
        arquivos_atuais = set(os.listdir(destino))

        # Verificar arquivos temporários de download
        arquivos_temp = [f for f in arquivos_atuais if f.endswith('.part') or f.endswith('.crdownload') or f.endswith('.tmp')]

        # Encontrar novos arquivos
        novos_arquivos = arquivos_atuais - arquivos_antes

        # Se houver novos arquivos e não houver arquivos temporários, o download foi concluído
        if novos_arquivos and not arquivos_temp:
            arquivo_baixado = list(novos_arquivos)[0]
            download_concluido = True
            print(f"Download concluído: {arquivo_baixado}")
            break

        print(f"Aguardando... {elapsed_time} segundos decorridos")

    if not download_concluido:
        print("Tempo limite de download excedido!")
    else:
        print(f"Arquivo salvo com sucesso em: {os.path.join(destino, arquivo_baixado)}")

    # Renomear o arquivo após o download
    novo_nome = "H_IMPORTACAO_GERAL_2026.xlsx"
    caminho_original = os.path.join(destino, arquivo_baixado)
    caminho_novo = os.path.join(destino, novo_nome)

    # Verificar se o arquivo de destino já existe e removê-lo se necessário
    if os.path.exists(caminho_novo):
        os.remove(caminho_novo)
        print(f"Arquivo existente removido: {caminho_novo}")

    # Move e sobrescreve automaticamente
    shutil.move(caminho_original, caminho_novo)
    print(f"Arquivo renomeado para: {novo_nome}")

    print("Automação concluída com sucesso!")

except Exception as e:
    print(f"Erro durante a automação: {e}")

finally:
    # fecha sempre (antes ficava aberto em caso de erro e as janelas se acumulavam)
    driver.quit()
