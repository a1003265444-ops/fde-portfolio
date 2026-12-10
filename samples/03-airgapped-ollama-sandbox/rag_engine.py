"""
Enterprise Private RAG Engine with Pre-Filtering Document ACL, Hybrid Retrieval (BM25-like + TF-IDF Vector),
Local Ollama Air-Gapped Adapter (no proxy, no cloud fallback), and SQLite Trace/Audit Logging.
Zero external dependencies (Python 3.9+ stdlib).
"""
import json
import math
import os
import re
import sqlite3
import time
import urllib.request
from collections import Counter
from pathlib import Path
from typing import Dict, List, Tuple

VALID_ROLES = {"SALES", "FINANCE", "RD", "ADMIN"}


STOP_CHARS = set("的了和是在为与及多少什么怎么如何吗呢吧啊个年对中上下来去有不人一二三")


def tokenize(text: str) -> List[str]:
    """Mixed Chinese bigram (primary) + filtered unigram + English/number word tokenizer."""
    text = text.lower()
    words = re.findall(r"[a-z0-9_.\-]{2,}", text)
    cjk_runs = re.findall(r"[\u4e00-\u9fff]+", text)
    cjk_tokens: List[str] = []
    for run in cjk_runs:
        for i in range(len(run)):
            if i + 1 < len(run):
                bg = run[i : i + 2]
                cjk_tokens.append(bg)
                cjk_tokens.append(bg)  # boost meaningful Chinese bigrams
            elif run[i] not in STOP_CHARS:
                cjk_tokens.append(run[i])
    return words + cjk_tokens


class EnterprisePrivateRAG:
    def __init__(self, docs_dir: Path, db_path: Path):
        self.docs_dir = Path(docs_dir)
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.chunks: List[Dict] = []
        self.idf: Dict[str, float] = {}
        self.avgdl: float = 1.0
        self._init_db()
        self.reindex()

    def _init_db(self) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS trace_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    user_role TEXT NOT NULL,
                    query TEXT NOT NULL,
                    matched_chunks INTEGER NOT NULL,
                    acl_blocked_hits INTEGER NOT NULL,
                    retrieval_ms REAL NOT NULL,
                    llm_ms REAL NOT NULL,
                    total_ms REAL NOT NULL,
                    est_tokens INTEGER NOT NULL,
                    llm_mode TEXT NOT NULL,
                    citations_json TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def reindex(self) -> int:
        """Load markdown docs, parse ACL metadata, split by section headings, and build hybrid index."""
        self.chunks = []
        chunk_idx = 0
        for path in sorted(self.docs_dir.glob("*.md")):
            raw = path.read_text(encoding="utf-8")
            lines = raw.splitlines()
            doc_title = lines[0].lstrip("# ").strip() if lines else path.stem

            roles_match = re.search(r"部门权限[：:]\s*([A-Za-z,]+)", raw)
            acl_roles = (
                [r.strip().upper() for r in roles_match.group(1).split(",") if r.strip()]
                if roles_match
                else ["ADMIN"]
            )
            sec_match = re.search(r"文档密级[：:]\s*(.+)", raw)
            classification = sec_match.group(1).strip() if sec_match else "受限"

            # Split into sections by '## '
            sections = re.split(r"(?m)^##\s+", raw)
            for s_i, sec in enumerate(sections[1:], start=1):
                sec_lines = [ln.strip() for ln in sec.strip().splitlines() if ln.strip()]
                if not sec_lines:
                    continue
                sec_title = sec_lines[0]
                body = "\n".join(sec_lines[1:]).strip()
                if not body:
                    continue
                chunk_idx += 1
                full_text = f"{doc_title} {sec_title}\n{body}"
                tokens = tokenize(full_text)
                tf = Counter(tokens)
                self.chunks.append(
                    {
                        "chunk_id": f"CHK-{chunk_idx:03d}",
                        "doc_file": path.name,
                        "doc_title": doc_title,
                        "section": sec_title,
                        "body": body,
                        "acl_roles": acl_roles,
                        "classification": classification,
                        "tokens": tokens,
                        "tf": tf,
                        "dl": len(tokens),
                    }
                )

        n_docs = max(len(self.chunks), 1)
        df: Counter = Counter()
        for ch in self.chunks:
            for term in set(ch["tokens"]):
                df[term] += 1
        self.idf = {t: math.log(1 + (n_docs - freq + 0.5) / (freq + 0.5)) for t, freq in df.items()}
        self.avgdl = sum(ch["dl"] for ch in self.chunks) / n_docs
        for ch in self.chunks:
            vec = {t: (cnt / max(ch["dl"], 1)) * self.idf.get(t, 0.0) for t, cnt in ch["tf"].items()}
            norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
            ch["vec"] = vec
            ch["norm"] = norm
        return len(self.chunks)

    @staticmethod
    def is_role_allowed(user_role: str, acl_roles: List[str]) -> bool:
        role = user_role.upper()
        if role == "ADMIN":
            return True
        return "ALL" in acl_roles or role in acl_roles

    def _score_chunk(self, q_tokens: List[str], q_vec: Dict[str, float], q_norm: float, ch: Dict) -> Tuple[float, float, float]:
        # 1. BM25 keyword score
        k1, b = 1.5, 0.75
        bm25 = 0.0
        for t in set(q_tokens):
            f = ch["tf"].get(t, 0)
            if f == 0:
                continue
            idf = self.idf.get(t, 0.0)
            bm25 += idf * (f * (k1 + 1)) / (f + k1 * (1 - b + b * ch["dl"] / self.avgdl))

        # 2. TF-IDF cosine vector similarity
        dot = sum(q_vec[t] * ch["vec"].get(t, 0.0) for t in q_vec)
        cosine = dot / (q_norm * ch["norm"])

        # 3. Hybrid fusion (normalized BM25 + semantic vector proxy)
        bm25_norm = bm25 / (bm25 + 4.0) if bm25 > 0 else 0.0
        hybrid = 0.55 * bm25_norm + 0.45 * cosine
        return round(hybrid, 4), round(bm25_norm, 4), round(cosine, 4)

    def retrieve(self, query: str, user_role: str, top_k: int = 3) -> Dict:
        role = user_role.upper()
        if role not in VALID_ROLES:
            raise ValueError(f"INVALID_ROLE:{user_role}")

        q_tokens = tokenize(query)
        q_tf = Counter(q_tokens)
        q_vec = {t: (cnt / max(len(q_tokens), 1)) * self.idf.get(t, 0.1) for t, cnt in q_tf.items()}
        q_norm = math.sqrt(sum(v * v for v in q_vec.values())) or 1.0

        scored = []
        for ch in self.chunks:
            hybrid, bm25_s, vec_s = self._score_chunk(q_tokens, q_vec, q_norm, ch)
            if hybrid >= 0.24:
                scored.append((hybrid, bm25_s, vec_s, ch))

        if not scored:
            return {"hits": [], "acl_blocked_hits": 0}

        best_score = max(x[0] for x in scored)
        cutoff = max(0.24, best_score * 0.65)

        allowed_hits = []
        blocked_hits = 0

        for hybrid, bm25_s, vec_s, ch in scored:
            if hybrid < cutoff:
                continue
            # STRICT PRE-FILTERING ACL: unauthorized chunks NEVER enter allowed_hits or LLM prompt
            if not self.is_role_allowed(role, ch["acl_roles"]):
                blocked_hits += 1
                continue
            allowed_hits.append(
                {
                    "chunk_id": ch["chunk_id"],
                    "doc_file": ch["doc_file"],
                    "doc_title": ch["doc_title"],
                    "section": ch["section"],
                    "body": ch["body"],
                    "classification": ch["classification"],
                    "acl_roles": ch["acl_roles"],
                    "score": hybrid,
                    "bm25_score": bm25_s,
                    "vector_score": vec_s,
                }
            )

        allowed_hits.sort(key=lambda x: x["score"], reverse=True)
        return {
            "hits": allowed_hits[:top_k],
            "acl_blocked_hits": blocked_hits,
        }

    def _call_local_ollama(self, query: str, context_blocks: List[Dict]) -> Tuple[str, str, int]:
        """Try isolated local Ollama loopback (no proxy, no cloud fallback)."""
        endpoint = os.environ.get("LLM_ENDPOINT", "http://127.0.0.1:11435/api/chat")
        model = os.environ.get("LLM_MODEL", "qwen3.5:9b")
        context_str = "\n\n".join(
            f"[{c['chunk_id']} | {c['doc_title']} - {c['section']}]\n{c['body']}" for c in context_blocks
        )
        prompt = (
            "你是企业内网私有化知识助手。严格仅依据下方【已通过权限校验的参考片段】用简洁中文作答，"
            "必须在关键结论后标注引用编号（如 [CHK-001]）。如果片段没有相关信息，直接回答“当前权限下未检索到相关资料”，严禁编造。\n\n"
            f"【参考片段】\n{context_str}\n\n【用户问题】\n{query}"
        )
        payload = json.dumps(
            {
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "stream": False,
                "options": {"temperature": 0.1, "num_ctx": 4096},
            }
        ).encode("utf-8")

        # Explicitly disable system proxy so requests NEVER leave loopback
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        req = urllib.request.Request(endpoint, data=payload, headers={"Content-Type": "application/json"})
        with opener.open(req, timeout=2.5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            answer = data.get("message", {}).get("content", "").strip()
            tokens = int(data.get("prompt_eval_count", 0)) + int(data.get("eval_count", 0))
            return answer, f"Ollama Local ({model})", max(tokens, len(prompt) // 2)

    def answer(self, query: str, user_role: str, top_k: int = 3, use_ollama: bool = True) -> Dict:
        t0 = time.perf_counter()
        ret = self.retrieve(query, user_role, top_k=top_k)
        t_ret = (time.perf_counter() - t0) * 1000.0

        hits = ret["hits"]
        blocked = ret["acl_blocked_hits"]

        t1 = time.perf_counter()
        if not hits:
            if blocked > 0:
                answer_text = (
                    f"【权限隔离已拦截】当前角色（{user_role.upper()}）无权访问相关受限文档"
                    f"（底层 ACL 预过滤已拦截 {blocked} 条高密级命中片段，未进入大模型上下文）。如需查阅请向管理层申请授权。"
                )
            else:
                answer_text = "当前企业知识库中未检索到与该问题匹配的有效文档片段，为防止幻觉不作推测性回答。"
            llm_mode = "ACL Gate / Zero-Leak"
            est_tokens = 0
        else:
            llm_mode = "Offline Grounded Synthesis"
            est_tokens = sum(len(h["body"]) for h in hits) // 2 + len(query)
            if use_ollama:
                try:
                    answer_text, llm_mode, est_tokens = self._call_local_ollama(query, hits)
                except Exception:
                    # Deterministic grounded synthesis fallback when local Ollama daemon is stopped
                    bullets = [
                        f"• 依据 {h['doc_title']}（{h['section']}）[{h['chunk_id']}]：\n  {h['body']}"
                        for h in hits
                    ]
                    answer_text = "基于当前权限内已核验文档，检索结论如下：\n" + "\n".join(bullets)
            else:
                bullets = [
                    f"• 依据 {h['doc_title']}（{h['section']}）[{h['chunk_id']}]：\n  {h['body']}"
                    for h in hits
                ]
                answer_text = "基于当前权限内已核验文档，检索结论如下：\n" + "\n".join(bullets)

        t_llm = (time.perf_counter() - t1) * 1000.0
        t_total = (time.perf_counter() - t0) * 1000.0

        citations = [
            {
                "chunk_id": h["chunk_id"],
                "doc_title": h["doc_title"],
                "section": h["section"],
                "classification": h["classification"],
                "score": h["score"],
                "bm25_score": h["bm25_score"],
                "vector_score": h["vector_score"],
            }
            for h in hits
        ]

        created_at = time.strftime("%Y-%m-%d %H:%M:%S")
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                INSERT INTO trace_logs
                (created_at, user_role, query, matched_chunks, acl_blocked_hits, retrieval_ms, llm_ms, total_ms, est_tokens, llm_mode, citations_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    created_at,
                    user_role.upper(),
                    query,
                    len(hits),
                    blocked,
                    round(t_ret, 2),
                    round(t_llm, 2),
                    round(t_total, 2),
                    est_tokens,
                    llm_mode,
                    json.dumps(citations, ensure_ascii=False),
                ),
            )
            conn.commit()

        return {
            "user_role": user_role.upper(),
            "query": query,
            "answer": answer_text,
            "citations": citations,
            "acl_blocked_hits": blocked,
            "metrics": {
                "retrieval_ms": round(t_ret, 2),
                "llm_ms": round(t_llm, 2),
                "total_ms": round(t_total, 2),
                "est_tokens": est_tokens,
                "llm_mode": llm_mode,
            },
        }

    def get_traces_and_stats(self, limit: int = 20) -> Dict:
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute("SELECT * FROM trace_logs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
            agg = conn.execute(
                """
                SELECT COUNT(*) as total_q,
                       COALESCE(SUM(acl_blocked_hits), 0) as total_blocked,
                       COALESCE(AVG(retrieval_ms), 0) as avg_ret_ms,
                       COALESCE(SUM(est_tokens), 0) as total_tokens
                FROM trace_logs
                """
            ).fetchone()
        return {
            "stats": {
                "indexed_chunks": len(self.chunks),
                "total_queries": agg["total_q"],
                "total_acl_blocks": agg["total_blocked"],
                "avg_retrieval_ms": round(agg["avg_ret_ms"], 2),
                "total_est_tokens": agg["total_tokens"],
            },
            "traces": [dict(r) for r in rows],
        }
