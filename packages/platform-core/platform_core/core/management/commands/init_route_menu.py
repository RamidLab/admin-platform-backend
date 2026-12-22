from django.conf import settings
from django.core.management.base import BaseCommand

from platform_core.rbac_module.models import MenuTypeChoices, Permission, RouteMenu
from utils.string import case_camel_to_snake
from utils.view_scanner import iter_base_views


class Command(BaseCommand):
    """扫描所有 BaseViewMixin 子类，根据 route_name 属性生成前端路由菜单。

    视图需设置 route_name 属性才会生成菜单。支持 sub_route_name 创建子菜单。
    """

    help = "初始化路由菜单"

    permission_prefix = settings.PERMISSION_CONFIG["permission_prefix"]

    created_count = 0

    def create_menu(
        self,
        module_code,
        submodule_code,
        route_title,
        route_name,
        url_path,
        component,
        menu_type,
        parent_menu=None,
    ):
        """
        根据视图生成菜单项
        """
        # 查找是否已存在菜单
        menu, created = RouteMenu.objects.get_or_create(
            title=route_title,
            name=route_name,
            path=url_path,
            parent=parent_menu,
            defaults={
                "menu_type": menu_type,
                "permission": Permission.objects.filter(
                    code=f"{self.permission_prefix}{module_code}{submodule_code}00"
                ).first(),
                "component": component,
            },
        )
        if created:
            self.stdout.write(f"创建菜单: {menu.name}")
            self.created_count += 1
        return menu

    def handle(self, *args, **options):
        self.stdout.write("初始化/更新路由菜单数据")
        scanned = 0
        created_routes = set()
        for app_config, obj in iter_base_views():
            module_code = getattr(obj, "module_code", None)
            module_name = getattr(obj, "module_name", None)
            submodule_name = getattr(obj, "submodule_name", None)
            submodule_code = getattr(obj, "submodule_code", None)
            route_name = getattr(obj, "route_name", None)
            sub_route_name = getattr(obj, "sub_route_name", None)
            # 视图可定义 menu_type 字符串（SYSTEM/MODULE/CUSTOM）或整数；
            # 未定义默认模块菜单(2)。模型为 IntegerField，必须转整数。
            _raw_menu_type = getattr(obj, "menu_type", None)
            if isinstance(_raw_menu_type, str):
                menu_type = {c.name: c.value for c in MenuTypeChoices}.get(
                    _raw_menu_type.upper(), MenuTypeChoices.MODULE.value
                )
            elif isinstance(_raw_menu_type, int):
                menu_type = _raw_menu_type
            else:
                menu_type = MenuTypeChoices.MODULE.value
            if not (module_code and route_name):
                continue

            unique_key = (
                f"{route_name or ''}:{sub_route_name or ''}" if sub_route_name else route_name or ""
            )
            if unique_key in created_routes:
                continue

            if sub_route_name:
                self.create_menu(
                    module_code,
                    submodule_code or "00",
                    submodule_name or module_name or "",
                    sub_route_name or route_name or "",
                    f"/{case_camel_to_snake(route_name or '', '-')}/{case_camel_to_snake(sub_route_name or '', '-')}",
                    f"/{case_camel_to_snake(route_name or '')}/{case_camel_to_snake(sub_route_name or '')}",
                    menu_type,
                )
            else:
                self.create_menu(
                    module_code,
                    submodule_code or "00",
                    submodule_name or module_name or "",
                    sub_route_name or route_name or "",
                    f"/{case_camel_to_snake(route_name or '', '-')}{'/' + case_camel_to_snake(sub_route_name or '', '-') if sub_route_name else ''}",
                    f"/{case_camel_to_snake(route_name or '')}{'/' + case_camel_to_snake(sub_route_name or '') if sub_route_name else ''}",
                    menu_type,
                )

            created_routes.add(unique_key)

            # 一个视图只创建一个菜单项
            scanned += 1

        self.stdout.write(
            f"权限初始化/更新完成，扫描 {scanned} 个视图，共创建 {self.created_count} 个权限"
        )
