# 尹世豪 · 前线部署工程师（FDE）作品集（V4.1 务实对齐版）

- **在线交互站**：https://a1003265444-ops.github.io/fde-portfolio/
- **最新 1 页简历 PDF**：[`assets/尹世豪_FDE简历.pdf`](assets/尹世豪_FDE简历.pdf)
- **7 页精简作品集 PDF**：[`assets/尹世豪_FDE作品集.pdf`](assets/尹世豪_FDE作品集.pdf)
- **认证与背景**：字节跳动 / 飞书生态认证 FDE（`ECO-AI-FDE-20269455`）· 实在智能 RPA 高级认证 · 软工+心理学双学位 · 500 人团队业绩第 2（Top 0.4%）

## 四大商业与技术融合案例（与 1 页简历 100% 同步）
1. **跨境电商情报采集与多模态素材生产**：Clarity v2.3（17 项验收）+ 2,600+ 小红书低粉爆款 + 规则/大模型打标与 94 条违禁词/分镜成本校验 + 本地 ComfyUI/AI 视频出主图与 A+ + 发票 OCR（上新准备由天级压至小时级）。
2. **企业私有化 AI 知识库与业务助手（数据不出域）**：本地 Ollama（`qwen3.5:9b`，8.5–9.7 tok/s）+ Seatbelt/Docker 断网 + BM25/向量混合检索 + **检索前部门级 ACL 硬过滤（6 项越权单测 0 泄露）** + Trace 审计看板。
3. **企业 B2B 销售 CRM（双端交付）与 4.7 万行线索 AI 质检**：24 表/3 看板/34 自动化流 + 多层级部门权限隔离 + 防重状态机 + 562 项回归 + 保存 4–5s/写表 1.1s 排障 + 4.7 万行 B2B 线索 AI 批量质检。
4. **GEO 品牌评测台与企业效能交付**：Node.js 零依赖 5 模型 300 样本对照组 + DNS 级 SSRF 防护（9 项单测）+ 1.3 万行会议 AI 质检（121 天日报）+ 湾区 MBA 班长论坛（13 表/660 分钟 0 重叠，一线视图 33→5 列）+ 跨境寻源与标讯工具。

## 3 套可一键验证的脱敏工程样板（共 19 项单测全绿）
| 样本目录 | 核心工程能力 | 一键运行测试 |
|---|---|---|
| [`samples/01-geo-ssrf-guard-and-eval/`](samples/01-geo-ssrf-guard-and-eval/) | DNS 级 SSRF 防护 + 含对照组配对 Eval（Node.js 零依赖） | `node --test`（9/9） |
| [`samples/02-bitable-iac-qa-starter/`](samples/02-bitable-iac-qa-starter/) | 峰会排期 0 重叠 + 一线视图 33→5 列认知负荷护栏（Python） | `python3 -m unittest`（4/4） |
| [`samples/03-airgapped-ollama-sandbox/`](samples/03-airgapped-ollama-sandbox/) | 企业私有化权限 RAG + 部门 ACL 硬过滤 + Seatbelt/Docker 断网 | `python3 -m unittest`（6/6） |
