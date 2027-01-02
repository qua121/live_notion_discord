"""CLIコントローラー

ユーザーインターフェースとして動作
"""

import logging
import time
import signal
from datetime import datetime, timedelta
from typing import List
import pytz

from domain.entities.channel import Channel
from application.use_cases.monitor_streams_use_case import MonitorStreamsUseCase
from domain.repositories.stream_repository import QuotaExceededError

logger = logging.getLogger(__name__)

JST = pytz.timezone("Asia/Tokyo")

SECONDS_PER_DAY = 24 * 60 * 60
UNITS_PER_CHECK = 2  # 1チャンネルを1回チェックするときのYouTube APIの消費量
DAILY_QUOTA_UNITS = 10000  # YouTube APIの1日の無料枠


def estimate_daily_units(channel_count: int, check_interval: int) -> float:
    """YouTube APIの1日の消費量の見込み（再試行の分は含まない）"""
    return channel_count * UNITS_PER_CHECK * SECONDS_PER_DAY / check_interval


def quota_warning(units: float) -> str:
    """1日の消費量の見込みが無料枠を超えるときの警告文"""
    return (
        f"この設定ではYouTube APIを1日に約{units:,.0f} units使い、"
        f"無料枠の{DAILY_QUOTA_UNITS:,} unitsを超える見込みです。"
        "check_interval を長くするか、チャンネルを減らしてください"
    )


class MonitorController:
    """監視を制御するCLIコントローラー"""

    def __init__(
        self, use_case: MonitorStreamsUseCase, channels: List[Channel], check_interval: int
    ):
        """
        Args:
            use_case: 配信監視ユースケース
            channels: 監視対象チャンネル
            check_interval: チェック間隔（秒）
        """
        self._use_case = use_case
        self._channels = channels
        self._check_interval = check_interval
        self._running = False

    def start(self) -> None:
        """監視を開始"""
        self._running = True

        # シグナルハンドラー設定（Ctrl+C対応）
        signal.signal(signal.SIGINT, self._handle_shutdown)
        signal.signal(signal.SIGTERM, self._handle_shutdown)

        self._log_startup()

        # 監視ループ（初回は即座にチェック）
        while self._running:
            try:
                self._run_cycle()

            except QuotaExceededError as e:
                self._handle_quota_exceeded(e)

            except Exception as e:
                logger.error(f"監視ループでエラー発生: {e}", exc_info=True)
                self._wait_with_interrupt_check(
                    self._check_interval, check_interval=1, show_progress=False
                )

    def _log_startup(self) -> None:
        """起動時の設定内容をログ出力"""
        logger.info("=" * 60)
        logger.info("YouTube配信監視システム起動")
        logger.info(f"監視チャンネル数: {len(self._channels)}")
        logger.info(f"チェック間隔: {self._check_interval}秒")
        self._warn_if_quota_may_be_exceeded()
        logger.info("=" * 60)

        for channel in self._channels:
            webhook_count = len(channel.webhooks)
            logger.info(f"  - {channel.name} ({channel.id}) - Webhook数: {webhook_count}")

        logger.info("=" * 60)
        logger.info("監視開始（Ctrl+Cで終了）")

    def _warn_if_quota_may_be_exceeded(self) -> None:
        """1日の消費量の見込みが無料枠を超えるなら警告"""
        units = estimate_daily_units(len(self._channels), self._check_interval)
        if units > DAILY_QUOTA_UNITS:
            logger.warning(quota_warning(units))

    def _run_cycle(self) -> None:
        """全チャンネルを1回チェックし、次のチェック時刻まで待機"""
        logger.info(f"チェック実行: {datetime.now(JST).strftime('%Y-%m-%d %H:%M:%S JST')}")

        self._use_case.execute(self._channels)

        if not self._running:
            return

        wait_seconds = self._calculate_wait_until_next_check()
        next_time = datetime.now(JST) + timedelta(seconds=wait_seconds)
        logger.info(
            f"次回チェックまで {wait_seconds}秒 待機 "
            f"(次回: {next_time.strftime('%H:%M:%S')} JST)"
        )
        self._wait_with_interrupt_check(wait_seconds, check_interval=1, show_progress=False)

    def _handle_quota_exceeded(self, error: QuotaExceededError) -> None:
        """クォータ超過時に、割り当てが戻るまで待機"""
        logger.error(f"YouTube APIクォータ超過: {error}")

        if error.wait_seconds <= 0:
            logger.error("待機時間の計算に失敗しました。60秒後にリトライします...")
            self._wait_with_interrupt_check(60, check_interval=1, show_progress=False)
            return

        resume_time = datetime.now(JST) + timedelta(seconds=error.wait_seconds)
        logger.info(
            f"JST {resume_time.strftime('%H:%M')}まで待機します"
            f"（{self._format_duration(error.wait_seconds)}）..."
        )
        logger.info("待機中はCtrl+Cで中断できます")

        # 待機（1秒ごとに終了フラグを確認）
        self._wait_with_interrupt_check(error.wait_seconds)

        if self._running:
            logger.info("待機完了。監視を再開します...")

    @staticmethod
    def _format_duration(seconds: int) -> str:
        """秒数を「約N時間M分」の形式に変換"""
        return f"約{seconds // 3600}時間{(seconds % 3600) // 60}分"

    def _wait_with_interrupt_check(
        self, total_seconds: int, check_interval: int = 1, show_progress: bool = True
    ) -> None:
        """
        指定秒数待機（定期的に終了フラグをチェック）

        Args:
            total_seconds: 待機秒数
            check_interval: チェック間隔（秒）デフォルト1秒
            show_progress: 進捗ログを表示するか（長時間待機用）
        """
        remaining = total_seconds

        while remaining > 0 and self._running:
            sleep_time = min(check_interval, remaining)
            time.sleep(sleep_time)
            remaining -= sleep_time

            # 進捗をログ出力（10分ごと、show_progressがTrueの場合のみ）
            if show_progress and remaining > 0 and remaining % 600 == 0:
                logger.info(f"残り待機時間: {self._format_duration(remaining)}")

    def _calculate_wait_until_next_check(self) -> int:
        """
        次のチェックまで何秒待つかを計算

        間隔が1日を割り切れる場合は、0時（JST）から数えた区切りの時刻に合わせる。
        割り切れない場合は、チェックの終了から間隔の秒数だけ待つ。

        例（間隔が300秒の場合）:
        - 現在時刻が14:23:45の場合 -> 14:25:00まで = 75秒
        - 現在時刻が14:25:00の場合 -> 14:30:00まで = 300秒
        """
        if SECONDS_PER_DAY % self._check_interval != 0:
            return self._check_interval

        now = datetime.now(JST)
        seconds_since_midnight = now.hour * 3600 + now.minute * 60 + now.second
        return self._check_interval - seconds_since_midnight % self._check_interval

    def _handle_shutdown(self, signum, frame):
        """シャットダウンハンドラー"""
        logger.info("終了シグナルを受信しました...")
        self._running = False
