"""ロギング設定"""

import logging
import re
import sys
import traceback
from pathlib import Path
from logging.handlers import RotatingFileHandler

# リクエストURLに含まれるAPIキー（?key=... / &key=...）
_API_KEY_PATTERN = re.compile(r"([?&]key=)[^&\s\"'<>]+")
# Discord Webhook URLのトークン（/api/webhooks/{id}/{token}）
_WEBHOOK_TOKEN_PATTERN = re.compile(r"(/webhooks/\d+/)[A-Za-z0-9_-]+")


def redact_secrets(text: str) -> str:
    """URLに含まれるAPIキーとWebhookのトークンを伏せる"""
    text = _API_KEY_PATTERN.sub(r"\1***", text)
    return _WEBHOOK_TOKEN_PATTERN.sub(r"\1***", text)


class RedactingFormatter(logging.Formatter):
    """秘密情報を伏せて出力するフォーマッター

    外部ライブラリのログやトレースバックにもURLが含まれるため、
    個々のログ呼び出しではなく、整形後の文字列全体を対象にする。
    """

    def format(self, record: logging.LogRecord) -> str:
        return redact_secrets(super().format(record))


class _RedactingErrorMixin:
    """ログの書き込みに失敗したときの表示でも、秘密情報を伏せる

    標準の handleError は、整形前のメッセージと、処理中だった元の例外のトレースバックを
    そのままコンソールに出す。フォーマッターを通らないので、ここで全体を伏せる。
    """

    def handleError(self, record: logging.LogRecord) -> None:
        if not logging.raiseExceptions or not sys.stderr:
            return
        try:
            text = (
                f"--- Logging error ---\n{traceback.format_exc()}"
                f"Message: {record.msg!r}\nArguments: {record.args!r}\n"
            )
            sys.stderr.write(redact_secrets(text))
        except Exception:
            pass  # 表示できなくても、監視は止めない


class _ConsoleHandler(_RedactingErrorMixin, logging.StreamHandler):
    pass


class _FileHandler(_RedactingErrorMixin, RotatingFileHandler):
    pass


def setup_logging(log_level: str = "INFO", log_file: str = "logs/monitor.log") -> None:
    """
    ロギングを設定

    Args:
        log_level: ログレベル（DEBUG, INFO, WARNING, ERROR）
        log_file: ログファイルパス
    """
    log_path = Path(log_file)
    log_path.parent.mkdir(parents=True, exist_ok=True)

    # ルートロガー設定
    logger = logging.getLogger()
    logger.setLevel(getattr(logging, log_level.upper()))

    # フォーマッター
    formatter = RedactingFormatter(
        "%(asctime)s - %(name)s - %(levelname)s - %(message)s", datefmt="%Y-%m-%d %H:%M:%S"
    )

    # コンソールハンドラー
    console_handler = _ConsoleHandler()
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)

    # ファイルハンドラー（ローテーション付き）
    file_handler = _FileHandler(
        log_file, maxBytes=10 * 1024 * 1024, backupCount=5, encoding="utf-8"  # 10MB
    )
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    logger.info("ロギング設定完了")
