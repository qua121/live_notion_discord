"""YouTubeStreamRepositoryの動作を固定するテスト（APIはモック、通信なし）"""

import json
import logging
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, patch

import pytest
from googleapiclient.errors import HttpError

from domain.entities.channel import Channel
from domain.value_objects.channel_id import ChannelId
from domain.value_objects.stream_status import StreamStatus
from domain.value_objects.webhook_config import WebhookConfig
from infrastructure.youtube.youtube_stream_repository import (
    QuotaExceededError,
    RepositoryError,
    YouTubeStreamRepository,
)

MODULE = "infrastructure.youtube.youtube_stream_repository"


def http_error(status: int, reason: str = "someReason") -> HttpError:
    """YouTube APIと同じ形のエラー本文を持つHttpErrorを作成"""
    body = {"error": {"message": "msg", "errors": [{"reason": reason, "message": "msg"}]}}
    response = Mock(status=status, reason="reason")
    return HttpError(response, json.dumps(body).encode("utf-8"))


def video(video_id: str, broadcast: str, **extra) -> dict:
    """videos.listの1件分のレスポンスを作成"""
    return {
        "id": video_id,
        "snippet": {
            "title": f"タイトル{video_id}",
            "liveBroadcastContent": broadcast,
            "publishedAt": "2026-01-01T00:00:00Z",
            "thumbnails": {"high": {"url": f"https://example.com/{video_id}.jpg"}},
        },
        **extra,
    }


PLAYLIST = {"items": [{"contentDetails": {"videoId": v}} for v in ("v1", "v2")]}


@pytest.fixture
def channel():
    return Channel(
        id=ChannelId("UC1234567890123456789012"),
        name="配信者A",
        webhooks=[WebhookConfig(url="https://discord.com/api/webhooks/1/a")],
    )


@pytest.fixture
def youtube():
    return Mock()


@pytest.fixture
def repository(youtube):
    with patch(f"{MODULE}.build", return_value=youtube):
        return YouTubeStreamRepository("dummy-key")


@pytest.fixture
def sleep():
    with patch(f"{MODULE}.time.sleep") as mock_sleep:
        yield mock_sleep


def set_responses(youtube, playlist, videos=()):
    """各APIのexecute()が順に返す値（例外なら送出）を設定"""
    youtube.playlistItems().list().execute.side_effect = list(playlist)
    youtube.videos().list().execute.side_effect = list(videos)
    youtube.playlistItems().list.reset_mock()
    youtube.videos().list.reset_mock()


class TestGetCurrentStream:
    """配信情報の取得"""

    def test_returns_first_live_video(self, repository, youtube, channel, caplog):
        live = video(
            "v2",
            "live",
            status={"privacyStatus": "public", "madeForKids": False},
            liveStreamingDetails={"actualStartTime": "2026-01-02T03:04:05Z"},
        )
        set_responses(
            youtube, [PLAYLIST], [{"items": [video("v1", "upcoming"), live, video("v3", "live")]}]
        )

        with caplog.at_level(logging.DEBUG, logger=MODULE):
            stream = repository.get_current_stream(channel)

        assert stream.video_id == "v2"
        assert stream.title == "タイトルv2"
        assert stream.thumbnail_url == "https://example.com/v2.jpg"
        assert stream.started_at == datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)
        assert stream.status is StreamStatus.LIVE
        youtube.playlistItems().list.assert_called_once_with(
            part="contentDetails", playlistId="UU1234567890123456789012", maxResults=50
        )
        youtube.videos().list.assert_called_once_with(
            part="snippet,liveStreamingDetails,status", id="v1,v2"
        )
        assert caplog.messages == [
            "配信検出: タイトルv2 (ID: v2) - Privacy: public, MadeForKids: False",
            "配信中: 配信者A - タイトルv2",
            "配信検出: タイトルv3 (ID: v3) - Privacy: unknown, MadeForKids: False",
            "配信中: 配信者A - タイトルv3",
        ]

    def test_returns_all_live_videos_without_extra_calls(self, repository, youtube, channel):
        """配信中の動画をすべて返す。APIの呼び出しは2回（2 units）のまま"""
        videos = [video("v1", "live"), video("v2", "none"), video("v3", "live")]
        set_responses(youtube, [PLAYLIST], [{"items": videos}])

        live = repository.get_live_streams(channel)

        assert [stream.video_id for stream in live.streams] == ["v1", "v3"]
        assert live.unreadable_ids == []
        assert youtube.playlistItems().list.call_count == 1
        assert youtube.videos().list.call_count == 1

    def test_checks_known_videos_and_recent_50_in_one_call(self, repository, youtube, channel):
        """通知済みの動画も一緒に調べる。1回に50件までなので、2 units のまま"""
        recent = [f"r{i}" for i in range(50)]
        playlist = {"items": [{"contentDetails": {"videoId": v}} for v in recent]}
        set_responses(youtube, [playlist], [{"items": [video("k1", "live"), video("r0", "none")]}])

        live = repository.get_live_streams(channel, known_video_ids=["k1", "r0"])

        assert [stream.video_id for stream in live.streams] == ["k1"]
        assert live.unreadable_ids == []
        assert youtube.playlistItems().list.call_count == 1
        youtube.videos().list.assert_called_once()
        ids = youtube.videos().list.call_args.kwargs["id"].split(",")
        assert ids == ["k1", "r0"] + recent[1:49]

    def test_missing_known_video_is_unreadable(self, repository, youtube, channel):
        """問い合わせた通知済みの動画が応答になければ、終わったとはみなさない"""
        set_responses(youtube, [PLAYLIST], [{"items": [video("v1", "none")]}])

        live = repository.get_live_streams(channel, known_video_ids=["v1", "v2"])

        assert live.streams == []
        assert live.unreadable_ids == ["v2"]

    def test_checks_known_videos_when_playlist_is_empty(self, repository, youtube, channel):
        set_responses(youtube, [{"items": []}], [{"items": [video("v1", "live")]}])

        live = repository.get_live_streams(channel, known_video_ids=["v1"])

        assert [stream.video_id for stream in live.streams] == ["v1"]

    def test_skips_only_unreadable_live_video(self, repository, youtube, channel, caplog):
        """読み取れない動画があっても、ほかの配信は返す"""
        broken = video("v1", "live")
        del broken["snippet"]["publishedAt"]
        set_responses(youtube, [PLAYLIST], [{"items": [broken, video("v2", "live")]}])

        live = repository.get_live_streams(channel)

        assert [stream.video_id for stream in live.streams] == ["v2"]
        assert live.unreadable_ids == ["v1"]
        assert caplog.messages == ["動画の情報を読み取れないため飛ばします (配信者A, ID: v1): 'publishedAt'"]

    def test_raises_when_no_live_video_is_readable(self, repository, youtube, channel, caplog):
        """読み取れる配信が1つもなければ、未配信とはせずエラーにする"""
        broken = video("v1", "live")
        del broken["snippet"]["publishedAt"]
        set_responses(youtube, [PLAYLIST], [{"items": [broken, video("v2", "none")]}])

        with pytest.raises(RepositoryError, match="^配信情報取得エラー: 'publishedAt'$"):
            repository.get_live_streams(channel)

        assert caplog.messages == ["予期しないエラー (配信者A): 'publishedAt'"]

    @pytest.mark.parametrize(
        "sizes, expected",
        [
            (["default", "medium", "high", "maxres"], "high"),
            (["default", "medium", "standard", "maxres"], "standard"),
            (["default", "medium"], "medium"),
            (["default"], "default"),
            ([], ""),
        ],
    )
    def test_thumbnail_size_fallback(self, repository, youtube, channel, sizes, expected):
        """high がなければ別のサイズを使い、1つもなくても配信を見つける"""
        live = video("v1", "live")
        live["snippet"]["thumbnails"] = {size: {"url": size} for size in sizes}
        set_responses(youtube, [PLAYLIST], [{"items": [live]}])

        assert repository.get_current_stream(channel).thumbnail_url == expected

    def test_thumbnails_missing(self, repository, youtube, channel):
        live = video("v1", "live")
        del live["snippet"]["thumbnails"]
        set_responses(youtube, [PLAYLIST], [{"items": [live]}])

        assert repository.get_current_stream(channel).thumbnail_url == ""

    @pytest.mark.parametrize("details", [{}, {"liveStreamingDetails": {}}])
    def test_falls_back_to_published_at(self, repository, youtube, channel, details):
        set_responses(youtube, [PLAYLIST], [{"items": [video("v1", "live", **details)]}])

        stream = repository.get_current_stream(channel)

        assert stream.started_at == datetime(2026, 1, 1, tzinfo=timezone.utc)

    def test_returns_none_when_no_live_video(self, repository, youtube, channel, caplog):
        set_responses(youtube, [PLAYLIST], [{"items": [video("v1", "upcoming")]}])

        with caplog.at_level(logging.DEBUG, logger=MODULE):
            assert repository.get_current_stream(channel) is None

        assert caplog.messages == ["配信なし: 配信者A"]

    def test_skips_videos_list_when_playlist_is_empty(self, repository, youtube, channel, caplog):
        set_responses(youtube, [{"items": []}])

        with caplog.at_level(logging.DEBUG, logger=MODULE):
            assert repository.get_current_stream(channel) is None

        youtube.videos().list.assert_not_called()
        assert caplog.messages == ["動画なし: 配信者A"]

    def test_wraps_malformed_response(self, repository, youtube, channel, caplog):
        set_responses(youtube, [{"items": [{}]}])

        with pytest.raises(RepositoryError, match="^配信情報取得エラー: 'contentDetails'$"):
            repository.get_current_stream(channel)

        assert caplog.messages == ["予期しないエラー (配信者A): 'contentDetails'"]


class TestRetry:
    """リトライとエラーの分類"""

    @pytest.mark.parametrize(
        "error, log_text",
        [
            (http_error(500), "失敗"),
            (TimeoutError("timed out"), "で予期しないエラー"),
        ],
    )
    def test_recovers_after_retry(
        self, repository, youtube, channel, sleep, caplog, error, log_text
    ):
        set_responses(youtube, [error, error, PLAYLIST], [{"items": []}])

        assert repository.get_current_stream(channel) is None

        assert youtube.playlistItems().list.call_count == 3
        assert [c.args for c in sleep.call_args_list] == [(1,), (2,)]
        assert caplog.messages == [
            f"playlistItems.list (配信者A) {log_text} (試行 1/3): {error}. 1秒後にリトライします...",
            f"playlistItems.list (配信者A) {log_text} (試行 2/3): {error}. 2秒後にリトライします...",
        ]

    def test_gives_up_after_max_retries(self, repository, youtube, channel, sleep, caplog):
        error = http_error(503)
        set_responses(youtube, [PLAYLIST], [error] * 3)

        with pytest.raises(RepositoryError) as exc_info:
            repository.get_current_stream(channel)

        assert str(exc_info.value) == (
            f"videos.list (配信者A) が3回のリトライ後も失敗しました: {error}"
        )
        assert exc_info.value.__cause__ is error
        assert youtube.playlistItems().list.call_count == 1
        assert youtube.videos().list.call_count == 3
        # 最後の失敗のあとは待たないが、ログは3回出る
        assert [c.args for c in sleep.call_args_list] == [(1,), (2,)]
        assert caplog.messages[-1].endswith("(試行 3/3): " + f"{error}. 4秒後にリトライします...")

    @pytest.mark.parametrize("status", [400, 403, 404])
    def test_does_not_retry_client_errors(
        self, repository, youtube, channel, sleep, caplog, status
    ):
        error = http_error(status)
        set_responses(youtube, [error])

        with pytest.raises(RepositoryError) as exc_info:
            repository.get_current_stream(channel)

        assert str(exc_info.value) == f"YouTube API エラー (playlistItems.list (配信者A)): {error}"
        assert exc_info.value.__cause__ is error
        assert youtube.playlistItems().list.call_count == 1
        sleep.assert_not_called()
        assert caplog.messages == []

    def test_quota_exceeded(self, repository, youtube, channel, sleep, caplog):
        set_responses(youtube, [http_error(403, "quotaExceeded")])

        with patch.object(repository, "_calculate_wait_until_quota_reset", return_value=7384):
            with pytest.raises(QuotaExceededError) as exc_info:
                repository.get_current_stream(channel)

        assert str(exc_info.value) == "クォータ超過。割り当てが戻るまで7384秒待機が必要です"
        assert youtube.playlistItems().list.call_count == 1
        sleep.assert_not_called()
        assert caplog.messages == [
            "YouTube APIクォータ超過を検出しました。割り当てが戻るまで待機します（約2時間3分）"
        ]

    @pytest.mark.parametrize(
        "body",
        [
            {"error": {"code": 403, "message": "API not enabled"}},
            {"error": {"code": 403, "message": "m", "details": ["quotaExceeded"]}},
            {},
        ],
    )
    def test_403_without_errors_list(self, repository, youtube, channel, sleep, caplog, body):
        """本文に errors の一覧がない403も、理由の分かるエラーになる"""
        response = Mock(status=403, reason="Forbidden")
        error = HttpError(response, json.dumps(body).encode("utf-8"))
        set_responses(youtube, [error])

        with pytest.raises(RepositoryError) as exc_info:
            repository.get_current_stream(channel)

        assert str(exc_info.value) == f"YouTube API エラー (playlistItems.list (配信者A)): {error}"
        sleep.assert_not_called()
        assert caplog.messages == []


class TestQuotaReset:
    """割り当てが戻る太平洋時間の0時まで待つ秒数。戻るのが遅れても空振りしないよう5分足す"""

    @staticmethod
    def wait(year, month, day, hour, minute=0, second=0, microsecond=0):
        """日本時間の指定の時刻から待つ秒数"""
        jst = timezone(timedelta(hours=9))
        now = datetime(year, month, day, hour, minute, second, microsecond, tzinfo=jst)
        with patch(f"{MODULE}.datetime", wraps=datetime) as mock_datetime:
            mock_datetime.now.side_effect = lambda tz: now.astimezone(tz)
            return YouTubeStreamRepository._calculate_wait_until_quota_reset()

    @pytest.mark.parametrize(
        "now, expected",
        [
            ((2026, 7, 1, 15), 3600),  # 夏は日本時間16:00に戻る
            ((2026, 7, 1, 16, 10), 24 * 3600 - 600),
            ((2026, 1, 15, 16), 3600),  # 冬は17:00
            ((2026, 1, 15, 17, 10), 24 * 3600 - 600),
            ((2026, 12, 31, 18), 23 * 3600),  # 年をまたぐ
        ],
    )
    def test_waits_until_pacific_midnight(self, now, expected):
        assert self.wait(*now) == expected + 300

    @pytest.mark.parametrize(
        "now, expected",
        [
            ((2026, 3, 8, 17, 30), 22 * 3600 + 1800),  # 夏時間が始まる日は23時間
            ((2026, 11, 1, 16, 30), 24 * 3600 + 1800),  # 終わる日は25時間
        ],
    )
    def test_day_of_dst_change(self, now, expected):
        assert self.wait(*now) == expected + 300

    def test_error_just_after_midnight_waits_only_a_few_minutes(self):
        """0時を過ぎてもまだ戻っていないときに、丸1日待たない"""
        assert self.wait(2026, 7, 1, 16, 2) == 180

    def test_never_wakes_up_early(self):
        assert self.wait(2026, 7, 1, 15, 0, 0, 500000) == 3900
