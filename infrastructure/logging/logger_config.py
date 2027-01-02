"""ロギング設定"""

import logging
import re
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


def _redact_record(record: logging.LogRecord) -> bool:
    """ログの元のメッセージも伏せるフィルター

    ディスクの空きがないなどで書き込みに失敗すると、logging は整形前のメッセージと引数を
    コンソールに出す。フォーマッターだけでは、そこにトークンが残る。
    """
    try:
        record.msg = redact_secrets(record.getMessage())
        record.args = None
    except Exception:
        pass  # 書式の間違いは、いつもどおり logging に報告させる
    return True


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
    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(formatter)
    console_handler.addFilter(_redact_record)
    logger.addHandler(console_handler)

    # ファイルハンドラー（ローテーション付き）
    file_handler = RotatingFileHandler(
        log_file, maxBytes=10 * 1024 * 1024, backupCount=5, encoding="utf-8"  # 10MB
    )
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(formatter)
    file_handler.addFilter(_redact_record)
    logger.addHandler(file_handler)

    logger.info("ロギング設定完了")
