"""監視中の障害が、読めるログになり、監視が続くことのテスト（通信は模擬の応答に差し替える）"""

import json
import logging
import ssl
from unittest.mock import Mock, patch

import httplib2
import pytest
import requests

from application.services.stream_change_detector import StreamChangeDetector
from application.use_cases.monitor_streams_use_case import MonitorStreamsUseCase
from domain.entities.channel import Channel
from domain.value_objects.channel_id import ChannelId
from domain.value_objects.webhook_config import WebhookConfig
from infrastructure.discord.discord_notification_gateway import DiscordNotificationGateway
from infrastructure.persistence.json_state_repository import JsonStateRepository
from infrastructure.youtube.youtube_stream_repository import YouTubeStreamRepository

LIVE = {
    "items": [
        {
            "id": "v1",
            "contentDetails": {"videoId": "v1"},
            "snippet": {
                "title": "配信",
                "liveBroadcastContent": "live",
                "publishedAt": "2026-01-01T00:00:00Z",
            },
        }
    ]
}


def api_error(reason, info):
    return {
        "error": {"message": "x", "errors": [{"reason": reason}], "details": [{"reason": info}]}
    }


@pytest.fixture
def post():
    with patch("requests.post", return_value=Mock(status_code=204)) as post:
        yield post


@pytest.fixture
def run_cycle(tmp_path, monkeypatch, caplog, post):
    """YouTube の応答を指定して2チャンネルを1周期調べ、警告以上のログを返す"""
    monkeypatch.setattr("time.sleep", lambda seconds: None)
    # main() で止めるライブラリの警告は、ここでは対象にしない
    monkeypatch.setattr(logging.getLogger("googleapiclient.http"), "disabled", True)
    answers: dict = {}

    def request(self, uri, *args, **kwargs):
        if isinstance(answers["body"], Exception):
            raise answers["body"]
        body = answers["body"]
        if not isinstance(body, bytes):
            body = (body if isinstance(body, str) else json.dumps(body)).encode()
        response = {"status": answers["status"], "content-type": "application/json"}
        return httplib2.Response(response), body

    monkeypatch.setattr(httplib2.Http, "request", request)
    use_case = MonitorStreamsUseCase(
        stream_repository=YouTubeStreamRepository("dummy-key"),
        notification_gateway=DiscordNotificationGateway(),
        state_repository=JsonStateRepository(str(tmp_path / "state.json")),
        change_detector=StreamChangeDetector(),
    )
    webhook = WebhookConfig("https://discord.com/api/webhooks/1/dummy")
    channels = [Channel(ChannelId(f"UC{n * 22}"), n.upper(), [webhook]) for n in "ab"]

    def _run(body, status=200, channel_count=2):
        answers.update(body=body, status=status)
        caplog.clear()
        with caplog.at_level(logging.DEBUG):
            use_case.execute(channels[:channel_count])
        return [r for r in caplog.records if r.levelno >= logging.WARNING]

    return _run


@pytest.mark.parametrize(
    "body, status, message",
    [
        (api_error("badRequest", "API_KEY_INVALID"), 400, "APIキーが正しくないか"),
        (api_error("accessNotConfigured", "SERVICE_DISABLED"), 403, "有効になっていません"),
        (api_error("playlistNotFound", "x"), 404, "チャンネルIDを確かめてください"),
        (httplib2.ServerNotFoundError("x"), 0, "YouTubeにつながりません"),
        (ssl.SSLCertVerificationError("x"), 0, "YouTubeの証明書を確かめられません"),
        ("<html>\nbusy</html>", 503, "一時的に応答できません"),
        ("<html>\nlogin</html>", 200, "想定外の応答"),
        ("<html>ログイン</html>".encode("shift_jis"), 200, "想定外の応答"),
    ],
)
def test_youtube_failure_is_one_line_per_cycle_and_recovers(
    run_cycle, post, caplog, body, status, message
):
    for _ in range(2):
        records = run_cycle(body, status)
        assert len(records) == 1
        line = records[0].getMessage()
        assert line.startswith("チャンネル A、B の監視中にエラー: ")
        assert message in line
        assert "\n" not in line
        assert records[0].exc_info is None
        # 調べるときのために、元のエラーは DEBUG で残す
        assert any(r.levelno == logging.DEBUG and r.exc_info for r in caplog.records)
    post.assert_not_called()

    assert run_cycle(LIVE) == []
    assert post.call_count == 2


def test_bug_during_youtube_call_keeps_traceback(run_cycle):
    """障害ではない間違いは、直せるように、どこで起きたかを通常のログに残す"""
    records = run_cycle(TypeError("real bug"), channel_count=1)
    traces = [r for r in records if r.exc_info]
    assert len(traces) == 1
    assert traces[0].levelno == logging.ERROR
    assert traces[0].exc_info[0] is TypeError
    assert "real bug" in records[-1].getMessage()


def test_bug_outside_youtube_call_keeps_traceback(run_cycle):
    with patch.object(StreamChangeDetector, "is_stream_started", side_effect=TypeError("bug")):
        records = run_cycle(LIVE, channel_count=1)
    assert [r.getMessage() for r in records] == ["チャンネル A の監視中にエラー: bug"]
    assert records[0].exc_info


def test_deleted_webhook_is_explained_and_given_up(run_cycle, post):
    post.return_value = Mock(status_code=404, text='{"message": "Unknown Webhook"}')
    for _ in range(3):
        lines = [r.getMessage() for r in run_cycle(LIVE, channel_count=1)]
        assert "Discordで削除されていないか、URLが正しいか確かめてください" in lines[0]
        assert "status=404" in lines[0]
        assert not any("\n" in line for line in lines)
    assert "あきらめます" in lines[-1]
    assert run_cycle(LIVE, channel_count=1) == []
    assert post.call_count == 3


@pytest.mark.parametrize(
    "failure, message",
    [
        (requests.ConnectionError("Max retries exceeded"), "Discordにつながりません"),
        (requests.ConnectTimeout("Max retries exceeded"), "（ConnectTimeout）"),
        (
            requests.exceptions.SSLError("Max retries exceeded: CERTIFICATE_VERIFY_FAILED"),
            "Discordの証明書を確かめられません",
        ),
        (Mock(status_code=502, text="<html>\n</html>"), "Discordが一時的に応答できません"),
    ],
)
def test_discord_outage_is_explained_and_recovers(run_cycle, post, failure, message):
    post.side_effect = [failure, Mock(status_code=204)]
    lines = [r.getMessage() for r in run_cycle(LIVE, channel_count=1)]
    assert message in lines[0]
    assert not any("\n" in line or "Max retries" in line for line in lines)
    assert run_cycle(LIVE, channel_count=1) == []
    assert post.call_count == 2
