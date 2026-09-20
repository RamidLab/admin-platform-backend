from django.contrib.auth import get_user_model
from django.db import models

from utils.models import BaseEnum, SnakeModel

User = get_user_model()


class DeviceTypeChoices(BaseEnum):
    PC = 1, "PC端"
    MOBILE = 2, "手机端"


class Device(models.Model, metaclass=SnakeModel):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="devices")
    device_type = models.IntegerField(
        choices=DeviceTypeChoices.choices(), default=DeviceTypeChoices.PC.value
    )
    fingerprint_data = models.TextField(blank=True, null=True)
    device_identifier = models.CharField(max_length=128)
    token_jti = models.CharField(max_length=256, blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("user", "device_type", "device_identifier")
        verbose_name = "设备"
        verbose_name_plural = "设备"

    def __str__(self):
        return f"{self.user.username}-{self.device_type}-{self.device_identifier}"
