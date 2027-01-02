"""
YouTube配信監視システム - メインエントリーポイント

Composition Root: 依存性の注入を行う
"""

import argparse
import io
import logging
import sys

from config.settings import Settings
from infrastructure.logging.logger_config import (
    RedactingFormatter,
    redact_secrets,
    setup_logging,
)

# Domain (interfaces only - no imports from infrastructure)
from application.use_cases.monitor_streams_use_case import MonitorStreamsUseCase
from application.services.stream_change_detector import StreamChangeDetector

# Infrastructure (concrete implementations)
from infrastructure.youtube.channel_finder import find_channel
from infrastructure.youtube.error_messages import explain_error
from infrastructure.youtube.youtube_stream_repository import YouTubeStreamRepository
from infrastructure.discord.discord_notification_gateway import DiscordNotificationGateway
from infrastructure.persistence.json_state_repository import JsonStateRepository

# Presentation
from presentation.cli.monitor_controller import MonitorController
from presentation.cli.notice_tester import run_test_notice
from presentation.cli.settings_report import describe_settings

logger = logging.getLogger(__name__)


CONFIG_PATH = "config/config.json"


def main() -> int:
    """コマンドの引数を読み、終了コードを返す"""
    # 出力先の文字コードにない文字（絵文字など）があっても、途中で止めない
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(errors="replace")
    # setup_logging より先に出る設定の警告でも、トークンを伏せる
    if logging.lastResort:
        logging.lastResort.setFormatter(RedactingFormatter())
    # 403のたびに出る英語の警告を止める。同じ内容は、こちらで説明して出す
    logging.getLogger("googleapiclient.http").setLevel(logging.ERROR)

    parser = argparse.ArgumentParser(
        description="YouTubeの配信開始をDiscordに通知します。オプションなしで監視を始めます。",
        allow_abbrev=False,
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--check",
        action="store_true",
        help="設定を確かめて内容を表示し、監視せずに終わる（通信しない）",
    )
    group.add_argument(
        "--test-notice",
        action="store_true",
        help="確認のあと、設定した通知先にテストのメッセージを送って終わる（メンションなし）",
    )
    group.add_argument(
        "--find-channel",
        metavar="チャンネル",
        help='"@ハンドル" かURLから、設定に書くチャンネルIDを調べて終わる（APIを1 unit使う）',
    )
    args = parser.parse_args()

    if args.check:
        return check_settings()
    if args.test_notice:
        return send_test_notice()
    if args.find_channel is not None:
        return show_channel_id(args.find_channel)
    return run_monitor()


def check_settings() -> int:
    """設定を確かめて内容を表示する。通信、通知、ファイルへの書き込みはしない"""
    try:
        report = describe_settings(Settings.load(CONFIG_PATH))
    except (ValueError, OSError) as e:
        return _report_settings_error(e)
    print(redact_secrets(report))
    print("設定を読み込めました。APIキーとWebhookが実際に使えるかは確かめていません")
    return 0


def send_test_notice() -> int:
    """設定した通知先に、メンションなしのテストのメッセージを送る"""
    try:
        settings = Settings.load(CONFIG_PATH)
    except (ValueError, OSError) as e:
        return _report_settings_error(e)
    gateway = DiscordNotificationGateway(color=settings.notification_color)
    return run_test_notice(settings.channels, gateway.send_test_notice)


def show_channel_id(text: str) -> int:
    """@ハンドルやURLからチャンネルIDを調べて表示する"""
    try:
        api_key = Settings.load_api_key()
    except (ValueError, OSError) as e:
        return _report_settings_error(e)
    try:
        found = find_channel(api_key, text)
    except ValueError as e:
        print(redact_secrets(str(e)))
        return 1
    except Exception as e:
        print(f"YouTubeで調べられませんでした: {redact_secrets(explain_error(e))}")
        return 1
    if not found:
        print("チャンネルが見つかりませんでした。書き間違いがないか確かめてください")
        return 1
    channel_id, name = found
    print(f"{name}\nチャンネルID: {channel_id}")
    print("名前を確かめて、IDを config/config.json の channels[].id に書いてください")
    return 0


def _report_settings_error(error: Exception) -> int:
    """設定の間違いを表示し、終了コードを返す"""
    # 間違えた項目にWebhookのURLが貼られていることがあるため、トークンを伏せる
    print(f"設定エラー: {redact_secrets(str(error))}")
    print("config.jsonと.envファイルを確認してください")
    return 1


def run_monitor() -> int:
    """監視を始める"""
    try:
        # 1. 設定読み込み
        settings = Settings.load(CONFIG_PATH)

        # 2. ロギング設定
        setup_logging(settings.log_level, "logs/monitor.log")

        logger.info("YouTube配信監視システムを起動します")

        # 3. Infrastructure層のインスタンス生成（具象実装）
        stream_repository = YouTubeStreamRepository(settings.youtube_api_key)
        notification_gateway = DiscordNotificationGateway(
            color=settings.notification_color, show_thumbnail=settings.show_thumbnail
        )
        state_repository = JsonStateRepository("data/state.json")

        # 4. Application層のサービス生成
        change_detector = StreamChangeDetector()

        # 5. Use Case生成（依存性注入）
        # ポイント: Use Caseは抽象（インターフェース）のみを知っている
        use_case = MonitorStreamsUseCase(
            stream_repository=stream_repository,  # StreamRepository型として注入
            notification_gateway=notification_gateway,  # NotificationGateway型として注入
            state_repository=state_repository,  # StateRepository型として注入
            change_detector=change_detector,
        )

        # 6. Presentation層（Controller）生成
        controller = MonitorController(
            use_case=use_case, channels=settings.channels, check_interval=settings.check_interval
        )

        # 7. 監視開始
        controller.start()

    except ValueError as e:
        return _report_settings_error(e)

    except KeyboardInterrupt:
        logger.info("ユーザーによる中断")
        return 0

    except Exception as e:
        logger.error(f"予期しないエラー: {e}", exc_info=True)
        return 1

    finally:
        logger.info("システム終了")

    return 0


if __name__ == "__main__":
    exit(main())
