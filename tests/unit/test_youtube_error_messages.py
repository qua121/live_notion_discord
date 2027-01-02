"""YouTube APIのエラーを、利用者が次にすることの分かる文にするテスト"""

import http.client
import json
import socket
import ssl

import httplib2
import pytest
from googleapiclient.errors import HttpError

from infrastructure.youtube.error_messages import explain_error


def http_error(status, reason="", info="", message="msg"):
    """YouTube APIと同じ形の本文を持つエラー"""
    error = {"code": status, "message": message, "errors": [{"reason": reason}]}
    if info:
        error["details"] = [{"@type": "x/google.rpc.ErrorInfo", "reason": info}]
    content = json.dumps({"error": error}).encode()
    return HttpError(httplib2.Response({"status": status}), content, "https://x/?key=DUMMY")


@pytest.mark.parametrize(
    "error, expected",
    [
        (http_error(400, "badRequest", "API_KEY_INVALID"), "APIキーが正しくないか、期限切れです"),
        (http_error(403, "accessNotConfigured", "SERVICE_DISABLED"), "有効になっていません"),
        (http_error(403, "accessNotConfigured"), "有効になっていません"),
        (http_error(403, "forbidden", "API_KEY_IP_ADDRESS_BLOCKED"), "APIキーの制限"),
        (http_error(403, "quotaExceeded"), "1日の割り当てを使い切りました"),
        (http_error(403, "quotaExceeded", "RATE_LIMIT_EXCEEDED"), "1日の割り当てを使い切りました"),
        (http_error(503), "一時的に応答できません（HTTP 503）"),
        (http_error(418, message="a\nb"), "エラーを返しました（HTTP 418: a b）"),
        (httplib2.ServerNotFoundError("x"), "YouTubeにつながりません"),
        (socket.timeout("x"), "YouTubeにつながりません"),
        (ConnectionResetError("x"), "YouTubeにつながりません"),
        (ConnectionResetError("x"), "（ConnectionResetError）"),
        (http.client.IncompleteRead(b""), "YouTubeにつながりません"),
        (ssl.SSLCertVerificationError("x"), "YouTubeの証明書を確かめられません"),
        (KeyError("x"), "KeyError"),
    ],
)
def test_explains_in_one_line(error, expected):
    text = explain_error(error)
    assert expected in text
    assert "\n" not in text
    assert "http" not in text
    assert "DUMMY" not in text


@pytest.mark.parametrize("content", [b"<html>\nbusy</html>", b"[]", b'{"error": "x"}', b"\xff"])
def test_body_in_another_form_is_not_shown(content):
    error = HttpError(httplib2.Response({"status": 403}), content)
    assert explain_error(error) == "YouTube APIがエラーを返しました（HTTP 403）"
