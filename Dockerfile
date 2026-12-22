# Service Admin Backend — 生产镜像
FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    TZ=Asia/Shanghai \
    PATH="/app/.venv/bin:$PATH" \
    DJANGO_ENV=production \
    DJANGO_SETTINGS_MODULE=config.settings.production

# uv
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

# 系统依赖：curl 用于健康检查，tzdata 用于 TZ 生效；
# build-essential + libldap2-dev/libsasl2-dev + libpq-dev 只为可选增强准备
# （LDAP 域账号走 `uv sync --extra ldap`，python-ldap 需在容器内源码编译）
# apt 带重试（网络抖动时部分 deb 下载不完整 → dpkg 自愈后重试）
RUN apt-get update && \
    for i in 1 2 3; do \
        apt-get install -y --no-install-recommends --fix-missing \
            build-essential libldap2-dev libsasl2-dev libssl-dev libpq-dev \
            curl ca-certificates tzdata && break || { dpkg --configure -a; sleep 5; }; \
    done && \
    ln -sf /usr/share/zoneinfo/Asia/Shanghai /etc/localtime && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app

# 先装依赖（利用层缓存）。核心依赖全是二进制轮子，默认不装 LDAP extra；
# 需要域账号登录时把下面改成 `uv sync --frozen --no-dev --no-install-project --extra ldap`。
# 容器内剔除 find-links：它指向 Windows 本地预编译轮子目录 .venv/wheels，镜像里不存在。
COPY pyproject.toml uv.lock ./
# platform-core 是 workspace 成员；uv sync 需要它的源码与清单一起参与构建
COPY packages/platform-core ./packages/platform-core
RUN sed -i '/find-links/d' pyproject.toml \
    && uv sync --frozen --no-dev --no-install-project

# 拷贝代码（密钥配置文件已被 .dockerignore 排除，运行时由 compose 挂载）
COPY . .

# 入口脚本
COPY scripts/deploy/entrypoint.sh /usr/local/bin/entrypoint.sh
RUN chmod +x /usr/local/bin/entrypoint.sh && mkdir -p /data/media /data/logs

EXPOSE 8000
ENTRYPOINT ["entrypoint.sh"]
