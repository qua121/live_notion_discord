"""配信監視ユースケース

責務:
1. 各チャンネルの配信中の動画をすべて取得
2. 前回の状態と比較して変化を検出
3. 配信開始を検出した場合は通知
4. 状態を更新して保存

依存性: インターフェース（抽象）のみに依存
"""

from dataclasses import replace
from typing import Dict, List
import logging
from datetime import datetime

from domain.entities.channel import Channel
from domain.entities.stream import Stream
from domain.repositories.stream_repository import (
    QuotaExceededError,
    RepositoryError,
    StreamRepository,
)
from domain.repositories.notification_gateway import (
    NotificationError,
    NotificationGateway,
    WebhookFailure,
)
from domain.repositories.state_repository import StateRepository
from domain.value_objects.webhook_config import WebhookConfig
from application.services.stream_change_detector import StreamChangeDetector
from domain.entities.stream_state import StreamState

logger = logging.getLogger(__name__)


class MonitorStreamsUseCase:
    """配信監視を実行するユースケース"""

    # 削除されたWebhookなどに拒否されたとき、同じ配信で送る回数の上限
    MAX_REJECTIONS = 3

    # 配信中か分からない動画を、通知済みとして残す数の上限。削除された動画がたまるのを防ぐ
    MAX_UNREADABLE_VIDEOS = 10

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

        # 障害が続いてもログが埋まらないよう、同じ理由の失敗は1行にまとめる
        failed_names: Dict[str, List[str]] = {}
        try:
            for channel in channels:
                try:
                    self._check_channel(channel)
                except QuotaExceededError:
                    # クォータ超過エラーは上位レイヤーで処理するため再送出
                    raise
                except RepositoryError as e:
                    failed_names.setdefault(str(e), []).append(str(channel.name))
                    logger.debug(f"チャンネル {channel.name} のエラーの詳細", exc_info=True)
                except Exception as e:
                    logger.error(f"チャンネル {channel.name} の監視中にエラー: {e}", exc_info=True)
        finally:
            for reason, names in failed_names.items():
                logger.error(f"チャンネル {'、'.join(names)} の監視中にエラー: {reason}")

    def _check_channel(self, channel: Channel) -> None:
        """単一チャンネルの監視処理"""
        logger.debug(f"チャンネル {channel.name} をチェック中")

        # 1. 前回の状態を取得
        previous_state = self._state_repo.get_state(channel.id)
        last_notified = previous_state.last_notified if previous_state else None

        # 2. 配信中の動画を取得（失敗時は例外になり、保存済みの状態は変えない）
        live = self._stream_repo.get_live_streams(
            channel, previous_state.notified_video_ids if previous_state else []
        )
        streams = live.streams

        notified_video_ids: List[str] = []
        webhook_failures: Dict[str, Dict[str, int]] = {}

        # 3. 配信中か分からなかった動画は終わったとは限らないため、通知済みのIDを残す
        if previous_state:
            unreadable_ids = [
                video_id
                for video_id in previous_state.notified_video_ids
                if video_id in live.unreadable_ids
            ]
            for video_id in unreadable_ids[-self.MAX_UNREADABLE_VIDEOS :]:
                notified_video_ids.append(video_id)
                if video_id in previous_state.webhook_failures:
                    webhook_failures[video_id] = previous_state.webhook_failures[video_id]

        # 4. 始まった順に確かめ、未通知の配信と、前回失敗した通知先に通知する
        for stream in sorted(streams, key=lambda s: s.started_at):
            video_id = stream.video_id
            is_notified = not self._change_detector.is_stream_started(previous_state, stream)
            failures = (
                dict(previous_state.webhook_failures.get(video_id, {})) if previous_state else {}
            )
            targets = [
                webhook
                for webhook in channel.webhooks
                if failures.get(webhook.id, 0) < self.MAX_REJECTIONS
                and (webhook.id in failures or not is_notified)
            ]
            if targets:
                failed = self._notify_start(replace(channel, webhooks=targets), stream)
                self._update_failures(failures, targets, failed)
                if len(failed) < len(targets):
                    is_notified = True
                    last_notified = datetime.now()

            if is_notified:
                notified_video_ids.append(video_id)
                # あきらめた通知先は、届いたものとして扱う
                failures = {k: n for k, n in failures.items() if n < self.MAX_REJECTIONS}
            else:
                failures = {k: n for k, n in failures.items() if n > 0}
            if failures:
                webhook_failures[video_id] = failures

        # 5. 状態更新
        if streams and not notified_video_ids and not webhook_failures:
            # 1つも通知できていなければ状態は更新しない（次回再試行）
            return
        if not streams and previous_state and not previous_state.is_live:
            # 未配信のまま変化なし
            return

        # 終わった配信のIDは、ここで一覧から外れる
        new_state = StreamState(
            is_live=bool(streams or notified_video_ids),
            notified_video_ids=notified_video_ids,
            last_checked=datetime.now(),
            last_notified=last_notified,
            webhook_failures=webhook_failures,
        )
        self._state_repo.save_state(channel.id, new_state)

    def _notify_start(self, channel: Channel, stream: Stream) -> List[WebhookFailure]:
        """配信開始を通知し、失敗した通知先を返す"""
        logger.info(f"配信開始を検知: {channel.name} - {stream.title}")
        try:
            failed = self._notification_gateway.notify_stream_start(channel, stream)
        except Exception as e:
            logger.error(f"通知送信失敗: {channel.name} - {e}")
            if isinstance(e, NotificationError) and e.failures:
                return e.failures
            return [WebhookFailure(webhook, is_rejected=False) for webhook in channel.webhooks]
        logger.info(f"通知送信完了: {channel.name}")
        return failed

    def _update_failures(
        self, failures: Dict[str, int], targets: List[WebhookConfig], failed: List[WebhookFailure]
    ) -> None:
        """送信の結果に合わせて、通知先ごとの拒否された回数を書き換える"""
        rejections = {webhook.id: failures.get(webhook.id, 0) for webhook in targets}
        for webhook_id in rejections:
            failures.pop(webhook_id, None)
        for failure in failed:
            webhook_id = failure.webhook.id
            failures[webhook_id] = rejections[webhook_id] + failure.is_rejected
            if failures[webhook_id] >= self.MAX_REJECTIONS:
                logger.error(
                    f"Webhook {webhook_id} に{self.MAX_REJECTIONS}回拒否されたため、"
                    "この配信の通知をあきらめます。削除されていないか、設定を確認してください"
                )
