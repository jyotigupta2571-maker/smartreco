"""
ChromaDB vector store wrapper.
Handles dual-write: products are embedded and stored here for semantic retrieval.
"""
import os
import chromadb
from chromadb.config import Settings

_client = None
_collection = None

COLLECTION_NAME = "products"


def _get_collection():
    global _client, _collection
    if _collection is not None:
        return _collection

    persist_dir = os.environ.get("CHROMA_PERSIST_DIR", "./chroma_db")
    _client = chromadb.PersistentClient(
        path=persist_dir,
        settings=Settings(anonymized_telemetry=False),
    )
    _collection = _client.get_or_create_collection(
        name=COLLECTION_NAME,
        metadata={"hnsw:space": "cosine"},
    )
    return _collection


def upsert_product(product):
    """Add or update a product in the vector store."""
    col = _get_collection()
    col.upsert(
        ids=[str(product.id)],
        documents=[product.chroma_text()],
        metadatas=[{
            "product_id": product.id,
            "title": product.title,
            "category": product.category,
            "level": product.level,
            "price": float(product.price),
            "tags": product.tags or "",
        }],
    )


def delete_product(product_id: int):
    """Remove a product from the vector store."""
    col = _get_collection()
    try:
        col.delete(ids=[str(product_id)])
    except Exception:
        pass  # May not exist


def query_products(query_text: str, n_results: int = 5, category_filter: str = None):
    """
    Semantic search over products.
    Returns list of dicts with product_id, title, category, distance.
    """
    col = _get_collection()

    count = col.count()
    if count == 0:
        return []

    actual_n = min(n_results, count)

    where = None
    if category_filter:
        where = {"category": {"$eq": category_filter}}

    results = col.query(
        query_texts=[query_text],
        n_results=actual_n,
        where=where,
        include=["documents", "metadatas", "distances"],
    )

    items = []
    if results and results["ids"]:
        for i, doc_id in enumerate(results["ids"][0]):
            meta = results["metadatas"][0][i]
            items.append({
                "product_id": int(doc_id),
                "title": meta.get("title", ""),
                "category": meta.get("category", ""),
                "distance": results["distances"][0][i],
            })
    return items


def rebuild_from_products(products):
    """Rebuild the entire vector store from the product list (used on startup)."""
    if not products:
        return
    col = _get_collection()
    col.upsert(
        ids=[str(p.id) for p in products],
        documents=[p.chroma_text() for p in products],
        metadatas=[{
            "product_id": p.id,
            "title": p.title,
            "category": p.category,
            "level": p.level,
            "price": float(p.price),
            "tags": p.tags or "",
        } for p in products],
    )
