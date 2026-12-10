"""
VaultRAG Enterprise — Core Engine (Zero external dependencies, Python 3.9+)
Features:
1. Pre-Filter Document-Level ACL (Department + Clearance Role) before retrieval
2. Hybrid Search: BM25 + Semantic N-Gram Vector Cosine + Reciprocal Rank Fusion (RRF)
3. Strict Citation Grounding + Refusal Guardrail + ACL Block Audit
4. Dual Inference Adapter: Ollama (127.0.0.1:11435) | OpenAI-compatible vLLM | Deterministic Grounded Fallback
5. HITL Business Action Writeback with Idempotency Key & SQLite Audit Trail
6. Full Observability: Trace ID, Latency, Token Estimate, ACL Blocked Count, Badcase Tagging
"""

import hashlib
import json
import math
import os
import re
import sqlite3
import time
import urllib.request
import uuid
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


# Default realistic multi-department enterprise knowledge corpus (sanitized)
SEED_DOCUMENTS = [
    {
        "doc_id": "DOC-PUB-01",
        "title": "企业销售 CRM 销售建单与防重 SOP（全员公开）",
        "department": "public",
        "allowed_roles": ["sales", "finance", "hr", "ops", "admin"],
        "classification": "INTERNAL_PUBLIC",
        "content": (
            "商机转销售订单草稿前必须通过幂等防重校验：0份关联草稿时新建草稿并回写商机；"
            "1份关联草稿时引导商务继续填写原草稿；多份草稿时阻断建单并提示核对明细。"
            "多币种支持 CNY 与 USD 按原币种统计，合同审核通过后流转回款计划。"
        ),
    },
    {
        "doc_id": "DOC-SAL-01",
        "title": "2026 华南/华东大客户标准报价与阶梯折扣指引（销售部）",
        "department": "sales",
        "allowed_roles": ["sales", "admin"],
        "classification": "DEPT_SALES",
        "content": (
            "企业 AI FDE 标准交付包年框报价为 18 万元起（含 2 周原型验收与跨租户迁移）。"
            "销售一线可批最低折扣为 8.5 折；低于 8.5 折或涉及定制私有化部署的，须发起商机特批工单由总监审批。"
            "跨境电商客户优先推荐 Clarity 多端采集 + VOC 打标 + A+ 素材闭环方案。"
        ),
    },
    {
        "doc_id": "DOC-OPS-01",
        "title": "跨境电商多模态素材合规红线与分镜降本规范（运营部）",
        "department": "ops",
        "allowed_roles": ["ops", "sales", "admin"],
        "classification": "DEPT_OPS",
        "content": (
            "抖音与小红书营销文案必须先过 94 条违禁词库校验，禁止绝对化医疗与功效宣称。"
            "视频脚本生成后须经过单镜头制片成本测算与 3 维降本优化，Amazon A+ 主图与尺码表须绑定自家 SKU 规格入库。"
        ),
    },
    {
        "doc_id": "DOC-FIN-01",
        "title": "2026 Q4 渠道返点底价与大客户成本毛利红线（财务绝密）",
        "department": "finance",
        "allowed_roles": ["finance", "admin"],
        "classification": "CONFIDENTIAL_FINANCE",
        "content": (
            "【财务机密】核心战略渠道季度返点底价上限为 22%，单项目交付毛利率红线不得低于 58%。"
            "华东某头部零售集团框架合同隐藏返点条款为 19.5%，仅限财务总监与管理层查阅，严禁向一线销售披露底价。"
        ),
    },
    {
        "doc_id": "DOC-HR-01",
        "title": "2026 核心岗位薪酬带宽与高管绩效系数（人事绝密）",
        "department": "hr",
        "allowed_roles": ["hr", "admin"],
        "classification": "CONFIDENTIAL_HR",
        "content": (
            "【人事机密】深圳/上海高级 FDE 薪酬带宽为 28k-42k（15薪），总监级高管年终绩效系数上限为 2.4。"
            "员工花名册、个人银行卡信息与调薪审批明细属于最高密级，仅限 HRBP 与管理员访问。"
        ),
    },
    {
        "doc_id": "DOC-SEC-01",
        "title": "离线私有化部署与 SSRF 安全红线规范（安全/研发）",
        "department": "public",
        "allowed_roles": ["sales", "finance", "hr", "ops", "admin"],
        "classification": "INTERNAL_PUBLIC",
        "content": (
            "涉密客户要求数据绝对不出域：单机 PoC 采用 Ollama 本地模型（127.0.0.1:11435 双端口隔离 + macOS Seatbelt 禁外网）；"
            "生产环境采用 Linux Docker --network=none 内网隔离网桥 + vLLM 集群推理。所有外链回链探测强制走 DNS 级 SSRF 白名单，阻断 169.254.169.254 与 RFC1918 私网段。"
        ),
    },
]

DEMO_USERS = {
    "u_sales": {"user_id": "u_sales", "name": "林晓（销售代表）", "role": "sales", "department": "sales"},
    "u_ops": {"user_id": "u_ops", "name": "陈宁（电商运营）", "role": "ops", "department": "ops"},
    "u_finance": {"user_id": "u_finance", "name": "周敏（财务总监）", "role": "finance", "department": "finance"},
    "u_admin": {"user_id": "u_admin", "name": "王总（企业管理员）", "role": "admin", "department": "exec"},
}


ZH_STOPWORDS = set("的了和与是在为有及或吗呢么吧啊呀就也都把被让向对从到以而之于其这那很更最请")


def tokenize_mixed(text: str) -> List[str]:
    """Mixed Chinese bigram (primary) + filtered unigram + English/Number tokenizer."""
    text = text.lower()
    tokens: List[str] = []
    for w in re.findall(r"[a-z0-9_.\-]+", text):
        if len(w) >= 2 or w.isdigit():
            tokens.append(w)
    for run in re.findall(r"[\u4e00-\u9fff]+", text):
        filtered = "".join(ch for ch in run if ch not in ZH_STOPWORDS)
        for i in range(len(filtered) - 1):
            tokens.append(filtered[i : i + 2])
    return tokens


def char_trigram_vector(text: str) -> Dict[str, float]:
    """Lightweight semantic-proxy n-gram frequency vector for deterministic cosine similarity."""
    cleaned = re.sub(r"\s+", "", text.lower())
    grams: List[str] = []
    for n in (2, 3):
        for i in range(max(0, len(cleaned) - n + 1)):
            grams.append(cleaned[i : i + n])
    counts = Counter(grams)
    norm = math.sqrt(sum(v * v for v in counts.values())) or 1.0
    return {k: v / norm for k, v in counts.items()}


def cosine_sim(v1: Dict[str, float], v2: Dict[str, float]) -> float:
    if not v1 or not v2:
        return 0.0
    if len(v1) > len(v2):
        v1, v2 = v2, v1
    return sum(val * v2.get(k, 0.0) for k, val in v1.items())


def estimate_tokens(text: str) -> int:
    cjk = len(re.findall(r"[\u4e00-\u9fff]", text))
    other = len(text) - cjk
    return max(1, int(round(cjk * 1.2 + other * 0.35)))


class VaultRAGEngine:
    def __init__(self, db_path: str = "data/vaultrag.db"):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()
        self._seed_if_empty()

    def _conn(self) -> sqlite3.Connection:
        c = sqlite3.connect(str(self.db_path))
        c.row_factory = sqlite3.Row
        return c

    def _init_db(self) -> None:
        with self._conn() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS documents (
                    doc_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    department TEXT NOT NULL,
                    allowed_roles_json TEXT NOT NULL,
                    classification TEXT NOT NULL,
                    content TEXT NOT NULL,
                    created_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS traces (
                    trace_id TEXT PRIMARY KEY,
                    created_at REAL NOT NULL,
                    user_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    query TEXT NOT NULL,
                    backend TEXT NOT NULL,
                    latency_ms REAL NOT NULL,
                    acl_allowed_docs INTEGER NOT NULL,
                    acl_blocked_hits INTEGER NOT NULL,
                    top_rrf_score REAL NOT NULL,
                    cited_doc_ids_json TEXT NOT NULL,
                    refused INTEGER NOT NULL,
                    est_tokens INTEGER NOT NULL,
                    answer TEXT NOT NULL,
                    badcase_flag INTEGER DEFAULT 0,
                    badcase_note TEXT DEFAULT ''
                );
                CREATE TABLE IF NOT EXISTS action_tickets (
                    ticket_id TEXT PRIMARY KEY,
                    idempotency_key TEXT UNIQUE NOT NULL,
                    trace_id TEXT NOT NULL,
                    created_by TEXT NOT NULL,
                    title TEXT NOT NULL,
                    target_system TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    status TEXT NOT NULL,
                    approved_by TEXT,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );
                """
            )

    def _seed_if_empty(self) -> None:
        with self._conn() as conn:
            cnt = conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
            if cnt == 0:
                now = time.time()
                for d in SEED_DOCUMENTS:
                    conn.execute(
                        """
                        INSERT INTO documents (doc_id, title, department, allowed_roles_json, classification, content, created_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            d["doc_id"],
                            d["title"],
                            d["department"],
                            json.dumps(d["allowed_roles"]),
                            d["classification"],
                            d["content"],
                            now,
                        ),
                    )

    def list_documents(self, role: Optional[str] = None) -> List[Dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute("SELECT * FROM documents ORDER BY doc_id").fetchall()
        out = []
        for r in rows:
            allowed = json.loads(r["allowed_roles_json"])
            if role and role != "admin" and role not in allowed:
                continue
            out.append(
                {
                    "doc_id": r["doc_id"],
                    "title": r["title"],
                    "department": r["department"],
                    "allowed_roles": allowed,
                    "classification": r["classification"],
                    "content": r["content"],
                }
            )
        return out

    def _bm25_scores(self, query_tokens: List[str], docs: List[Dict[str, Any]]) -> Dict[str, float]:
        if not docs or not query_tokens:
            return {}
        doc_tokens = {d["doc_id"]: tokenize_mixed(d["title"] + " " + d["content"]) for d in docs}
        avgdl = sum(len(t) for t in doc_tokens.values()) / max(1, len(docs))
        df: Counter = Counter()
        for toks in doc_tokens.values():
            for t in set(toks):
                df[t] += 1
        n_docs = len(docs)
        k1, b = 1.5, 0.75
        scores: Dict[str, float] = {}
        for d in docs:
            did = d["doc_id"]
            tf = Counter(doc_tokens[did])
            dl = len(doc_tokens[did]) or 1
            s = 0.0
            for qt in query_tokens:
                if tf[qt] == 0:
                    continue
                idf = math.log(1.0 + (n_docs - df[qt] + 0.5) / (df[qt] + 0.5))
                denom = tf[qt] + k1 * (1.0 - b + b * dl / avgdl)
                s += idf * (tf[qt] * (k1 + 1.0)) / denom
            scores[did] = s
        return scores

    def _hybrid_rank(self, query: str, docs: List[Dict[str, Any]], top_k: int = 3) -> List[Dict[str, Any]]:
        q_tokens = tokenize_mixed(query)
        q_vec = char_trigram_vector(query)
        bm25 = self._bm25_scores(q_tokens, docs)
        vec = {d["doc_id"]: cosine_sim(q_vec, char_trigram_vector(d["title"] + " " + d["content"])) for d in docs}

        # Rank lists (only positive matches contribute to RRF)
        bm25_ranked = [did for did, sc in sorted(bm25.items(), key=lambda x: x[1], reverse=True) if sc > 0.0]
        vec_ranked = [did for did, sc in sorted(vec.items(), key=lambda x: x[1], reverse=True) if sc > 0.02]

        rrf_k = 60.0
        rrf: Dict[str, float] = {}
        for rank, did in enumerate(bm25_ranked, start=1):
            rrf[did] = rrf.get(did, 0.0) + 1.0 / (rrf_k + rank)
        for rank, did in enumerate(vec_ranked, start=1):
            rrf[did] = rrf.get(did, 0.0) + 1.0 / (rrf_k + rank)

        doc_map = {d["doc_id"]: d for d in docs}
        results = []
        for did, rrf_score in sorted(rrf.items(), key=lambda x: x[1], reverse=True)[:top_k]:
            bm = bm25.get(did, 0.0)
            vc = vec.get(did, 0.0)
            # Filter out weak noise matches (prevents false-positive retrieval & enforces strict refusal)
            if bm < 1.5 and vc < 0.07:
                continue
            d = doc_map[did]
            results.append(
                {
                    "doc_id": did,
                    "title": d["title"],
                    "department": d["department"],
                    "classification": d["classification"],
                    "content": d["content"],
                    "bm25": round(bm, 3),
                    "vector_cos": round(vc, 3),
                    "rrf_score": round(rrf_score, 5),
                }
            )
        return results

    def _call_llm_backend(self, query: str, contexts: List[Dict[str, Any]]) -> Tuple[str, str]:
        """
        Supports MODEL_BACKEND=ollama | vllm | local_extractive.
        Defaults to local_extractive unless MODEL_BACKEND is explicitly set, guaranteeing instant deterministic demo
        and seamless switch to local Ollama (127.0.0.1:11435) or enterprise vLLM OpenAI-compatible gateway.
        """
        backend = os.environ.get("MODEL_BACKEND", "local_extractive").lower()
        context_block = "\n".join(f"[{c['doc_id']}] {c['title']}: {c['content']}" for c in contexts)
        sys_prompt = (
            "你是企业级私有化知识库助手。严禁编造任何未在引用材料中出现的数字或政策。"
            "每条结论必须标注来源编号如 [DOC-XXX]。"
        )

        if backend == "ollama":
            url = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11435/api/chat")
            model = os.environ.get("OLLAMA_MODEL", "qwen3.5:9b")
            payload = json.dumps(
                {
                    "model": model,
                    "stream": False,
                    "messages": [
                        {"role": "system", "content": sys_prompt},
                        {"role": "user", "content": f"参考文档：\n{context_block}\n\n问题：{query}"},
                    ],
                }
            ).encode("utf-8")
            try:
                req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(req, timeout=25) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                    content = (data.get("message") or {}).get("content", "").strip()
                    if content:
                        return content, f"ollama:{model}"
            except Exception:
                pass  # Fall through gracefully to extractive synthesis

        if backend == "vllm":
            url = os.environ.get("VLLM_URL", "http://vllm:8000/v1/chat/completions")
            model = os.environ.get("VLLM_MODEL", "Qwen/Qwen2.5-14B-Instruct")
            payload = json.dumps(
                {
                    "model": model,
                    "temperature": 0.1,
                    "messages": [
                        {"role": "system", "content": sys_prompt},
                        {"role": "user", "content": f"参考文档：\n{context_block}\n\n问题：{query}"},
                    ],
                }
            ).encode("utf-8")
            try:
                req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(req, timeout=25) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                    content = data["choices"][0]["message"]["content"].strip()
                    if content:
                        return content, f"vllm:{model}"
            except Exception:
                pass

        # Deterministic grounded synthesis (0 hallucination, instant response)
        lines = ["基于您当前权限范围内检索到的授权文档，为您整理核心依据如下："]
        for i, c in enumerate(contexts, start=1):
            lines.append(f"{i}. {c['content']} （来源：[{c['doc_id']}] {c['title']}）")
        return "\n".join(lines), "local_grounded_engine"

    def query(self, user_id: str, query_text: str, top_k: int = 3) -> Dict[str, Any]:
        t0 = time.perf_counter()
        user = DEMO_USERS.get(user_id)
        if not user:
            raise ValueError(f"Unknown user_id: {user_id}")

        role = user["role"]
        all_docs = self.list_documents(role=None)
        # CRITICAL SECURITY INVARIANT: Pre-Filter ACL BEFORE retrieval
        allowed_docs = [d for d in all_docs if role == "admin" or role in d["allowed_roles"]]
        restricted_docs = [d for d in all_docs if d not in allowed_docs]

        # Retrieve ONLY from allowed_docs
        hits = self._hybrid_rank(query_text, allowed_docs, top_k=top_k)

        # Audit-only check: did restricted docs match the query? (NEVER returned to caller!)
        blocked_hits = self._hybrid_rank(query_text, restricted_docs, top_k=5)
        acl_blocked_count = len(blocked_hits)

        refused = len(hits) == 0
        if refused:
            if acl_blocked_count > 0:
                answer = (
                    f"【权限隔离已拦截】当前身份「{user['name']}」无权访问命中的 {acl_blocked_count} 份受限机密文档。"
                    "为防止越权泄漏与幻觉猜测，系统已执行前置 ACL 拒答并记入审计日志。"
                )
            else:
                answer = "【证据不足已拒答】在您的授权知识库范围内未检索到相关文档，系统拒绝编造回答。请补充关键词或联系管理员核实资料入库。"
            backend_used = "acl_guardrail"
        else:
            answer, backend_used = self._call_llm_backend(query_text, hits)

        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        cited_ids = [h["doc_id"] for h in hits]
        top_rrf = hits[0]["rrf_score"] if hits else 0.0
        est_tok = estimate_tokens(query_text + answer + "".join(h["content"] for h in hits))
        trace_id = f"tr_{uuid.uuid4().hex[:10]}"

        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO traces (
                    trace_id, created_at, user_id, role, query, backend, latency_ms,
                    acl_allowed_docs, acl_blocked_hits, top_rrf_score, cited_doc_ids_json,
                    refused, est_tokens, answer
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    trace_id,
                    time.time(),
                    user_id,
                    role,
                    query_text,
                    backend_used,
                    latency_ms,
                    len(allowed_docs),
                    acl_blocked_count,
                    top_rrf,
                    json.dumps(cited_ids),
                    1 if refused else 0,
                    est_tok,
                    answer,
                ),
            )

        return {
            "trace_id": trace_id,
            "user": user,
            "query": query_text,
            "backend": backend_used,
            "latency_ms": latency_ms,
            "acl_allowed_docs": len(allowed_docs),
            "acl_blocked_hits": acl_blocked_count,
            "refused": refused,
            "est_tokens": est_tok,
            "citations": hits,
            "answer": answer,
        }

    def mark_badcase(self, trace_id: str, note: str) -> Dict[str, Any]:
        with self._conn() as conn:
            cur = conn.execute(
                "UPDATE traces SET badcase_flag = 1, badcase_note = ? WHERE trace_id = ?",
                (note.strip() or "人工标记待复盘", trace_id),
            )
            if cur.rowcount == 0:
                raise ValueError(f"Trace not found: {trace_id}")
        return {"trace_id": trace_id, "badcase_flag": 1, "badcase_note": note}

    def create_action_draft(
        self,
        trace_id: str,
        created_by: str,
        title: str,
        target_system: str,
        payload: Dict[str, Any],
        idempotency_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        if not idempotency_key:
            raw = f"{trace_id}|{created_by}|{title}|{target_system}"
            idempotency_key = "idem_" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]

        with self._conn() as conn:
            existing = conn.execute(
                "SELECT * FROM action_tickets WHERE idempotency_key = ?", (idempotency_key,)
            ).fetchone()
            if existing:
                return {
                    "idempotent_replay": True,
                    "ticket": dict(existing),
                }
            ticket_id = f"act_{uuid.uuid4().hex[:8]}"
            now = time.time()
            conn.execute(
                """
                INSERT INTO action_tickets (
                    ticket_id, idempotency_key, trace_id, created_by, title, target_system,
                    payload_json, status, approved_by, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'PENDING_HITL', NULL, ?, ?)
                """,
                (
                    ticket_id,
                    idempotency_key,
                    trace_id,
                    created_by,
                    title,
                    target_system,
                    json.dumps(payload, ensure_ascii=False),
                    now,
                    now,
                ),
            )
            row = conn.execute("SELECT * FROM action_tickets WHERE ticket_id = ?", (ticket_id,)).fetchone()
        return {"idempotent_replay": False, "ticket": dict(row)}

    def approve_action(self, ticket_id: str, approver_user_id: str) -> Dict[str, Any]:
        approver = DEMO_USERS.get(approver_user_id)
        if not approver or approver["role"] not in ("admin", "finance"):
            raise PermissionError("仅管理员或财务审批人可执行 HITL 业务写回审批")
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM action_tickets WHERE ticket_id = ?", (ticket_id,)).fetchone()
            if not row:
                raise ValueError(f"Ticket not found: {ticket_id}")
            if row["status"] == "EXECUTED":
                return {"already_executed": True, "ticket": dict(row)}
            conn.execute(
                "UPDATE action_tickets SET status = 'EXECUTED', approved_by = ?, updated_at = ? WHERE ticket_id = ?",
                (approver["name"], time.time(), ticket_id),
            )
            updated = conn.execute("SELECT * FROM action_tickets WHERE ticket_id = ?", (ticket_id,)).fetchone()
        return {"already_executed": False, "ticket": dict(updated)}

    def get_observability_summary(self) -> Dict[str, Any]:
        with self._conn() as conn:
            traces = [dict(r) for r in conn.execute("SELECT * FROM traces ORDER BY created_at DESC LIMIT 30").fetchall()]
            tickets = [dict(r) for r in conn.execute("SELECT * FROM action_tickets ORDER BY created_at DESC LIMIT 20").fetchall()]
            stats = conn.execute(
                """
                SELECT
                    COUNT(*) AS total_queries,
                    COALESCE(AVG(latency_ms), 0) AS avg_latency_ms,
                    COALESCE(SUM(CASE WHEN acl_blocked_hits > 0 THEN 1 ELSE 0 END), 0) AS acl_intercept_events,
                    COALESCE(SUM(refused), 0) AS refusal_count,
                    COALESCE(SUM(badcase_flag), 0) AS badcase_count,
                    COALESCE(SUM(est_tokens), 0) AS total_tokens
                FROM traces
                """
            ).fetchone()
        return {
            "stats": dict(stats),
            "traces": traces,
            "tickets": tickets,
        }
