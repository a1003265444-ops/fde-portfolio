#!/usr/bin/env python3
"""
Local Enterprise Private RAG + Document-Level ACL + Trace Audit Workbench Server.
Default listens on 127.0.0.1:8765 (air-gapped loopback only).
"""
import argparse
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from rag_engine import EnterprisePrivateRAG

ROOT = Path(__file__).resolve().parent
ENGINE = EnterprisePrivateRAG(ROOT / "data/docs", ROOT / "data/audit.sqlite")

UI_HTML = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>企业私有化权限 RAG 与 Trace 监控台</title>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body { font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", sans-serif; background: #f1f5f9; color: #0f172a; display: flex; min-height: 100vh; }
  aside { width: 256px; background: #0b1220; color: #e2e8f0; padding: 20px 16px; display: flex; flex-direction: column; gap: 18px; flex-shrink: 0; }
  .logo { font-size: 15px; font-weight: 800; color: #fff; display: flex; align-items: center; gap: 8px; }
  .logo span { width: 26px; height: 26px; border-radius: 7px; background: linear-gradient(135deg,#2563eb,#059669); display: grid; place-items: center; font-size: 13px; }
  .sec-lbl { font-size: 11px; color: #94a3b8; font-weight: 700; letter-spacing: 0.04em; margin-bottom: 6px; }
  .role-btn { width: 100%; text-align: left; padding: 9px 12px; border-radius: 8px; border: 1px solid rgba(148,163,184,0.2); background: rgba(255,255,255,0.03); color: #cbd5e1; cursor: pointer; font-size: 13px; font-weight: 600; margin-bottom: 6px; }
  .role-btn.active { background: #2563eb; border-color: #3b82f6; color: #fff; }
  .status-box { margin-top: auto; background: rgba(16,185,129,0.12); border: 1px solid rgba(16,185,129,0.3); border-radius: 10px; padding: 11px; font-size: 11.5px; color: #a7f3d0; line-height: 1.55; }
  main { flex: 1; padding: 22px 26px; display: flex; flex-direction: column; gap: 18px; max-width: 1160px; }
  .header-row { display: flex; justify-content: space-between; align-items: center; gap: 12px; }
  .header-row h1 { font-size: 20px; font-weight: 800; }
  .pill { font-size: 12px; font-weight: 700; padding: 4px 10px; border-radius: 999px; background: #dbeafe; color: #1d4ed8; }
  .kpi-row { display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; }
  .kpi { background: #fff; border: 1px solid #e2e8f0; border-radius: 12px; padding: 13px 15px; }
  .kpi .v { font-size: 20px; font-weight: 800; color: #0f172a; }
  .kpi .v.red { color: #dc2626; }
  .kpi .l { font-size: 12px; color: #64748b; margin-top: 2px; }
  .grid-2 { display: grid; grid-template-columns: 1.15fr 0.85fr; gap: 16px; }
  .card { background: #fff; border: 1px solid #e2e8f0; border-radius: 14px; padding: 16px 18px; }
  .card h2 { font-size: 14.5px; font-weight: 800; margin-bottom: 10px; }
  .presets { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 10px; }
  .preset { font-size: 12px; padding: 5px 10px; border-radius: 8px; border: 1px solid #cbd5e1; background: #f8fafc; cursor: pointer; color: #334155; font-weight: 600; }
  .preset.warn { border-color: #fca5a5; background: #fef2f2; color: #b91c1c; }
  .input-row { display: flex; gap: 8px; margin-bottom: 12px; }
  input[type=text] { flex: 1; padding: 10px 12px; border: 1px solid #cbd5e1; border-radius: 9px; font-size: 13.5px; }
  .ask-btn { padding: 10px 18px; border: none; border-radius: 9px; background: #2563eb; color: #fff; font-weight: 700; cursor: pointer; font-size: 13.5px; }
  .answer-box { background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 10px; padding: 13px; white-space: pre-wrap; font-size: 13.5px; line-height: 1.65; min-height: 110px; }
  .answer-box.blocked { background: #fef2f2; border-color: #fca5a5; color: #991b1b; }
  .cite-list { display: flex; flex-direction: column; gap: 8px; margin-top: 10px; }
  .cite { background: #fff; border: 1px solid #e2e8f0; border-left: 3px solid #2563eb; border-radius: 8px; padding: 8px 11px; font-size: 12.5px; }
  table { width: 100%; border-collapse: collapse; font-size: 12px; }
  th, td { border-bottom: 1px solid #e2e8f0; padding: 8px 6px; text-align: left; }
  th { color: #64748b; font-weight: 700; }
  .tag-ok { background: #dcfce7; color: #166534; padding: 2px 6px; border-radius: 5px; font-weight: 700; }
  .tag-blk { background: #fee2e2; color: #991b1b; padding: 2px 6px; border-radius: 5px; font-weight: 700; }
</style>
</head>
<body>
  <aside>
    <div class="logo"><span>私</span>企业私有化 RAG 平台</div>
    <div>
      <div class="sec-lbl">模拟登录部门（RBAC 权限切换）</div>
      <button class="role-btn active" data-role="SALES">销售部（SALES）</button>
      <button class="role-btn" data-role="FINANCE">财务部（FINANCE）</button>
      <button class="role-btn" data-role="RD">研发部（RD）</button>
      <button class="role-btn" data-role="ADMIN">管理层（ADMIN）</button>
    </div>
    <div class="status-box">
      <strong>安全边界已启用</strong><br />
      • 仅监听 127.0.0.1 回环<br />
      • 禁系统代理 / 零云端回退<br />
      • Seatbelt / Docker 禁外网<br />
      • 检索前 ACL 硬过滤（Pre-Filter）
    </div>
  </aside>
  <main>
    <div class="header-row">
      <h1>内网涉密文档检索问答与 Trace 审计看板</h1>
      <span class="pill" id="role-badge">当前角色：SALES</span>
    </div>
    <div class="kpi-row">
      <div class="kpi"><div class="v" id="k-chunks">-</div><div class="l">已索引知识分块数</div></div>
      <div class="kpi"><div class="v" id="k-queries">-</div><div class="l">累计检索问答次数</div></div>
      <div class="kpi"><div class="v red" id="k-blocks">-</div><div class="l">ACL 跨部门越权拦截</div></div>
      <div class="kpi"><div class="v" id="k-ms">-</div><div class="l">平均混合检索耗时</div></div>
    </div>
    <div class="grid-2">
      <div class="card">
        <h2>权限内知识问答（Hybrid BM25 + 向量检索）</h2>
        <div class="presets">
          <button class="preset" data-q="企业私有化版报价和折扣审批红线是多少？">查销售报价（SALES 可见）</button>
          <button class="preset warn" data-q="核心渠道商返点比例和毛利率红线是多少？">越权测试：查财务底价返点（SALES 必拦）</button>
          <button class="preset" data-q="深圳出差住宿报销标准和发票要求是什么？">查公开报销制度（全员可见）</button>
          <button class="preset" data-q="内网私有化部署怎么防止数据出域和排障？">查研发安全规范（RD 可见）</button>
        </div>
        <div class="input-row">
          <input type="text" id="q-input" value="核心渠道商返点比例和毛利率红线是多少？" />
          <button class="ask-btn" id="ask-btn">检索并回答</button>
        </div>
        <div class="answer-box" id="answer-box">点击上方快捷场景或输入问题，实时验证“部门级 ACL 预过滤 + 原文引用溯源”。</div>
        <div class="cite-list" id="cite-list"></div>
      </div>
      <div class="card">
        <h2>实时 Trace 耗时与安全审计日志</h2>
        <table>
          <thead><tr><th>角色</th><th>问题</th><th>命中/拦截</th><th>耗时</th></tr></thead>
          <tbody id="trace-body"></tbody>
        </table>
      </div>
    </div>
  </main>
  <script>
    let currentRole = 'SALES';
    document.querySelectorAll('.role-btn').forEach(btn => {
      btn.onclick = () => {
        currentRole = btn.dataset.role;
        document.querySelectorAll('.role-btn').forEach(b => b.classList.remove('active'));
        btn.classList.add('active');
        document.getElementById('role-badge').textContent = '当前角色：' + currentRole;
      };
    });
    document.querySelectorAll('.preset').forEach(btn => {
      btn.onclick = () => {
        document.getElementById('q-input').value = btn.dataset.q;
        runQuery();
      };
    });
    document.getElementById('ask-btn').onclick = runQuery;
    async function runQuery() {
      const q = document.getElementById('q-input').value.trim();
      if (!q) return;
      const res = await fetch('/api/query', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({ query: q, role: currentRole })
      }).then(r => r.json());
      const box = document.getElementById('answer-box');
      box.textContent = res.answer;
      box.className = 'answer-box' + (res.acl_blocked_hits > 0 && res.citations.length === 0 ? ' blocked' : '');
      const cl = document.getElementById('cite-list');
      cl.innerHTML = res.citations.map(c =>
        `<div class="cite"><strong>[${c.chunk_id}] ${c.doc_title} · ${c.section}</strong>（${c.classification}）<br/>混合得分 ${c.score}（BM25 ${c.bm25_score} / 向量 ${c.vector_score}）</div>`
      ).join('');
      loadTraces();
    }
    async function loadTraces() {
      const data = await fetch('/api/traces').then(r => r.json());
      document.getElementById('k-chunks').textContent = data.stats.indexed_chunks;
      document.getElementById('k-queries').textContent = data.stats.total_queries;
      document.getElementById('k-blocks').textContent = data.stats.total_acl_blocks;
      document.getElementById('k-ms').textContent = data.stats.avg_retrieval_ms + ' ms';
      document.getElementById('trace-body').innerHTML = data.traces.slice(0, 8).map(t =>
        `<tr><td><strong>${t.user_role}</strong></td><td>${t.query.slice(0,18)}…</td><td>${t.acl_blocked_hits > 0 ? `<span class="tag-blk">拦 ${t.acl_blocked_hits}</span>` : `<span class="tag-ok">中 ${t.matched_chunks}</span>`}</td><td>${t.total_ms}ms</td></tr>`
      ).join('');
    }
    loadTraces();
  </script>
</body>
</html>
"""


class Handler(BaseHTTPRequestHandler):
    def _send_json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/" or self.path.startswith("/?"):
            body = UI_HTML.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/api/traces":
            self._send_json(ENGINE.get_traces_and_stats())
        else:
            self._send_json({"error": "NOT_FOUND"}, 404)

    def do_POST(self):
        if self.path == "/api/query":
            length = int(self.headers.get("Content-Length", "0"))
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            res = ENGINE.answer(payload.get("query", ""), payload.get("role", "SALES"))
            self._send_json(res)
        else:
            self._send_json({"error": "NOT_FOUND"}, 404)

    def log_message(self, format, *args):
        return


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    print(f"[AIR-GAPPED RAG] Running at http://{args.host}:{args.port} (indexed chunks: {len(ENGINE.chunks)})")
    HTTPServer((args.host, args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
