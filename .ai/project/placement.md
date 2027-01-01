---
title: 后端模板存放约定
owner: template
last_verified: 2027-01-01
---

# 存放约定（backend 模板）

- 模板公共层：`packages/platform-core/**`（业务项目不直接改源，通过模板同步或版本依赖获取）。
- 模板壳与示例：`config/`、`apps/demo_module`、`utils/` 与接线配置。
- 业务项目层：业务 app、业务模型扩展（profile 模型）与专属配置。
- 测试：Django 测试按 app 放在 `tests/` 或 app 内 `tests.py`；零外部服务（SQLite + locmem）。
- AI 资产：`.ai/baseline/`（通用基线）、`.ai/project/`（本模板约定）、`.ai/local/`（个人本地，不入库）。
