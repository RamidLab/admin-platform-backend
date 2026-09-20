"""慢 CPU 环境密码哈希适配。

服务器 CPU 计算慢 ~50 倍，Django 6 默认 PBKDF2 1_200_000 次迭代在服务器上
单次验证耗时 16s+（登录超时）。本 hasher 将迭代降至可配置值（默认 100_000，
慢 CPU 下约 1.3s，普通机器 0.04s），并保持 algorithm 为 pbkdf2_sha256，
旧哈希（1.2M 迭代）仍可验证。must_update 仅把更弱的哈希升级到本迭代数，
绝不把更强的旧哈希降级重哈希（防"登录一次把 1.2M 强哈希降为 10 万"）。
"""

import os

from django.contrib.auth.hashers import PBKDF2PasswordHasher


class FastPBKDF2PasswordHasher(PBKDF2PasswordHasher):
    """低迭代 PBKDF2，专为慢 CPU 部署环境优化登录耗时。"""

    algorithm = "pbkdf2_sha256"
    # 默认 10 万次迭代（OWASP 2015 标准水平）；可用 PBKDF2_ITERATIONS 环境变量覆盖
    iterations = int(os.environ.get("PBKDF2_ITERATIONS", "100000"))

    def must_update(self, encoded):
        """只允许把更弱的存储哈希升级到本 hasher 的迭代数；
        绝不把更强的旧哈希（如 Django 6 默认 1.2M 迭代）降级重哈希。"""
        try:
            iterations = int(encoded.split("$", 3)[1])
        except (IndexError, ValueError):
            return True
        return iterations < self.iterations
