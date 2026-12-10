# 企业私有化 AI 知识库与权限 RAG 平台（数据不出域）

面向企业涉密文档（报价红线、财务返点、研发部署规范、内部制度）的纯内网 AI 问答与审计系统：
1. **数据 100% 不出域**：本地通过 `127.0.0.1:11435` 对接 Ollama（`qwen3.5:9b`），强制忽略系统代理、禁云回退，并附 macOS Seatbelt 内核禁外网策略（`security/localhost-only.sb`）与 Linux 生产级 Docker 断网编排（`docker/docker-compose.yml` `internal: true`）。
2. **检索前文档级权限隔离（Pre-Filtering ACL）**：按部门角色（`SALES / FINANCE / RD / ADMIN`）在检索召回阶段硬过滤，确保无权文档绝不进入大模型上下文（彻底杜绝靠 Prompt 遮羞导致的数据泄露）。
3. **混合检索 + 原文引用溯源**：BM25 关键词 + TF-IDF 向量混合召回，所有回答强制绑定 `[CHK-xxx]` 来源章节，防幻觉。
4. **Trace 耗时与安全审计看板**：SQLite 实时记录每次查询的角色、检索耗时、模型耗时、Token 估算及跨部门越权拦截次数。

## 本地一键验证与演示
```bash
cd /Users/yinshihao/.gemini/antigravity/scratch/enterprise-private-rag
# 1. 运行 6 项权限隔离与混合检索自动化测试（含红队越权测试）
python3 -m unittest tests/test_acl_and_rag.py -v

# 2. 启动本机演示服务（浏览器打开 http://127.0.0.1:8765）
python3 server.py
# 若在 macOS 内核断网沙箱下运行：
sandbox-exec -f security/localhost-only.sb python3 server.py
```
