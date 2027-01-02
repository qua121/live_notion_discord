"""Discord Webhookを使用した通知送信実装

NotificationGatewayインターフェースの具象実装
"""

import logging
import time
import requests
from datetime import datetime
from typing import Any, Dict, List, Optional

from urllib3.exceptions import ProtocolError, ReadTimeoutError

from domain.entities.channel import Channel
from domain.entities.stream import Stream
from domain.repositories.notification_gateway import (
    NotificationError,
    NotificationGateway,
    WebhookFailure,
)
from domain.value_objects.webhook_config import WebhookConfig

logger = logging.getLogger(__name__)


class _RejectedError(NotificationError):
    """送り直しても成功しない見込みのエラー（Webhookの削除など）"""


class _MaybeDeliveredError(NotificationError):
    """送ったあとに応答がなく、届いたかどうか分からないエラー"""


class DiscordNotificationGateway(NotificationGateway):
    """Discord Webhookを使用した通知送信の実装"""

    # 送信の制限（429）で、その場で待って送り直す秒数の上限。長ければ次のチェックに任せる
    MAX_RETRY_AFTER = 5

    def __init__(self, color: int = 16711680, show_thumbnail: bool = True):
        """
        Args:
            color: 埋め込みの色（デフォルト: 赤）
            show_thumbnail: サムネイル画像を付けるか
        """
        self._color = color
        self._show_thumbnail = show_thumbnail

    def notify_stream_start(self, channel: Channel, stream: Stream) -> List[WebhookFailure]:
        """
        配信開始通知を複数のDiscord Webhookに送信

        複数のwebhookが設定されている場合、全てに送信を試みる。
        - 一部だけ失敗した場合は、失敗したWebhookを返す
        - 全て失敗した場合はNotificationErrorを投げる
        - 届いたか分からない場合は失敗にしない。送り直すと、メンションが繰り返されるため
        """
        if not channel.webhooks:
            raise NotificationError(f"チャンネル '{channel.name}' にWebhookが設定されていません")

        embed = self._create_embed(channel, stream)
        failures: List[WebhookFailure] = []

        logger.info(f"Discord通知送信開始: {channel.name} (Webhook数: {len(channel.webhooks)})")

        for webhook_config in channel.webhooks:
            short_url = f"{webhook_config.url[:50]}..."
            try:
                self._send_to_webhook(
                    webhook_config.url, {"content": webhook_config.mention, "embeds": [embed]}
                )
                logger.info(f"Discord通知送信成功: {channel.name} -> {short_url}")
            except _MaybeDeliveredError as e:
                logger.warning(
                    f"Discordの応答がありません。届いた可能性があるので、送り直しません: "
                    f"{channel.name} -> {short_url} - {e}"
                )
            except Exception as e:
                failures.append(WebhookFailure(webhook_config, isinstance(e, _RejectedError)))
                logger.warning(f"Discord通知送信失敗: {channel.name} -> {short_url} - {e}")

        success_count = len(channel.webhooks) - len(failures)

        # 結果のサマリーをログ出力
        logger.info(
            f"Discord通知送信完了: {channel.name} - 失敗: {len(failures)}/{len(channel.webhooks)}"
        )

        # 全て失敗した場合のみエラーを投げる
        if success_count == 0:
            raise NotificationError(f"全てのWebhookへの送信に失敗: {channel.name}", failures)
        return failures

    def send_test_notice(self, webhook: WebhookConfig, channel_names: List[str]) -> None:
        """
        通知先を確かめるメッセージを送る。設定にメンションがあっても付けない

        Raises:
            NotificationError: 送れなかった場合、または届いたか分からない場合
        """
        embed = {
            "title": "通知の確認",
            "description": f"通知するチャンネル: {'、'.join(map(str, channel_names))}"[:4000],
            "color": self._color,
        }
        payload = {
            "content": "【テスト】配信は始まっていません。通知が届くかを確かめるメッセージです。",
            "embeds": [embed],
            "allowed_mentions": {"parse": []},
        }
        try:
            self._send_to_webhook(webhook.url, payload)
        except _MaybeDeliveredError as e:
            raise NotificationError(
                f"応答がありません。Discordで届いているか見てください - {e}"
            ) from e

    def _send_to_webhook(self, webhook_url: str, payload: Dict[str, Any]) -> None:
        """
        単一のWebhookに通知を送信

        Args:
            webhook_url: Discord Webhook URL
            payload: 送る内容（本文とEmbedなど）

        Raises:
            NotificationError: 送信に失敗した場合
        """
        try:
            response = requests.post(webhook_url, json=payload, timeout=10)

            retry_after = self._get_retry_after(response)
            if retry_after is not None:
                logger.info(f"Discordの送信の制限のため、{retry_after}秒後に送り直します")
                time.sleep(retry_after)
                response = requests.post(webhook_url, json=payload, timeout=10)

            status = response.status_code
            if status != 204:
                # 408と429以外の400番台は、同じ内容を送り直しても成功しない
                is_rejected = 400 <= status < 500 and status not in (408, 429)
                error_type = _RejectedError if is_rejected else NotificationError
                raise error_type(self._explain_status(status, response.text))

        except requests.RequestException as e:
            if self._may_be_delivered(e):
                raise _MaybeDeliveredError(f"通知送信の結果が不明: {e}") from e
            logger.debug(f"Discordへの接続の失敗: {e}")
            raise NotificationError(self._explain_connection_error(e)) from e

    @staticmethod
    def _explain_connection_error(error: requests.RequestException) -> str:
        """Discordに接続できなかった理由を1行で説明する"""
        if "CERTIFICATE_VERIFY_FAILED" in str(error):
            return (
                "Discordの証明書を確かめられません。"
                "パソコンの日時と、プロキシやセキュリティソフトの設定を確かめてください"
            )
        return (
            "Discordにつながりません。インターネットの接続を確かめてください"
            f"（{type(error).__name__}）"
        )

    @staticmethod
    def _explain_status(status: int, body: str) -> str:
        """Discordが返したエラーの意味を1行で説明する"""
        if status in (401, 404):
            return (
                "Webhookが使えません。Discordで削除されていないか、URLが正しいか"
                f"確かめてください（status={status}）"
            )
        if status >= 500:
            return f"Discordが一時的に応答できません（status={status}）"
        return f"Discord API エラー: status={status}, body={' '.join(body.split())}"

    @staticmethod
    def _may_be_delivered(error: requests.RequestException) -> bool:
        """送ったあとの時間切れか切断か。接続できなかった場合は、届いていない

        TLSの接続中の無応答などは、例外からは区別できないので、届いた可能性があるとみなす。
        """
        # 接続後の切断は、urllib3のProtocolErrorを包んだConnectionErrorになる
        cause = error.args[0] if error.args else None
        return isinstance(error, requests.ReadTimeout) or isinstance(
            cause, (ProtocolError, ReadTimeoutError)
        )

    @classmethod
    def _get_retry_after(cls, response: requests.Response) -> Optional[float]:
        """その場で送り直すまでの秒数。送り直さない場合はNone"""
        if response.status_code != 429:
            return None
        try:
            seconds = float(response.headers.get("Retry-After", ""))
        except ValueError:
            return None
        return seconds if 0 <= seconds <= cls.MAX_RETRY_AFTER else None

    def _create_embed(self, channel: Channel, stream: Stream) -> dict:
        """埋め込み（Embed）を作成"""
        embed: Dict[str, Any] = {
            "title": f"🔴 {channel.name} が配信を開始しました!",
            "description": stream.title,
            "url": f"https://www.youtube.com/watch?v={stream.video_id}",
            "color": self._color,
            "timestamp": datetime.utcnow().isoformat(),
            "footer": {"text": "YouTube Live"},
        }
        if self._show_thumbnail and stream.thumbnail_url:
            embed["image"] = {"url": stream.thumbnail_url}
        return embed
