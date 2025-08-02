import os
import asyncio
from fastapi import FastAPI
from pydantic import BaseModel
from typing import List

from openai import AsyncOpenAI

from pymilvus import connections
from pymilvus import MilvusClient, AnnSearchRequest, RRFRanker
from sentence_transformers import SentenceTransformer

# Initialize FastAPI app
app = FastAPI()
embedder = SentenceTransformer("all-MiniLM-L6-v2")

# Environment variables
client = AsyncOpenAI(
    api_key=os.environ.get("OPENAI_API_KEY"),
    base_url=os.environ.get("OPENAI_API_BASE")
)
model_name = os.environ.get("OPENAI_MODEL")
semaphore = asyncio.Semaphore(5)

# Milvus connection
MILVUS_URI = os.environ.get("MILVUS_URI")
MILVUS_TOKEN = os.environ.get("MILVUS_TOKEN")
connections.connect(alias="default", uri=MILVUS_URI, token=MILVUS_TOKEN)

# Pydantic models
class QARequest(BaseModel):
    question: str
    top_k: int = 5

class QAResponse(BaseModel):
    answer: str
    contexts: List[str]

# LLM Call
async def call_llm(prompt: str, temperature: float = 0.3) -> str:
    async with semaphore:
        resp = await client.chat.completions.create(
            model=model_name,
            messages=[
                {"role": "system", "content": "You are a helpful assistant."},
                {"role": "user", "content": prompt}
            ],
            temperature=temperature,
        )
        return resp.choices[0].message.content.strip()

# Hybrid Search
def hybrid_search1(query, collection_name, embedding, k=5, output_fields=None):
    try:
        milvus_client = MilvusClient(
            uri=MILVUS_URI,
            token=MILVUS_TOKEN
        )
        if isinstance(embedding, dict) and "dense" in embedding:
            dense_vec = embedding["dense"][0]
        else:
            dense_vec = embedding[0]

        full_text_search_params = {"metric_type": "BM25"}
        full_text_search_req = AnnSearchRequest(
            [query],
            "sparse_vector",
            full_text_search_params,
            limit=k,
        )
        dense_search_params = {"metric_type": "L2"}
        dense_req = AnnSearchRequest(
            [dense_vec],
            "embedding",
            dense_search_params,
            limit=k,
        )
        hybrid_results = milvus_client.hybrid_search(
            collection_name,
            [full_text_search_req, dense_req],
            ranker=RRFRanker(),
            limit=k,
            output_fields=output_fields,
        )
        return hybrid_results
    except Exception as e:
        print("Error in search_hybrid: %s", e)
        raise

# Endpoint
@app.post("/qa_hybrid_rag/", response_model=QAResponse)
async def rag_qaaa(req: QARequest):
    q_emb = embedder.encode(req.question).tolist()
    q_emb = {"dense": [q_emb]}
    results = hybrid_search1(
        req.question,
        "pdf_chunks_new",
        embedding=q_emb,
        k=req.top_k,
        output_fields=["text"]
    )
    hits = results[0]
    contexts = []
    for hit in hits:
        contexts.append(hit.entity.get('text'))
    prompt = f"""Use the following contexts to answer the question:
{"\n---\n".join(contexts)}
Question: {req.question}
Answer:"""
    answer = await call_llm(prompt)
    return QAResponse(answer=answer, contexts=contexts)
