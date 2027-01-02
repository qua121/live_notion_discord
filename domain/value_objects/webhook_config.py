"""Webhook設定値オブジェクト

Discord WebhookのURLとメンションをセットで管理する
"""

from dataclasses import dataclass
import re


@dataclass(frozen=True)
class WebhookConfig:
    """Discord Webhook設定を表す値オブジェクト"""

    url: str
    mention: str = ""

    # Discord Webhook URLの形式: https://discord.com/api/webhooks/{id}/{token}
    WEBHOOK_PATTERN = re.compile(
        r"^https://(?:(?:canary|ptb)\.)?discord(?:app)?\.com/api/webhooks/\d+/[A-Za-z0-9_-]+$"
    )

    @property
    def id(self) -> str:
        """WebhookのID（URLのうち、トークンを含まない部分）"""
        return self.url.split("/")[-2]

    def __post_init__(self):
        if not self.WEBHOOK_PATTERN.fullmatch(self.url):
            # URLにはトークンが含まれるため、入力値はメッセージに出さない
            raise ValueError(
                "不正なWebhook URL形式: "
                "https://discord.com/api/webhooks/{ID}/{トークン} の形で設定してください"
            )
