from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.tools.base import ToolDefinition
from app.tools.files.policy import (
    FileAccessError,
    is_hidden_or_noise,
    knowledge_root,
    read_text,
    relative_label,
)

KNOWLEDGE_SUFFIXES = {".md", ".markdown", ".txt"}
MAX_FILES = 300
MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_CHUNKS = 3000
CHUNK_CHARS = 600
CHUNK_OVERLAP = 80
MODES = ("keyword", "semantic", "hybrid")

_ASCII_WORD = re.compile(r"[a-z0-9][a-z0-9_.\-+]*")
_CJK_CHAR = re.compile(r"[\u4e00-\u9fff]")
_HEADING = re.compile(r"^#\s+(.+)$", re.MULTILINE)


@dataclass(slots=True)
class Chunk:
    source: str
    title: str
    index: int
    text: str
    keyword_tokens: list[str]
    semantic_tokens: list[str]


def _split_chunks(text: str) -> list[str]:
    paragraphs = [item.strip() for item in re.split(r"\n\s*\n", text) if item.strip()]
    if not paragraphs:
        return []
    chunks: list[str] = []
    buffer = ""
    for paragraph in paragraphs:
        while len(paragraph) > CHUNK_CHARS:
            if buffer:
                chunks.append(buffer)
                buffer = ""
            chunks.append(paragraph[:CHUNK_CHARS])
            paragraph = paragraph[CHUNK_CHARS - CHUNK_OVERLAP :]
        if not buffer:
            buffer = paragraph
        elif len(buffer) + len(paragraph) + 1 <= CHUNK_CHARS:
            buffer = f"{buffer}\n{paragraph}"
        else:
            chunks.append(buffer)
            buffer = paragraph
    if buffer:
        chunks.append(buffer)
    return chunks


def _keyword_tokens(text: str) -> list[str]:
    """关键词检索词元：英文词 + 中文二元组。

    不使用单字，避免“子/的/成”等单字命中造成虚假相关。
    """
    lowered = text.lower()
    tokens = _ASCII_WORD.findall(lowered)
    cjk = _CJK_CHAR.findall(lowered)
    tokens.extend(f"{cjk[i]}{cjk[i + 1]}" for i in range(len(cjk) - 1))
    return tokens


def _semantic_tokens(text: str) -> list[str]:
    """字符 n-gram 向量使用的词元：英文词 + 中文二元组 + 三元组。"""
    lowered = text.lower()
    tokens = _ASCII_WORD.findall(lowered)
    cjk = _CJK_CHAR.findall(lowered)
    tokens.extend(f"{cjk[i]}{cjk[i + 1]}" for i in range(len(cjk) - 1))
    tokens.extend(
        f"{cjk[i]}{cjk[i + 1]}{cjk[i + 2]}" for i in range(len(cjk) - 2)
    )
    return tokens


def _load_corpus(root: Path) -> tuple[list[Chunk], dict[str, Any]]:
    if not root.exists() or not root.is_dir():
        raise FileAccessError(
            f"知识库目录不存在或不是目录：{root}；请先放入知识文档再检索。"
        )
    files = []
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        if any(is_hidden_or_noise(part) for part in path.relative_to(root).parts):
            continue
        if path.suffix.lower() not in KNOWLEDGE_SUFFIXES:
            continue
        if path.stat().st_size > MAX_FILE_BYTES:
            continue
        files.append(path)
    files.sort(key=lambda item: item.as_posix())
    truncated = len(files) > MAX_FILES
    files = files[:MAX_FILES]

    chunks: list[Chunk] = []
    for path in files:
        text, _encoding = read_text(path)
        title_match = _HEADING.search(text)
        title = title_match.group(1).strip() if title_match else path.stem
        source = relative_label(path, root)
        for index, piece in enumerate(_split_chunks(text)):
            if len(chunks) >= MAX_CHUNKS:
                truncated = True
                break
            chunks.append(
                Chunk(
                    source=source,
                    title=title,
                    index=index,
                    text=piece,
                    keyword_tokens=_keyword_tokens(piece),
                    semantic_tokens=_semantic_tokens(piece),
                )
            )
        if len(chunks) >= MAX_CHUNKS:
            break

    if not chunks:
        raise FileAccessError(
            f"知识库目录中没有可检索的文档（支持 .md/.txt）：{root}"
        )
    meta = {
        "root": str(root),
        "corpus_files": len({chunk.source for chunk in chunks}),
        "corpus_chunks": len(chunks),
        "truncated": truncated,
    }
    return chunks, meta


def _idf(documents: list[list[str]]) -> dict[str, float]:
    total = len(documents)
    df: Counter[str] = Counter()
    for tokens in documents:
        df.update(set(tokens))
    return {
        token: math.log((total + 1) / (count + 1)) + 1.0
        for token, count in df.items()
    }


def _bm25(
    query_tokens: list[str],
    doc_tokens: list[str],
    idf: dict[str, float],
    avgdl: float,
    k1: float = 1.5,
    b: float = 0.75,
) -> float:
    if not query_tokens or not doc_tokens:
        return 0.0
    tf = Counter(doc_tokens)
    dl = len(doc_tokens)
    score = 0.0
    for token in set(query_tokens):
        frequency = tf.get(token, 0)
        if not frequency:
            continue
        denominator = frequency + k1 * (1 - b + b * dl / max(avgdl, 1e-9))
        score += idf.get(token, 0.0) * frequency * (k1 + 1) / denominator
    return score


def _cosine(
    query_tokens: list[str], doc_tokens: list[str], idf: dict[str, float]
) -> float:
    if not query_tokens or not doc_tokens:
        return 0.0
    query = Counter(query_tokens)
    document = Counter(doc_tokens)
    shared = query.keys() & document.keys()
    if not shared:
        return 0.0
    dot = sum(
        idf.get(token, 0.0) ** 2 * query[token] * document[token] for token in shared
    )
    query_norm = math.sqrt(
        sum((idf.get(token, 0.0) * value) ** 2 for token, value in query.items())
    )
    doc_norm = math.sqrt(
        sum((idf.get(token, 0.0) * value) ** 2 for token, value in document.items())
    )
    if not query_norm or not doc_norm:
        return 0.0
    return dot / (query_norm * doc_norm)


def _snippet(text: str, query: str, limit: int = 300) -> str:
    flattened = " ".join(text.split())
    if len(flattened) <= limit:
        return flattened
    lowered = flattened.lower()
    position = lowered.find(query.lower())
    if position < 0:
        for token in _keyword_tokens(query):
            position = lowered.find(token)
            if position >= 0:
                break
    if position < 0:
        return flattened[:limit]
    start = max(0, position - limit // 4)
    return flattened[start : start + limit]


def search(
    question: str, *, mode: str = "hybrid", top_k: int = 5, min_score: float = 0.12
) -> dict[str, Any]:
    root = knowledge_root()
    chunks, meta = _load_corpus(root)

    query_keyword = _keyword_tokens(question)
    query_semantic = _semantic_tokens(question)
    if not query_keyword:
        raise ValueError("question 中没有可用于检索的有效词元")

    keyword_idf = _idf([chunk.keyword_tokens for chunk in chunks])
    semantic_idf = _idf([chunk.semantic_tokens for chunk in chunks])
    avgdl = sum(len(chunk.keyword_tokens) for chunk in chunks) / len(chunks)

    scored: list[tuple[float, Chunk, float, float]] = []
    for chunk in chunks:
        bm25_raw = _bm25(query_keyword, chunk.keyword_tokens, keyword_idf, avgdl)
        bm25_ratio = bm25_raw / (bm25_raw + 1.0) if bm25_raw > 0 else 0.0
        cosine = _cosine(query_semantic, chunk.semantic_tokens, semantic_idf)
        if mode == "keyword":
            score = bm25_ratio
        elif mode == "semantic":
            score = cosine
        else:
            score = 0.55 * bm25_ratio + 0.45 * cosine
        scored.append((score, chunk, bm25_ratio, cosine))

    scored.sort(key=lambda item: item[0], reverse=True)
    results: list[dict[str, Any]] = []
    for score, chunk, bm25_ratio, cosine in scored:
        # 零分片段永远不返回：避免“检索不到”被伪装成低置信度知识库内容
        if score <= 0 or score < min_score:
            continue
        present = [
            token
            for token in set(query_keyword)
            if token in chunk.keyword_tokens
        ]
        present.sort(key=lambda token: keyword_idf.get(token, 0.0), reverse=True)
        results.append(
            {
                "source": chunk.source,
                "title": chunk.title,
                "chunk_index": chunk.index,
                "score": round(score, 4),
                "keyword_score": round(bm25_ratio, 4),
                "semantic_score": round(cosine, 4),
                "snippet": _snippet(chunk.text, question),
                "matched_terms": present[:6],
            }
        )
        if len(results) >= top_k:
            break

    method = {
        "keyword": "BM25 关键词检索",
        "semantic": "字符 n-gram TF-IDF 向量余弦相似度（本地向量检索，未使用神经嵌入模型）",
        "hybrid": "BM25 与字符 n-gram 向量的加权混合检索（权重 0.55/0.45）",
    }[mode]
    return {
        "query": question,
        "mode": mode,
        "retrieval": {
            "method": method,
            "vector_model": "tfidf_char_ngram" if mode != "keyword" else None,
            **meta,
        },
        "count": len(results),
        "results": results,
        "no_results": not results,
        "note": (
            "未在知识库中检索到足够相关的内容：不得把模型自带知识当作知识库事实，"
            "也不得编造知识库来源。"
            if not results
            else "结果来自本地知识库文档片段，引用时必须标注 source；"
            "片段之外的内容不能当作该文档的结论。"
        ),
    }


async def knowledge_retrieval(arguments: dict[str, Any]) -> dict[str, Any]:
    question = arguments.get("question")
    if not isinstance(question, str) or not question.strip():
        raise ValueError("question 必须是非空字符串")
    question = question.strip()
    if len(question) > 300:
        raise ValueError("question 长度不能超过 300")
    mode = arguments.get("mode", "hybrid")
    if mode not in MODES:
        raise ValueError("mode 必须是 keyword、semantic 或 hybrid")
    top_k = arguments.get("top_k", 5)
    if isinstance(top_k, bool) or not isinstance(top_k, int):
        raise ValueError("top_k 必须是整数")
    if not 1 <= top_k <= 10:
        raise ValueError("top_k 必须在 1 到 10 之间")
    min_score = arguments.get("min_score", 0.12)
    if isinstance(min_score, bool) or not isinstance(min_score, (int, float)):
        raise ValueError("min_score 必须是数字")
    if not 0.0 <= float(min_score) <= 1.0:
        raise ValueError("min_score 必须在 0 到 1 之间")

    return search(question, mode=mode, top_k=top_k, min_score=float(min_score))


def build_tool() -> ToolDefinition:
    return ToolDefinition(
        name="knowledge_retrieval",
        description=(
            "从项目本地知识库（Markdown/TXT 文档）检索相关内容，支持关键词 BM25、"
            "字符 n-gram 向量与混合检索，返回来源文件名、片段与匹配词。"
            "检索不到时明确返回空结果，不冒充知识库事实。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "question": {"type": "string", "description": "要检索的问题或关键词"},
                "mode": {
                    "type": "string",
                    "enum": list(MODES),
                    "default": "hybrid",
                    "description": "关键词 / 向量 / 混合检索",
                },
                "top_k": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 10,
                    "default": 5,
                    "description": "返回的片段数上限",
                },
                "min_score": {
                    "type": "number",
                    "minimum": 0,
                    "maximum": 1,
                    "default": 0.12,
                    "description": "相关性阈值，低于该值的片段不会返回",
                },
            },
            "required": ["question"],
            "additionalProperties": False,
        },
        handler=knowledge_retrieval,
        timeout_seconds=20.0,
        category="file",
        risk_level="medium",
        security_level="restricted",
        tags=["knowledge", "retrieval", "search", "rag"],
    )
