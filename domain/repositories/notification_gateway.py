"""通知送信のゲートウェイインターフェース（抽象）"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import List, Sequence
from domain.entities.channel import Channel
from domain.entities.stream import Stream
from domain.value_objects.webhook_config import WebhookConfig


@dataclass(frozen=True)
class WebhookFailure:
    """1つのWebhookへの通知の失敗"""

    webhook: WebhookConfig
    is_rejected: bool  # 削除済みなどで、送り直しても成功しない見込みか


class NotificationError(Exception):
    """通知送信エラー"""

    def __init__(self, message: str, failures: Sequence[WebhookFailure] = ()):
        super().__init__(message)
        self.failures = list(failures)


class NotificationGateway(ABC):
    """通知を送信するためのゲートウェイインターフェース"""

    @abstractmethod
    def notify_stream_start(self, channel: Channel, stream: Stream) -> List[WebhookFailure]:
        """
        配信開始通知を、チャンネルのすべてのWebhookに送信

        Args:
            channel: 配信を開始したチャンネル
            stream: 開始した配信

        Returns:
            失敗したWebhook。すべて成功した場合は空

        Raises:
            NotificationError: すべてのWebhookへの送信に失敗した場合
        """
        pass
