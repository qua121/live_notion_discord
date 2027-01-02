"""設定管理クラス"""

import json
import os
import logging
import re
from pathlib import Path
from typing import List, Dict, Any
from dataclasses import dataclass
from dotenv import load_dotenv

from domain.entities.channel import Channel
from domain.value_objects.channel_id import ChannelId
from domain.value_objects.webhook_config import WebhookConfig

logger = logging.getLogger(__name__)

ENV_PATH = "config/.env"
SAMPLE_API_KEY = "your_youtube_api_key_here"  # .env.example の仮の値
# Windowsのメモ帳などが先頭に付けるBOMがあっても、なくても読める
FILE_ENCODING = "utf-8-sig"
DEFAULT_CHECK_INTERVAL = 300  # 秒
MIN_CHECK_INTERVAL = 60  # 秒
DEFAULT_COLOR = 16711680  # 赤
MAX_COLOR = 0xFFFFFF
COLOR_CODE_PATTERN = re.compile(r"#[0-9A-Fa-f]{6}")


def _require_object(value: Any, label: str) -> Dict[str, Any]:
    """valueが辞書であることを確かめて返す"""
    if not isinstance(value, dict):
        raise ValueError(f"{label} は {{ }} で囲んで設定してください")
    return value


def _require_list(value: Any, label: str) -> List[Any]:
    """valueがリストであることを確かめて返す"""
    if not isinstance(value, list):
        raise ValueError(f"{label} は [ ] で囲んで設定してください")
    return value


def _require_string(value: Any, label: str) -> str:
    """valueが文字列であることを確かめて返す"""
    if not isinstance(value, str):
        raise ValueError(f"{label} は文字列で設定してください")
    return value


def _parse_mention(data: Dict[str, Any], label: str, default: str = "") -> str:
    """mention を取り出す（null はメンションなし。文字列でなければValueError）"""
    value = data.get("mention", default)
    return "" if value is None else _require_string(value, f"{label}.mention")


@dataclass
class _ChannelDefinition:
    """channels セクション1件分の解析結果（Channel生成前の中間データ）"""

    name: str
    webhooks: List[WebhookConfig]
    mention: str


@dataclass
class Settings:
    """アプリケーション設定"""

    youtube_api_key: str
    discord_webhook_url: str
    check_interval: int
    channels: List[Channel]
    notification_color: int
    show_thumbnail: bool
    log_level: str

    @classmethod
    def load(cls, config_path: str = "config/config.json") -> "Settings":
        """
        設定ファイルと環境変数から設定を読み込む

        Args:
            config_path: config.jsonのパス

        Returns:
            Settingsインスタンス

        Raises:
            ValueError: 設定が不正な場合
        """
        youtube_api_key = cls.load_api_key()
        discord_webhook_url = os.getenv("DISCORD_WEBHOOK_URL") or ""

        # config.json読み込み
        config_file = Path(config_path)
        if not config_file.exists():
            raise ValueError(
                f"設定ファイルが見つかりません: {config_path}\n"
                f"config/config.json.example をコピーして config/config.json を作成してください。\n"
                f"コマンド: cp config/config.json.example config/config.json"
            )

        config_data = _require_object(cls._read_json(config_file), "config.json の全体")

        # チャンネルリスト作成（新旧両形式サポート）
        channels = cls._load_channels(config_data, discord_webhook_url)

        if not channels:
            raise ValueError("監視対象チャンネルが設定されていません")

        notification = _require_object(config_data.get("notification", {}), "notification")
        if notification.get("include_end_notification"):
            logger.warning("include_end_notification は未対応のため、配信終了の通知は送られません")

        return cls(
            youtube_api_key=youtube_api_key,
            discord_webhook_url=discord_webhook_url,
            check_interval=cls._parse_check_interval(config_data),
            channels=channels,
            notification_color=cls._parse_color(notification),
            show_thumbnail=cls._parse_show_thumbnail(notification),
            log_level=cls._parse_log_level(config_data),
        )

    @staticmethod
    def load_api_key() -> str:
        """
        .envファイルを読み、YouTubeのAPIキーを返す

        Raises:
            ValueError: APIキーがない、または .env を読めない場合
        """
        # .envファイル読み込み
        try:
            load_dotenv(ENV_PATH, encoding=FILE_ENCODING)
        except UnicodeDecodeError:
            raise ValueError(f"{ENV_PATH} を読めません。UTF-8 で保存し直してください") from None

        youtube_api_key = os.getenv("YOUTUBE_API_KEY")

        if not youtube_api_key:
            raise ValueError("YOUTUBE_API_KEY が設定されていません")
        if youtube_api_key == SAMPLE_API_KEY:
            raise ValueError(
                "YOUTUBE_API_KEY が見本のままです。取得したAPIキーに置き換えてください"
            )
        return youtube_api_key

    @staticmethod
    def _read_json(path: Path) -> Any:
        """
        JSONファイルを読む

        Raises:
            ValueError: UTF-8でない、またはJSONとして読めない場合
        """
        try:
            with open(path, "r", encoding=FILE_ENCODING) as f:
                return json.load(f)
        except UnicodeDecodeError:
            raise ValueError(
                f"{path.as_posix()} を読めません。UTF-8 で保存し直してください"
            ) from None
        except json.JSONDecodeError as e:
            raise ValueError(
                f"{path.as_posix()} の{e.lineno}行目か、それより前に書き間違いがあります。"
                '// で始まるコメント、カンマの過不足、閉じていない " や括弧がないか'
                f"確かめてください（{e.msg}）"
            ) from None

    @staticmethod
    def _parse_check_interval(config_data: Dict[str, Any]) -> int:
        """
        チェック間隔（秒）を取り出す

        Raises:
            ValueError: 整数でない、または最小値より短い場合
        """
        value = config_data.get("check_interval", DEFAULT_CHECK_INTERVAL)
        # boolはintの一種なので除く
        if not isinstance(value, int) or isinstance(value, bool) or value < MIN_CHECK_INTERVAL:
            raise ValueError(
                f"check_interval は {MIN_CHECK_INTERVAL} 以上の整数（秒）で"
                f"設定してください: {value!r}"
            )
        return value

    @staticmethod
    def _parse_color(notification: Dict[str, Any]) -> int:
        """埋め込みの色を取り出す（カラーコードか、範囲内の整数でなければValueError）"""
        value = notification.get("color", DEFAULT_COLOR)
        if isinstance(value, str) and COLOR_CODE_PATTERN.fullmatch(value):
            return int(value[1:], 16)
        # boolはintの一種なので除く
        if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= MAX_COLOR:
            raise ValueError(
                'notification.color は "#FF0000" のような # と6桁のカラーコードか、'
                f"0 から {MAX_COLOR} までの整数で設定してください: {value!r}"
            )
        return value

    @staticmethod
    def _parse_show_thumbnail(notification: Dict[str, Any]) -> bool:
        """サムネイルを付けるかを取り出す（真偽値でなければValueError）"""
        value = notification.get("show_thumbnail", True)
        if not isinstance(value, bool):
            raise ValueError(
                f'notification.show_thumbnail は true か false で（" で囲まずに）'
                f"設定してください: {value!r}"
            )
        return value

    @staticmethod
    def _parse_log_level(config_data: Dict[str, Any]) -> str:
        """ログレベルを取り出す（大文字と小文字は区別しない。loggingにない名前ならValueError）"""
        value = config_data.get("log_level", "INFO")
        if not isinstance(value, str) or not isinstance(logging.getLevelName(value.upper()), int):
            raise ValueError(
                "log_level は DEBUG、INFO、WARNING、ERROR、CRITICAL のどれかで"
                f"設定してください: {value!r}"
            )
        return value

    @staticmethod
    def _parse_webhooks(
        channel_data: Dict[str, Any], default_webhook_url: str, label: str = "channels[]"
    ) -> List[WebhookConfig]:
        """
        チャンネル設定からWebhook設定リストを解析する

        新形式（推奨）:
        {
            "id": "UC...",
            "name": "...",
            "webhooks": [
                {"url": "https://...", "mention": "@everyone"}
            ]
        }

        旧形式（後方互換性）:
        {
            "id": "UC...",
            "name": "...",
            "mention": "@everyone"
        }

        Args:
            channel_data: チャンネル設定の辞書
            default_webhook_url: 環境変数のDISCORD_WEBHOOK_URL
            label: エラーに示す、チャンネル設定の位置

        Returns:
            WebhookConfigのリスト

        Raises:
            ValueError: 設定が不正な場合、または必要な環境変数がない場合
        """
        # 新形式: webhooksフィールドがある場合
        if "webhooks" in channel_data:
            webhooks = []
            entries = _require_list(channel_data["webhooks"], f"{label}.webhooks")
            for i, webhook_data in enumerate(entries):
                webhook_label = f"{label}.webhooks[{i}]"
                _require_object(webhook_data, webhook_label)
                url = _require_string(webhook_data.get("url"), f"{webhook_label}.url")
                mention = _parse_mention(webhook_data, webhook_label)
                webhooks.append(WebhookConfig(url=url, mention=mention))
            return webhooks

        # 旧形式: mentionフィールドのみの場合
        # 環境変数のDISCORD_WEBHOOK_URLを使用して自動変換
        if not default_webhook_url:
            raise ValueError("DISCORD_WEBHOOK_URL が設定されていません")
        logger.warning(
            f"チャンネル '{channel_data.get('name', channel_data['id'])}' は旧形式の設定を使用しています。"
            f"新形式への移行を推奨します。詳細はREADME.mdを参照してください。"
        )

        mention = _parse_mention(channel_data, label, default="@everyone")
        webhook = WebhookConfig(url=default_webhook_url, mention=mention)
        return [webhook]

    @classmethod
    def _load_channels(cls, config_data: Dict[str, Any], default_webhook_url: str) -> List[Channel]:
        """
        新旧両形式の設定をサポートしたチャンネル読み込み

        Args:
            config_data: config.jsonの内容
            default_webhook_url: 環境変数のDISCORD_WEBHOOK_URL

        Returns:
            Channelのリスト

        Raises:
            ValueError: 設定が不正な場合
        """
        section_webhooks = cls._parse_webhooks_section(config_data)

        # 同じIDが複数回定義されている場合は最後の定義を使う
        definitions: Dict[str, _ChannelDefinition] = {}
        for i, channel_data in enumerate(
            _require_list(config_data.get("channels", []), "channels")
        ):
            label = f"channels[{i}]"
            _require_object(channel_data, label)
            channel_id = _require_string(channel_data.get("id"), f"{label}.id")
            definitions[channel_id] = cls._parse_channel(
                channel_data,
                default_webhook_url,
                has_webhooks_section="webhooks" in config_data,
                label=label,
            )

        cls._merge_section_webhooks(definitions, section_webhooks)

        return [
            cls._build_channel(channel_id, definition)
            for channel_id, definition in definitions.items()
        ]

    @classmethod
    def _parse_webhooks_section(cls, config_data: Dict[str, Any]) -> Dict[str, List[WebhookConfig]]:
        """
        新形式の webhooks セクションを解析する

        Args:
            config_data: config.jsonの内容

        Returns:
            チャンネルIDからWebhookConfigのリストへの対応（セクションがなければ空）

        Raises:
            ValueError: 設定が不正な場合
        """
        webhooks_by_channel: Dict[str, List[WebhookConfig]] = {}
        if "webhooks" not in config_data:
            return webhooks_by_channel

        logger.info("Webhook中心設定を検出")
        for i, webhook_entry in enumerate(_require_list(config_data["webhooks"], "webhooks")):
            label = f"webhooks[{i}]"
            cls._validate_webhook_entry(webhook_entry, label)

            url = webhook_entry["url"]
            # URLにはトークンが含まれるため、名前がなければ位置で示す
            name = webhook_entry.get("name") or label
            channel_ids = webhook_entry["channels"]

            if not channel_ids:
                logger.warning(
                    f"Webhook '{name}' は 監視対象チャンネルが設定されていません（スキップ）"
                )
                continue

            webhook = WebhookConfig(url=url, mention=_parse_mention(webhook_entry, label))
            for channel_id in channel_ids:
                webhooks_by_channel.setdefault(channel_id, []).append(webhook)

            logger.info(f"  Webhook '{name}' → {len(channel_ids)}チャンネル")

        return webhooks_by_channel

    @classmethod
    def _parse_channel(
        cls,
        channel_data: Dict[str, Any],
        default_webhook_url: str,
        has_webhooks_section: bool,
        label: str,
    ) -> _ChannelDefinition:
        """
        channels セクションの1件を解析する

        name がなければチャンネルIDを名前にする。上位の webhooks セクションがない設定では、
        通知先の指定がなければ環境変数のWebhookを使う。

        Args:
            channel_data: チャンネル設定の辞書
            default_webhook_url: 環境変数のDISCORD_WEBHOOK_URL
            has_webhooks_section: 上位の webhooks セクションがあるか
            label: エラーに示す、チャンネル設定の位置
        """
        name = channel_data.get("name", channel_data["id"])

        webhooks: List[WebhookConfig] = []
        if "webhooks" in channel_data or "mention" in channel_data or not has_webhooks_section:
            webhooks = cls._parse_webhooks(channel_data, default_webhook_url, label)

        return _ChannelDefinition(
            name=name, webhooks=webhooks, mention=_parse_mention(channel_data, label)
        )

    @staticmethod
    def _merge_section_webhooks(
        definitions: Dict[str, _ChannelDefinition],
        section_webhooks: Dict[str, List[WebhookConfig]],
    ) -> None:
        """
        webhooks セクションのWebhookを、重複を除いて各チャンネルの定義に追加する

        Raises:
            ValueError: 未定義のチャンネルIDが参照されている場合
        """
        for channel_id, webhooks in section_webhooks.items():
            if channel_id not in definitions:
                raise ValueError(
                    f"チャンネルID '{channel_id}' が webhooks セクションで参照されていますが、"
                    f"channels セクションに定義されていません。"
                )

            merged = definitions[channel_id].webhooks
            for webhook in webhooks:
                if webhook in merged:
                    logger.debug(f"重複したWebhook設定を検出（スキップ）: {webhook.url[:50]}...")
                else:
                    merged.append(webhook)

    @staticmethod
    def _build_channel(channel_id: str, definition: _ChannelDefinition) -> Channel:
        """
        解析結果から Channel エンティティを生成する

        Raises:
            ValueError: Webhookが1つもない、またはIDや名前が不正な場合
        """
        if not definition.webhooks:
            raise ValueError(
                f"チャンネル '{definition.name}' ({channel_id}) には "
                f"最低1つのWebhook設定が必要です"
            )

        try:
            valid_id = ChannelId(channel_id)
        except ValueError as e:
            raise ValueError(
                f"{e}\n@ハンドルやURLからIDを調べるには: "
                'python main.py --find-channel "@ハンドル"'
            ) from None

        channel = Channel(
            id=valid_id,
            name=definition.name,
            webhooks=definition.webhooks,
            mention=definition.mention,
        )

        if len(channel.webhooks) > 1:
            logger.info(
                f"チャンネル '{channel.name}' は {len(channel.webhooks)} 個の"
                f"Webhookで監視されています（重複監視）"
            )
        return channel

    @staticmethod
    def _validate_webhook_entry(webhook_entry: Any, label: str) -> None:
        """
        新形式のwebhook設定をバリデーション

        Args:
            webhook_entry: webhooksセクションの各エントリ
            label: エラーに示す、エントリの位置

        Raises:
            ValueError: 設定が不正な場合
        """
        _require_object(webhook_entry, label)
        if "url" not in webhook_entry:
            raise ValueError("webhooks セクションの各エントリには 'url' が必要です")
        _require_string(webhook_entry["url"], f"{label}.url")

        if "channels" not in webhook_entry:
            problem = "webhooks セクションの各エントリには 'channels' が必要です"
        elif not isinstance(webhook_entry["channels"], list):
            problem = "webhooks.channels は配列である必要があります"
        else:
            for i, channel_id in enumerate(webhook_entry["channels"]):
                _require_string(channel_id, f"{label}.channels[{i}]")
            return

        raise ValueError(f"{problem}\nWebhook: {webhook_entry.get('name') or label}")
