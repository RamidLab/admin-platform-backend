__all__ = ["get_device"]

import hashlib

from django.http import HttpRequest

from platform_core.auth_module.models import DeviceTypeChoices


def get_device(request: HttpRequest):
    """从 HTTP 请求中提取设备信息。

    Args:
        request: Django HttpRequest 对象。

    Returns:
        tuple: (fingerprint_raw, device_identifier, device_type)
            - fingerprint_raw: 原始指纹（User-Agent + IP）。
            - device_identifier: SHA-256 哈希的设备标识符。
            - device_type: "PC" 或 "Mobile"。
    """
    # 获取请求的 User-Agent
    user_agent = request.META.get("HTTP_USER_AGENT", "")

    # 生成一个简单的设备指纹，基于 User-Agent 和 IP 地址
    fingerprint_raw = f"{user_agent}-{request.META.get('REMOTE_ADDR', '')}"
    device_identifier = hashlib.sha256(fingerprint_raw.encode("utf-8")).hexdigest()

    # 判断设备类型 (PC端 or 手机端)
    if "Mobile" in user_agent or "Android" in user_agent or "iPhone" in user_agent:
        device_type = DeviceTypeChoices.MOBILE.value
    else:
        device_type = DeviceTypeChoices.PC.value

    return fingerprint_raw, device_identifier, device_type
