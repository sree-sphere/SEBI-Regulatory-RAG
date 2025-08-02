# RAG Explorer with Profiling and SEBI IPO Document Processing

This project provides a modular pipeline for document ingestion, embedding, storage, retrieval-augmented generation (RAG), profile generation and web search integration

## Architecture
- **PDF Ingestion**: Chunk PDFs into logical sections, generate embeddings, and store in Milvus.
- **Recursive RAG Service**: Asynchronous FastAPI endpoints to answer questions using stored embeddings and an LLM, with support for iterative decomposition.
- **Profile Generation API**: Generate or enrich person/organization profiles via provided data and optional web search.
- **Web Search Integration**: Asynchronously load and transform web pages into text using SerpAPI and LangChain community loaders.
- **Selenium Utilities**: Scripts to scrape SEBI web listings (extract links) and download embedded PDFs.
- **Streamlit Frontend**: Five-tab application for RAG exploration, PDF ingestion, profile search, compliance checklists, and downloads.

---

## Prerequisites

- **Python** 3.8 or higher  
- **Milvus** instance (v2.x) running and reachable  
- **SEBI website** access for Selenium scripts (Chromium driver)  
- Valid API keys in environment:
  - `OPENAI_API_KEY` & optional `OPENAI_API_BASE`, `OPENAI_MODEL`
  - `OPEN_ROUTER_API_KEY` (for alternative LLM routing)
  - `MILVUS_URI`, `MILVUS_TOKEN`
  - `SERPAPI_KEY` (if using web search features)

Consifure environment variables:
```
OPENAI_API_KEY=...
OPENAI_API_BASE=...
OPENAI_MODEL=...
OPEN_ROUTER_API_KEY=... #Optional
MILVUS_URI=...
MILVUS_TOKEN=...
COLLECTION=...
SERPAPI_KEY=...
```

---
## Project Structure

```
.
├── api.py
├── ingestion.py
├── RAG.py
├── selenium_extract_links.py
├── selenium_extract_pdf.py
├── websearcher.py
└── main.py
```

1. `ingestion.py`
- Functions:
    - `chunk_pdf(path)`: Splits a PDF into heading-based and fixed-length text chunks.
    - `ingest_pdf(path, drop_collection=False)`: Embeds chunks, optionally drops existing Milvus collection, and inserts vectors with metadata.
- Classes:
    - `Embeddor`: Wraps `SentenceTransformer` to generate embeddings.
    - `MilvusVectorStore`: Manages collection schema (dense & BM25 sparse vectors) and data insertion.

2. `RAG.py`
- FastAPI App: Exposes `/qa_recursive_rag/` endpoint.
- Core Logic:
    - `recursive_rag(question, max_depth, subsection)`: Iteratively retrieves contexts via Milvus hybrid (BM25 + dense) search, generates answers, checks completeness, and decomposes the query if needed.
    - `call_llm`, `decompose_query`, `hybrid_search_fn`: Helpers for asynchronous LLM calls and Milvus retrieval.
3. `websearcher.py`
- Class `WebSearcher`:
    - `get_search_urls(query)`: Uses SerpAPI to fetch top Google results.
    - `search_company_info(query)`: Asynchronously loads HTML, transforms to text, and returns structured content and articles.
4. `selenium_extract_links.py`
- Headless Selenium script to:
    1. Navigate SEBI listing pages within a date range.
    2. Fill “Date From” / “Date To” inputs.
    3. Paginate through results and extract date, title, and link for each entry.
    4. Output a JSON-like list of records.
5. `selenium_extract_pdf.py`
- Headless Selenium script to:
    1. Navigate to a SEBI document page.
    2. Switch to the PDF iframe.
    3. Click the embedded PDF viewer’s download button.
    4. Monitor the local download directory for completion.
6. `api.py`
- FastAPI Endpoints:
    - `POST /generate-profile`: Generate profile from supplied fields.
    - `POST /search-and-generate`: Combine SerpAPI web search and profile generation.
    - `POST /qa_recursive_rag/`: Recursive RAG question answering over ingested PDFs.
- Models (`Pydantic`):
    - `ProfileRequest`, `SearchRequest`, `QARequest`, and corresponding response models.
7. `main.py`
- Streamlit App with tabs:
    1. **Recursive RAG** – Query ingested PDF data.
    2. **Data Ingestion** – Upload PDF, chunk & ingest into Milvus.
    3. **Profile Search** – Call `/search-and-generate` to fetch and summarize profiles.
    4. **Compliance Checklist** – checklist workflows
    5. **Downloads** – file download utilities

---

## Configuration & Customization
- Date Ranges in Selenium scripts can be adjusted via START_DATE/END_DATE constants.
- Chunk Size: Modify MAX_CHUNK_LENGTH in ingestion.py.
- Embedding Model: Change default in Embeddor constructor (all-MiniLM-L6-v2).
- LLM Settings: Adjust model names and API base URLs in RAG.py and api.py.

---

## Dependencies
- **Core**: `fastapi`, `uvicorn`, `streamlit`, `python-dotenv`, `pydantic`, `requests`
- **Vector Search**: `sentence-transformers`, `pymilvus`, `scikit-learn`
- **LLM**: `openai`
- **Document Processing**: `pdfplumber`
- **Web Scraping**: `selenium`, `chromedriver-autoinstaller`, `webdriver-manager`, `serpapi`, `beautifulsoup4`, `langchain-community`