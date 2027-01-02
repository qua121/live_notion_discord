"""ログにAPIキーとWebhookのトークンが残らないことのテスト"""

import io
import logging
from datetime import datetime
from logging.handlers import RotatingFileHandler
from unittest.mock import Mock, patch

import httplib2
import pytest
import requests

from domain.entities.channel import Channel
from domain.entities.stream import Stream
from domain.value_objects.channel_id import ChannelId
from domain.value_objects.stream_status import StreamStatus
from domain.value_objects.webhook_config import WebhookConfig
from infrastructure.discord.discord_notification_gateway import DiscordNotificationGateway
from infrastructure.logging.logger_config import redact_secrets, setup_logging
from infrastructure.youtube.youtube_stream_repository import YouTubeStreamRepository

API_KEY = "DUMMY-api_key"
TOKEN = "DUMMY-webhook_token"
WEBHOOK_URL = f"https://discord.com/api/webhooks/123456789012345678/{TOKEN}"


@pytest.fixture
def log_file(tmp_path):
    """本番と同じ設定でファイルに書き出し、終わったら元に戻す"""
    root = logging.getLogger()
    handlers, level = root.handlers[:], root.level
    path = tmp_path / "monitor.log"
    setup_logging("DEBUG", str(path))
    yield path
    for handler in root.handlers[:]:
        if handler not in handlers:
            root.removeHandler(handler)
            handler.close()
    root.setLevel(level)


@pytest.fixture
def channel():
    return Channel(
        id=ChannelId("UC1234567890123456789012"),
        name="テスト",
        webhooks=[WebhookConfig(url=WEBHOOK_URL)],
    )


@pytest.mark.parametrize(
    "text, expected",
    [
        (
            "GET https://example.com/v3/videos?key=abc&alt=json",
            "GET https://example.com/v3/videos?key=***&alt=json",
        ),
        (
            '<HttpError 403 when requesting https://example.com/v3?part=id&key=abc returned "x">',
            '<HttpError 403 when requesting https://example.com/v3?part=id&key=*** returned "x">',
        ),
        ("url: /api/webhooks/123/ab-c_d?wait=true (x)", "url: /api/webhooks/123/***?wait=true (x)"),
        ("動画: 普通のログ key=abc", "動画: 普通のログ key=abc"),
    ],
)
def test_redact_secrets(text, expected):
    assert redact_secrets(text) == expected


@pytest.mark.parametrize("status", [403, 500])
def test_youtube_api_error_does_not_log_api_key(log_file, channel, status):
    """APIのエラー、トレースバック、ライブラリのDEBUGログのどれにもキーが出ない"""
    response = httplib2.Response({"status": status, "content-type": "application/json"})
    body = b'{"error": {"code": 1, "message": "x", "errors": [{"reason": "forbidden"}]}}'
    with (
        patch.object(httplib2.Http, "request", lambda *args, **kwargs: (response, body)),
        patch("infrastructure.youtube.youtube_stream_repository.time.sleep"),
    ):
        repository = YouTubeStreamRepository(API_KEY)
        try:
            repository.get_current_stream(channel)
        except Exception:
            logging.getLogger("test").error("監視中にエラー", exc_info=True)

    text = log_file.read_text(encoding="utf-8")
    assert "HttpError" in text
    assert "Traceback" in text
    assert "key=***" in text
    assert API_KEY not in text


def test_discord_connection_error_does_not_log_token(log_file, channel):
    stream = Stream(
        video_id="v1",
        title="t",
        thumbnail_url="https://example.com/a.jpg",
        started_at=datetime(2026, 1, 1),
        status=StreamStatus.LIVE,
    )
    error = requests.ConnectionError(f"Max retries exceeded with url: {WEBHOOK_URL[19:]}")
    with patch("requests.post", side_effect=error):
        try:
            DiscordNotificationGateway().notify_stream_start(channel, stream)
        except Exception:
            logging.getLogger("test").error("通知送信失敗", exc_info=True)

    text = log_file.read_text(encoding="utf-8")
    assert "Max retries exceeded" in text
    assert "/webhooks/123456789012345678/***" in text
    assert TOKEN not in text


def test_invalid_webhook_url_error_does_not_contain_token():
    with pytest.raises(ValueError, match="不正なWebhook URL形式") as error:
        WebhookConfig(url=f"{WEBHOOK_URL} ")
    assert TOKEN not in str(error.value)


def our_handlers():
    """setup_logging が加えた (コンソール, ファイル) のハンドラー"""
    console, file = [
        h for h in logging.getLogger().handlers if "logger_config" in type(h).__module__
    ]
    assert isinstance(file, RotatingFileHandler)
    return console, file


def test_rotated_files_are_limited_and_all_outputs_are_redacted(log_file):
    """世代の数に上限があり、古いファイルとコンソールでもトークンを伏せる"""
    console, file = our_handlers()
    console.setStream(io.StringIO())
    assert (file.maxBytes, file.backupCount) == (10 * 1024 * 1024, 5)

    file.maxBytes = 200
    for _ in range(20):
        logging.getLogger("test").warning("送信先: %s", WEBHOOK_URL)

    files = list(log_file.parent.glob("monitor.log*"))
    assert len(files) == 6
    for text in [path.read_text(encoding="utf-8") for path in files] + [console.stream.getvalue()]:
        assert "/webhooks/123456789012345678/***" in text
        assert TOKEN not in text


@pytest.mark.parametrize("args", [(WEBHOOK_URL,), ()])
def test_failure_to_write_log_does_not_show_token(log_file, capsys, args):
    """書き込みに失敗すると、logging が元のメッセージをコンソールに出す。そこでも伏せる"""
    _, file = our_handlers()
    message = "送信先: %s" if args else f"送信先: {WEBHOOK_URL} 100%"
    with patch.object(file, "shouldRollover", side_effect=PermissionError("使用中")):
        logging.getLogger("test").warning(message, *args)

    text = capsys.readouterr().err
    assert "--- Logging error ---" in text
    assert "/webhooks/123456789012345678/***" in text
    assert TOKEN not in text


@pytest.mark.parametrize("output", ["console", "file"])
@pytest.mark.parametrize(
    "original",
    [
        requests.ConnectionError(f"Max retries exceeded with url: {WEBHOOK_URL}"),
        ValueError(f"when requesting https://example.com/v3?part=id&key={API_KEY}"),
    ],
)
def test_failure_to_write_log_hides_secrets_of_original_error(log_file, capsys, output, original):
    """例外の処理中に書き込みに失敗すると、元の例外のトレースバックも出る。そこでも伏せる"""
    console, file = our_handlers()
    broken = Mock(write=Mock(side_effect=OSError("空きがありません")), encoding="utf-8")
    handler = console if output == "console" else file
    with (
        patch.object(handler, "stream", broken),
        patch.object(file, "shouldRollover", return_value=False),
    ):
        try:
            raise original
        except Exception:
            logging.getLogger("test").error("失敗", exc_info=True)

    text = capsys.readouterr().err
    assert "--- Logging error ---" in text
    assert "空きがありません" in text
    assert type(original).__name__ in text
    assert TOKEN not in text
    assert API_KEY not in text
