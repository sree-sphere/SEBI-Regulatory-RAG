import os
import re
import pdfplumber
from typing import List
from sentence_transformers import SentenceTransformer
from pymilvus import (
    connections,
    utility,
    FieldSchema, CollectionSchema, DataType,
    Collection,
    Function, FunctionType
)

# ── GLOBALS ───────────────────────────────────────────────────────────────────
MILVUS_URI      = os.environ["MILVUS_URI"]
MILVUS_TOKEN    = os.environ["MILVUS_TOKEN"]
COLLECTION_NAME = os.environ.get("COLLECTION")
VECTOR_DIM      = 384
MAX_CHUNK_LENGTH = 5000  # Maximum number of characters per chunk

# ── PDF CHUNKING ────────────────────────────────────────────────────────────────
def is_heading(text: str) -> bool:
    letters_only = re.sub(r'[^A-Za-z ]', '', text).strip()
    words = text.split()
    return (
        letters_only
        and letters_only.upper() == letters_only
        and 1 < len(words) <= 10
    )

def _split_long_chunk(chunk: dict, max_len: int):
    text = chunk['text']
    parts = [text[i:i+max_len] for i in range(0, len(text), max_len)]
    return [
        {
            "start_page": chunk["start_page"],
            "end_page": chunk["end_page"],
            "section": chunk["section"],
            "subsection": chunk["subsection"],
            "chunk_page": chunk["start_page"],
            "text": part
        }
        for part in parts
    ]

def chunk_pdf(path: str) -> List[dict]:
    chunks = []
    current_section = "COVER PAGE"
    current_subsection = "COVER PAGE"
    in_cover = True
    current = {
        "start_page": None,
        "end_page": None,
        "section": current_section,
        "subsection": current_subsection,
        "chunk_page": None,
        "text": ""
    }

    with pdfplumber.open(path) as pdf:
        for page_num, page in enumerate(pdf.pages, start=1):
            page_text = page.extract_text() or ""
            for line in page_text.split("\n"):
                line_stripped = line.strip()

                # Heading detection
                if is_heading(line_stripped):
                    if in_cover and line_stripped == "TABLE OF CONTENTS":
                        in_cover = False
                        current_section = current_subsection = "TABLE OF CONTENTS"
                    else:
                        if line_stripped.startswith("SECTION"):
                            current_section = line_stripped
                            current_subsection = "-"
                        else:
                            current_subsection = line_stripped

                    if current["text"].strip():
                        chunks.append(current)
                    current = {
                        "start_page": page_num,
                        "end_page": page_num,
                        "section": current_section,
                        "subsection": current_subsection,
                        "chunk_page": page_num,
                        "text": line + "\n"
                    }
                    continue

                # Blank line flush
                if not line_stripped:
                    if current["text"].strip():
                        chunks.append(current)
                    current = {
                        "start_page": None,
                        "end_page": None,
                        "section": current_section,
                        "subsection": current_subsection,
                        "chunk_page": None,
                        "text": ""
                    }
                    continue

                # Accumulate text
                if current["start_page"] is None:
                    current["start_page"] = page_num
                    current["chunk_page"] = page_num
                current["end_page"] = page_num
                current["text"] += line + "\n"

    if current["text"].strip():
        chunks.append(current)

    # Split oversized chunks
    final_chunks = []
    for chunk in chunks:
        if len(chunk["text"]) > MAX_CHUNK_LENGTH:
            final_chunks.extend(_split_long_chunk(chunk, MAX_CHUNK_LENGTH))
        else:
            final_chunks.append(chunk)

    return final_chunks

# ── EMBEDDING & MILVUS STORE ────────────────────────────────────────────────────
class Embeddor:
    def __init__(self, model_name: str = "all-MiniLM-L6-v2"):
        self.model = SentenceTransformer(model_name)

    def embed(self, texts: List[str]) -> List[List[float]]:
        embeddings = self.model.encode(
            texts,
            convert_to_numpy=True,
            show_progress_bar=False
        )
        return embeddings.tolist()

class MilvusVectorStore:
    def __init__(
        self,
        collection_name: str = COLLECTION_NAME,
        dim: int = VECTOR_DIM,
        drop_collection: bool = False
    ):
        # Connect
        connections.connect(alias="default", uri=MILVUS_URI, token=MILVUS_TOKEN)

        # Schema definition
        fields = [
            FieldSchema("chunk_id",    DataType.INT64,         is_primary=True, auto_id=True),
            FieldSchema("start_page",  DataType.INT64),
            FieldSchema("end_page",    DataType.INT64),
            FieldSchema("chunk_page",  DataType.INT64),
            FieldSchema("section",     DataType.VARCHAR, max_length=65535),
            FieldSchema("subsection",  DataType.VARCHAR, max_length=65535),
            FieldSchema("text",        DataType.VARCHAR, max_length=65535, enable_analyzer=True),
            FieldSchema("embedding",   DataType.FLOAT_VECTOR,   dim=dim),
            FieldSchema("sparse_vector", DataType.SPARSE_FLOAT_VECTOR)
        ]
        schema = CollectionSchema(fields, description="PDF chunk embeddings")

        # BM25 function
        bm25_fn = Function(
            name="text_bm25_emb",
            input_field_names=["text"],
            output_field_names=["sparse_vector"],
            function_type=FunctionType.BM25
        )
        schema.add_function(bm25_fn)

        # Create or reuse
        existing = utility.list_collections(using="default")
        if collection_name in existing:
            if drop_collection:
                Collection(name=collection_name, using="default").drop()
                self.collection = Collection(name=collection_name, schema=schema, using="default")
            else:
                self.collection = Collection(name=collection_name, using="default")
        else:
            self.collection = Collection(name=collection_name, schema=schema, using="default")

        # Indexes & load
        try:
            self.collection.create_index(
                field_name="embedding",
                index_params={"index_type":"IVF_FLAT","metric_type":"L2","params":{"nlist":384}}
            )
        except:
            pass
        try:
            self.collection.create_index(
                field_name="sparse_vector",
                index_params={
                    "index_type":"SPARSE_INVERTED_INDEX","metric_type":"BM25",
                    "params":{"inverted_index_algo":"DAAT_MAXSCORE","bm25_k1":1.2,"bm25_b":0.75}
                }
            )
        except:
            pass
        self.collection.load()

    def insert(self, entities: List[dict]) -> None:
        self.collection.insert(entities)
        self.collection.flush()

# ── FULL INGEST PIPELINE ───────────────────────────────────────────────────────
def ingest_pdf(path: str, drop_collection: bool = False) -> int:
    """
    Chunk, embed, and ingest a PDF into Milvus.
    If drop_collection=True, the collection is dropped first.
    Returns number of chunks inserted.
    """
    chunks = chunk_pdf(path)
    emb = Embeddor()
    texts = [c["text"] for c in chunks]
    vectors = emb.embed(texts)

    entities = []
    for c, v in zip(chunks, vectors):
        entities.append({
            "start_page":  c["start_page"],
            "end_page":    c["end_page"],
            "chunk_page":  c["chunk_page"],
            "section":     c["section"],
            "subsection":  c.get("subsection",""),
            "text":        c["text"],
            "embedding":   v
        })

    store = MilvusVectorStore(drop_collection=drop_collection)
    store.insert(entities)
    return len(entities)
