"""チェック間隔と通知の設定値のテスト"""

import json

import pytest

from config.settings import Settings


@pytest.fixture
def load(tmp_path, monkeypatch):
    """設定の一部を指定して読み込む"""
    monkeypatch.setenv("YOUTUBE_API_KEY", "dummy-key")
    monkeypatch.setenv("DISCORD_WEBHOOK_URL", "https://discord.com/api/webhooks/1/dummy")

    def _load(**values):
        config = {"channels": [{"id": "UC1234567890123456789012", "name": "A"}], **values}
        config_file = tmp_path / "config.json"
        config_file.write_text(json.dumps(config), encoding="utf-8")
        return Settings.load(str(config_file))

    return _load


def test_check_interval_defaults_to_300(load):
    assert load().check_interval == 300


def test_minimum_check_interval_is_accepted(load):
    assert load(check_interval=60).check_interval == 60


@pytest.mark.parametrize("value", [59, 0, -1, "300", 300.5, True, None])
def test_invalid_check_interval_is_rejected(load, value):
    with pytest.raises(ValueError, match="check_interval は 60 以上の整数（秒）で"):
        load(check_interval=value)


@pytest.mark.parametrize(
    "notification, expected",
    [({}, True), ({"show_thumbnail": True}, True), ({"show_thumbnail": False}, False)],
)
def test_show_thumbnail(load, notification, expected):
    assert load(notification=notification).show_thumbnail is expected


def test_warns_that_end_notification_is_not_supported(load, caplog):
    load(notification={"include_end_notification": True})
    assert "include_end_notification は未対応のため、配信終了の通知は送られません" in caplog.text


def test_no_warning_when_end_notification_is_off(load, caplog):
    load(notification={"include_end_notification": False})
    assert "include_end_notification" not in caplog.text


def test_youtube_api_key_is_required(load, monkeypatch):
    # config/.env があっても読ませない
    monkeypatch.setattr("config.settings.load_dotenv", lambda path: None)
    monkeypatch.delenv("YOUTUBE_API_KEY")
    with pytest.raises(ValueError, match="YOUTUBE_API_KEY が設定されていません"):
        load()


@pytest.mark.parametrize("channels", [[], None])
def test_at_least_one_channel_is_required(tmp_path, monkeypatch, channels):
    monkeypatch.setenv("YOUTUBE_API_KEY", "dummy-key")
    monkeypatch.setenv("DISCORD_WEBHOOK_URL", "https://discord.com/api/webhooks/1/dummy")
    config_file = tmp_path / "config.json"
    config = {} if channels is None else {"channels": channels}
    config_file.write_text(json.dumps(config), encoding="utf-8")
    with pytest.raises(ValueError, match="監視対象チャンネルが設定されていません"):
        Settings.load(str(config_file))
