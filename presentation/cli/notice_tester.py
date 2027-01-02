"""設定した通知先に、テストのメッセージを送る"""

from typing import Callable, Dict, List

from domain.entities.channel import Channel
from domain.repositories.notification_gateway import NotificationError
from domain.value_objects.webhook_config import WebhookConfig
from infrastructure.logging.logger_config import redact_secrets

SendTestNotice = Callable[[WebhookConfig, List[str]], None]


def run_test_notice(channels: List[Channel], send: SendTestNotice) -> int:
    """
    確認の入力を受けてから、通知先ごとに1通ずつ送る

    Args:
        channels: 監視対象チャンネル
        send: 通知先と、そこに通知するチャンネルの名前を受け取って送る関数

    Returns:
        終了コード。取り消したときと、1つでも送れなかったときは1
    """
    # IDが同じでもトークンが違えば、別の通知先として確かめる
    webhooks: Dict[str, WebhookConfig] = {}
    names: Dict[str, List[str]] = {}
    for channel in channels:
        for webhook in channel.webhooks:
            webhooks.setdefault(webhook.url, webhook)
            webhook_names = names.setdefault(webhook.url, [])
            if channel.name not in webhook_names:
                webhook_names.append(channel.name)

    print(f"{len(webhooks)}件の通知先に、テストのメッセージを1通ずつ送ります（メンションなし）")
    for number, url in enumerate(webhooks, 1):
        print(f"  通知先{number}: {'、'.join(map(str, names[url]))}")

    if not _is_confirmed():
        print("送りませんでした")
        return 1

    has_failure = False
    for number, (url, webhook) in enumerate(webhooks.items(), 1):
        try:
            send(webhook, names[url])
            print(f"通知先{number}: 送りました")
        except NotificationError as e:
            has_failure = True
            print(f"通知先{number}: 届いたことを確かめられませんでした - {redact_secrets(str(e))}")
        except KeyboardInterrupt:
            print("中断しました")
            return 1
    return 1 if has_failure else 0


def _is_confirmed() -> bool:
    try:
        return input("送る場合は yes と入力してください: ").strip().lower() == "yes"
    except (EOFError, KeyboardInterrupt):
        print()
        return False
