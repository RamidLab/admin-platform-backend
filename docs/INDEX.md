# 文档目录

本目录是 Service Backend 模板的部署文档。业务无关，按"要不要外部服务"两条路线走。

## 文档列表

| 文档 | 说明 | 适用场景 |
|---|---|---|
| [LOCAL_DEPLOYMENT.md](./LOCAL_DEPLOYMENT.md) | 本地部署指南 | 开发机上起服务（零外部服务 / 带 Docker 依赖两种路线） |
| [SERVER_DEPLOYMENT.md](./SERVER_DEPLOYMENT.md) | 服务器部署指南 | Ubuntu/Linux 生产部署、gunicorn + Celery + nginx 反代 |
| [../README.md](../README.md) | 项目说明 | 能力清单、目录结构、加新模块的步骤、配置项参考 |
| [../AGENTS.md](../AGENTS.md) | 仓库速查（面向 AI 与新成员） | 命令、架构约定、踩坑清单 |
| [../CHANGELOG.md](../CHANGELOG.md) | 变更日志 | 每次改动的来源与影响 |

## 该看哪一篇

- **只想十分钟跑起来**（不装 Postgres/Redis/MinIO，不碰 LDAP）：
  `LOCAL_DEPLOYMENT.md` 的"路线 A"。默认 SQLite + 内存缓存 + 本地账号即可登录并访问示例接口。
- **要和生产一致**（Postgres + Redis + MinIO 起在本地容器里）：
  `LOCAL_DEPLOYMENT.md` 的"路线 B"，容器编排在 `docker/compose.yml`（Windows 可用
  `.\docker\ctl.ps1 start`，脚本只提供 PowerShell 版）。
- **上服务器**：`SERVER_DEPLOYMENT.md`，含必填密钥清单、`docker/compose.app.yml`
  （web + Celery worker + beat + 前端）与手工 gunicorn 起法、nginx `/api` 反代要点。

## 关键事实（三篇文档共用）

- API 前缀 `/api/`，开发端口 `8000`；OpenAPI schema 在 `/api/schema/`。
- 环境变量**不会**被自动加载：本仓库不装 python-dotenv，`uv run` 也不默认读 `.env`。
  本地用 `uv run --env-file .env ...`，容器用 `env_file:`，systemd 用 `EnvironmentFile=`。
  变量清单见 `.env.example`。
- 分层配置 `config/.config.json5` 每段都可选（模板 `config/.config.example.json5`）：
  `SpecialUser.LOCAL_FOUNDER_ADMIN` 决定首次能否用本地超管登录；`Storage` 段决定走不走
  MinIO/S3；`Base` + `AD` 两段配合已安装的 LDAP 可选依赖才启用域账号。
- 初始化命令 `init_system` 幂等，靠仓库根的 `.init_done` 哨兵防重复；重跑先删该文件。
- 迁移文件随仓库发布，`migrate` 直接可用；改模型才需要 `makemigrations`。
- 时间一律 naive（`USE_TZ = False`，`Asia/Shanghai`），容器与数据库同样按东八区配置。

## 获取帮助

先看 `../AGENTS.md` 的 Gotchas 段（覆盖了 Windows 编码、权限缓存、Redis 缺席退化、
菜单不补种等常见"看起来坏了"的现象），再对照本文档的验证步骤定位；仍无法解决就在仓库提
Issue，附上命令与完整报错。
