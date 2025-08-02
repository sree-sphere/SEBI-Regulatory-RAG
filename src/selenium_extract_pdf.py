#specific file
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from webdriver_manager.chrome import ChromeDriverManager
from selenium.webdriver.chrome.service import Service
import os
import time
import urllib.parse # To parse URLs and extract filenames

def download_sebi_pdf(url, download_path="SEBI_Downloads", max_download_wait_time=300):
    """
    Opens a SEBI public issue URL, switches to the PDF iframe,
    waits for the PDF viewer elements to be ready,
    clicks the download button, and then waits for the download
    to complete before closing the browser.

    Args:
        url (str): The URL of the SEBI public issue document page.
        download_path (str): The local directory where PDFs will be downloaded.
                             Defaults to "SEBI_Downloads".
                             Will be converted to an absolute path.
        max_download_wait_time (int): Maximum time (in seconds) to wait for the download to complete.
                                      Defaults to 300 seconds (5 minutes).
    """

    # --- Convert download_path to an absolute path ---
    absolute_download_path = os.path.abspath(download_path)

    # Ensure the download directory exists
    if not os.path.exists(absolute_download_path):
        os.makedirs(absolute_download_path)
        print(f"Created download directory: {absolute_download_path}")
    else:
        print(f"Download directory already exists: {absolute_download_path}")

    # Set Chrome options for automatic PDF download
    chrome_options = webdriver.ChromeOptions()
    preferences = {
        "download.default_directory": absolute_download_path,
        "plugins.always_open_pdf_externally": True,
        "download.prompt_for_download": False,
        "download.directory_upgrade": True,
        "safeBrowse.enabled": True,
    }
    chrome_options.add_experimental_option("prefs", preferences)
    chrome_options.add_argument("--window-size=1920,1080")
    chrome_options.add_argument("--headless=new")


    service = Service(ChromeDriverManager().install())
    driver = webdriver.Chrome(service=service, options=chrome_options)
    # service = webdriver.Chrome(options=chrome_options)
    print("WebDriver initialized with download preferences.")

    # Variable to store the expected filename
    expected_filename = None

    try:
        # --- Navigate to the Page ---
        driver.get(url)
        print(f"Navigated to: {url}")

        wait = WebDriverWait(driver, 60) # Increased overall timeout for page elements

        # --- Step 1: Wait for the iframe to be present and switch to it ---
        print("Waiting for the PDF iframe to be present...")
        iframe_element = wait.until(EC.presence_of_element_located((By.XPATH, "//div[@class='cover']/iframe")))

        # Get the src attribute of the iframe to derive the PDF URL
        iframe_src = iframe_element.get_attribute("src")
        # Extract the actual PDF URL from the iframe's src
        # The src is something like: ../../../web/?file=https://www.sebi.gov.in/sebi_data/attachdocs/jun-2024/1718873279257.pdf
        # We need the part after 'file='
        parsed_src = urllib.parse.urlparse(iframe_src)
        query_params = urllib.parse.parse_qs(parsed_src.query)
        pdf_url_in_iframe = query_params.get('file', [None])[0]

        if pdf_url_in_iframe:
            # Extract the filename from the actual PDF URL
            expected_filename = os.path.basename(urllib.parse.urlparse(pdf_url_in_iframe).path)
            print(f"Expected PDF filename: {expected_filename}")
        else:
            print("Could not derive PDF filename from iframe src. Will monitor for any new file.")
            # If filename cannot be derived, we'll monitor for *any* new .pdf file
            # This is less precise but a fallback.

        driver.switch_to.frame(iframe_element)
        print("Switched to the PDF iframe.")

        # --- Step 2: Now that we are inside the iframe, wait for its contents ---
        # 2.1 Wait for the main PDF viewer container within the iframe
        print("Waiting for main PDF viewer container inside iframe...")
        wait.until(EC.presence_of_element_located((By.ID, "viewerContainer")))
        print("PDF viewer container is present inside iframe.")

        # 2.2 Wait for the toolbar to be visible within the iframe
        print("Waiting for toolbar to be visible inside iframe...")
        wait.until(EC.visibility_of_element_located((By.ID, "toolbarContainer")))
        print("Toolbar container is visible inside iframe.")

        # 2.3 Wait for the page number input to become active and show a valid page count.
        print("Waiting for page count to be available (numPages > 0 or 'of 1') inside iframe...")
        wait.until(lambda d: d.find_element(By.ID, "numPages").text.replace("of", "").strip() not in ["0", ""])
        num_pages_text = driver.find_element(By.ID, "numPages").text
        page_number_max = driver.find_element(By.ID, "pageNumber").get_attribute('max')
        print(f"Page count available. Displayed: '{num_pages_text}', Max page attribute: '{page_number_max}'")

        # 2.4 Wait for the loading bar to disappear (optional but good practice)
        print("Waiting for PDF loading bar to disappear inside iframe...")
        try:
            WebDriverWait(driver, 15).until(EC.invisibility_of_element_located((By.ID, "loadingBar")))
            print("PDF loading bar disappeared.")
        except:
            print("Loading bar did not disappear within timeout, proceeding.")

        # --- Wait for the download button to be clickable ---
        print("Waiting for the 'Download' button to become clickable inside iframe...")
        download_button = wait.until(EC.element_to_be_clickable((By.ID, "download")))
        print("The 'Download' button is now clickable inside iframe.")

        # A very short sleep after the button is clickable, just a small buffer
        time.sleep(1)

        # --- Step 3: Click the Download Button within the iframe ---
        download_button.click()
        print("Clicked the 'Download' button. Initiating download monitoring...")

        # --- Step 4: Wait for the download to complete ---
        if expected_filename:
            full_download_path = os.path.join(absolute_download_path, expected_filename)
            temp_download_path = full_download_path + ".crdownload" # Chrome's temporary extension
            
            start_time = time.time()
            download_completed = False

            while time.time() - start_time < max_download_wait_time:
                # Check for temporary file first
                if os.path.exists(temp_download_path):
                    print(f"Download in progress: {temp_download_path}")
                elif os.path.exists(full_download_path):
                    print(f"Download complete: {full_download_path}")
                    download_completed = True
                    break
                else:
                    # If neither temp nor final exists, it might not have started yet, or failed quickly.
                    print("Waiting for download to appear...")
                time.sleep(5) # Check every 5 seconds

            if download_completed:
                print("PDF download successfully completed!")
            else:
                print(f"Download did not complete within {max_download_wait_time} seconds or file not found. Check download directory.")
        else:
            print("Could not determine expected filename, so cannot specifically wait for download completion.")
            print(f"Allowing {max_download_wait_time} seconds in total for general download and then closing.")
            time.sleep(max_download_wait_time) # Fallback to a long sleep if filename couldn't be determined

    except Exception as e:
        print(f"An error occurred during PDF download: {e}")
        driver.save_screenshot("error_screenshot.png")
        print("Screenshot saved as error_screenshot.png")

    finally:
        try:
            driver.switch_to.default_content()
            print("Switched back to default content.")
        except:
            pass

        # Only quit the driver after all actions, including download monitoring, are complete
        driver.quit()
        print("Browser closed.")

# --- Example Usage ---
# if __name__ == "__main__":
#     pdf_url = "https://www.sebi.gov.in/filings/public-issues/jun-2024/godavari-biorefineries-limited_84190.html"
#     download_dir = "SEBI_Downloads" # This will be converted to an absolute path

#     download_sebi_pdf(pdf_url, download_dir, max_download_wait_time=600) # Increased max wait to 10 minutes