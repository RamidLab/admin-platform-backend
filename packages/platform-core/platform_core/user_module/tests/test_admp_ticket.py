"""Offline contract tests for ADManager Plus ticket acquisition."""

from unittest import TestCase
from unittest.mock import patch
from urllib.parse import parse_qs, urlencode

import httpx

from platform_core.user_module import admp

_CFG = {
    "url": "https://admp.test:8443/prefix/",
    "login_name": "fake user+测试@example.test",
    "password": "fake p&ss+=%?#测试",
    "domain": "directory.example.test",
}
_TICKET = "fake-issued-ticket"
_FORM = {
    "loginName": _CFG["login_name"],
    "password": _CFG["password"],
    "domainName": "ADManager Plus Authentication",
}


class TicketTests(TestCase):
    def setUp(self):
        self.cache = self.enterContext(patch.object(admp, "cache"))
        self.cache.get.return_value = None
        self.enterContext(patch.object(admp, "_fallback_ticket", None))
        self.enterContext(patch.object(admp, "_LAST_AUTH_ERROR", ""))
        self.requests = []
        self.response = httpx.Response(200, json={"LoginStatus": "true", "AuthTicket": _TICKET})
        client = self.enterContext(
            httpx.Client(transport=httpx.MockTransport(self._respond), trust_env=False)
        )
        self.enterContext(patch.object(admp.httpx, "post", client.post))
        self.enterContext(patch.object(admp.httpx, "get", client.get))

    def _respond(self, request):
        self.requests.append(request)
        return self.response

    def test_ticket_uses_post_form_without_query_and_is_cached(self):
        with self.assertNoLogs(admp.logger, level="DEBUG"):
            self.assertEqual(admp._get_ticket(_CFG), _TICKET)
            self.assertEqual(admp._get_ticket(_CFG), _TICKET)

        (request,) = self.requests
        self.assertEqual(request.method, "POST")
        self.assertEqual(str(request.url), "https://admp.test:8443/prefix/RestAPI/APIAuthToken")
        self.assertEqual(request.url.query, b"")
        self.assertEqual(request.headers["content-type"], "application/x-www-form-urlencoded")
        self.assertEqual(
            parse_qs(request.content.decode("ascii")), {k: [v] for k, v in _FORM.items()}
        )
        self.assertEqual(set(request.extensions["timeout"].values()), {12})
        self.cache.set.assert_called_once_with(
            admp._CACHE_KEY_TICKET, _TICKET, admp._CACHE_TTL_SECONDS
        )

    def test_auth_domain_can_be_overridden(self):
        cfg = {**_CFG, "auth_domain": "Custom Auth Domain"}
        self.assertEqual(admp._get_ticket(cfg), _TICKET)
        (request,) = self.requests
        form = parse_qs(request.content.decode("ascii"))
        self.assertEqual(form["domainName"], ["Custom Auth Domain"])

    def test_failures_do_not_log_echoed_credentials_form_or_ticket_or_retry(self):
        echo = f"{_FORM['loginName']} {_FORM['password']} {urlencode(_FORM)} {_TICKET}"
        for fields, message in (
            ({"IAM_ERROR_STATUS": True, "eSTATUS": echo}, "临时拦截"),
            ({"LoginStatus": "false", "LoginStatusMessage": echo}, "拒绝登录"),
        ):
            with self.subTest(message=message):
                self.requests.clear()
                self.response = httpx.Response(403, json=fields)
                with self.assertLogs(admp.logger, level="WARNING") as captured:
                    self.assertIsNone(admp._get_ticket(_CFG))
                self.assertEqual([request.method for request in self.requests], ["POST"])
                self.assertIn(message, admp._LAST_AUTH_ERROR)
                reported = " ".join([*captured.output, admp._LAST_AUTH_ERROR])
                for secret in (_FORM["loginName"], _FORM["password"], urlencode(_FORM), _TICKET):
                    self.assertNotIn(secret, reported)
        self.cache.set.assert_not_called()

    def test_configured_query_is_rejected_without_sending_a_request(self):
        with self.assertLogs(admp.logger, level="WARNING") as captured:
            self.assertIsNone(admp._get_ticket({**_CFG, "url": f"{_CFG['url']}?q={_TICKET}"}))
        self.assertEqual(self.requests, [])
        self.assertNotIn(_TICKET, " ".join([*captured.output, admp._LAST_AUTH_ERROR]))
