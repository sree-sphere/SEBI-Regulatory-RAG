# import os
# import json
# import asyncio
# from typing import List, Optional

# from fastapi import FastAPI, HTTPException
# from pydantic import BaseModel, Field
# from dotenv import load_dotenv
# from pymilvus import MilvusClient, AnnSearchRequest, RRFRanker
# from sentence_transformers import SentenceTransformer
# from openai import AsyncOpenAI, OpenAI
# from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS

# # ── ENV & GLOBALS ──────────────────────────────────────────────────────────────
# load_dotenv(override=True)
# OPENAI_KEY   = os.environ["OPENAI_API_KEY"]
# OPENAI_BASE  = os.environ.get("OPENAI_API_BASE")
# OPENAI_MODEL = os.environ.get("OPENAI_MODEL")
# MILVUS_URI   = os.environ["MILVUS_URI"]
# MILVUS_TOKEN = os.environ["MILVUS_TOKEN"]
# OPEN_ROUTER_API_KEY = os.environ.get("OPEN_ROUTER_API_KEY", "")

# # openai = AsyncOpenAI(api_key=OPEN_ROUTER_API_KEY, base_url="https://openrouter.ai/api/v1")
# # llm_semaphore = asyncio.Semaphore(5)
# client = OpenAI(
#     api_key=os.environ.get("OPENAI_API_KEY"),
#     base_url=os.environ.get("OPENAI_API_BASE")
# )

# embedder = SentenceTransformer("all-MiniLM-L6-v2")
# STOP_WORDS = set(ENGLISH_STOP_WORDS)

# app = FastAPI(title="SEBI RAG Service")

# COLLECTION_NAME = "pdf_chunks"
# VECTOR_DIM      = 384

# # ── ASYNC LLM UTILITIES ─────────────────────────────────────────────────────────
# def call_llm(prompt: str, temperature: float = 0.0) -> str:
#     """
#     Synchronous wrapper for OpenAI chat completions.
#     """
#     resp = client.chat.completions.create(
#         model=OPENAI_MODEL,
#         messages=[
#             {"role": "system", "content": "You are a helpful assistant."},
#             {"role": "user",   "content": prompt}
#         ],
#         temperature=temperature,
#     )
#     return resp.choices[0].message.content.strip()

# # ── RETRIEVAL & RECURSIVE RAG ────────────────────────────────────────────────────

# async def answer_question_sync(
#     question: str,
#     top_k: int = 5
# ) -> str:
#     milvus_client = MilvusClient(
#                 uri=MILVUS_URI,
#                 token=MILVUS_TOKEN
#             )
#     # 1) Embed the question
#     q_vec = embedder.encode([question])[0].tolist()
 
#     # 2) Build the two AnnSearchRequests
#     sparse_req = AnnSearchRequest(
#         data=[question],
#         anns_field="sparse_vector",
#         param={"metric_type": "BM25"},
#         limit=top_k
#     )
#     dense_req = AnnSearchRequest(
#         data=[q_vec],
#         anns_field="embedding",
#         param={"metric_type": "L2"},
#         limit=top_k
#     )
 
#     # 3) **Correct** hybrid_search call: positional reqs + rerank
#     hits = milvus_client.hybrid_search(
#         collection_name=COLLECTION_NAME,
#         reqs=[sparse_req, dense_req],  # <-- reqs
#         rerank=RRFRanker(),               # <-- rerank
#         limit=top_k,
#         output_fields=["page_number", "text"]
#     )[0]
 
#     # 4) Build the prompt
#     context = "\n\n---\n\n".join(
#         f"(p.{h.entity['page_number']}) {h.entity['text']}"
#         for h in hits
#     )
#     prompt = (
#         "Use the following extracted document snippets to answer the question:\n\n"
#         f"{context}\n\nQuestion: {question}\nAnswer:"
#     )
#     contexts = []
#     new_hits = [h for h in hits if h not in contexts]
#     contexts.extend(new_hits)
#     # 5) Call the LLM
#     return call_llm(prompt, temperature=0.2), contexts

# # ── MODELS & ENDPOINTS ───────────────────────────────────────────────────────────
# class QARequest(BaseModel):
#     question: str = Field(..., min_length=1)
#     subsection: Optional[str] = Field(None, min_length=1, description="Section to search in")

# class QAResponse(BaseModel):
#     answer: str
#     contexts: List[str]

# @app.post("/qa_recursive_rag/", response_model=QAResponse)
# async def qa_rag(req: QARequest):
#     """FastAPI endpoint: recursive RAG QA."""
#     # answer, contexts = await recursive_rag(req.question, subsection=req.subsection)
#     answer, contexts = await answer_question_sync(req.question)  # Ensure we have a synchronous answer as well
#     if not contexts:
#         raise HTTPException(status_code=404, detail="No contexts found")
#     return QAResponse(answer=answer, contexts=contexts)
