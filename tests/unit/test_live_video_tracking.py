"""配信中の動画を見失わないことのテスト（YouTube APIとDiscordはモック、通信なし）"""

import json
from unittest.mock import Mock, patch

import pytest

from application.services.stream_change_detector import StreamChangeDetector
from application.use_cases.monitor_streams_use_case import MonitorStreamsUseCase
from domain.entities.channel import Channel
from domain.value_objects.channel_id import ChannelId
from domain.value_objects.webhook_config import WebhookConfig
from infrastructure.persistence.json_state_repository import JsonStateRepository
from infrastructure.youtube.youtube_stream_repository import YouTubeStreamRepository
from presentation.cli.monitor_controller import UNITS_PER_CHECK

CHANNEL_ID = "UCaaaaaaaaaaaaaaaaaaaaaa"
CHANNEL = Channel(
    ChannelId(CHANNEL_ID), "A", [WebhookConfig("https://discord.com/api/webhooks/1/dummy")]
)


class FakeYouTube:
    """アップロード一覧（新しい順）と、配信中の動画を持つ偽のAPI。どちらも1回50件まで返す"""

    def __init__(self):
        self.uploads = []
        self.live = set()
        self.missing = set()  # 応答から抜ける動画
        self.calls = 0

    def playlistItems(self):
        return Mock(list=self._list_uploads)

    def videos(self):
        return Mock(list=self._list_videos)

    def _response(self, items):
        self.calls += 1
        return Mock(execute=Mock(return_value={"items": items}))

    def _list_uploads(self, maxResults, **_):
        assert maxResults <= 50
        return self._response(
            [{"contentDetails": {"videoId": v}} for v in self.uploads[:maxResults]]
        )

    def _list_videos(self, id, **_):
        ids = id.split(",")
        assert len(ids) <= 50
        return self._response([self._video(v) for v in ids if v not in self.missing])

    def _video(self, video_id):
        return {
            "id": video_id,
            "snippet": {
                "title": video_id,
                "liveBroadcastContent": "live" if video_id in self.live else "none",
                "publishedAt": "2026-01-01T00:00:00Z",
                "thumbnails": {"high": {"url": "https://example.com/t.jpg"}},
            },
        }


@pytest.fixture
def youtube():
    return FakeYouTube()


@pytest.fixture
def state_file(tmp_path):
    return tmp_path / "state.json"


@pytest.fixture
def cycle(youtube, state_file):
    """1周期実行し、通知した動画IDを返す。消費が2 unitsを超えないことも毎回確かめる"""
    with patch("infrastructure.youtube.youtube_stream_repository.build", return_value=youtube):
        repository = YouTubeStreamRepository("dummy-key")

    def _cycle():
        gateway = Mock(notify_stream_start=Mock(return_value=[]))
        youtube.calls = 0
        MonitorStreamsUseCase(
            stream_repository=repository,
            notification_gateway=gateway,
            state_repository=JsonStateRepository(str(state_file)),
            change_detector=StreamChangeDetector(),
        ).execute([CHANNEL])
        assert youtube.calls <= UNITS_PER_CHECK == 2
        return [c.args[1].video_id for c in gateway.notify_stream_start.call_args_list]

    return _cycle


def test_live_video_missing_once_is_not_notified_again(youtube, cycle):
    """videos.list の応答から一度抜けても、終わったとはみなさない"""
    youtube.uploads, youtube.live = ["v1"], {"v1"}
    assert cycle() == ["v1"]
    youtube.missing = {"v1"}
    assert cycle() == []
    assert cycle() == []
    youtube.missing = set()
    assert cycle() == []


def test_empty_playlist_once_is_not_notified_again(youtube, cycle):
    youtube.uploads, youtube.live = ["v1"], {"v1"}
    assert cycle() == ["v1"]
    youtube.uploads, youtube.missing = [], {"v1"}
    assert cycle() == []
    youtube.uploads, youtube.missing = ["v1"], set()
    assert cycle() == []


def test_live_video_after_20_uploads_is_notified(youtube, cycle):
    youtube.uploads, youtube.live = [f"u{i}" for i in range(20)] + ["v1"], {"v1"}
    assert cycle() == ["v1"]


@pytest.mark.parametrize("uploads", [20, 50, 200])
def test_notified_video_is_followed_after_many_uploads(youtube, cycle, state_file, uploads):
    """通知済みの配信は、何件投稿されて後ろに下がっても追い続ける"""
    youtube.uploads, youtube.live = ["v1"], {"v1"}
    assert cycle() == ["v1"]
    youtube.uploads = [f"u{i}" for i in range(uploads)] + ["v1"]
    assert cycle() == []
    youtube.uploads = ["v1"]
    assert cycle() == []

    # 終わったことも分かる
    youtube.uploads, youtube.live = [f"u{i}" for i in range(uploads)] + ["v1"], set()
    assert cycle() == []
    assert json.loads(state_file.read_text("utf-8"))[CHANNEL_ID]["notified_video_ids"] == []


def test_ended_video_is_forgotten(youtube, cycle, state_file):
    youtube.uploads, youtube.live = ["v1"], {"v1"}
    cycle()
    youtube.live = set()
    cycle()
    state = json.loads(state_file.read_text("utf-8"))[CHANNEL_ID]
    assert (state["is_live"], state["notified_video_ids"]) == (False, [])


def test_deleted_videos_do_not_pile_up(youtube, cycle, state_file):
    """削除された動画は応答に戻らないため、残すのは新しい10件まで"""
    for i in range(15):
        youtube.uploads, youtube.live = [f"v{i}"], {f"v{i}"}
        assert cycle() == [f"v{i}"]
        youtube.missing.add(f"v{i}")
    youtube.uploads = []
    assert cycle() == []

    ids = json.loads(state_file.read_text("utf-8"))[CHANNEL_ID]["notified_video_ids"]
    assert ids == [f"v{i}" for i in range(5, 15)]
