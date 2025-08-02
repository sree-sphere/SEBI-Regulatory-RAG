import streamlit as st
import json
import os
import time
import requests
import urllib.parse
from pathlib import Path
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
import tempfile

def get_chrome_driver():
    """Initialize Chrome driver with proper options for Streamlit deployment"""
    chrome_options = Options()
    
    # Essential options for headless operation
    chrome_options.add_argument("--headless=new")
    chrome_options.add_argument("--no-sandbox")
    chrome_options.add_argument("--disable-dev-shm-usage")
    chrome_options.add_argument("--disable-gpu")
    chrome_options.add_argument("--window-size=1920,1080")
    chrome_options.add_argument("--disable-extensions")
    chrome_options.add_argument("--disable-plugins")
    chrome_options.add_argument("--remote-debugging-port=9222")
    
    # Try to initialize driver
    try:
        # For local development
        driver = webdriver.Chrome(options=chrome_options)
        return driver
    except Exception as e:
        st.error(f"Failed to initialize Chrome driver: {e}")
        st.info("Make sure Chrome and ChromeDriver are installed and accessible.")
        return None

def download_pdf_direct(pdf_url, download_dir="downloads", filename=None):
    """
    Alternative method: Download PDF directly using requests
    This is more reliable in Streamlit environments
    """
    try:
        # Create download directory
        os.makedirs(download_dir, exist_ok=True)
        
        # Extract filename from URL if not provided
        if not filename:
            parsed_url = urllib.parse.urlparse(pdf_url)
            filename = os.path.basename(parsed_url.path)
            if not filename or not filename.endswith('.pdf'):
                filename = f"document_{int(time.time())}.pdf"
        
        # Full path for the downloaded file
        file_path = os.path.join(download_dir, filename)
        
        # Download the PDF
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
        }
        
        response = requests.get(pdf_url, headers=headers, stream=True, timeout=30)
        response.raise_for_status()
        
        # Write the PDF content to file
        with open(file_path, 'wb') as f:
            for chunk in response.iter_content(chunk_size=8192):
                if chunk:
                    f.write(chunk)
        
        return file_path
    except Exception as e:
        st.error(f"Failed to download PDF directly: {e}")
        return None

def extract_pdf_url_from_sebi_page(page_url):
    """
    Extract the direct PDF URL from a SEBI page using Selenium
    """
    driver = get_chrome_driver()
    if not driver:
        return None
    
    try:
        driver.get(page_url)
        wait = WebDriverWait(driver, 30)
        
        # Wait for iframe and extract PDF URL
        iframe_element = wait.until(EC.presence_of_element_located((By.XPATH, "//div[@class='cover']/iframe")))
        iframe_src = iframe_element.get_attribute("src")
        
        # Parse the iframe src to get the actual PDF URL
        parsed_src = urllib.parse.urlparse(iframe_src)
        query_params = urllib.parse.parse_qs(parsed_src.query)
        pdf_url = query_params.get('file', [None])[0]
        
        return pdf_url
    except Exception as e:
        st.error(f"Failed to extract PDF URL from {page_url}: {e}")
        return None
    finally:
        driver.quit()

def download_sebi_pdf_streamlit(page_url, download_dir="downloads"):
    """
    Streamlit-optimized version of SEBI PDF downloader
    """
    try:
        # Step 1: Extract the direct PDF URL
        st.info(f"Extracting PDF URL from: {page_url}")
        pdf_url = extract_pdf_url_from_sebi_page(page_url)
        
        if not pdf_url:
            st.error("Could not extract PDF URL from the page")
            return False
        
        st.success(f"Found PDF URL: {pdf_url}")
        
        # Step 2: Download the PDF directly
        st.info("Downloading PDF...")
        file_path = download_pdf_direct(pdf_url, download_dir)
        
        if file_path and os.path.exists(file_path):
            st.success(f"PDF downloaded successfully: {file_path}")
            
            # Provide download button in Streamlit
            with open(file_path, "rb") as file:
                st.download_button(
                    label="Download PDF",
                    data=file.read(),
                    file_name=os.path.basename(file_path),
                    mime="application/pdf"
                )
            return True
        else:
            st.error("PDF download failed")
            return False
            
    except Exception as e:
        st.error(f"Error in download process: {e}")
        return False

# Streamlit Interface
def main():
    st.title("SEBI PDF Downloader")
    
    # Create download directory
    download_dir = "sebi_downloads"
    os.makedirs(download_dir, exist_ok=True)
    
    option = st.radio(
        "Choose Source for PDF Links",
        ["Extract from SEBI site", "Import from extracted.json", "Single URL Download"]
    )
    
    pdf_links = []
    
    if option == "Extract from SEBI site":
        st.warning("⚠️ Web scraping may be slow in Streamlit Cloud. Consider using 'Import from extracted.json' for better performance.")
        
        if st.button("Extract Links"):
            with st.spinner("Extracting links from SEBI site..."):
                try:
                    from selenium_extract_links import extract_links
                    pdf_links = extract_links()
                    
                    if pdf_links:
                        st.success(f"Found {len(pdf_links)} PDF links.")
                        # Save to session state
                        st.session_state.pdf_links = pdf_links
                    else:
                        st.warning("No PDF links found.")
                except Exception as e:
                    st.error(f"Failed to extract links: {e}")
    
    elif option == "Import from extracted.json":
        if st.button("Load JSON"):
            try:
                with open("extracted.json", "r") as f:
                    pdf_links = json.load(f)
                st.success(f"Loaded {len(pdf_links)} PDF links from extracted.json.")
                st.session_state.pdf_links = pdf_links
            except Exception as e:
                st.error(f"Failed to load extracted.json: {e}")
    
    elif option == "Single URL Download":
        url_input = st.text_input("Enter SEBI PDF page URL:")
        if url_input and st.button("Download Single PDF"):
            with st.spinner("Downloading PDF..."):
                success = download_sebi_pdf_streamlit(url_input, download_dir)
                if success:
                    st.balloons()
    
    # Handle bulk downloads
    if hasattr(st.session_state, 'pdf_links') and st.session_state.pdf_links:
        pdf_links = st.session_state.pdf_links
        
        st.subheader(f"Found {len(pdf_links)} PDFs")
        
        # Limit downloads for demo
        max_downloads = st.slider("Number of PDFs to download:", 1, min(10, len(pdf_links)), 2)
        
        if st.button("Start Bulk Download"):
            progress_bar = st.progress(0)
            status_text = st.empty()
            
            successful_downloads = 0
            
            for i, link_data in enumerate(pdf_links[:max_downloads]):
                if isinstance(link_data, dict):
                    page_url = link_data.get('Link', '')
                    title = link_data.get('Title', f'Document {i+1}')
                else:
                    page_url = str(link_data)
                    title = f'Document {i+1}'
                
                status_text.text(f"Downloading {i+1}/{max_downloads}: {title[:50]}...")
                
                try:
                    success = download_sebi_pdf_streamlit(page_url, download_dir)
                    if success:
                        successful_downloads += 1
                except Exception as e:
                    st.error(f"Failed to download {title}: {e}")
                
                progress_bar.progress((i + 1) / max_downloads)
                time.sleep(1)  # Small delay to prevent overwhelming the server
            
            status_text.text(f"Completed! Successfully downloaded {successful_downloads}/{max_downloads} PDFs")
            
            if successful_downloads > 0:
                st.balloons()
                st.success(f"Downloaded {successful_downloads} PDFs to {download_dir}")
                
                # Show downloaded files
                if os.path.exists(download_dir):
                    files = [f for f in os.listdir(download_dir) if f.endswith('.pdf')]
                    if files:
                        st.subheader("Downloaded Files:")
                        for file in files[:10]:  # Show first 10 files
                            file_path = os.path.join(download_dir, file)
                            with open(file_path, "rb") as f:
                                st.download_button(
                                    label=f"📄 {file}",
                                    data=f.read(),
                                    file_name=file,
                                    mime="application/pdf"
                                )

# Alternative simplified approach for testing
def test_direct_download():
    st.header("Direct PDF Download Test")
    
    # Test with a known SEBI PDF URL
    test_url = st.text_input(
        "Test with direct PDF URL:",
        value="https://www.sebi.gov.in/sebi_data/attachdocs/jun-2024/1718873279257.pdf"
    )
    
    if st.button("Test Direct Download"):
        if test_url:
            file_path = download_pdf_direct(test_url, "test_downloads")
            if file_path:
                st.success(f"Direct download successful: {file_path}")
                with open(file_path, "rb") as file:
                    st.download_button(
                        label="Download Test PDF",
                        data=file.read(),
                        file_name=os.path.basename(file_path),
                        mime="application/pdf"
                    )

if __name__ == "__main__":
    # Add tabs for different approaches
    tab1, tab2 = st.tabs(["Main App", "Direct Download Test"])
    
    with tab1:
        main()
    
    with tab2:
        test_direct_download()