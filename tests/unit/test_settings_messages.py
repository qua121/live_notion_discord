"""設定読み込みのログ、エラー文言、マージ順を固定するテスト"""

import logging

import pytest

from config.settings import Settings
from domain.value_objects.webhook_config import WebhookConfig

DEFAULT_URL = "https://discord.com/api/webhooks/999/zzz"
URL_1 = "https://discord.com/api/webhooks/123456789012345678/aaa"
URL_2 = "https://discord.com/api/webhooks/222/bbb"
ID_1 = "UCxxxxxxxxxxxxxxxx111111"
ID_2 = "UCxxxxxxxxxxxxxxxx222222"


@pytest.fixture
def load(caplog):
    """設定を読み込み、(チャンネル, ログ)を返す"""

    def _load(config_data):
        with caplog.at_level(logging.DEBUG, logger="config.settings"):
            channels = Settings._load_channels(config_data, DEFAULT_URL)
        return channels, [(r.levelname, r.getMessage()) for r in caplog.records]

    return _load


def test_merge_order_and_logs(load):
    """個別設定が先、webhooksセクションが後。重複は除き、チャンネル順はchannelsの順"""
    channels, logs = load(
        {
            "webhooks": [
                {"url": URL_1, "channels": [ID_2, ID_1]},
                {"name": "サブ", "url": URL_2, "mention": "@here", "channels": [ID_1]},
                {"name": "空", "url": URL_2, "channels": []},
                {"url": URL_1, "channels": []},
            ],
            "channels": [
                {"id": ID_1, "name": "A", "webhooks": [{"url": URL_2, "mention": "@here"}]},
                {"id": ID_2, "name": "B", "mention": "<@&1>"},
            ],
        }
    )

    assert [(str(c.id), c.name, c.mention, c.webhooks) for c in channels] == [
        (ID_1, "A", "", [WebhookConfig(URL_2, "@here"), WebhookConfig(URL_1)]),
        (ID_2, "B", "<@&1>", [WebhookConfig(DEFAULT_URL, "<@&1>"), WebhookConfig(URL_1)]),
    ]
    assert logs == [
        ("INFO", "Webhook中心設定を検出"),
        ("INFO", f"  Webhook '{URL_1[:50]}...' → 2チャンネル"),
        ("INFO", "  Webhook 'サブ...' → 1チャンネル"),
        ("WARNING", "Webhook '空' は 監視対象チャンネルが設定されていません（スキップ）"),
        (
            "WARNING",
            f"Webhook '{URL_1[:50]}' は 監視対象チャンネルが設定されていません（スキップ）",
        ),
        (
            "WARNING",
            "チャンネル 'B' は旧形式の設定を使用しています。"
            "新形式への移行を推奨します。詳細はREADME.mdを参照してください。",
        ),
        ("DEBUG", f"重複したWebhook設定を検出（スキップ）: {URL_2[:50]}..."),
        ("INFO", "チャンネル 'A' は 2 個のWebhookで監視されています（重複監視）"),
        ("INFO", "チャンネル 'B' は 2 個のWebhookで監視されています（重複監視）"),
    ]


@pytest.mark.parametrize(
    "config_data, message",
    [
        (
            {"channels": [{"id": ID_1, "name": "A", "webhooks": []}]},
            f"チャンネル 'A' ({ID_1}) には 最低1つのWebhook設定が必要です",
        ),
        (
            # webhooks セクションへの書き忘れを、環境変数のWebhookへの @everyone にしない
            {
                "webhooks": [{"url": URL_1, "channels": [ID_1]}],
                "channels": [{"id": ID_1, "name": "A"}, {"id": ID_2, "name": "B"}],
            },
            f"チャンネル 'B' ({ID_2}) には 最低1つのWebhook設定が必要です",
        ),
        (
            {"webhooks": [], "channels": [{"id": ID_1}]},
            f"チャンネル '{ID_1}' ({ID_1}) には 最低1つのWebhook設定が必要です",
        ),
        (
            {"webhooks": [{"url": URL_1}]},
            "webhooks セクションの各エントリには 'channels' が必要です\n"
            f"Webhook: {URL_1[:50]}...",
        ),
        (
            {"webhooks": [{"name": "メイン", "url": URL_1, "channels": ID_1}]},
            "webhooks.channels は配列である必要があります\nWebhook: メイン",
        ),
        (
            {"webhooks": [{"url": URL_1, "channels": [ID_2]}], "channels": []},
            f"チャンネルID '{ID_2}' が webhooks セクションで参照されていますが、"
            "channels セクションに定義されていません。",
        ),
    ],
)
def test_error_messages(load, config_data, message):
    with pytest.raises(ValueError) as exc_info:
        load(config_data)
    assert str(exc_info.value) == message


def test_empty_config_has_no_channels(load):
    assert load({}) == ([], [])


@pytest.mark.parametrize(
    "channel_data, name, mention",
    [
        ({"id": ID_1, "mention": "@here"}, ID_1, "@here"),
        ({"id": ID_1, "name": "A"}, "A", "@everyone"),
        ({"id": ID_1}, ID_1, "@everyone"),
    ],
)
def test_optional_channel_fields(load, channel_data, name, mention):
    """name と mention は省略でき、通知先は環境変数のWebhookになる"""
    channels, _ = load({"channels": [channel_data]})

    assert [(c.name, c.webhooks) for c in channels] == [
        (name, [WebhookConfig(DEFAULT_URL, mention)])
    ]


def test_default_webhook_is_not_added_to_configured_channels(load):
    """webhooks で通知先を指定したチャンネルには、環境変数のWebhookを加えない"""
    channels, _ = load(
        {
            "webhooks": [{"url": URL_1, "channels": [ID_1]}],
            "channels": [{"id": ID_1}, {"id": ID_2, "webhooks": [{"url": URL_2}]}],
        }
    )

    assert [(c.name, c.webhooks) for c in channels] == [
        (ID_1, [WebhookConfig(URL_1)]),
        (ID_2, [WebhookConfig(URL_2)]),
    ]
