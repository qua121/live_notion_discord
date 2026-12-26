"""監視1周期の動作を固定するテスト（YouTubeとDiscordはモック、通信なし）"""

import json
import logging
from datetime import datetime
from unittest.mock import Mock, patch

import pytest
import pytz

from application.services.stream_change_detector import StreamChangeDetector
from application.use_cases.monitor_streams_use_case import MonitorStreamsUseCase
from domain.entities.channel import Channel
from domain.entities.stream import Stream
from domain.value_objects.channel_id import ChannelId
from domain.value_objects.stream_status import StreamStatus
from domain.value_objects.webhook_config import WebhookConfig
from infrastructure.persistence.json_state_repository import JsonStateRepository
from infrastructure.youtube.youtube_stream_repository import (
    QuotaExceededError,
    YouTubeStreamRepository,
)
from presentation.cli.monitor_controller import MonitorController

USE_CASE_MODULE = "application.use_cases.monitor_streams_use_case"
CONTROLLER_MODULE = "presentation.cli.monitor_controller"

CHANNEL_A = "UCaaaaaaaaaaaaaaaaaaaaaa"
CHANNEL_B = "UCbbbbbbbbbbbbbbbbbbbbbb"


def make_channel(channel_id: str, name: str) -> Channel:
    return Channel(
        id=ChannelId(channel_id),
        name=name,
        webhooks=[WebhookConfig(url="https://discord.com/api/webhooks/1/a")],
    )


def make_stream(video_id: str) -> Stream:
    return Stream(
        video_id=video_id,
        title=f"配信{video_id}",
        thumbnail_url="https://example.com/t.jpg",
        started_at=datetime(2026, 1, 1),
        status=StreamStatus.LIVE,
    )


def make_quota_error(wait_seconds: int) -> QuotaExceededError:
    """実際のリポジトリが送出するクォータ超過エラーを取り出す"""
    from googleapiclient.errors import HttpError

    body = {"error": {"message": "m", "errors": [{"reason": "quotaExceeded"}]}}
    youtube = Mock()
    youtube.playlistItems().list().execute.side_effect = HttpError(
        Mock(status=403, reason="r"), json.dumps(body).encode("utf-8")
    )
    with patch("infrastructure.youtube.youtube_stream_repository.build", return_value=youtube):
        repository = YouTubeStreamRepository("dummy-key")
    with patch.object(repository, "_calculate_wait_until_jst_18", return_value=wait_seconds):
        with pytest.raises(QuotaExceededError) as exc_info:
            repository.get_current_stream(make_channel(CHANNEL_A, "A"))
    return exc_info.value


class TestUseCaseStateTransitions:
    """配信状態の変化に応じた通知と状態保存"""

    @pytest.fixture
    def state_file(self, tmp_path):
        return tmp_path / "state.json"

    @pytest.fixture
    def stream_repo(self):
        return Mock()

    @pytest.fixture
    def gateway(self):
        return Mock()

    @pytest.fixture
    def run(self, state_file, stream_repo, gateway):
        """指定時刻に1周期実行し、保存された状態を返す"""
        use_case = MonitorStreamsUseCase(
            stream_repository=stream_repo,
            notification_gateway=gateway,
            state_repository=JsonStateRepository(str(state_file)),
            change_detector=StreamChangeDetector(),
        )

        def _run(hour, current, channels=(make_channel(CHANNEL_A, "A"),)):
            stream_repo.get_current_stream.side_effect = current
            with patch(f"{USE_CASE_MODULE}.datetime") as mock_datetime:
                mock_datetime.now.return_value = datetime(2026, 1, 1, hour)
                use_case.execute(list(channels))
            return json.loads(state_file.read_text("utf-8")) if state_file.exists() else None

        return _run

    @staticmethod
    def state(is_live, video_id, checked, notified):
        return {
            CHANNEL_A: {
                "is_live": is_live,
                "video_id": video_id,
                "last_checked": f"2026-01-01T{checked:02d}:00:00",
                "last_notified": f"2026-01-01T{notified:02d}:00:00" if notified else None,
            }
        }

    def test_full_lifecycle(self, run, gateway):
        # 初回は未配信として保存
        assert run(1, [None]) == self.state(False, None, 1, None)
        # 未配信のままなら保存しない
        assert run(2, [None]) == self.state(False, None, 1, None)
        assert gateway.notify_stream_start.call_count == 0
        # 配信開始
        assert run(3, [make_stream("v1")]) == self.state(True, "v1", 3, 3)
        assert gateway.notify_stream_start.call_count == 1
        # 配信継続: 確認時刻だけ更新
        assert run(4, [make_stream("v1")]) == self.state(True, "v1", 4, 3)
        assert gateway.notify_stream_start.call_count == 1
        # 別の配信に切り替わったら再通知
        assert run(5, [make_stream("v2")]) == self.state(True, "v2", 5, 5)
        assert gateway.notify_stream_start.call_count == 2
        # 配信終了: 通知なし、最終通知時刻は残す
        assert run(6, [None]) == self.state(False, None, 6, 5)
        assert gateway.notify_stream_start.call_count == 2

    def test_notification_failure_keeps_state_for_retry(self, run, gateway, caplog):
        gateway.notify_stream_start.side_effect = RuntimeError("NG")
        with caplog.at_level(logging.INFO, logger=USE_CASE_MODULE):
            assert run(1, [make_stream("v1")]) is None
        assert caplog.messages == [
            "監視開始: 1チャンネル",
            "配信開始を検知: A - 配信v1",
            "通知送信失敗: A - NG",
        ]

        gateway.notify_stream_start.side_effect = None
        assert run(2, [make_stream("v1")]) == self.state(True, "v1", 2, 2)

    def test_error_in_one_channel_does_not_stop_others(self, run, stream_repo, caplog):
        channels = [make_channel(CHANNEL_B, "B"), make_channel(CHANNEL_A, "A")]
        result = run(1, [RuntimeError("NG"), None], channels)
        assert result == self.state(False, None, 1, None)
        assert caplog.messages == ["チャンネル B の監視中にエラー: NG"]

    def test_quota_error_stops_remaining_channels(self, run, stream_repo):
        channels = [make_channel(CHANNEL_B, "B"), make_channel(CHANNEL_A, "A")]
        with pytest.raises(QuotaExceededError):
            run(1, [make_quota_error(10), None], channels)
        assert stream_repo.get_current_stream.call_count == 1


class TestControllerLoop:
    """監視ループの待機とログ"""

    @pytest.fixture
    def run_loop(self, caplog):
        """ユースケースが指定の結果を返す1周期を実行し、(待機引数, ログ)を返す"""

        def _run_loop(result, now=datetime(2026, 1, 29, 14, 23, 45)):
            controller = MonitorController(
                use_case=Mock(execute=Mock(side_effect=[result])),
                channels=[make_channel(CHANNEL_A, "A")],
                check_interval=120,
            )
            sleeps = []

            def fake_sleep(seconds):
                sleeps.append(seconds)
                if len(sleeps) >= 3:
                    controller._running = False

            jst_now = pytz.timezone("Asia/Tokyo").localize(now)
            with (
                patch(f"{CONTROLLER_MODULE}.signal.signal"),
                patch(f"{CONTROLLER_MODULE}.time.sleep", side_effect=fake_sleep),
                patch(f"{CONTROLLER_MODULE}.datetime") as mock_datetime,
                caplog.at_level(logging.INFO, logger=CONTROLLER_MODULE),
            ):
                mock_datetime.now.return_value = jst_now
                controller.start()
            return sleeps, caplog.messages

        return _run_loop

    def test_startup_and_normal_cycle(self, run_loop):
        sleeps, messages = run_loop(None)
        assert sleeps == [1, 1, 1]
        assert messages == [
            "=" * 60,
            "YouTube配信監視システム起動",
            "監視チャンネル数: 1",
            "チェック間隔: 120秒 (5分)",
            "=" * 60,
            f"  - A ({CHANNEL_A}) - Webhook数: 1",
            "=" * 60,
            "監視開始（Ctrl+Cで終了）",
            "チェック実行: 2026-01-29 14:23:45 JST",
            "次回チェックまで 75秒 待機 (次回: 14:25:00 JST)",
        ]

    @pytest.mark.parametrize(
        "now, expected",
        [
            (datetime(2026, 1, 29, 14, 25, 0), "300秒 待機 (次回: 14:30:00 JST)"),
            (datetime(2026, 1, 29, 14, 58, 30, 999999), "90秒 待機 (次回: 15:00:00 JST)"),
            (datetime(2026, 1, 31, 23, 59, 59), "1秒 待機 (次回: 00:00:00 JST)"),
        ],
    )
    def test_next_check_time(self, run_loop, now, expected):
        # 待機が1秒で終わるケースは2周目に入り、モックが尽きてエラー経路で止まる
        _, messages = run_loop(None, now)
        assert f"次回チェックまで {expected}" in messages

    def test_quota_exceeded_waits_until_reset(self, run_loop):
        sleeps, messages = run_loop(make_quota_error(7384))
        assert sleeps == [60, 60, 60]
        assert messages[-3:] == [
            "YouTube APIクォータ超過: クォータ超過。JST 18:00まで7384秒待機が必要です",
            "JST 18:00まで待機します（約2時間3分）...",
            "待機中はCtrl+Cで中断できます",
        ]

    def test_quota_wait_progress_and_resume(self, run_loop):
        # 130秒 = 60 + 60 + 10。3回目のsleepで停止するため再開ログは出ない
        sleeps, messages = run_loop(make_quota_error(130))
        assert sleeps == [60, 60, 10]
        assert "待機完了。監視を再開します..." not in messages

        # 2回で待ち終われば再開ログが出て、次の周期に入る
        sleeps, messages = run_loop(make_quota_error(61))
        assert sleeps[:2] == [60, 1]
        assert "待機完了。監視を再開します..." in messages

    def test_quota_exceeded_with_zero_wait(self, run_loop):
        sleeps, messages = run_loop(make_quota_error(0))
        assert sleeps == [1, 1, 1]
        assert messages[-1] == "待機時間の計算に失敗しました。60秒後にリトライします..."

    def test_unexpected_error_keeps_running(self, run_loop):
        sleeps, messages = run_loop(RuntimeError("NG"))
        assert sleeps == [1, 1, 1]
        assert messages[-1] == "監視ループでエラー発生: NG"
