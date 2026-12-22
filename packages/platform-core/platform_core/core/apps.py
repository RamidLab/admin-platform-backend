import logging
import threading

from django.apps import AppConfig

logger = logging.getLogger(__name__)


class CoreConfig(AppConfig):
    """核心模块配置：响应格式、错误处理、权限基类、管理命令。"""

    default_auto_field = "django.db.models.BigAutoField"
    verbose_name = "项目核心"
    name = "platform_core.core"

    # 进程内同步锁：防止同进程多次 ready() 并发触发权限同步
    _sync_lock = threading.Lock()
    _sync_done = False

    def ready(self):
        """启动时后台同步权限码，不影响启动速度。

        权限同步：默认跳过（PERM_SYNC=1 才启用）——gunicorn --preload 下多 worker
        并发 import fastmcp 会触发 _ModuleLock 死锁（deadlock detected），导致
        后端启动卡死。权限码由 entrypoint 的 init_system 一次性写入。
        （proxy-only 改造：MCP 包不再装进 backend，无 library 预热；权限种子走
        HTTP /permissions。）
        """
        import os as _os

        if _os.environ.get("PERM_SYNC") == "1" and not CoreConfig._sync_done:

            def _sync_permissions():
                with CoreConfig._sync_lock:
                    if CoreConfig._sync_done:
                        return
                    try:
                        from django.core.management import call_command

                        call_command("init_permissions", verbosity=0)
                        call_command("init_role_permissions", verbosity=0)
                        call_command("init_mcp_permissions", verbosity=0)
                        logger.info("权限码自动同步完成")
                    except Exception as e:
                        logger.warning("权限码同步失败（可手动执行 init_system）: %s", e)
                    finally:
                        CoreConfig._sync_done = True

            threading.Thread(target=_sync_permissions, daemon=True).start()
