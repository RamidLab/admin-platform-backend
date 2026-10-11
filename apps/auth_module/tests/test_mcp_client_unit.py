"""utils.mcp_client 单元测试（SSE/JSON 解析、读写重试策略、token 生命周期、/health）。

不依赖真实 MCP 服务与数据库：patch httpx.Client 与 _init_session，走公共 call_mcp 入口。
服务名与工具名都是示例性的（注册表由环境变量决定，模板默认为空）。
"""

from types import SimpleNamespace
from unittest import mock

from django.conf import settings
from django.test import SimpleTestCase, override_settings

from utils import mcp_client

SVC = {
    "product": {
        "prefix": "SM_",
        "url": "http://127.0.0.1:8001",
        "json_response": True,
    },
    "catalog": {
        "prefix": "CA_",
        "url": "http://127.0.0.1:8002",
    },
    "retry": {
        "prefix": "RT_",
        "url": "http://127.0.0.1:8003",
        "retry": {"timeout": 5, "reads": 2, "writes": 0},
    },
}


def _json_success(payload: dict, rid: int = 1) -> dict:
    return {"jsonrpc": "2.0", "id": rid, "result": {"structuredContent": payload, "content": []}}


def _json_iserror(message: str, rid: int = 1) -> dict:
    return {
        "jsonrpc": "2.0",
        "id": rid,
        "result": {"isError": True, "content": [{"type": "text", "text": message}]},
    }


def _json_rpc_error(message: str, rid: int = 1) -> dict:
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32000, "message": message}}


class FakeResponse:
    def __init__(self, status: int = 200, text: str = "", headers: dict | None = None):
        self.status_code = status
        self.text = text
        self.headers = headers or {}

    @property
    def is_success(self) -> bool:
        return 200 <= self.status_code < 300

    def json(self):
        import json as _json

        return _json.loads(self.text)


class FakeClient:
    captured: list[dict] = []

    def __init__(self, queue: list, timeout=None):
        self._queue = queue
        self.timeout = timeout

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def _next(self) -> FakeResponse:
        return self._queue.pop(0) if self._queue else FakeResponse(599, "no more responses")

    def post(self, url, *, json=None, headers=None):
        resp = self._next()
        FakeClient.captured.append(
            {
                "url": url,
                "method": "POST",
                "json": json,
                "headers": dict(headers or {}),
                "timeout": self.timeout,
                "status": resp.status_code,
                "text": resp.text,
                "ct": resp.headers.get("content-type", ""),
            }
        )
        return resp

    def get(self, url):
        resp = self._next()
        FakeClient.captured.append(
            {
                "url": url,
                "method": "GET",
                "headers": {},
                "timeout": self.timeout,
                "status": resp.status_code,
                "text": resp.text,
                "ct": resp.headers.get("content-type", ""),
            }
        )
        return resp


class McpClientUnitBase(SimpleTestCase):
    def setUp(self):
        FakeClient.captured = []
        patchers = [
            mock.patch("utils.mcp_client._init_session", return_value="sess-1"),
            mock.patch("utils.mcp_client.httpx.Client"),
        ]
        self._init_mock = patchers[0].start()
        self._http_mock = patchers[1].start()
        self._http_mock.side_effect = lambda timeout=None: FakeClient(self._queue, timeout)
        for p in patchers:
            self.addCleanup(p.stop)
        self._queue: list = []

    def set_responses(self, responses: list):
        self._queue = list(responses)

    def last_call(self) -> dict:
        return FakeClient.captured[-1]

    @property
    def calls(self) -> list:
        return FakeClient.captured


class TestJsonAndSseParsing(McpClientUnitBase):
    @override_settings(MCP_SERVICES={"product": SVC["product"]})
    def test_json_mode_parses_single_response(self):
        self.set_responses(
            [
                FakeResponse(
                    200, mcp_client._json.dumps(_json_success({"code": 0, "data": {"x": 1}}))
                )
            ]
        )
        out = mcp_client.call_mcp("product", "get_item", token="tok")
        assert out == {"code": 0, "data": {"x": 1}}
        # JSON 响应模式下只协商 application/json
        assert self.last_call()["headers"]["Accept"] == "application/json"

    @override_settings(MCP_SERVICES={"catalog": SVC["catalog"]})
    def test_sse_multi_event_returns_final_result(self):
        """progress 通知 + result 多事件：必须返回最终 result，而非进度帧。"""
        sse = (
            "event: message\n"
            'data: {"jsonrpc":"2.0","method":"notifications/progress",'
            '"params":{"progressToken":1,"progress":50,"total":100}}\n\n'
            'data: {"jsonrpc":"2.0","id":1,"result":{"structuredContent":'
            '{"code":0,"message":"ok","data":{"sse":true}}}}\n\n'
        )
        self.set_responses([FakeResponse(200, sse, {"content-type": "text/event-stream"})])
        out = mcp_client.call_mcp("catalog", "list_items", token="tok")
        assert out == {"code": 0, "message": "ok", "data": {"sse": True}}

    @override_settings(MCP_SERVICES={"catalog": SVC["catalog"]})
    def test_unknown_content_type_tries_json_then_sse(self):
        sse = (
            'data: {"jsonrpc":"2.0","id":1,"result":{"structuredContent":'
            '{"code":0,"data":{"fallback":1}}}}\n\n'
        )
        self.set_responses([FakeResponse(200, sse, {"content-type": "text/plain"})])
        out = mcp_client.call_mcp("catalog", "list_items", token="tok")
        assert out == {"code": 0, "data": {"fallback": 1}}


class TestRetryPolicy(McpClientUnitBase):
    @override_settings(MCP_SERVICES={"retry": SVC["retry"]})
    def test_read_tool_retries_on_5xx_then_succeeds(self):
        ok = FakeResponse(200, mcp_client._json.dumps(_json_success({"code": 0})))
        self.set_responses([FakeResponse(500, "boom"), ok])
        out = mcp_client.call_mcp("retry", "get_job", token="tok")
        assert out == {"code": 0}
        assert len(self.calls) == 2

    @override_settings(MCP_SERVICES={"retry": SVC["retry"]})
    def test_write_tool_never_retries_on_5xx(self):
        ok = FakeResponse(200, mcp_client._json.dumps(_json_success({"code": 0})))
        self.set_responses([FakeResponse(500, "boom"), ok])
        out = mcp_client.call_mcp("retry", "delete_job", token="tok")
        assert out["code"] == -1
        assert len(self.calls) == 1  # 写工具单次尝试，绝不重放

    @override_settings(MCP_SERVICES={"retry": SVC["retry"]})
    def test_unknown_prefix_never_retries_on_5xx(self):
        """两个名单里都没有的前缀按写处理。

        `resolve_/approve_/merge_` 这类工具名不在启发式表内，若"未知即读"，一次网络抖动
        就会把同一笔写重放三遍。少重试一次读的代价远小于重复执行一次写。
        """
        ok = FakeResponse(200, mcp_client._json.dumps(_json_success({"code": 0})))
        self.set_responses([FakeResponse(500, "boom"), ok])
        mcp_client.call_mcp("retry", "resolve_job", token="tok")
        assert len(self.calls) == 1  # 未登记前缀＝写：单次尝试

    @override_settings(MCP_SERVICES={"retry": SVC["retry"]})
    def test_read_tool_retries_on_transient_parse_failure(self):
        ok = FakeResponse(200, mcp_client._json.dumps(_json_success({"code": 0})))
        self.set_responses(
            [FakeResponse(200, "not-json{{", {"content-type": "application/json"}), ok]
        )
        out = mcp_client.call_mcp("retry", "get_job", token="tok")
        assert out == {"code": 0}
        assert len(self.calls) == 2

    @override_settings(MCP_SERVICES={"retry": SVC["retry"]})
    def test_iserror_never_retried_even_for_read_tool(self):
        resp = FakeResponse(200, mcp_client._json.dumps(_json_iserror("boom")))
        self.set_responses([resp])
        out = mcp_client.call_mcp("retry", "get_job", token="tok")
        assert out["code"] == -1
        assert "boom" in out["message"]
        assert len(self.calls) == 1

    @override_settings(MCP_SERVICES={"retry": SVC["retry"]})
    def test_jsonrpc_error_returns_error(self):
        resp = FakeResponse(200, mcp_client._json.dumps(_json_rpc_error("bad request")))
        self.set_responses([resp])
        out = mcp_client.call_mcp("retry", "get_job", token="tok")
        assert out["code"] == -1
        assert "bad request" in out["message"]

    @override_settings(MCP_SERVICES={"retry": SVC["retry"]})
    def test_session_404_self_heals_once_even_for_write_tool(self):
        # 对端重启致缓存 session 失效：404/-32600 在请求被处理前拒绝，
        # 重建会话重发一次（写工具豁免「绝不重放」——从未送达服务端）
        sess_gone = FakeResponse(
            404,
            '{"jsonrpc":"2.0","id":"server-error","error":{"code":-32600,'
            '"message":"Session not found"}}',
        )
        ok = FakeResponse(200, mcp_client._json.dumps(_json_success({"code": 0})))
        self.set_responses([sess_gone, ok])
        with mock.patch("time.sleep"):
            out = mcp_client.call_mcp("retry", "delete_job", token="tok")
        assert out == {"code": 0}
        assert len(self.calls) == 2

    @override_settings(MCP_SERVICES={"retry": SVC["retry"]})
    def test_session_heal_consumed_once_no_second_try(self):
        # 自愈只一次：重建后仍 404（如服务真挂了）不得无限重发
        sess_gone = FakeResponse(
            404,
            '{"jsonrpc":"2.0","id":"server-error","error":{"code":-32600,'
            '"message":"Session not found"}}',
        )
        self.set_responses([sess_gone, sess_gone])
        with mock.patch("time.sleep"):
            out = mcp_client.call_mcp("retry", "delete_job", token="tok")
        assert out["code"] == -1
        assert len(self.calls) == 2

    @override_settings(MCP_SERVICES={"retry": SVC["retry"]})
    def test_plain_404_without_session_marker_not_healed(self):
        # 无 -32600/Session not found 特征的 404 属确定性错误，不触发自愈
        ok = FakeResponse(200, mcp_client._json.dumps(_json_success({"code": 0})))
        self.set_responses([FakeResponse(404, "not found"), ok])
        out = mcp_client.call_mcp("retry", "get_job", token="tok")
        assert out["code"] == -1
        assert len(self.calls) == 1

    @override_settings(MCP_SERVICES={"retry": SVC["retry"]})
    def test_timeout_from_service_entry(self):
        self.set_responses([FakeResponse(200, mcp_client._json.dumps(_json_success({"code": 0})))])
        mcp_client.call_mcp("retry", "get_job", token="tok")
        assert self.last_call()["timeout"] == 5


class TestTokenLifecycle(McpClientUnitBase):
    @override_settings(MCP_SERVICES={"product": SVC["product"]})
    def test_user_scenario_mints_short_token_per_call_without_cache(self):
        def ok_response() -> FakeResponse:
            return FakeResponse(200, mcp_client._json.dumps(_json_success({"code": 0})))

        user = SimpleNamespace(pk=7, username="alice")

        self.set_responses([ok_response()])
        out_a = mcp_client.call_mcp("product", "get_item", user=user)
        assert out_a == {"code": 0}
        auth_a = self.last_call()["headers"].get("Authorization", "")
        assert auth_a.startswith("Bearer ")
        # 进程级 token 长缓存已移除
        assert not hasattr(mcp_client, "_token_cache")

        # 第二次调用独立新签 token（不读任何缓存）
        self.set_responses([ok_response()])
        out_b = mcp_client.call_mcp("product", "get_item", user=user)
        assert out_b == {"code": 0}
        auth_b = self.last_call()["headers"].get("Authorization", "")
        assert len(self.calls) == 2
        assert auth_b != auth_a  # 每次调用新 token，绝不复用旧缓存

    @override_settings(MCP_SERVICES={"product": SVC["product"]})
    def test_explicit_token_wins(self):
        self.set_responses([FakeResponse(200, mcp_client._json.dumps(_json_success({"code": 0})))])
        mcp_client.call_mcp("product", "get_item", token="explicit-tok")
        assert self.last_call()["headers"]["Authorization"] == "Bearer explicit-tok"

    @override_settings(MCP_SERVICES={"product": SVC["product"]})
    def test_missing_token_and_user_returns_error(self):
        out = mcp_client.call_mcp("product", "get_item")
        assert out["code"] == -1
        assert len(self.calls) == 0


class TestHealth(McpClientUnitBase):
    @override_settings(MCP_SERVICES={"product": SVC["product"]})
    def test_health_ok(self):
        self.set_responses(
            [FakeResponse(200, '{"ok": true}', {"content-type": "application/json"})]
        )
        out = mcp_client.mcp_health("product")
        assert out["code"] == 0
        assert out["data"] == {"ok": True}
        assert out["status"] == 200
        assert self.last_call()["url"] == "http://127.0.0.1:8001/health"

    @override_settings(MCP_SERVICES={"product": SVC["product"]})
    def test_health_failure(self):
        self.set_responses([FakeResponse(503, "unavailable")])
        out = mcp_client.mcp_health("product")
        assert out["code"] == -1
        assert out["status"] == 503


class TestClassification(McpClientUnitBase):
    @override_settings(MCP_SERVICES={"product": SVC["product"]})
    def test_read_write_classification(self):
        svc = SVC["product"]
        assert mcp_client._is_read_tool(svc, "get_item") is True
        assert mcp_client._is_read_tool(svc, "list_items") is True
        assert mcp_client._is_read_tool(svc, "add_item") is False
        assert mcp_client._is_read_tool(svc, "update_item") is False
        assert mcp_client._is_read_tool(svc, "delete_item") is False

    def test_svc_policy_defaults(self):
        timeout, reads, writes = mcp_client._svc_policy(SVC["product"])
        assert (timeout, reads, writes) == (30.0, 3, 0)

    def test_svc_policy_override(self):
        timeout, reads, writes = mcp_client._svc_policy(SVC["retry"])
        assert (timeout, reads, writes) == (5.0, 2, 0)


class TestInitializeHandshake(SimpleTestCase):
    """initialize 请求体：clientInfo 的标识与版本取自发行包元数据，不写死在代码里。"""

    @override_settings(MCP_SERVICES={"product": SVC["product"]})
    def test_client_info_version_tracks_distribution_metadata(self):
        post = mock.Mock(return_value=FakeResponse(200, "", {"mcp-session-id": "sess-handshake"}))
        client = mock.MagicMock()
        client.__enter__.return_value.post = post
        with mock.patch("utils.mcp_client.httpx.Client", return_value=client):
            sid = mcp_client._init_session(
                "handshake-probe", "http://127.0.0.1:8001", {}, force=True
            )
        assert sid == "sess-handshake"

        body = post.call_args.kwargs["json"]
        assert body["method"] == "initialize"
        client_info = body["params"]["clientInfo"]
        assert client_info["name"] == mcp_client._CLIENT_NAME
        # 与 API 文档版本号同源（都来自 service-backend 发行包元数据）
        assert client_info["version"] == settings.SPECTACULAR_SETTINGS["VERSION"]
