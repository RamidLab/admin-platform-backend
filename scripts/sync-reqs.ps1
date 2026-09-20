# 由 pyproject/uv.lock 导出 requirements.txt（供不走 uv 的安装路径，如 pip/CI 镜像）
# 注意：LDAP 是可选增强（optional extra）——默认导出只含核心依赖；
# 需要域账号依赖时把命令改成 uv export --format requirements-txt --no-dev --extra ldap -o requirements.txt
uv export --format requirements-txt --no-dev -o requirements.txt
Write-Host "requirements.txt generated"
