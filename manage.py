#!/usr/bin/env python
"""Django's command-line utility for administrative tasks."""

import os
import sys


def main():
    """Run administrative tasks."""
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        raise ImportError(
            "Couldn't import Django. Are you sure it's installed and "
            "available on your PYTHONPATH environment variable? Did you "
            "forget to activate a virtual environment?"
        ) from exc
    argv = list(sys.argv)
    # Django 默认从当前目录发现测试，发现不到安装在 packages/platform-core 内的公共包；
    # 未指定标签时补上 platform_core 与示例业务 apps，保证 `manage.py test` 跑全量。
    if len(argv) > 1 and argv[1] == "test" and not any(not arg.startswith("-") for arg in argv[2:]):
        argv.extend(["platform_core", "apps"])
    execute_from_command_line(argv)


if __name__ == "__main__":
    main()
