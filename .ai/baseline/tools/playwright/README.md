---
title: Playwright 复用工具
owner: ai-baseline
last_verified: 2027-01-01
---

# Playwright 复用工具

供前端验收与走查脚本复用，避免每次重写浏览器启动、登录（含滑块）、截图与结果汇总。

## 文件

| 文件 | 作用 |
|---|---|
| `session.mjs` | 会话工具：配置读取、Chromium 定位、UI 登录（含滑块）、令牌登录、`check` / `shot` / `goto` / `finish` |
| `.ai/baseline/templates/local/playwright.config.example.json` | 个人本地配置模板；实际配置写入 `.ai/local/playwright.config.json`（不入库） |

## 配置

复制模板为 `.ai/local/playwright.config.json`，填写本地地址与测试账号（仅本地，不入库）：

| 字段 | 说明 |
|---|---|
| `baseUrl` | 前端地址，如 `http://127.0.0.1:5666` |
| `apiUrl` | 后端接口地址，如 `http://127.0.0.1:8000` |
| `login.mode` | `auto`（默认，先 UI 登录，失败回退令牌）/ `ui` / `token` |
| `login.username` / `login.password` / `login.tenantCode` | 测试账号；可用环境变量 `PW_USERNAME`、`PW_PASSWORD`、`PW_TENANT_CODE` 覆盖 |
| `frontendDir` | 前端工程目录（可留空，工具自动发现含 `apps/web-antd/.env` 的目录） |
| `playwrightModule` | Playwright ESM 入口（可留空，自动在前端 `node_modules` 中查找） |
| `chromiumExecutable` | Chromium 可执行文件（可留空，自动扫描 Playwright 浏览器缓存目录） |
| `sessionKey` | 登录态 sessionStorage 键（可留空，按 `<VITE_APP_NAMESPACE>-<web-antd 版本>-dev-core-access` 推导） |
| `outDir` | 截图与 `result.json` 输出目录，默认 `_tmp_ui/pw` |
| `viewport` / `locale` | 视口与语言 |

环境变量优先于本地配置：`PW_CONFIG`（配置路径）、`PW_BASE_URL`、`PW_API_URL`、`PW_USERNAME`、`PW_PASSWORD`、`PW_TENANT_CODE`、`PW_CHROMIUM`、`PW_PLAYWRIGHT_MODULE`、`PW_LOGIN_MODE`。

## 用法

```js
import { createSession } from '<工作区根>/.ai/baseline/tools/playwright/session.mjs';

const s = await createSession({ outDir: '_tmp_ui/my-check' }); // 自动登录（含滑块）
await s.goto('/fund/compare');
s.check('C1', '页面对比页可用', s.page.url().includes('/fund/compare'));
await s.shot('compare');
await s.goto('/fund/watch-pool');
const tabs = await s.page.locator('.tabs-chrome__item').count();
s.check('C2', '标签已累计', tabs >= 2, { tabs });
s.check('C3', '无页面报错', s.errors.length === 0, s.errors);
const summary = await s.finish(); // 写 result.json、关闭浏览器；失败时退出码为 1
```

方法说明：

| 方法 | 说明 |
|---|---|
| `createSession({ outDir, viewport, login, autoLogin, headless })` | 启动浏览器、创建页面并默认自动登录；`login.mode` 可临时覆盖 |
| `s.goto(route, waitMs)` | 打开站内路径并等待 |
| `s.check(id, name, ok, detail)` | 记录并打印一条断言结果 |
| `s.shot(name, target)` | 截图（禁用动画、带超时保护）到输出目录 |
| `s.login(mode)` | 手动触发登录（`autoLogin: false` 时使用） |
| `s.finish()` | 汇总并写出 `result.json`，关闭浏览器 |

## 约定

1. 登录逻辑只维护在本工具内：页面改版时只改 `session.mjs`，业务脚本不动。
2. 真实 UI 登录（含滑块验证）是默认路径；令牌登录仅作为回退，不得绕过页面验证替代验收结论。
3. 测试账号只写 `.ai/local/playwright.config.json` 或环境变量，不写入仓库、脚本与报告。
4. 验收脚本按业务命名保存在项目本地测试目录（如 `_tmp_ui/pw-<topic>.mjs`），结果写入对应输出目录，不提交到代码仓库。
