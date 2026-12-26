"""配信情報取得のリポジトリインターフェース（抽象）

Infrastructure層で実装される
"""

from abc import ABC, abstractmethod
from typing import List, Optional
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
    def get_live_streams(self, channel: Channel) -> List[Stream]:
        """
        チャンネルの配信中の動画をすべて取得

        Args:
            channel: 取得対象のチャンネル

        Returns:
            配信中のStreamのリスト。配信していない場合は空

        Raises:
            QuotaExceededError: クォータ超過エラー
            RepositoryError: APIエラーやネットワークエラー
        """
        pass

    def get_current_stream(self, channel: Channel) -> Optional[Stream]:
        """配信中の動画のうち、最初に見つかった1つを取得（配信していない場合はNone）"""
        streams = self.get_live_streams(channel)
        return streams[0] if streams else None
