"""配信監視ユースケース

責務:
1. 各チャンネルの配信中の動画をすべて取得
2. 前回の状態と比較して変化を検出
3. 配信開始を検出した場合は通知
4. 状態を更新して保存

依存性: インターフェース（抽象）のみに依存
"""

from typing import List
import logging
from datetime import datetime

from domain.entities.channel import Channel
from domain.entities.stream import Stream
from domain.repositories.stream_repository import QuotaExceededError, StreamRepository
from domain.repositories.notification_gateway import NotificationGateway
from domain.repositories.state_repository import StateRepository
from application.services.stream_change_detector import StreamChangeDetector
from application.dto.stream_state_dto import StreamStateDto

logger = logging.getLogger(__name__)


class MonitorStreamsUseCase:
    """配信監視を実行するユースケース"""

    def __init__(
        self,
        stream_repository: StreamRepository,
        notification_gateway: NotificationGateway,
        state_repository: StateRepository,
        change_detector: StreamChangeDetector,
    ):
        """
        依存性注入（すべて抽象インターフェースに依存）
        """
        self._stream_repo = stream_repository
        self._notification_gateway = notification_gateway
        self._state_repo = state_repository
        self._change_detector = change_detector

    def execute(self, channels: List[Channel]) -> None:
        """
        監視を実行

        Args:
            channels: 監視対象のチャンネルリスト

        Raises:
            QuotaExceededError: YouTube APIクォータ超過時
        """
        logger.info(f"監視開始: {len(channels)}チャンネル")

        for channel in channels:
            try:
                self._check_channel(channel)
            except QuotaExceededError:
                # クォータ超過エラーは上位レイヤーで処理するため再送出
                raise
            except Exception as e:
                logger.error(f"チャンネル {channel.name} の監視中にエラー: {e}", exc_info=True)

    def _check_channel(self, channel: Channel) -> None:
        """単一チャンネルの監視処理"""
        logger.debug(f"チャンネル {channel.name} をチェック中")

        # 1. 配信中の動画を取得（失敗時は例外になり、保存済みの状態は変えない）
        live = self._stream_repo.get_live_streams(channel)
        streams = live.streams

        # 2. 前回の状態を取得
        previous_state = self._state_repo.get_state(channel.id)
        last_notified = previous_state.last_notified if previous_state else None

        # 3. 始まった順に確かめ、未通知の配信だけ通知する
        notified_video_ids = []
        for stream in sorted(streams, key=lambda s: s.started_at):
            if self._change_detector.is_stream_started(previous_state, stream):
                if not self._notify_start(channel, stream):
                    continue
                last_notified = datetime.now()
            notified_video_ids.append(stream.video_id)

        # 読み取れなかった動画は終わったとは限らないため、通知済みのIDを残す
        if previous_state:
            notified_video_ids += [
                video_id
                for video_id in previous_state.notified_video_ids
                if video_id in live.unreadable_ids
            ]

        # 4. 状態更新
        if streams and not notified_video_ids:
            # 1つも通知できていなければ状態は更新しない（次回再試行）
            return
        if not streams and previous_state and not previous_state.is_live:
            # 未配信のまま変化なし
            return

        # 終わった配信のIDは、ここで一覧から外れる
        new_state = StreamStateDto(
            is_live=bool(streams),
            notified_video_ids=notified_video_ids,
            last_checked=datetime.now(),
            last_notified=last_notified,
        )
        self._state_repo.save_state(channel.id, new_state)

    def _notify_start(self, channel: Channel, stream: Stream) -> bool:
        """配信開始を通知し、成功したかどうかを返す"""
        logger.info(f"配信開始を検知: {channel.name} - {stream.title}")
        try:
            self._notification_gateway.notify_stream_start(channel, stream)
        except Exception as e:
            logger.error(f"通知送信失敗: {channel.name} - {e}")
            return False
        logger.info(f"通知送信完了: {channel.name}")
        return True
