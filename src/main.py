import os
import streamlit as st
import asyncio
import tempfile
import requests
from datetime import datetime

from RAG import recursive_rag
from ingestion import ingest_pdf
from streamlit import rerun
from pymilvus import connections, Collection
import json
import re
import os
from typing import List, Dict, Any
from dotenv import load_dotenv
from pymilvus import connections, Collection
from openai import AsyncOpenAI, OpenAI
import streamlit as st

load_dotenv()

# ── STREAMLIT APP SETUP ────────────────────────────────────────────────────────
st.set_page_config(page_title="RAG Explorer", layout="wide")
COLLECTION_NAME = os.environ.get("COLLECTION")
QUESTIONS_FILE  = "questions.json"
OUTPUT_REPORT   = "sanity_report.json"
OPENAI_MODEL  = "meta-llama/Meta-Llama-3-8B-Instruct"
OPENAI_APIKEY = os.getenv("OPENAI_API_KEY")

client = OpenAI(
    api_key=os.environ.get("OPENAI_API_KEY"),
    base_url=os.environ.get("OPENAI_API_BASE")
)
MILVUS_URI   = os.environ["MILVUS_URI"]
MILVUS_TOKEN = os.environ["MILVUS_TOKEN"]
connections.connect(alias="default", uri=MILVUS_URI, token=MILVUS_TOKEN)

# Create three tabs
tabs = st.tabs(["Recursive RAG", "Data Ingestion", "Profile Search", "Compliance Checklist", "Downloads"])

# ── Tab 1: Recursive RAG ───────────────────────────────────────────────────────
with tabs[0]:
    st.header("Recursive Retrieval-Augmented Generation (RAG)")
    question = st.text_input("Enter your question:", "Who are the legal counsels to the Issue?")

    # Try to fetch distinct subsections from Milvus for dropdown
    try:
        coll = Collection(name=COLLECTION_NAME, using="default")
        records = coll.query(expr="True", output_fields=["subsection"])
        subs = sorted({r["subsection"] for r in records if r.get("subsection")})
        subsections = ["(all)"] + subs
        subsection = st.selectbox("Filter by subsection:", subsections)
        if subsection == "(all)":
            subsection = None
    except Exception:
        # Fallback if Milvus not reachable or no data yet
        subsection = st.text_input("Optional subsection filter:", "") or None


    if st.button("Generate Answer"):
        if not question.strip():
            st.error("Please enter a question.")
        else:
            with st.spinner("Running RAG pipeline..."):
                try:
                    answer, contexts = asyncio.run(
                        recursive_rag(question)
                    )
                except Exception as e:
                    st.error(f"Error: {e}")
                    st.stop()

            st.subheader("Answer")
            st.write(answer)

            st.subheader("Retrieved Contexts")
            for i, ctx in enumerate(contexts, 1):
                st.markdown(f"**Context {i}:** {ctx}")

# ── Tab 2: Data Ingestion ───────────────────────────────────────────────────────
with tabs[1]:
    st.header("PDF → Milvus Ingestion")

    uploaded = st.file_uploader("Upload a PDF to ingest", type=["pdf"])
    drop_flag = st.checkbox("❗ Drop existing collection before ingesting", value=True, help="This will delete all existing data in the collection before ingesting the new PDF.")

    if uploaded:
        st.markdown(f"**File:** {uploaded.name} ({uploaded.size/1024:.1f} KB)")
        if st.button("Start Ingestion"):
            # save to temp file
            with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
                tmp.write(uploaded.read())
                tmp_path = tmp.name

            with st.spinner("Chunking, embedding, and uploading to Milvus..."):
                try:
                    count = ingest_pdf(tmp_path, drop_collection=drop_flag)
                except Exception as e:
                    st.error(f"Ingestion failed: {e}")
                    st.stop()

            st.success(f"Ingestion complete: {count} chunks inserted.")
            st.info("Switch back to the RAG tab to query your PDF.")
            # rerun()  # uncomment if you need to reload the subsection list automatically

# ── Tab 3: Profile Search ───────────────────────────────────────────────────────
with tabs[2]:
    # Inject custom CSS for styling
    st.markdown("""
    <style>
        .main-header {
            text-align: center;
            padding: 2rem;
            background: linear-gradient(90deg, #667eea 0%, #764ba2 100%);
            border-radius: 10px;
            color: white;
            margin-bottom: 2rem;
        }
        .result-container {
            background-color: #f8f9fa;
            border-radius: 10px;
            padding: 20px;
            margin: 20px 0;
            border: 1px solid #dee2e6;
            color: #333;
        }
        .sources-container {
            background-color: #e9ecef;
            border-radius: 8px;
            padding: 15px;
            margin-top: 15px;
            border-left: 4px solid #667eea;
            color: #333;
        }
    </style>
    """, unsafe_allow_html=True)

    st.header("Profile Search")
    API_BASE_URL = "http://localhost:8000"

    # Initialize session state
    if 'profile_summary' not in st.session_state:
        st.session_state.profile_summary = None
    if 'sources' not in st.session_state:
        st.session_state.sources = None

    # Search inputs
    col1, col2 = st.columns([4, 1])
    with col1:
        search_query = st.text_input(
            "Enter person's name or organization:",
            placeholder="Vivek Sharma, Hexaware",
            key="profile_search_query",
        )
    with col2:
        st.write("")  # spacing
        search_button = st.button("🔍 Search", type="primary", use_container_width=True)

    # Call out to API
    if search_button:
        if not search_query.strip():
            st.error("Please enter a search query")
        else:
            with st.spinner("Searching and generating profile..."):
                try:
                    resp = requests.post(
                        f"{API_BASE_URL}/search-and-generate",
                        json={
                            "query": search_query.strip(),
                            "include_web_search": True
                        },
                        headers={"Content-Type": "application/json"},
                        timeout=60
                    )
                    result = resp.json() if resp.status_code == 200 else {"success": False, "error": f"API returned status code: {resp.status_code}"}
                except Exception as e:
                    result = {"success": False, "error": str(e)}

                if result.get("success"):
                    st.session_state.profile_summary = result.get("profile_summary")
                    st.session_state.sources = result.get("sources")
                    st.success("✅ Profile generated successfully!")
                else:
                    st.error(f"❌ Error: {result.get('error', 'Unknown error')}")

    # Display results
    if st.session_state.profile_summary:
        st.markdown(f"""
        <div class="result-container">
            <h4>Generated Profile</h4>
            <p><small><em>Generated on: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</em></small></p>
            <div style="white-space: pre-wrap; line-height: 1.6;">{st.session_state.profile_summary}</div>
        </div>
        """, unsafe_allow_html=True)

        if st.session_state.sources:
            st.markdown(f"""
            <div class="sources-container">
                <h5>📚 Sources</h5>
                <div style="white-space: pre-wrap; font-size: 0.9em;">{st.session_state.sources}</div>
            </div>
            """, unsafe_allow_html=True)

        if st.button("🗑️ Clear Results"):
            st.session_state.profile_summary = None
            st.session_state.sources = None
            rerun()

    else:
        st.markdown("---")
        st.info("💡 Enter a name or organization above and click Search to generate a profile summary.")
        st.markdown("---")
        st.markdown("""
        <div style="text-align: center; color: #666; padding: 10px;">
            <small>Make sure your API server is running on http://localhost:8000</small>
        </div>
        """, unsafe_allow_html=True)    

def load_questions(path: str) -> list[dict]:
    """Load the list of questions from a JSON file."""
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)
        
def call_llm(prompt: str, temperature: float = 0.0) -> str:
    """
    Synchronous wrapper for OpenAI chat completions.
    """
    resp = client.chat.completions.create(
        model=OPENAI_MODEL,
        messages=[
            {"role": "system", "content": "You are a helpful assistant."},
            {"role": "user",   "content": prompt}
        ],
        temperature=temperature,
    )
    return resp.choices[0].message.content.strip()
    
def llm_phrase_counts(text: str, phrases: List[str]) -> Dict[str, int]:
    """
    Ask the LLM to count occurrences of each phrase in the text.
    Returns a dict { phrase: count }.
    """
    # build a concise prompt
    prompt = (
        "Given the following text delimited by triple backticks:\n\n"
        f"```{text}```\n\n"
        "And the list of phrases:\n\n"
        f"{json.dumps(phrases, indent=2)}\n\n"
        "For each phrase, determine how many times it appears in the text (case-insensitive).\n"
        "Return your answer as a JSON object mapping each phrase string to its integer count.\n"
        "Do not include any additional text."
    )

    resp = call_llm(prompt)
    try:
        # parse the JSON returned by the model
        return json.loads(resp)
    except json.JSONDecodeError:
        # fallback: simple regex count as backup
        counts = {}
        for ph in phrases:
            counts[ph] = len(re.findall(re.escape(ph), text, flags=re.IGNORECASE))
        return counts
        
def llm_chunk_contains(chunk_text: str, phrase: str) -> bool:
    """
    Ask the LLM if the chunk_text contains the information described by phrase.
    Returns True if LLM answers YES, False otherwise.
    """
    prompt = (
        "Given the following text chunk, answer with ONLY 'YES' or 'NO'.\n\n"
        f"Text:\n'''{chunk_text}'''\n\n"
        f"Question: Does this text contain the information about:\n\"{phrase}\"?\n"
    )
    answer = call_llm(prompt)
    return answer.strip().upper().startswith("Y")
    
def run_sanity_checks():
    # 1) Load the questions
    if not os.path.isfile(QUESTIONS_FILE):
        st.error(f"Error: '{QUESTIONS_FILE}' not found.")
        return

    with open(QUESTIONS_FILE, "r", encoding="utf-8") as f:
        questions: List[Dict[str, Any]] = json.load(f)

    # 2) Connect to Milvus
    connections.connect(alias="default", uri=MILVUS_URI, token=MILVUS_TOKEN)
    coll = Collection(name=COLLECTION_NAME, alias="default")

    # 3) Determine total entities for paging
    total = coll.num_entities

    report: Dict[str, Any] = {}

    for q in questions:
        qid      = q["id"]
        section  = q["section"]
        required = q["required_phrases"]

        # 4) Fetch all chunks in that section
        expr = f'section == "{section}"'
        hits = coll.query(
            expr=expr,
            output_fields=["start_page", "chunk_page", "text"],
            limit=total
        )

        # 5) For each phrase, use the LLM to check each chunk
        phrase_results: Dict[str, Dict[str, Any]] = {}
        for ph in required:
            matching = []
            for row in hits:
                txt = row["text"]
                if llm_chunk_contains(txt, ph):
                    matching.append({
                        "start_page":  row["start_page"],
                        "text": txt
                    })
            present = "YES" if matching else "NO"
            phrase_results[ph] = {
                "present": present,
                "chunks": matching,
            }

        # 6) Overall PASS if all phrases present
        overall = "PASS" if all(r["present"] == "YES" for r in phrase_results.values()) else "FAIL"

        report[qid] = {
            "description": q["description"],
            "section": section,
            "status": overall,
            "checks": phrase_results
        }

    # 7) Write the JSON report
    with open(OUTPUT_REPORT, "w", encoding="utf-8") as out:
        json.dump(report, out, indent=2)

    st.success(f"✅ Sanity check complete. Report written to {OUTPUT_REPORT}")
    st.write(report)

# ── Tab 4: Compliance Checklist ────────────────────────────────────────────────
with tabs[3]:
    st.header("Compliance Checklist")

    st.markdown("""
    <p style="text-align: center; color: #666;">
        This tool checks if all required phrases are present in the ingested data.
        It uses the LLM to verify each phrase against the text chunks.
    </p>
    """, unsafe_allow_html=True)

    st.markdown("---")
    
    # Button to run sanity checks
    if st.button("Run Sanity Checks"):
        run_sanity_checks()

# ── Tab 4: Downloads ───────────────────────────────────────────────────────────
from selenium_extract_links import extract_links
from selenium_extract_pdf import download_sebi_pdf

with tabs[4]:
    st.header("Download SEBI PDFs")
    with st.container():

        option = st.radio(
            "Choose Source for PDF Links",
            ["Extract from SEBI site", "Import from extracted.json"]
        )

        pdf_links = []

        if option == "Extract from SEBI site":
            if st.button("Extract Links"):
                with st.spinner("Extracting links from SEBI site..."):
                    pdf_links = extract_links()
                    if not pdf_links:
                        st.warning("No PDF links found. Please ensure the SEBI page is accessible.")
                    else:
                        st.success(f"Found {len(pdf_links)} PDF links.")

        elif option == "Import from extracted.json":
            if st.button("Load JSON"):
                try:
                    with open("extracted.json", "r") as f:
                        pdf_links = json.loads(f.read())
                    st.success(f"Loaded {len(pdf_links)} PDF links from extracted.json.")
                except Exception as e:
                    st.error(f"Failed to load extracted.json: {e}")

        # Download and show PDFs if links are available
        if pdf_links:
            st.subheader("Downloading PDFs...")
            for i, pdf_url in enumerate(pdf_links[:2], 1):
                st.markdown(f"{i}. [{pdf_url}]({pdf_url})")
                download_sebi_pdf(pdf_url, "SEBI_Downloads", max_download_wait_time=600)

            st.success("PDF download completed.")
        else:
            st.info("No links to download yet. Choose a method above.")