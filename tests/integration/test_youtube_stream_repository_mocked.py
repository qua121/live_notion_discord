"""YouTubeの統合テストを、モックのAPIで動かすテスト（キー不要、通信なし）

統合テストはキーがないとスキップされるため、テスト自体が壊れていないことをCIで確かめる
"""

from unittest.mock import Mock, patch

import pytest
from googleapiclient.errors import HttpError

from domain.value_objects.webhook_config import WebhookConfig
from infrastructure.youtube.youtube_stream_repository import YouTubeStreamRepository
from tests.integration.test_youtube_stream_repository import (  # noqa: F401
    TestYouTubeStreamRepository as _IntegrationTests,
    test_channel,
)

PLAYLIST = {"items": [{"contentDetails": {"videoId": "v1"}}]}
VIDEOS = {
    "items": [
        {
            "id": "v1",
            "snippet": {
                "title": "テスト配信",
                "liveBroadcastContent": "live",
                "publishedAt": "2026-01-01T00:00:00Z",
                "thumbnails": {"high": {"url": "https://example.com/v1.jpg"}},
            },
        }
    ]
}


class TestWithMockedApi(_IntegrationTests):
    """統合テストと同じ内容を、モックのAPIで実行する"""

    @pytest.fixture(autouse=True)
    def channel_ids(self, monkeypatch):
        monkeypatch.setenv("TEST_CHANNEL_ID", "UC1234567890123456789012")
        monkeypatch.setenv("TEST_CHANNEL_ID_2", "UC2234567890123456789012")

    @pytest.fixture
    def repository(self):
        def list_playlist_items(playlistId, **_):
            if playlistId.startswith("UU000"):
                error = HttpError(Mock(status=404, reason="Not Found"), b"{}")
                return Mock(execute=Mock(side_effect=error))
            return Mock(execute=Mock(return_value=PLAYLIST))

        youtube = Mock()
        youtube.playlistItems().list.side_effect = list_playlist_items
        youtube.videos().list().execute.return_value = VIDEOS
        with patch(
            "infrastructure.youtube.youtube_stream_repository.build", return_value=youtube
        ):
            repository = YouTubeStreamRepository("dummy-key")

        get_current_stream = repository.get_current_stream

        def checked(channel):
            assert all(isinstance(webhook, WebhookConfig) for webhook in channel.webhooks)
            return get_current_stream(channel)

        with patch.object(repository, "get_current_stream", side_effect=checked):
            yield repository
