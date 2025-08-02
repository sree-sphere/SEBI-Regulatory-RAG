from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
import time
import re # For regular expressions to extract total records
import json

# --- Configuration ---
URL = "https://www.sebi.gov.in/sebiweb/home/HomeAction.do?doListing=yes&sid=3&ssid=15&smid=10"
START_DATE = "01-01-2024"  # Example: January 1, 2024
END_DATE = "29-06-2024"    # Example: January 31, 2024
# For testing pagination, you might want a wider date range, e.g.:
# START_DATE = "01-01-2023"
# END_DATE = "31-12-2024"

# --- Initialize WebDriver ---
chrome_options = Options()
chrome_options.add_argument("--headless=new")
driver = webdriver.Chrome(options=chrome_options)

def extract_links():
    def extract_page_data(driver_instance):
        """
        Extracts date, title, and link from the current page's table.
        """
        page_data = []
        try:
            # Wait for the table to be present and visible
            wait = WebDriverWait(driver_instance, 10)
            wait.until(EC.visibility_of_element_located((By.ID, "sample_1")))

            rows = driver_instance.find_elements(By.XPATH, "//table[@id='sample_1']/tbody/tr")
            for row in rows:
                try:
                    date_element = row.find_element(By.TAG_NAME, "td")
                    date = date_element.text

                    title_link_element = row.find_element(By.XPATH, ".//td[2]/a")
                    title = title_link_element.text
                    link = title_link_element.get_attribute('href')

                    page_data.append({
                        "Date": date,
                        "Title": title,
                        "Link": link
                    })
                except Exception as e:
                    print(f"Error processing row on current page: {e}")
                    continue
        except Exception as e:
            print(f"Could not find the table or its contents on the current page: {e}")
        return page_data

    try:
        # --- Navigate to the Page ---
        driver.get(URL)

        # --- Wait for elements to be available ---
        wait = WebDriverWait(driver, 20)

        # --- Locate and Fill "Date From" ---
        from_date_field = wait.until(EC.presence_of_element_located((By.ID, "fromDate")))
        driver.execute_script(f"document.getElementById('fromDate').value = '{START_DATE}';")
        print(f"Set 'fromDate' to: {START_DATE}")

        # --- Locate and Fill "To Date" ---
        to_date_field = wait.until(EC.presence_of_element_located((By.ID, "toDate")))
        driver.execute_script(f"document.getElementById('toDate').value = '{END_DATE}';")
        print(f"Set 'toDate' to: {END_DATE}")

        # --- Locate and Click the "GO" Button ---
        go_button = wait.until(EC.element_to_be_clickable((By.XPATH, "//a[contains(@href, \"javascript: searchFormNewsList('s','-1');\")]")))
        print("Located the 'GO' button.")
        go_button.click()
        print("Clicked 'GO'.")

        # --- Wait for the results table to load and pagination info to appear ---
        wait.until(EC.presence_of_element_located((By.ID, "sample_1")))
        print("Results table loaded.")
        time.sleep(2) # Give a little extra time for pagination to render fully

        all_extracted_data = []
        current_page = 1
        total_pages = 1 # Assume 1 page initially

        while True:
            print(f"\n--- Extracting data from Page {current_page} ---")
            all_extracted_data.extend(extract_page_data(driver))

            # Check for pagination and determine total pages
            pagination_info_element = None
            try:
                # Look for the pagination div that contains page numbers
                pagination_info_element = wait.until(EC.presence_of_element_located((By.CLASS_NAME, "pagination_inner")))
                pagination_text = pagination_info_element.text
                match = re.search(r'of (\d+) records', pagination_text)
                if match:
                    total_records = int(match.group(1))
                    # Assuming 25 records per page, calculate total pages. Adjust if different.
                    total_pages = (total_records + 24) // 25
                    print(f"Total records: {total_records}, Calculated total pages: {total_pages}")
                else:
                    print("Could not parse total records from pagination text.")
            except Exception as e:
                print(f"No pagination info found or error parsing: {e}. Assuming single page.")
                total_pages = 1 # If no pagination, it's just one page

            if current_page >= total_pages:
                print("Reached the last page or no more pages. Exiting pagination loop.")
                break

            # Try to find the "Next" page button or the next page number link
            next_page_link = None
            try:
                # Option 1: Find the specific next page number link
                # This looks for a link with the exact next page number in its text,
                # and a specific javascript function in its href.
                next_page_link_xpath = f"//div[@class='pagination_outer']//a[normalize-space(text())='{current_page + 1}']"
                next_page_link = wait.until(EC.element_to_be_clickable((By.XPATH, next_page_link_xpath)))
                print(f"Found next page link for page {current_page + 1}.")
            except:
                # Option 2: Find the "Next" arrow icon link
                try:
                    next_page_link = wait.until(EC.element_to_be_clickable((By.XPATH, "//div[@class='pagination_outer']//a[contains(@title, 'Next') and contains(@href, \"javascript: searchFormNewsList('n')\")]")))
                    print("Found 'Next' arrow link.")
                except:
                    print("No 'Next' page link found. Assuming current page is the last.")
                    break # No more next page links, so break the loop

            if next_page_link:
                next_page_link.click()
                print(f"Clicked to navigate to page {current_page + 1}.")
                current_page += 1

                try:
                    initial_first_row_text = ""
                    try:
                        first_row_element = wait.until(EC.presence_of_element_located((By.XPATH, "//table[@id='sample_1']/tbody/tr[1]/td[2]/a")))
                        initial_first_row_text = first_row_element.text
                        print(f"Initial first row text: {initial_first_row_text}")
                    except:
                        print("Could not get initial first row text, proceeding with visibility wait.")
                        # If no rows, we can't check for staleness of a row element.

                    # After click, wait for the table to be visible again.
                    wait.until(EC.visibility_of_element_located((By.ID, "sample_1")))

                    # If we had an initial first row text, wait until the new first row text is different,
                    # or until the element itself becomes stale.
                    if initial_first_row_text:
                        print("Waiting for new content to load...")
                        wait.until_not(EC.text_to_be_present_in_element((By.XPATH, "//table[@id='sample_1']/tbody/tr[1]/td[2]/a"), initial_first_row_text))
                        print("New content detected.")

                    time.sleep(2) # A small delay to ensure the page is fully rendered
                except Exception as wait_e:
                    print(f"Error during wait after page navigation: {wait_e}")
                    time.sleep(5) # Fallback sleep if advanced waiting fails
            else:
                print("No next page link found. Assuming this is the last page.")
                break

        # --- Print all extracted data ---
        print("\n--- All Extracted Search Results ---")
        if all_extracted_data:
            with open("extracted.json","w") as f:
                f.write(json.dumps(all_extracted_data, indent = 4))
            print(f"\nTotal records extracted: {len(all_extracted_data)}")
            return all_extracted_data
        else:
            print("No results found for the specified date range.")
        return []

    except Exception as e:
        print(f"An error occurred: {e}")
        return []

    finally:
        # --- Close the browser ---
        driver.quit()