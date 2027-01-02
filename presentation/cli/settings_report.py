"""設定の内容を、利用者に見せる文章にする"""

import re
from typing import List

from config.settings import Settings
from presentation.cli.monitor_controller import (
    DAILY_QUOTA_UNITS,
    estimate_daily_units,
    quota_warning,
)

SAMPLE_CHANNEL_ID = "UCxxxxxxxxxxxxxxxxxxxxxx"  # config.json.example の仮の値
# 全員、オンラインの人、ロール、利用者へのメンション
MENTION_PATTERN = re.compile(r"@everyone|@here|<@[&!]?\d+>")


def describe_settings(settings: Settings) -> str:
    """
    この設定で起動すると何が起きるかを説明する

    Webhook の URL と API キーは含めない。
    """
    interval = settings.check_interval
    minutes = f"（{interval // 60}分）" if interval % 60 == 0 else ""
    units = estimate_daily_units(len(settings.channels), interval)

    lines = [f"監視するチャンネル: {len(settings.channels)}件"]
    for channel in settings.channels:
        mentions = "、".join(w.mention or "メンションなし" for w in channel.webhooks)
        lines.append(
            f"  - {channel.name} ({channel.id}): 通知先 {len(channel.webhooks)}件（{mentions}）"
        )
    lines += [
        f"チェック間隔: {interval}秒{minutes}",
        f"YouTube APIの消費: 1日に約{units:,.0f} units"
        f"（無料枠 {DAILY_QUOTA_UNITS:,} units の約{units / DAILY_QUOTA_UNITS:.0%}）",
        f"サムネイル画像: {'付ける' if settings.show_thumbnail else '付けない'}",
        f"通知の色: #{settings.notification_color:06X}",
    ]
    lines += [f"注意: {warning}" for warning in _find_warnings(settings, units)]
    return "\n".join(lines)


def _find_warnings(settings: Settings, units: float) -> List[str]:
    """起動はできるが、思いどおりに動かない見込みの設定を探す"""
    warnings = []
    if units > DAILY_QUOTA_UNITS:
        warnings.append(quota_warning(units))
    for channel in settings.channels:
        if str(channel.id) == SAMPLE_CHANNEL_ID:
            warnings.append(f"チャンネル '{channel.name}' のチャンネルIDが見本のままです")
        for webhook in channel.webhooks:
            if webhook.mention and not MENTION_PATTERN.search(webhook.mention):
                warnings.append(
                    f"チャンネル '{channel.name}' の mention は、メンションとして働かない文字です: "
                    f"{webhook.mention}"
                )
    return warnings
