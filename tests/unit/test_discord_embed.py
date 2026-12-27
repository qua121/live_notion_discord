"""通知の埋め込みのテスト"""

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


@pytest.mark.parametrize(
    "options, image",
    [
        ({}, {"url": THUMBNAIL}),
        ({"show_thumbnail": True}, {"url": THUMBNAIL}),
        ({"show_thumbnail": False}, None),
    ],
)
def test_thumbnail_follows_setting(options, image):
    channel = Channel(
        id=ChannelId("UC1234567890123456789012"),
        name="A",
        webhooks=[WebhookConfig(url="https://discord.com/api/webhooks/1/dummy")],
    )
    stream = Stream("v1", "配信", THUMBNAIL, datetime(2026, 1, 1), StreamStatus.LIVE)

    with patch("requests.post", return_value=Mock(status_code=204)) as post:
        DiscordNotificationGateway(**options).notify_stream_start(channel, stream)

    assert post.call_args.kwargs["json"]["embeds"][0].get("image") == image
