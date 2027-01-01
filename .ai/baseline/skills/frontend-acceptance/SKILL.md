---
name: frontend-acceptance
description: 前端页面或交互完成后进行 Playwright 点击走查、用户体验验收与灰度测试清单时使用。
owner: ai-baseline
last_verified: 2027-01-01
---

# 前端验收与灰度走查

## 适用场景
- 前端功能完成后的自测验收、提交前走查、灰度测试清单编制。
- 用户要求“帮我点一下/用 Playwright 测一下/看体验如何”。

## 前置条件与不适用
- 先阅读 `.ai/baseline/rules/qa-acceptance.md` 与项目 UI 规范。
- 需要可访问的测试环境地址与测试账号；无环境时先向用户确认环境与范围，不伪造结果。
- 凭据由用户输入或环境变量提供，不写入报告、脚本与截图。
- 登录（含滑块）、截图、断言汇总统一复用 `.ai/baseline/tools/playwright/session.mjs`；配置写入 `.ai/local/playwright.config.json`（模板 `.ai/baseline/templates/local/playwright.config.example.json`），不重复编写登录代码。

## 步骤
1. 明确范围：页面、入口路径、角色、核心流程、已知限制、验收环境地址。
2. 准备浏览器自动化：优先用 `createSession()` 启动会话（默认真实 UI 登录含滑块，失败回退令牌）；记录浏览器与视口，保存截图与 console/网络日志。脚本按业务命名保存在项目本地测试目录（如 `_tmp_ui/pw-<topic>.mjs`），不提交到代码仓库。
3. 正常路径：从入口进入，走完核心流程；验证加载态、空态、成功态、错误态与关键数据展示。
4. 对抗与边界场景（至少覆盖）：
   - 连点/重复提交、快速切换筛选或页签、返回与刷新、直接访问 URL、取消操作、会话过期。
   - 空数据、接口失败或超时、慢网络、超长文本、极大数值、缺失字段、特殊字符。
   - 窗口尺寸变化、深色与浅色模式、键盘操作、多标签页、并发操作状态不一致。
   - 越权/无权限页面、直接猜测 URL 或参数。
5. 每步断言：页面状态符合预期、无 console error、无失败请求、无遮挡溢出、数据与接口一致；留存截图与日志路径。
6. 记录问题并按严重级别（阻断/严重/一般/建议）分类，填写灰度测试清单（模板 `.ai/baseline/templates/frontend-acceptance-checklist.md`）。
7. 将清单交用户评估；未经用户确认不擅自修改实现（用户要求一并修复时再进入 `code-implementation`）。
8. 清理测试产生或修改的数据（如可恢复）。

## 门禁与验证
- 每个用例都有实际执行证据（截图路径、console/网络摘要或可复核的日志）。
- 正常路径 + 异常/边界/权限场景均有覆盖；未测项须写明原因与风险。
- 存在阻断/严重问题时不得给出“体验通过”结论。
- 报告与截图中无凭据、令牌、个人信息与生产数据。
- 脚本复用通用工具且登录逻辑未重复实现；结果文件（`result.json`）与截图路径可复核。

## 输出要求
- 灰度测试清单（Markdown 或表格）：编号、场景、步骤、预期、实际、级别、证据、状态。
- 问题摘要与建议修复方向。
- 覆盖范围、未测范围与残余风险。

## 参考
- `.ai/baseline/rules/qa-acceptance.md`
- `.ai/baseline/templates/frontend-acceptance-checklist.md`
- 项目 UI 规范与设计系统文档
