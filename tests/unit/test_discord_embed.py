"""Discordに送る通知の中身のテスト"""

from datetime import datetime
from unittest.mock import Mock, patch

import pytest

from domain.entities.channel import Channel
from domain.entities.stream import Stream
from domain.value_objects.channel_id import ChannelId
from domain.value_objects.stream_status import StreamStatus
from domain.value_objects.webhook_config import WebhookConfig
from infrastructure.discord.discord_notification_gateway import DiscordNotificationGateway

THUMBNAIL = "https://example.com/t.jpg"


def send(thumbnail=THUMBNAIL, **options):
    """1件通知し、requests.post の呼び出しを返す"""
    channel = Channel(
        id=ChannelId("UC1234567890123456789012"),
        name="A",
        webhooks=[WebhookConfig(url="https://discord.com/api/webhooks/1/dummy", mention="@here")],
    )
    stream = Stream("v1", "配信", thumbnail, datetime(2026, 1, 1), StreamStatus.LIVE)

    with patch("requests.post", return_value=Mock(status_code=204)) as post:
        DiscordNotificationGateway(**options).notify_stream_start(channel, stream)
    return post.call_args


@pytest.mark.parametrize(
    "options, image",
    [
        ({}, {"url": THUMBNAIL}),
        ({"show_thumbnail": True}, {"url": THUMBNAIL}),
        ({"show_thumbnail": False}, None),
    ],
)
def test_thumbnail_follows_setting(options, image):
    assert send(**options).kwargs["json"]["embeds"][0].get("image") == image


def test_no_image_when_thumbnail_is_unknown():
    assert "image" not in send(thumbnail="").kwargs["json"]["embeds"][0]


def test_notification_content():
    """見出し、配信へのリンク、色、メンションが届き、応答がなければ10秒で打ち切る"""
    call = send(color=123)

    payload = call.kwargs["json"]
    embed = payload["embeds"][0]
    assert call.args == ("https://discord.com/api/webhooks/1/dummy",)
    assert call.kwargs["timeout"] == 10
    assert payload["content"] == "@here"
    assert embed["title"] == "🔴 A が配信を開始しました!"
    assert embed["description"] == "配信"
    assert embed["url"] == "https://www.youtube.com/watch?v=v1"
    assert embed["color"] == 123
