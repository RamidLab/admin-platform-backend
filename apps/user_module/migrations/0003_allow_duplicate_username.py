"""允许多租户下的同名账号。

账号唯一性从「全局 username」下沉到「(租户, username)」：

- 平台方账号（租户 0）与租户账号都叫 ``admin`` 是合法场景；
- 登录时由客户端带 ``tenant_code`` 指定租户，服务端按 (租户, 账号) 定位；
- JWT 身份靠主键 ``user_id``，所以重名不影响登录后流程。

用 ``schema_editor.alter_field`` 让 ORM 自己处理唯一约束的移除：SQLite 的表级
UNIQUE 需要重建表，PostgreSQL 是 DROP CONSTRAINT，两者都不能靠一条裸 SQL 通用
处理。state 不动（auth.User 的字段定义在 contrib.auth 里，改它会牵动几十张外键表），
只改数据库层的约束；ORM 的 create/save 不跑 full_clean，所以重名能正常写入。

应用层建号查重改到「租户内」完成（见 tenant_module.creation / LocalUserCreateView）。
"""

from django.db import migrations
from django.db.migrations.operations.base import Operation


class _DropUsernameUnique(Operation):
    """把 auth_user.username 的全局唯一约束改成普通索引（仅动数据库，不动 state）。"""

    def state_forwards(self, app_label, state):
        pass

    @staticmethod
    def _toggle_unique(from_state, *, unique: bool):
        User = from_state.apps.get_model("auth", "User")
        old = User._meta.get_field("username")
        new = old.clone()
        new.unique = unique
        new._unique = unique
        # clone() 不复制 model/name 绑定，_field_should_be_altered 会访问
        # old_field.concrete，必须由 set_attributes_from_name 补上。
        new.set_attributes_from_name("username")
        new.model = User
        return User, old, new

    def database_forwards(self, app_label, schema_editor, from_state, to_state):
        User, old, new = self._toggle_unique(from_state, unique=False)
        # SQLite 会重建整张表去掉表级 UNIQUE；PostgreSQL 直接 DROP CONSTRAINT。
        schema_editor.alter_field(User, old, new)
        # 保证按 username 的查询仍有索引（去唯一后可能只剩无索引列）。
        schema_editor.execute(
            "CREATE INDEX IF NOT EXISTS auth_user_username_idx ON auth_user (username)"
        )

    def database_backwards(self, app_label, schema_editor, from_state, to_state):
        User, old, new = self._toggle_unique(from_state, unique=True)
        schema_editor.alter_field(User, old, new)
        schema_editor.execute("DROP INDEX IF EXISTS auth_user_username_idx")

    def describe(self):
        return "Make auth_user.username non-unique for tenant-scoped accounts"


class Migration(migrations.Migration):
    dependencies = [
        ("user_module", "0002_department_tenant_userinfo_tenant_and_more"),
    ]

    operations = [
        _DropUsernameUnique(),
    ]
