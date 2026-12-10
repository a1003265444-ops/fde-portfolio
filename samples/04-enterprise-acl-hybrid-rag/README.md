# VaultRAG Enterprise · 企业级私有化权限隔离 RAG 与可观测系统

专为**涉密/中大型企业内网 AI 落地**设计的生产级参考实现（Python 标准库零第三方依赖，一键本地运行，同时内置 Docker 内网隔离编排与 Ollama / vLLM 双推理后端适配）。

## 核心工程特性（直击 Senior FDE 面试必考点）
1. **前置文档级 ACL 权限隔离（Pre-Filter ACL）**：在检索打分之前按用户角色与部门物理过滤文档池，确保销售账号绝不会检索到财务底价或人事薪资机密（彻底规避 Post-filter 召回空洞与 Prompt 注入泄密）。
2. **混合检索与融合重排（Hybrid RAG + RRF）**：结合 BM25 关键词精确匹配 + N-gram 语义向量余弦相似度 + Reciprocal Rank Fusion (`k=60`) 融合排序；命中不足或被 ACL 拦截时强制触发**确定性拒答防幻觉**。
3. **全链路可观测监控台（Observability）**：SQLite 持久化记录每条请求的 `trace_id`、端到端耗时、Token 估算、ACL 拦截命中数与人工 Badcase 标注。
4. **HITL 业务写回与幂等防重**：基于检索依据生成目标系统（如 企业销售 CRM）写回草稿，按 `idempotency_key` 阻断重复提交，且强制管理员/财务审批后方可转为 `EXECUTED`。
5. **双轨私有化部署**：
   - **单机离线 PoC**：`sandbox-exec -f localhost-only.sb` + 本机 Ollama 双端口隔离（`127.0.0.1:11435`）；
   - **企业服务器生产**：`docker compose up -d`（`internal: true` 断网隔离网桥 + `MODEL_BACKEND=vllm` 无缝切入内网 GPU 推理集群）。

## 快速启动与测试
```bash
# 1. 运行 12 项核心自动化单测（ACL 隔离、混合检索、拒答、幂等写回、Trace 闭环）
python3 -m unittest discover -s tests -v

# 2. 一键启动本地控制台（浏览器打开 http://127.0.0.1:8787 ）
python3 server.py

# 3. 连接本机 Ollama 离线模型（需先启动 11435 端口服务）
MODEL_BACKEND=ollama OLLAMA_URL=http://127.0.0.1:11435/api/chat python3 server.py

# 4. Docker 容器化断网部署
docker compose up --build -d
```
