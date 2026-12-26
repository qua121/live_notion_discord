"""配信情報取得のリポジトリインターフェース（抽象）

Infrastructure層で実装される
"""

from abc import ABC, abstractmethod
from typing import Optional
from domain.entities.channel import Channel
from domain.entities.stream import Stream


class QuotaExceededError(Exception):
    """配信情報の取得元のクォータ超過エラー"""

    def __init__(self, message: str, wait_seconds: int):
        """
        Args:
            message: エラーメッセージ
            wait_seconds: クォータが回復するまでの待機秒数
        """
        super().__init__(message)
        self.wait_seconds = wait_seconds


class StreamRepository(ABC):
    """配信情報を取得するためのリポジトリインターフェース"""

    @abstractmethod
    def get_current_stream(self, channel: Channel) -> Optional[Stream]:
        """
        チャンネルの現在の配信を取得

        Args:
            channel: 取得対象のチャンネル

        Returns:
            配信中の場合はStreamオブジェクト、配信していない場合はNone

        Raises:
            QuotaExceededError: クォータ超過エラー
            RepositoryError: APIエラーやネットワークエラー
        """
        pass
