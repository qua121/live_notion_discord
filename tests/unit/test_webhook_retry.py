"""一部の通知先だけ失敗したときの送り直しのテスト（requests.post はモック、通信なし）"""

import json
import socket
import threading
from datetime import datetime
from unittest.mock import Mock, patch

import pytest
import requests
from urllib3.exceptions import ReadTimeoutError

from application.services.stream_change_detector import StreamChangeDetector
from application.use_cases.monitor_streams_use_case import MonitorStreamsUseCase
from domain.entities.channel import Channel
from domain.entities.stream import Stream
from domain.repositories.notification_gateway import NotificationError
from domain.repositories.stream_repository import LiveStreams
from domain.value_objects.channel_id import ChannelId
from domain.value_objects.stream_status import StreamStatus
from domain.value_objects.webhook_config import WebhookConfig
from infrastructure.discord.discord_notification_gateway import DiscordNotificationGateway
from infrastructure.persistence.json_state_repository import JsonStateRepository

CHANNEL_ID = "UCaaaaaaaaaaaaaaaaaaaaaa"
A = WebhookConfig("https://discord.com/api/webhooks/111/tokenA", "@everyone")
B = WebhookConfig("https://discord.com/api/webhooks/222/tokenB", "@here")
C = WebhookConfig("https://discord.com/api/webhooks/333/tokenC")


@pytest.fixture
def state_file(tmp_path):
    return tmp_path / "state.json"


@pytest.fixture
def cycle(state_file):
    """1周期実行し、送信した (Webhook ID, 動画ID) を順に返す。状態は毎回ファイルから読む"""

    def _cycle(responses, videos=("v1",), webhooks=(A, B), unreadable=()):
        sent = []

        def post(url, json, timeout):
            webhook_id = url.split("/")[-2]
            sent.append((webhook_id, json["embeds"][0]["url"].split("=")[-1]))
            result = responses.get(webhook_id, 204)
            if isinstance(result, Exception):
                raise result
            return Mock(status_code=result, text="err", headers={})

        streams = [
            Stream(v, v, "https://example.com/t.jpg", datetime(2026, 1, 1), StreamStatus.LIVE)
            for v in videos
        ]
        live = LiveStreams(streams, unreadable_ids=list(unreadable))
        use_case = MonitorStreamsUseCase(
            stream_repository=Mock(get_live_streams=Mock(return_value=live)),
            notification_gateway=DiscordNotificationGateway(),
            state_repository=JsonStateRepository(str(state_file)),
            change_detector=StreamChangeDetector(),
        )
        with patch("requests.post", post):
            use_case.execute([Channel(ChannelId(CHANNEL_ID), "配信者", list(webhooks))])
        return sent

    return _cycle


@pytest.mark.parametrize("error", [429, 500, requests.ConnectTimeout("timeout")])
def test_only_failed_webhook_is_retried(cycle, error):
    assert cycle({"222": error}) == [("111", "v1"), ("222", "v1")]
    assert cycle({}) == [("222", "v1")]
    assert cycle({}) == []


@pytest.mark.parametrize(
    "error",
    [
        requests.ReadTimeout("timeout"),
        # 応答の本文を待つ間の時間切れ
        requests.ConnectionError(ReadTimeoutError(Mock(), "/", "timeout")),
    ],
)
def test_no_answer_after_sending_is_not_retried(cycle, caplog, error):
    """送ったあとの時間切れは、届いているかもしれない。送り直すと @everyone が繰り返される"""
    assert cycle({"222": error}) == [("111", "v1"), ("222", "v1")]
    assert cycle({}) == []
    assert "届いた可能性がある" in caplog.text


@pytest.mark.parametrize("answers", [False, True])
def test_real_connection_errors(answers):
    """接続できなければ失敗、受け取ったあとに切れたら届いた可能性がある、と見分ける"""
    server = socket.create_server(("127.0.0.1", 0))
    url = f"http://127.0.0.1:{server.getsockname()[1]}/api/webhooks/1/token"

    def read_and_close():
        connection, _ = server.accept()
        with connection:
            connection.recv(65536)

    if answers:
        thread = threading.Thread(target=read_and_close)
        thread.start()
    else:
        server.close()
    channel = Mock(webhooks=[Mock(url=url, mention="")])
    channel.name = "配信者"
    stream = Stream("v1", "v1", "", datetime(2026, 1, 1), StreamStatus.LIVE)

    with patch.dict("os.environ", {"NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1"}):
        if answers:
            assert DiscordNotificationGateway().notify_stream_start(channel, stream) == []
            thread.join()
            server.close()
        else:
            with pytest.raises(NotificationError):
                DiscordNotificationGateway().notify_stream_start(channel, stream)


def test_temporary_failure_is_retried_while_live(cycle):
    """Discordの障害が長引いても、配信が続く間は送り直す"""
    cycle({"222": 503})
    for _ in range(10):
        assert cycle({"222": 503}) == [("222", "v1")]
    assert cycle({}) == [("222", "v1")]


@pytest.mark.parametrize("status", [400, 401, 403, 404])
def test_gives_up_after_three_rejections(cycle, caplog, status):
    """削除されたWebhookなどには、同じ配信で3回までしか送らない"""
    sent = [cycle({"222": status}) for _ in range(5)]
    assert sent == [[("111", "v1"), ("222", "v1")], [("222", "v1")], [("222", "v1")], [], []]
    assert "この配信の通知をあきらめます" in caplog.text

    # 次の配信では、また試す
    assert cycle({}, videos=("v2",)) == [("111", "v2"), ("222", "v2")]


def test_gives_up_when_the_only_webhook_rejects(cycle):
    sent = [cycle({"111": 404}, webhooks=(A,)) for _ in range(5)]
    assert sent == [[("111", "v1")]] * 3 + [[], []]

    # 設定を直して別のWebhookにすれば、続いている配信も通知する
    assert cycle({}, webhooks=(B,)) == [("222", "v1")]


def test_rejection_and_outage_at_the_same_time(cycle):
    """拒否であきらめた通知先があっても、障害だった通知先には送り直す"""
    responses = {"111": 404, "222": 503}
    for _ in range(3):
        assert cycle(responses) == [("111", "v1"), ("222", "v1")]
    assert cycle(responses) == [("222", "v1")]
    assert cycle({}) == [("222", "v1")]
    assert cycle({}) == []


def test_each_video_is_retried_separately(cycle):
    cycle({"222": 503}, videos=("v1",))
    assert sorted(cycle({}, videos=("v1", "v2"))) == [("111", "v2"), ("222", "v1"), ("222", "v2")]


def test_retry_survives_while_video_is_unreadable(cycle):
    cycle({"222": 503})
    assert cycle({}, videos=("v2",), unreadable=("v1",)) == [("111", "v2"), ("222", "v2")]
    assert cycle({}, videos=("v2", "v1")) == [("222", "v1")]


def test_gives_up_when_same_webhook_is_listed_twice(cycle):
    """メンションだけ違う同じWebhookでも、あきらめる回数を数えられる"""
    webhooks = (A, WebhookConfig(A.url, "@here"))
    sent = [len(cycle({"111": 404}, webhooks=webhooks)) for _ in range(5)]
    assert sent == [2, 2, 2, 0, 0]


def test_webhook_added_during_stream_is_not_notified(cycle):
    """通知済みの配信は、あとから加えた通知先には送らない"""
    cycle({})
    assert cycle({}, webhooks=(A, B, C)) == []


def test_state_file_keeps_old_fields_and_no_token(cycle, state_file):
    """以前の版が読む項目は今までどおり。送り直す相手はIDだけを足す"""
    cycle({"222": 429})

    text = state_file.read_text(encoding="utf-8")
    state = json.loads(text)[CHANNEL_ID]
    assert state["is_live"] is True
    assert state["notified_video_ids"] == ["v1"]
    assert set(state) == {
        "is_live",
        "notified_video_ids",
        "last_checked",
        "last_notified",
        "webhook_failures",
    }
    assert state["webhook_failures"] == {"v1": {"222": 0}}
    assert "token" not in text


def test_finished_retry_leaves_no_record(cycle, state_file):
    cycle({"222": 429})
    cycle({})
    assert "webhook_failures" not in json.loads(state_file.read_text(encoding="utf-8"))[CHANNEL_ID]


def test_state_without_failures_is_not_notified_again(cycle, state_file):
    """以前の版が保存したファイルを読んでも、通知済みの配信を送り直さない"""
    old = {
        "is_live": True,
        "notified_video_ids": ["v1"],
        "last_checked": "2026-01-01T00:00:00",
        "last_notified": "2026-01-01T00:00:00",
    }
    state_file.write_text(json.dumps({CHANNEL_ID: old}), encoding="utf-8")
    assert cycle({}) == []


class TestRetryAfter:
    """Discordの送信の制限（429）で、待つ時間が短ければその場で1回だけ送り直す"""

    @staticmethod
    def send(responses):
        """1件通知し、(送信回数, 待った秒数, 失敗したか) を返す"""
        stream = Stream("v1", "配信", "", datetime(2026, 1, 1), StreamStatus.LIVE)
        channel = Channel(ChannelId(CHANNEL_ID), "配信者", [A])
        with (
            patch("requests.post", side_effect=responses) as post,
            patch("infrastructure.discord.discord_notification_gateway.time.sleep") as sleep,
        ):
            try:
                DiscordNotificationGateway().notify_stream_start(channel, stream)
                is_failed = False
            except NotificationError:
                is_failed = True
        return post.call_count, [c.args[0] for c in sleep.call_args_list], is_failed

    @staticmethod
    def limited(retry_after=None):
        headers = {} if retry_after is None else {"Retry-After": retry_after}
        return Mock(status_code=429, text="limited", headers=headers)

    @pytest.mark.parametrize("retry_after, seconds", [("1", 1), ("0.5", 0.5), ("5", 5)])
    def test_retries_after_short_wait(self, retry_after, seconds):
        responses = [self.limited(retry_after), Mock(status_code=204)]
        assert self.send(responses) == (2, [seconds], False)

    def test_retries_only_once(self):
        assert self.send([self.limited("1"), self.limited("1")]) == (2, [1], True)

    @pytest.mark.parametrize("retry_after", [None, "6", "3600", "-1", "nan", "soon"])
    def test_leaves_long_or_unknown_wait_to_next_check(self, retry_after):
        assert self.send([self.limited(retry_after)]) == (1, [], True)
