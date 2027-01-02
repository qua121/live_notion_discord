# Webhook中心設定形式の設計

2026-01-29 に追加した、1つのWebhookで複数チャンネルを監視できる設定形式の、設計の記録です。書き方は [README.md](README.md#設定形式のマイグレーションv120以降) にあります。

## 読み込みの流れ

`config/settings.py` の `Settings._load_channels()` が、新旧の形式をまとめて読みます。

1. 上位の `webhooks` セクションを読む（`_parse_webhooks_section()`）
2. `channels` セクションと、その中の個別のWebhookを読む（`_parse_channel()`）
3. 両方を合わせ、重複を除く（`_merge_section_webhooks()`）
4. `Channel` エンティティを作る（`_build_channel()`）

## 新形式の設定例

```json
{
  "check_interval": 300,
  "webhooks": [
    {
      "name": "メインサーバー",
      "url": "https://discord.com/api/webhooks/...",
      "mention": "@everyone",
      "channels": ["UCxxx111...", "UCxxx222...", "UCxxx333..."]
    },
    {
      "name": "サブサーバー",
      "url": "https://discord.com/api/webhooks/...",
      "mention": "<@&1234567890>",
      "channels": ["UCxxx444...", "UCxxx555..."]
    }
  ],
  "channels": [
    {"id": "UCxxx111...", "name": "配信者A"},
    {"id": "UCxxx222...", "name": "配信者B"},
    {"id": "UCxxx333...", "name": "配信者C"},
    {"id": "UCxxx444...", "name": "配信者D"},
    {"id": "UCxxx555...", "name": "配信者E"}
  ]
}
```

## 設計の判断

- **旧形式も読む**: `channels[].mention` や `channels[].webhooks` だけの設定も、そのまま動きます。
- **新旧を混ぜられる**: 同じチャンネルの通知先は、個別のWebhook、`webhooks` セクションの順に合わせます。
- **同じチャンネルを複数のWebhookに通知できる**: URLとメンションが両方同じものだけを、重複として除きます。
- **通知先の書き忘れはエラーにする**: `webhooks` セクションがある設定で通知先のないチャンネルがあれば、起動しません。環境変数のWebhookに `@everyone` 付きで送ると、意図しない通知になるためです。
- **定義のないチャンネルはエラーにする**: `webhooks[].channels` に書いたIDは、`channels` にも必要です。
- **チャンネルのない通知先は飛ばす**: `channels` が空のWebhookは、警告を出して使いません。

テストは `tests/unit/test_settings_webhook_centric.py` と `tests/unit/test_settings_messages.py` にあります。
