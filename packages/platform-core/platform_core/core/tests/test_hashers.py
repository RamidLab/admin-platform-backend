"""安全加固回归测试：FastPBKDF2PasswordHasher.must_update 不降级强哈希。"""

from django.test import SimpleTestCase

from platform_core.core.hashers import FastPBKDF2PasswordHasher


class FastPBKDF2HasherMustUpdateTest(SimpleTestCase):
    """迭代数降级防护：弱哈希升级、同档/强档不重哈希。"""

    def setUp(self):
        self.hasher = FastPBKDF2PasswordHasher()

    @staticmethod
    def _encoded(iterations: int) -> str:
        # pbkdf2_sha256$<iterations>$<salt>$<hash>，must_update 只解析第二段
        return f"pbkdf2_sha256${iterations}$abcdefgh$0123456789abcdef"

    def test_weaker_encoded_requires_update(self):
        assert self.hasher.must_update(self._encoded(1_000)) is True

    def test_equal_iterations_no_update(self):
        assert self.hasher.must_update(self._encoded(self.hasher.iterations)) is False

    def test_stronger_old_hash_never_downgraded(self):
        # Django 6 默认 1.2M 迭代远高于本 hasher 的 10 万 —— 登录不能把它降档重哈希
        assert self.hasher.must_update(self._encoded(1_200_000)) is False

    def test_unparseable_encoded_defaults_to_update(self):
        assert self.hasher.must_update("garbage-not-a-password-hash") is True
