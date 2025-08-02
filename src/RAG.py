import os
import json
import asyncio
from typing import List, Optional

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from dotenv import load_dotenv
from pymilvus import MilvusClient, AnnSearchRequest, RRFRanker
from sentence_transformers import SentenceTransformer
from openai import AsyncOpenAI
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS

load_dotenv(override=True)
OPENAI_KEY   = os.environ["OPENAI_API_KEY"]
OPENAI_BASE  = os.environ.get("OPENAI_API_BASE")
OPENAI_MODEL = os.environ.get("OPENAI_MODEL")
MILVUS_URI   = os.environ["MILVUS_URI"]
MILVUS_TOKEN = os.environ["MILVUS_TOKEN"]
OPEN_ROUTER_API_KEY = os.environ.get("OPEN_ROUTER_API_KEY", "")

openai = AsyncOpenAI(api_key=OPEN_ROUTER_API_KEY, base_url="https://openrouter.ai/api/v1")
llm_semaphore = asyncio.Semaphore(5)

embedder = SentenceTransformer("all-MiniLM-L6-v2")
STOP_WORDS = set(ENGLISH_STOP_WORDS)

app = FastAPI(title="SEBI RAG Service")

COLLECTION_NAME = os.environ.get("COLLECTION")
VECTOR_DIM      = 384

# ASYNC LLM UTILITIES
async def call_llm(prompt: str, temperature: float=0.3) -> str:
    """Call the OpenAI chat completion API asynchronously."""
    async with llm_semaphore:
        resp = await openai.chat.completions.create(
            model="qwen/qwen3-14b:free",
            messages=[
                {"role":"system",  "content":"You are a helpful assistant."},
                {"role":"user",    "content":prompt}
            ],
            temperature=temperature
        )
        return resp.choices[0].message.content.strip()

async def decompose_query(question: str) -> List[str]:
    """Break the user's question into atomic sub-questions."""
    prompt = (
        "Break the following question into a JSON array of atomic sub-questions:\n\n"
        f"{question}"
    )
    resp = await call_llm(prompt, temperature=0.3)
    try:
        return json.loads(resp)
    except:
        # Fallback: split on newlines
        return [q.strip() for q in resp.split("\n") if q.strip()]

# RETRIEVAL & RECURSIVE RAG
def hybrid_search_fn(query: str, embedding: List[float], k: int, hybrid_filter: str) -> List[str]:
    """
    Perform a hybrid (dense + BM25) search against Milvus.
    Returns a list of matched text chunks.
    """
    mil = MilvusClient(uri=MILVUS_URI, token=MILVUS_TOKEN)

    # BM25 sparse search
    sparse_args = {
        "data":      [query],
        "anns_field":"sparse_vector",
        "param":     {"metric_type": "BM25"},
        "limit":     k
    }
    if hybrid_filter:
        sparse_args["expr"] = hybrid_filter
    full_text_search_req = AnnSearchRequest(**sparse_args)

    # L2 dense search
    dense_args = {
        "data":      [embedding],
        "anns_field":"embedding",
        "param":     {"metric_type": "L2"},
        "limit":     k
    }
    if hybrid_filter:
        dense_args["expr"] = hybrid_filter
    dense_search_req = AnnSearchRequest(**dense_args)

    # Combine via hybrid_search
    results = mil.hybrid_search(
        COLLECTION_NAME,
        [full_text_search_req, dense_search_req],
        ranker=RRFRanker(),
        limit=k,
        output_fields=["text"],
    )

    # Unwrap results
    return [hit.entity.get("text", "") for hit in results[0]]

async def recursive_rag(question: str, max_depth: int=3, subsection: Optional[str]=None) -> (str, List[str]):
    """
    Perform recursive RAG:
      1) retrieve contexts
      2) generate answer
      3) check completeness
      4) decompose and recurse if needed
    """
    depth, contexts = 0, []
    prompt_tmpl = "Use these contexts to answer:\n---\n{}\nQ: {}\nA:"

    while depth < max_depth:
        # embed and retrieve
        q_vec = embedder.encode([question])[0].tolist()
        filt = f"subsection=='{subsection}'" if subsection else ""
        hits = hybrid_search_fn(question, q_vec, k=5, hybrid_filter=filt)
        # dedupe and accumulate
        new_hits = [h for h in hits if h not in contexts]
        contexts.extend(new_hits)

        # generate answer
        answer = await call_llm(prompt_tmpl.format("\n".join(contexts), question))

        # check coverage
        check = await call_llm(
            ("Reply 'Yes' if your answer fully covers the question, otherwise 'No'.\n"
             f"Q: {question}\nA: {answer}")
        )
        if check.strip().lower().startswith("yes"):
            return answer, contexts

        # decompose and pick next sub-question
        subs = await decompose_query(question)
        question = subs[min(depth, len(subs)-1)]
        depth += 1

    return answer, contexts

# MODELS & ENDPOINTS
class QARequest(BaseModel):
    question: str = Field(..., min_length=1)
    subsection: Optional[str] = Field(None, min_length=1, description="Section to search in")

class QAResponse(BaseModel):
    answer: str
    contexts: List[str]

@app.post("/qa_recursive_rag/", response_model=QAResponse)
async def qa_rag(req: QARequest):
    """FastAPI endpoint: recursive RAG QA."""
    answer, contexts = await recursive_rag(req.question, subsection=req.subsection)
    if not contexts:
        raise HTTPException(status_code=404, detail="No contexts found")
    return QAResponse(answer=answer, contexts=contexts)
