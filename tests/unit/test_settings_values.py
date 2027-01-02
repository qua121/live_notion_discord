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
    monkeypatch.setattr("config.settings.load_dotenv", lambda path, encoding: None)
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


WEBHOOK_URL = "https://discord.com/api/webhooks/2/dummy"
CHANNEL_ID = "UC1234567890123456789012"


@pytest.mark.parametrize(
    "value",
    ["255", "ff0000", "#f00", "#ff00000", "#gg0000", "#ff0000\n", "＃ff0000", "#１２３４５６", ""]
    + [99999999, 0x1000000, -1, 1.5, True, None],
)
def test_invalid_color_is_rejected(load, value):
    with pytest.raises(ValueError, match=r'notification\.color は "#FF0000" のような'):
        load(notification={"color": value})


@pytest.mark.parametrize(
    "value, expected",
    [("#FF0000", 16711680), ("#9b59b6", 10181046), ("#000000", 0), ("#FFFFFF", 16777215)],
)
def test_color_code_is_accepted(load, value, expected):
    assert load(notification={"color": value}).notification_color == expected


@pytest.mark.parametrize("value", [0, 16777215])
def test_color_range_is_accepted(load, value):
    assert load(notification={"color": value}).notification_color == value


@pytest.mark.parametrize("value", ["false", "true", 0, 1, None])
def test_invalid_show_thumbnail_is_rejected(load, value):
    with pytest.raises(ValueError, match=r"notification\.show_thumbnail は true か false で"):
        load(notification={"show_thumbnail": value})


@pytest.mark.parametrize("value", ["VERBOSE", "", 10, None])
def test_invalid_log_level_is_rejected(load, value):
    with pytest.raises(ValueError, match="log_level は DEBUG、INFO、WARNING、ERROR、CRITICAL の"):
        load(log_level=value)


@pytest.mark.parametrize("value", ["DEBUG", "info", "Warning", "WARN", "FATAL", "NOTSET"])
def test_log_levels_that_worked_are_still_accepted(load, value):
    assert load(log_level=value).log_level == value


@pytest.mark.parametrize(
    "values, message",
    [
        ({"notification": None}, r"notification は \{ \} で囲んで"),
        ({"notification": []}, r"notification は \{ \} で囲んで"),
        ({"webhooks": None}, r"webhooks は \[ \] で囲んで"),
        ({"webhooks": ["x"]}, r"webhooks\[0\] は \{ \} で囲んで"),
        ({"webhooks": [{"url": None, "channels": []}]}, r"webhooks\[0\]\.url は文字列で"),
        (
            {"webhooks": [{"url": WEBHOOK_URL, "channels": [[]]}]},
            r"webhooks\[0\]\.channels\[0\] は文字列で",
        ),
        ({"channels": None}, r"channels は \[ \] で囲んで"),
        ({"channels": {}}, r"channels は \[ \] で囲んで"),
        ({"channels": [CHANNEL_ID]}, r"channels\[0\] は \{ \} で囲んで"),
        ({"channels": [{"name": "A"}]}, r"channels\[0\]\.id は文字列で"),
        ({"channels": [{"id": CHANNEL_ID}, {"id": 1}]}, r"channels\[1\]\.id は文字列で"),
        (
            {"channels": [{"id": CHANNEL_ID, "webhooks": None}]},
            r"channels\[0\]\.webhooks は \[ \] で",
        ),
        (
            {"channels": [{"id": CHANNEL_ID, "webhooks": [1]}]},
            r"channels\[0\]\.webhooks\[0\] は \{ \} で",
        ),
        (
            {"channels": [{"id": CHANNEL_ID, "webhooks": [{"mention": "@here"}]}]},
            r"channels\[0\]\.webhooks\[0\]\.url は文字列で",
        ),
        ({"channels": [{"id": CHANNEL_ID, "mention": 1}]}, r"channels\[0\]\.mention は文字列で"),
        (
            {"channels": [{"id": CHANNEL_ID, "webhooks": [{"url": WEBHOOK_URL, "mention": []}]}]},
            r"channels\[0\]\.webhooks\[0\]\.mention は文字列で",
        ),
        (
            {"webhooks": [{"url": WEBHOOK_URL, "mention": ["@here"], "channels": [CHANNEL_ID]}]},
            r"webhooks\[0\]\.mention は文字列で",
        ),
    ],
)
def test_wrong_structure_is_explained(load, values, message):
    with pytest.raises(ValueError, match=message):
        load(**values)


def test_top_level_must_be_an_object(tmp_path, monkeypatch):
    monkeypatch.setenv("YOUTUBE_API_KEY", "dummy-key")
    config_file = tmp_path / "config.json"
    config_file.write_text("[]", encoding="utf-8")
    with pytest.raises(ValueError, match=r"config\.json の全体 は \{ \} で囲んで"):
        Settings.load(str(config_file))


@pytest.mark.parametrize(
    "channel, message",
    [
        ({"id": f"{CHANNEL_ID}\n"}, "不正なチャンネルID形式"),
        ({"id": CHANNEL_ID, "webhooks": [{"url": f"{WEBHOOK_URL}\n"}]}, "不正なWebhook URL形式"),
    ],
)
def test_trailing_newline_is_rejected(load, channel, message):
    with pytest.raises(ValueError, match=message):
        load(channels=[channel])


class TestDefaultWebhookVariable:
    """環境変数 DISCORD_WEBHOOK_URL は、使う設定のときだけ求める"""

    @pytest.fixture(autouse=True)
    def without_variable(self, load, monkeypatch):
        # config/.env があっても読ませない
        monkeypatch.setattr("config.settings.load_dotenv", lambda path, encoding: None)
        monkeypatch.delenv("DISCORD_WEBHOOK_URL")

    @pytest.mark.parametrize(
        "values",
        [
            {"channels": [{"id": CHANNEL_ID, "webhooks": [{"url": WEBHOOK_URL}]}]},
            {
                "webhooks": [{"url": WEBHOOK_URL, "channels": [CHANNEL_ID]}],
                "channels": [{"id": CHANNEL_ID}],
            },
        ],
    )
    def test_not_required_when_unused(self, load, values):
        assert [w.url for w in load(**values).channels[0].webhooks] == [WEBHOOK_URL]

    @pytest.mark.parametrize(
        "channel", [{"id": CHANNEL_ID}, {"id": CHANNEL_ID, "mention": "@here"}]
    )
    def test_required_when_used(self, load, channel):
        with pytest.raises(ValueError, match="DISCORD_WEBHOOK_URL が設定されていません"):
            load(channels=[channel])
