"""配信情報取得のリポジトリインターフェース（抽象）

Infrastructure層で実装される
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import List, Optional, Sequence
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


class RepositoryError(Exception):
    """配信情報を取得できなかったエラー。メッセージは、利用者に見せる説明にする"""


@dataclass(frozen=True)
class LiveStreams:
    """チャンネルの配信中の動画"""

    streams: List[Stream]
    unreadable_ids: List[str] = field(default_factory=list)  # 配信中か分からなかった動画のID


class StreamRepository(ABC):
    """配信情報を取得するためのリポジトリインターフェース"""

    @abstractmethod
    def get_live_streams(
        self, channel: Channel, known_video_ids: Sequence[str] = ()
    ) -> LiveStreams:
        """
        チャンネルの配信中の動画をすべて取得

        Args:
            channel: 取得対象のチャンネル
            known_video_ids: 前回まで配信中だった動画のID。最近の動画になくても調べる

        Returns:
            配信中の動画。配信していない場合は streams が空

        Raises:
            QuotaExceededError: クォータ超過エラー
            RepositoryError: APIエラーやネットワークエラー、読み取れる配信が1つもない場合
        """
        pass

    def get_current_stream(self, channel: Channel) -> Optional[Stream]:
        """配信中の動画のうち、最初に見つかった1つを取得（配信していない場合はNone）"""
        streams = self.get_live_streams(channel).streams
        return streams[0] if streams else None
