"""资源模块配置 — 上传文件类型白名单注册表。

只登记"类型 → 允许的扩展名 + 可上传角色"这一层通用信息，路由与校验都读它
（见 `urls.py` 与 `services.FileService`）。某个业务数据集自己的字段/表单配置
不属于这里，由该业务模块自带。
"""

FILE_TYPES: dict[str, dict] = {
    "document": {
        "extensions": ["pdf", "doc", "docx", "xls", "xlsx", "ppt", "pptx"],
        "permissions": ["SUPER_ADMIN", "ADMIN"],
    },
    "import": {
        "extensions": ["csv", "xls", "xlsx", "json"],
        "permissions": ["SUPER_ADMIN", "ADMIN"],
    },
}
