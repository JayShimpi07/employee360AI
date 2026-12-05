import re
import math
import hashlib
from typing import List, Dict, Any, Tuple
import numpy as np

# Common English stopwords to discount in dense projection and lexical matching
STOPWORDS = {
    'a', 'about', 'above', 'after', 'again', 'against', 'all', 'am', 'an', 'and', 'any', 'are', 'aren',
    'as', 'at', 'be', 'because', 'been', 'before', 'being', 'below', 'between', 'both', 'but', 'by',
    'can', 'could', 'did', 'do', 'does', 'doing', 'don', 'down', 'during', 'each', 'few', 'for', 'from',
    'further', 'had', 'has', 'have', 'having', 'he', 'her', 'here', 'hers', 'herself', 'him', 'himself',
    'his', 'how', 'i', 'if', 'in', 'into', 'is', 'it', 'its', 'itself', 'just', 'me', 'more', 'most',
    'my', 'myself', 'no', 'nor', 'not', 'now', 'of', 'off', 'on', 'once', 'only', 'or', 'other', 'our',
    'ours', 'ourselves', 'out', 'over', 'own', 'same', 'she', 'should', 'so', 'some', 'such', 'than',
    'that', 'the', 'their', 'theirs', 'them', 'themselves', 'then', 'there', 'these', 'they', 'this',
    'those', 'through', 'to', 'too', 'under', 'until', 'up', 'very', 'was', 'we', 'were', 'what', 'when',
    'where', 'which', 'while', 'who', 'whom', 'why', 'with', 'you', 'your', 'yours', 'yourself', 'yourselves'
}

# Domain terminology synonyms for HR, Engineering Standards, and IT Security
DOMAIN_SYNONYMS: Dict[str, List[str]] = {
    'leave': ['pto', 'vacation', 'holiday', 'absence', 'sick', 'leaves', 'timeoff', 'days'],
    'leaves': ['leave', 'pto', 'vacation', 'holiday', 'absence', 'sick', 'timeoff'],
    'pto': ['leave', 'vacation', 'holiday', 'paid time off', 'leaves'],
    'vacation': ['leave', 'pto', 'holiday', 'leaves'],
    'sla': ['turnaround', 'review', 'hours', 'sla', 'timeline', 'coverage', 'approval'],
    'review': ['pr', 'pull request', 'approval', 'code review', 'peer', 'reviews'],
    'reviews': ['review', 'pr', 'pull request', 'approval', 'code review', 'peer'],
    'pr': ['pull request', 'code review', 'peer approval', 'review'],
    'laptop': ['macbook', 'thinkpad', 'workstation', 'hardware', 'computer', 'device'],
    'hardware': ['laptop', 'macbook', 'thinkpad', 'workstation', 'monitor', 'peripherals', 'asset'],
    'remote': ['wfh', 'home office', 'work from home', 'telecommute', 'hybrid', 'stipend'],
    'test': ['coverage', 'unit test', 'pytest', 'regression', 'testing', 'tests'],
    'coverage': ['test', 'unit test', 'regression', 'suite', 'testing'],
}

def stem_word(w: str) -> str:
    """Lightweight suffix stemmer for morphological root alignment."""
    w = w.lower().strip()
    if w.endswith('leaves'):
        return 'leav'
    for suffix in ('ing', 'tion', 'tions', 'ies', 'es', 'ed', 'ment', 'ments', 's', 'e'):
        if len(w) > len(suffix) + 2 and w.endswith(suffix):
            w = w[:-len(suffix)]
            break
    return w

class GroundedRAGEngine:
    """
    Lightweight, deterministic local RAG Engine.
    Performs text chunking, dense semantic embedding projection (384-dim),
    and hybrid similarity search with confidence gating.
    """

    DIMENSION = 384

    @classmethod
    def chunk_document(cls, text: str, chunk_size: int = 350, overlap: int = 50) -> List[Dict[str, Any]]:
        """
        Splits text into overlapping semantic paragraph chunks.
        """
        paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
        chunks = []
        chunk_idx = 0

        for para in paragraphs:
            # If paragraph is within reasonable size, treat as chunk
            if len(para) <= chunk_size:
                chunks.append({
                    "chunk_index": chunk_idx,
                    "content": para,
                    "length": len(para)
                })
                chunk_idx += 1
            else:
                # Split by sentences
                sentences = re.split(r'(?<=[.!?])\s+', para)
                current_chunk = ""
                for sent in sentences:
                    if len(current_chunk) + len(sent) < chunk_size:
                        current_chunk += " " + sent if current_chunk else sent
                    else:
                        if current_chunk:
                            chunks.append({
                                "chunk_index": chunk_idx,
                                "content": current_chunk.strip(),
                                "length": len(current_chunk.strip())
                            })
                            chunk_idx += 1
                        current_chunk = sent
                if current_chunk:
                    chunks.append({
                        "chunk_index": chunk_idx,
                        "content": current_chunk.strip(),
                        "length": len(current_chunk.strip())
                    })
                    chunk_idx += 1

        return chunks

    @classmethod
    def generate_embedding(cls, text: str) -> List[float]:
        """
        Generates a normalized 384-dimensional dense semantic embedding vector.
        Uses stopword-calibrated feature projection and character n-gram hashing.
        """
        clean_text = text.lower().strip()
        tokens = re.findall(r'\b[a-z0-9_-]+\b', clean_text)
        
        vec = np.zeros(cls.DIMENSION, dtype=np.float32)

        if not tokens:
            return vec.tolist()

        # Word & Subword Feature Projection
        for token in tokens:
            # Discount common grammatical stopwords so domain terms dominate
            weight = 0.25 if token in STOPWORDS else 2.5
            h1 = int(hashlib.md5(token.encode('utf-8')).hexdigest(), 16) % cls.DIMENSION
            vec[h1] += weight

            # Secondary character trigram hashes for partial / morphological matching
            if len(token) >= 3 and token not in STOPWORDS:
                for j in range(len(token) - 2):
                    trigram = token[j:j+3]
                    h2 = int(hashlib.sha256(trigram.encode('utf-8')).hexdigest(), 16) % cls.DIMENSION
                    vec[h2] += 0.5

        # L2 Normalization
        norm = np.linalg.norm(vec)
        if norm > 0:
            vec = vec / norm

        return vec.tolist()

    @classmethod
    def cosine_similarity(cls, vec_a: List[float], vec_b: List[float]) -> float:
        """
        Computes cosine similarity between two vectors (-1.0 to 1.0).
        """
        a = np.array(vec_a, dtype=np.float32)
        b = np.array(vec_b, dtype=np.float32)
        norm_a = np.linalg.norm(a)
        norm_b = np.linalg.norm(b)
        if norm_a == 0 or norm_b == 0:
            return 0.0
        return float(np.dot(a, b) / (norm_a * norm_b))

    @classmethod
    def hybrid_similarity(
        cls, query: str, chunk_content: str, query_vec: List[float], chunk_vec: List[float]
    ) -> float:
        """
        Calibrated hybrid scoring combining dense vector projection (50%)
        with lexical stem & domain synonym alignment (50%).
        """
        # 1. Dense Cosine Similarity
        cos_sim = cls.cosine_similarity(query_vec, chunk_vec)

        # 2. Lexical & Morphological Token Alignment
        q_tokens = [w for w in re.findall(r'\b[a-z0-9_-]+\b', query.lower()) if w not in STOPWORDS]
        if not q_tokens:
            return max(0.0, float(cos_sim))

        chunk_tokens = re.findall(r'\b[a-z0-9_-]+\b', chunk_content.lower())
        chunk_stems = {stem_word(w) for w in chunk_tokens} | set(chunk_tokens)

        exact_matches = 0
        syn_matches = 0
        for t in q_tokens:
            st = stem_word(t)
            if t in chunk_tokens or st in chunk_stems:
                exact_matches += 1
            elif any(syn in chunk_tokens or stem_word(syn) in chunk_stems for syn in DOMAIN_SYNONYMS.get(t, [])):
                syn_matches += 1

        match_ratio = (exact_matches * 1.0 + syn_matches * 0.75) / max(len(q_tokens), 1)

        # Character n-gram Jaccard on non-stopword tokens
        clean_q = ' '.join(q_tokens)
        q_trigrams = {clean_q[i:i+3] for i in range(len(clean_q)-2)}
        c_trigrams = {chunk_content.lower()[i:i+3] for i in range(len(chunk_content)-2)}
        jaccard = len(q_trigrams & c_trigrams) / max(len(q_trigrams | c_trigrams), 1)

        lexical_score = min(1.0, match_ratio * 0.75 + jaccard * 1.5)

        # Weighted hybrid combination
        final_score = 0.50 * max(0.0, cos_sim) + 0.50 * lexical_score
        return float(min(0.98, max(0.0, final_score)))

    @classmethod
    def search_similar(
        cls, query: str, chunks: List[Dict[str, Any]], top_k: int = 3, threshold: float = 0.20
    ) -> List[Dict[str, Any]]:
        """
        Scores all chunks against query and returns top-k results above similarity threshold.
        """
        query_vec = cls.generate_embedding(query)
        scored = []

        for chunk in chunks:
            chunk_content = chunk.get("content", "")
            # Recompute or use embedding
            chunk_vec = chunk.get("embedding") or cls.generate_embedding(chunk_content)
            sim = cls.hybrid_similarity(query, chunk_content, query_vec, chunk_vec)
            if sim >= threshold:
                scored.append({
                    "chunk_index": chunk.get("chunk_index", 0),
                    "content": chunk_content,
                    "similarity": round(sim, 4),
                    "document_id": chunk.get("document_id")
                })

        scored.sort(key=lambda x: x["similarity"], reverse=True)
        return scored[:top_k]
