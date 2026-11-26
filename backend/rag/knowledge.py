"""Per-course semantic RAG using SentenceTransformers + FAISS."""
from __future__ import annotations
from pathlib import Path
from typing import Any
import hashlib, json, re, threading, math, os
import numpy as np
from pypdf import PdfReader
from config import PAPERS_DIR, EMBEDDING_MODEL, EMBEDDING_DEVICE, EMBEDDING_BATCH_SIZE

COURSES_DIR = PAPERS_DIR / "courses"
QUERY_PREFIX = "为这个句子生成表示以用于检索相关文章："
_model = None
_model_name = None
_lock = threading.RLock()
_cache: dict[str, tuple[Any, list[dict[str, Any]]]] = {}

def normalize_course(course: str | None) -> str:
    name = (course or "通用课程").strip()[:120] or "通用课程"
    slug = hashlib.sha1(name.encode("utf-8")).hexdigest()[:12]
    return name, slug

def _paths(course: str | None):
    name, slug = normalize_course(course)
    folder = COURSES_DIR / slug
    folder.mkdir(parents=True, exist_ok=True)
    return name, folder, folder / "knowledge.faiss", folder / "metadata.json", folder / "uploads"

def split_text(text: str, size: int = 900, overlap: int = 150) -> list[str]:
    text = re.sub(r"\n{3,}", "\n\n", text.replace("\x00", " ")).strip()
    if not text: return []
    out, start = [], 0
    while start < len(text):
        end = min(len(text), start + size)
        if end < len(text):
            boundary = max(text.rfind("\n", start + size // 2, end), text.rfind("。", start + size // 2, end), text.rfind("；", start + size // 2, end), text.rfind(".", start + size // 2, end))
            if boundary > start: end = boundary + 1
        part = text[start:end].strip()
        if part: out.append(part)
        if end >= len(text): break
        start = max(start + 1, end - overlap)
    return out

def _load_model():
    global _model, _model_name
    with _lock:
        if _model is not None and _model_name == EMBEDDING_MODEL: return _model
        try: from sentence_transformers import SentenceTransformer
        except ImportError as exc: raise RuntimeError("缺少语义检索依赖，请执行 pip install -r requirements.txt") from exc
        try: _model = SentenceTransformer(EMBEDDING_MODEL, device=EMBEDDING_DEVICE or None)
        except Exception as exc: raise RuntimeError(f"无法加载 Embedding 模型 {EMBEDDING_MODEL}；首次运行需下载模型，或配置本地模型目录。") from exc
        _model_name = EMBEDDING_MODEL
        return _model

def _embed(texts: list[str]) -> np.ndarray:
    if not texts: return np.zeros((0, 0), dtype="float32")
    vectors = _load_model().encode(texts, batch_size=EMBEDDING_BATCH_SIZE, show_progress_bar=False, convert_to_numpy=True, normalize_embeddings=True)
    return np.asarray(vectors, dtype="float32")

def _faiss():
    try: import faiss; return faiss
    except ImportError as exc: raise RuntimeError("缺少 FAISS，请执行 pip install -r requirements.txt") from exc

def _load(course: str | None):
    name, folder, index_path, meta_path, uploads = _paths(course)
    key = normalize_course(course)[1]
    if key in _cache: return name, _cache[key][0], _cache[key][1], folder, uploads
    index, items = None, []
    if index_path.exists() and meta_path.exists():
        try:
            idx = _faiss().read_index(str(index_path)); meta = json.loads(meta_path.read_text(encoding="utf-8"))
            if len(meta.get("items", [])) == idx.ntotal and meta.get("embedding_model") == EMBEDDING_MODEL: index, items = idx, meta["items"]
        except Exception: pass
    _cache[key] = (index, items)
    return name, index, items, folder, uploads

def _save(course: str | None, items: list[dict[str, Any]], texts: list[str] | None = None):
    name, folder, index_path, meta_path, uploads = _paths(course)
    if texts is None: texts = [x["text"] for x in items]
    vectors = _embed(texts) if texts else np.zeros((0, 0), dtype="float32")
    index = None
    if len(vectors):
        index = _faiss().IndexFlatIP(int(vectors.shape[1])); index.add(vectors); _faiss().write_index(index, str(index_path))
    else: index_path.unlink(missing_ok=True)
    meta_path.write_text(json.dumps({"course": name, "embedding_model": EMBEDDING_MODEL, "items": items}, ensure_ascii=False, indent=2), encoding="utf-8")
    _cache[normalize_course(course)[1]] = (index, items)

def extract_document(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return "\n\n".join(page.extract_text() or "" for page in PdfReader(str(path)).pages).strip()
    if suffix == ".docx":
        from docx import Document
        doc = Document(str(path))
        return "\n".join(p.text for p in doc.paragraphs if p.text.strip()).strip()
    if suffix == ".pptx":
        from pptx import Presentation
        prs = Presentation(str(path)); parts=[]
        for i, slide in enumerate(prs.slides, 1):
            texts=[shape.text for shape in slide.shapes if getattr(shape, "has_text_frame", False) and shape.text.strip()]
            if texts: parts.append(f"[幻灯片 {i}]\n" + "\n".join(texts))
        return "\n\n".join(parts).strip()
    if suffix in {".txt", ".md"}:
        return path.read_text(encoding="utf-8-sig").strip()
    raise ValueError("不支持的文件格式")

def index_file(path: Path, course: str = "通用课程") -> dict[str, Any]:
    text = extract_document(path)
    if not text: raise ValueError("没有从 PDF 中提取到可检索文本；扫描件请先 OCR。")
    chunks = split_text(text)
    with _lock:
        name, index, items, folder, uploads = _load(course)
        retained = [x for x in items if x.get("filename") != path.name]
        additions = [{"course": name, "filename": path.name, "chunk_id": i + 1, "text": chunk, "page": None} for i, chunk in enumerate(chunks)]
        _save(name, retained + additions)
    return {"course": name, "filename": path.name, "chunks": len(chunks), "characters": len(text), "embedding_model": EMBEDDING_MODEL, "index_type": "FAISS + BM25 hybrid (cosine similarity)", "status": "indexed"}

def _tokens(text: str) -> list[str]:
    # Character bigrams retain useful Chinese terms without requiring a tokenizer.
    text = (text or "").lower()
    words = re.findall(r"[a-z0-9_]+|[\u4e00-\u9fff]+", text)
    tokens: list[str] = []
    for word in words:
        if re.fullmatch(r"[\u4e00-\u9fff]+", word):
            tokens.extend([word[i:i+2] for i in range(max(1, len(word)-1))] if len(word) > 1 else [word])
        else:
            tokens.append(word)
    return tokens

def _bm25_scores(query: str, items: list[dict[str, Any]]) -> list[float]:
    qtokens = _tokens(query)
    docs = [_tokens(x.get("text", "")) for x in items]
    if not qtokens or not docs: return [0.0] * len(docs)
    n = len(docs); avgdl = sum(map(len, docs)) / max(1, n); k1, b = 1.5, 0.75
    df: dict[str, int] = {}
    for doc in docs:
        for term in set(doc): df[term] = df.get(term, 0) + 1
    scores=[]
    for doc in docs:
        tf: dict[str,int] = {}
        for term in doc: tf[term] = tf.get(term,0)+1
        score=0.0
        for term in qtokens:
            f=tf.get(term,0)
            if not f: continue
            idf=math.log(1+(n-df.get(term,0)+0.5)/(df.get(term,0)+0.5))
            score += idf * (f*(k1+1))/(f+k1*(1-b+b*len(doc)/max(avgdl,1)))
        scores.append(score)
    return scores

def search(query: str, top_k: int = 4, course: str = "通用课程", threshold: float = 0.0, mode: str = "hybrid", rerank: bool = False) -> list[dict[str, Any]]:
    query = (query or "").strip(); threshold = max(-1.0, min(1.0, float(threshold)))
    if not query or top_k < 1: return []
    with _lock:
        name, index, items, folder, uploads = _load(course)
        if not items or index is None or index.ntotal == 0: return []
        vector = _embed([QUERY_PREFIX + query])
        if vector.shape[1] != index.d:
            _save(name, items); name, index, items, folder, uploads = _load(name)
        candidate_k = min(max(int(top_k) * 4, int(top_k)), index.ntotal)
        scores, ids = index.search(vector, candidate_k)
        dense = {int(i): float(sc) for sc, i in zip(scores[0], ids[0]) if i >= 0}
        bm25 = _bm25_scores(query, items)
        bm_order = sorted(range(len(items)), key=lambda i: bm25[i], reverse=True)[:candidate_k]
        if mode == "dense":
            ranked = sorted(dense, key=lambda i: dense[i], reverse=True)
        elif mode == "bm25":
            ranked = bm_order
        else:
            # Reciprocal Rank Fusion combines lexical and semantic rankings.
            dense_order = sorted(dense, key=lambda i: dense[i], reverse=True)
            rrf = {}
            for rank, idx in enumerate(dense_order, 1): rrf[idx] = rrf.get(idx, 0) + 1/(60+rank)
            for rank, idx in enumerate(bm_order, 1): rrf[idx] = rrf.get(idx, 0) + 1/(60+rank)
            ranked = sorted(rrf, key=rrf.get, reverse=True)
        results=[]
        for idx in ranked:
            item = items[idx]
            # Threshold always uses cosine similarity, not the fused score.
            cosine = dense.get(idx)
            if cosine is None:
                cosine = float(np.dot(vector[0], index.reconstruct(int(idx))))
            if cosine < threshold: continue
            results.append({**item, "score": round(float(cosine),4), "bm25_score": round(float(bm25[idx]),4), "retrieval_mode": mode})
            if len(results) >= min(index.ntotal, int(top_k) * 4): break
        if rerank and results:
            try:
                from sentence_transformers import CrossEncoder
                global _reranker, _reranker_name
                model_name = os.getenv("RERANKER_MODEL", "")
                if model_name:
                    if globals().get("_reranker") is None or globals().get("_reranker_name") != model_name:
                        globals()["_reranker"] = CrossEncoder(model_name)
                        globals()["_reranker_name"] = model_name
                    pairs = [[query, x["text"]] for x in results]
                    rr = globals()["_reranker"].predict(pairs)
                    results = [dict(x, rerank_score=round(float(sc),4)) for x,sc in zip(results,rr)]
                    results.sort(key=lambda x:x["rerank_score"], reverse=True)
                else:
                    for x in results: x["rerank_warning"] = "未配置 RERANKER_MODEL，未执行重排序"
            except Exception as exc:
                for x in results: x["rerank_warning"] = f"重排序未启用：{exc}"
        return results[:top_k]

def list_documents(course: str | None = None) -> list[dict[str, Any]]:
    if course:
        name, index, items, folder, uploads = _load(course)
        counts = {}
        for x in items: counts[x["filename"]] = counts.get(x["filename"], 0) + 1
        return [{"course": name, "filename": f, "chunks": n} for f, n in sorted(counts.items())]
    result = []
    if COURSES_DIR.exists():
        for meta in COURSES_DIR.glob("*/metadata.json"):
            try:
                data = json.loads(meta.read_text(encoding="utf-8")); counts = {}
                for x in data.get("items", []): counts[x["filename"]] = counts.get(x["filename"], 0) + 1
                result.extend({"course": data.get("course", "通用课程"), "filename": f, "chunks": n} for f, n in counts.items())
            except Exception: continue
    return sorted(result, key=lambda x: (x["course"], x["filename"]))

def index_status(course: str = "通用课程") -> dict[str, Any]:
    name, index, items, folder, uploads = _load(course)
    return {"course": name, "engine": "sentence-transformers + FAISS", "embedding_model": EMBEDDING_MODEL, "indexed_chunks": len(items), "documents": len({x.get("filename") for x in items}), "index_ready": bool(items) and index is not None and index.ntotal > 0, "index_file": "knowledge.faiss", "metadata_file": "metadata.json"}

def evaluate_retrieval(course: str, cases: list[dict[str, Any]], top_k: int = 5, threshold: float = 0.0) -> dict[str, Any]:
    """Evaluate retrieval against cases with expected_filename and/or expected_text substring."""
    rows, hit_count, reciprocal_sum, relevant_count, score_sum, score_n = [], 0, 0.0, 0, 0.0, 0
    for case in cases:
        q = str(case.get("query", "")).strip()
        if not q: continue
        hits = search(q, top_k=top_k, course=course, threshold=threshold)
        filename = case.get("expected_filename"); expected_text = case.get("expected_text")
        rank = next((i + 1 for i, h in enumerate(hits) if (filename and h.get("filename") == filename) or (expected_text and expected_text.lower() in h.get("text", "").lower())), None)
        hit = rank is not None
        hit_count += int(hit); reciprocal_sum += 1 / rank if rank else 0; relevant_count += 1
        score_sum += sum(h["score"] for h in hits); score_n += len(hits)
        rows.append({"query": q, "expected_filename": filename, "hit": hit, "rank": rank, "retrieved": [{"filename": h["filename"], "chunk_id": h["chunk_id"], "score": h["score"], "excerpt": h["text"][:220]} for h in hits]})
    n = len(rows)
    return {"course": course, "cases": n, "top_k": top_k, "threshold": threshold, "hit_rate": round(hit_count/n, 4) if n else 0, "mrr": round(reciprocal_sum/n, 4) if n else 0, "precision_at_k": round(sum((1 if r["hit"] else 0)/max(1, top_k) for r in rows)/n,4) if n else 0, "recall_at_k": round(hit_count/n,4) if n else 0, "ndcg_at_k": round(sum((1/math.log2((r["rank"] or (top_k+1))+1)) if r["hit"] else 0 for r in rows)/n,4) if n else 0, "mean_similarity": round(score_sum/score_n, 4) if score_n else 0, "metrics_note": "指标基于每题单个 expected_filename 或 expected_text 标注；多相关文档场景应扩展标注集。", "results": rows}
