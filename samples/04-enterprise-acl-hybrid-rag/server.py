#!/usr/bin/env python3
"""
VaultRAG Enterprise — Loopback-Only Local & Dockerized HTTP Server (Zero external dependencies)
Run locally: python3 server.py (binds 127.0.0.1:8787 by default)
Run in Docker: HOST=0.0.0.0 PORT=8787 MODEL_BACKEND=ollama|vllm python3 server.py
"""
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from rag_engine import DEMO_USERS, VaultRAGEngine

ROOT = Path(__file__).resolve().parent
INDEX_HTML = ROOT / "index.html"
ENGINE = VaultRAGEngine(db_path=os.environ.get("VAULTRAG_DB", str(ROOT / "data/vaultrag.db")))


class VaultRAGHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        return

    def _send_json(self, status: int, payload: dict):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length", "0") or "0")
        raw = self.rfile.read(length) if length > 0 else b"{}"
        return json.loads(raw.decode("utf-8"))

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path in ("/", "/index.html"):
            html = INDEX_HTML.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)
            return

        if parsed.path == "/api/health":
            self._send_json(
                200,
                {
                    "ok": True,
                    "service": "VaultRAG Enterprise",
                    "backend": os.environ.get("MODEL_BACKEND", "local_extractive"),
                },
            )
            return

        if parsed.path == "/api/bootstrap":
            qs = parse_qs(parsed.query)
            uid = (qs.get("user_id") or ["u_sales"])[0]
            role = (DEMO_USERS.get(uid) or DEMO_USERS["u_sales"])["role"]
            self._send_json(
                200,
                {
                    "ok": True,
                    "users": list(DEMO_USERS.values()),
                    "visible_docs": ENGINE.list_documents(role=role),
                    "total_docs": len(ENGINE.list_documents(role=None)),
                    "observability": ENGINE.get_observability_summary(),
                },
            )
            return

        self._send_json(404, {"ok": False, "error": "Not found"})

    def do_POST(self):
        parsed = urlparse(self.path)
        try:
            body = self._read_json()
            if parsed.path == "/api/query":
                res = ENGINE.query(
                    user_id=body.get("user_id", "u_sales"),
                    query_text=body.get("query", "").strip(),
                    top_k=int(body.get("top_k", 3)),
                )
                self._send_json(200, {"ok": True, "data": res})
                return

            if parsed.path == "/api/badcase":
                res = ENGINE.mark_badcase(body["trace_id"], body.get("note", ""))
                self._send_json(200, {"ok": True, "data": res})
                return

            if parsed.path == "/api/actions/draft":
                res = ENGINE.create_action_draft(
                    trace_id=body["trace_id"],
                    created_by=body.get("created_by", "u_sales"),
                    title=body["title"],
                    target_system=body.get("target_system", "ENTERPRISE_CRM"),
                    payload=body.get("payload") or {},
                    idempotency_key=body.get("idempotency_key"),
                )
                self._send_json(200, {"ok": True, "data": res})
                return

            if parsed.path == "/api/actions/approve":
                res = ENGINE.approve_action(body["ticket_id"], body["approver_user_id"])
                self._send_json(200, {"ok": True, "data": res})
                return

            self._send_json(404, {"ok": False, "error": "Not found"})
        except PermissionError as e:
            self._send_json(403, {"ok": False, "error": str(e)})
        except Exception as e:
            self._send_json(400, {"ok": False, "error": str(e)})


if __name__ == "__main__":
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "8787"))
    print(f"[VaultRAG Enterprise] Listening on http://{host}:{port} (backend={os.environ.get('MODEL_BACKEND', 'local_extractive')})")
    ThreadingHTTPServer((host, port), VaultRAGHandler).serve_forever()
