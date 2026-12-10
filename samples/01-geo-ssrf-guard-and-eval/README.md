# Sample 01 · GEO SSRF 安全探测与配对 Eval 引擎（脱敏工程样板）

源自「GEO 运营工作台」核心安全与评测模块的脱敏实现（Node.js 20 零第三方依赖）。

## 架构决策（ADR）
1. **为什么不用黑名单字符串匹配防 SSRF？** 仅检查 `localhost` 会被 DNS Rebinding、IPv6 映射地址（`::ffff:127.0.0.1`）和云元数据地址（`169.254.169.254`）绕过；必须先协议白名单校验，再在 DNS 解析后对所有返回 IP 做网段判定（并在 30x 跳转每一跳复检）。
2. **为什么配对评测必须引入对照组与 HITL 隔离？** 单看绝对提及率无法排除模型版本漂移；按 `(questionId, platform, entryMode, round)` 四元组严格配对，并设置参照题对照组 + 模糊样本人工复核队列，才能把“AI 增长效果”做成可审计证据。

## 本地运行单测
```bash
node --test test/guard-and-eval.test.mjs
```
