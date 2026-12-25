import os
import uuid

from fastembed import TextEmbedding
from qdrant_client import QdrantClient, models

COLLECTION = "scam_tactics"
EMBED_MODEL = os.environ.get("EMBED_MODEL", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2")
EMBED_CACHE = os.environ.get("EMBED_CACHE", "/models/embed")


class Rag:
    """Retrieves the guidance that fits what the trainee just said (Urdu or English)."""

    ORDINARY = -1  # index stored for examples of ordinary answers, which need no special guidance

    def __init__(self, url, tactics, ordinary):
        """tactics: {scam id: [tactic, ...]}, each tactic with its 'when' example sentences."""
        self.embedder = TextEmbedding(EMBED_MODEL, cache_dir=EMBED_CACHE)
        self.client = QdrantClient(url=url)
        self.seed(tactics, ordinary)

    def embed(self, texts):
        # Small batches keep the embedding model's working memory low.
        return [v.tolist() for v in self.embedder.embed(texts, batch_size=4)]

    def seed(self, tactics, ordinary):
        """Loads every example sentence into the vector database. Safe to run from every child."""
        rows = [
            (scam, index, example)
            for scam, items in tactics.items()
            for index, tactic in enumerate(items)
            for example in tactic["when"]
        ] + [(scam, self.ORDINARY, example) for scam in tactics for example in ordinary]
        vectors = self.embed([text for _, _, text in rows])
        if not self.client.collection_exists(COLLECTION):
            try:
                self.client.create_collection(
                    COLLECTION,
                    vectors_config=models.VectorParams(size=len(vectors[0]), distance=models.Distance.COSINE),
                )
            except Exception:
                pass  # another child created it first
        self.client.upsert(
            COLLECTION,
            points=[
                models.PointStruct(
                    id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"{scam}:{index}:{text}")),
                    vector=vector,
                    payload={"scam": scam, "tactic": index, "text": text},
                )
                for (scam, index, text), vector in zip(rows, vectors)
            ],
        )

    def match(self, scam, said):
        """Returns (tactic index, similarity 0..1) of the closest example for this scam, or None."""
        hits = self.client.query_points(
            COLLECTION,
            query=self.embed([said])[0],
            query_filter=models.Filter(
                must=[models.FieldCondition(key="scam", match=models.MatchValue(value=scam))]
            ),
            limit=1,
        ).points
        return (hits[0].payload["tactic"], hits[0].score) if hits else None
