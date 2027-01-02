# Live Stream Discord Bot

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python Version](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![Code Style: Black](https://img.shields.io/badge/code%20style-black-000000.svg)](https://github.com/psf/black)
[![Architecture: Clean](https://img.shields.io/badge/architecture-clean-green.svg)](https://blog.cleancoder.com/uncle-bob/2012/08/13/the-clean-architecture.html)

YouTube配信の開始を自動検知してDiscordに通知するPythonアプリケーションです。
YouTube APIの消費は、1チャンネルの1回のチェックで2 unitsです。初期設定の5分間隔なら、無料枠で17チャンネルまで監視できます。
クリーンアーキテクチャに準拠した保守性の高い設計で、VTuberや配信者のファンコミュニティに最適です。

> **⚠️ 以前の版から更新する方へ**: `check_interval` の設定が効くようになりました。
> これまでは値に関係なく5分間隔でした。`config/config.json` が `60` のままだと、更新後は1分間隔になり、APIの消費が5倍になります。
> 今までと同じ動きにするには、`300` に変えてください。60未満の値は起動時にエラーになります。

---

## 目次

- [特徴](#特徴)
- [デモ](#デモ)
- [クイックスタート](#クイックスタート)
- [インストール](#インストール)
- [設定](#設定)
- [使用方法](#使用方法)
- [アーキテクチャ](#アーキテクチャ)
- [トラブルシューティング](#トラブルシューティング)
- [FAQ](#faq)
- [開発](#開発)
- [コントリビューション](#コントリビューション)
- [ライセンス](#ライセンス)

---

## 特徴

### コア機能
- ✅ **複数チャンネル同時監視**: 複数のYouTubeチャンネルを同時に監視可能
- ✅ **リッチな通知**: Discord Webhookで埋め込み（Embed）形式の美しい通知を送信
- ✅ **重複通知防止**: 配信状態を永続化し、同じ配信の重複通知を防止
- ✅ **クリーンアーキテクチャ**: 保守性・拡張性・テスタビリティを重視した設計
- ✅ **詳細なログ**: ファイル＆コンソールに詳細なログを出力
- ✅ **カスタマイズ可能**: チェック間隔、メンション、通知色などを柔軟に設定
- ✅ **テストコード完備**: ユニットテスト + 統合テストで品質を保証

### API最適化（v1.1.0）
- 🚀 **低コストAPI設計**: 1チャンネルの1回のチェックで2 units（`search.list` を使う方式は100 units）
- 🚀 **チェック間隔を選べる**: 60秒以上で設定可能（[間隔ごとの消費量](#間隔ごとの消費量)）
- 🚀 **事前作成配信枠対応**: 週初めに複数配信枠を作成するケースにも対応
- 🚀 **自動リトライ機能**: 一時的なネットワークエラーに自動対応（指数バックオフ）

---

## デモ

### 通知イメージ

「🔴 配信者A が配信を開始しました!」という見出しの埋め込みに、配信タイトル、配信へのリンク、サムネイル画像が付きます。

### 実行例

```bash
$ python main.py
2026-01-21 20:00:00 - root - INFO - ロギング設定完了
2026-01-21 20:00:00 - __main__ - INFO - YouTube配信監視システムを起動します
2026-01-21 20:00:00 - presentation.cli.monitor_controller - INFO - ============================================================
2026-01-21 20:00:00 - presentation.cli.monitor_controller - INFO - YouTube配信監視システム起動
2026-01-21 20:00:00 - presentation.cli.monitor_controller - INFO - 監視チャンネル数: 2
2026-01-21 20:00:00 - presentation.cli.monitor_controller - INFO - チェック間隔: 300秒
2026-01-21 20:00:00 - presentation.cli.monitor_controller - INFO - ============================================================
2026-01-21 20:00:00 - presentation.cli.monitor_controller - INFO -   - 配信者A (UCxxxxxxxxxxxxxxxxxxxxxx) - Webhook数: 1
2026-01-21 20:00:00 - presentation.cli.monitor_controller - INFO -   - 配信者B (UCyyyyyyyyyyyyyyyyyyyyyy) - Webhook数: 1
2026-01-21 20:00:00 - presentation.cli.monitor_controller - INFO - ============================================================
2026-01-21 20:00:00 - presentation.cli.monitor_controller - INFO - 監視開始（Ctrl+Cで終了）
```

---

## クイックスタート

最速で動かすためのステップ:

```bash
# 1. 依存関係をインストール
pip install -r requirements.txt

# 2. 環境変数を設定（.envファイル作成）
cp config/.env.example config/.env
# config/.env を編集してYouTube API KeyとDiscord Webhook URLを設定

# 3. 監視対象チャンネルを設定
cp config/config.json.example config/config.json
# config/config.json を編集してチャンネルIDとWebhook URLを設定

# 4. 設定を確かめる（通信も通知もしません）
python main.py --check

# 5. 起動
python main.py
```

詳細は[インストール](#インストール)セクションを参照してください。

---

## インストール

### 前提条件

- **Python 3.10以上**
- **YouTube Data API v3のAPIキー**
- **Discord Webhook URL**

### 1. リポジトリのクローン

```bash
git clone https://github.com/qua121/live_notion_discord.git
cd live_notion_discord
```

### 2. 依存関係のインストール

```bash
pip install -r requirements.txt
```

**必要なパッケージ:**
- `requests` - Discord Webhook通信用
- `google-api-python-client` - YouTube Data API v3クライアント
- `python-dotenv` - 環境変数管理
- `pytz` - 日本時間の計算

### 3. YouTube Data API v3キーの取得

1. [Google Cloud Console](https://console.cloud.google.com/) にアクセス
2. 新しいプロジェクトを作成
3. **APIとサービス** → **ライブラリ** から **YouTube Data API v3** を検索して有効化
4. **認証情報** → **認証情報を作成** → **APIキー** を選択
5. 作成されたAPIキーをコピー

**重要**: APIキーは第三者に公開しないでください。

### 4. Discord Webhookの作成

1. Discordサーバーの設定を開く
2. **連携サービス** → **ウェブフック** → **新しいウェブフック**
3. ウェブフック名を設定（例: `YouTube配信通知`）
4. 通知を送信したいチャンネルを選択
5. **ウェブフックURLをコピー** をクリック

### 5. 環境変数の設定

```bash
cp config/.env.example config/.env
```

`config/.env` を編集:

```env
YOUTUBE_API_KEY=あなたのYouTube API Key
DISCORD_WEBHOOK_URL=あなたのDiscord Webhook URL
```

`config/config.json` ですべての通知先を `webhooks` に書く場合、`DISCORD_WEBHOOK_URL` は要りません。

### 6. 監視対象チャンネルの設定

```bash
cp config/config.json.example config/config.json
```

`config/config.json` を編集し、次の仮の値を置き換えます。

- `UCxxxxxxxxxxxxxxxxxxxxxx`（2か所）: 監視するチャンネルのID
- `webhooks[].url`: 通知先のDiscord Webhook URL

JSONにはコメントを書けません。`//` で始まる行を加えると起動時にエラーになります。
各項目の意味は[設定](#設定)、Webhookやチャンネルを増やす書き方は[設定形式のマイグレーション](#設定形式のマイグレーションv120以降)を参照してください。

通知先が1つだけなら、次の短い形でも動きます。通知は `config/.env` の `DISCORD_WEBHOOK_URL` に送られます。

```json
{
  "check_interval": 300,
  "channels": [
    {
      "id": "UCxxxxxxxxxxxxxxxxxxxxxx",
      "name": "配信者A",
      "mention": "@everyone"
    }
  ],
  "notification": {
    "show_thumbnail": true,
    "color": "#FF0000"
  },
  "log_level": "INFO"
}
```

#### YouTubeチャンネルIDの取得方法

**方法1: チャンネルURLから取得**
```
https://www.youtube.com/channel/UCxxxxxxxxxxxxxxxxxxxxxx
                             ↑ この部分がチャンネルID
```

**方法2: @ハンドルから取得**

`config/.env` にAPIキーを設定してから、次のコマンドを実行します。名前とチャンネルIDが表示されます。APIを1 unit使います。

```bash
python main.py --find-channel "@channelname"
```

`@` の代わりに `https://www.youtube.com/@channelname` のようなURLも使えます。PowerShellでは `@` を `"` で囲まないと渡せません。

**注意**: チャンネルIDは必ず **UC で始まる24文字** です。`?si=` などのパラメータは不要です。

---

## 設定

### config/config.json の詳細

| 項目 | 型 | 説明 | デフォルト |
|------|------|------|------------|
| `check_interval` | number | チェック間隔（秒、60以上の整数） | 300 |
| `webhooks[].url` | string | 通知先のDiscord Webhook URL | - |
| `webhooks[].channels` | array | この通知先に知らせるチャンネルIDの一覧 | - |
| `webhooks[].mention` | string | この通知先で付けるメンション | なし |
| `webhooks[].name` | string | ログに出す名前（任意） | - |
| `channels[].id` | string | YouTubeチャンネルID（UC始まり24文字） | - |
| `channels[].name` | string | 表示名（任意） | チャンネルID |
| `channels[].webhooks` | array | このチャンネルだけの通知先（`url` と `mention`） | - |
| `channels[].mention` | string | Discordメンション（`@everyone`, `@here`, `<@&ロールID>`） | `@everyone` |
| `notification.color` | string / number | 埋め込みの色（`"#RRGGBB"`。0〜16777215の整数も可） | `"#FF0000"`（赤） |
| `notification.show_thumbnail` | boolean | サムネイル表示（`true` か `false`） | true |
| `log_level` | string | ログレベル（DEBUG/INFO/WARNING/ERROR/CRITICAL） | INFO |

1日を割り切れる間隔（60、300、600、3600など）では、日本時間の0時から数えた区切りの時刻にチェックします。300なら毎時0分、5分、10分です。割り切れない間隔（420など）では、チェックが終わってからその秒数だけ待ちます。

`channels[].mention` は、環境変数 `DISCORD_WEBHOOK_URL` のWebhookに送るときのメンションです。
上位の `webhooks` がない設定では、`channels[].webhooks` と `mention` を省略したチャンネルも `DISCORD_WEBHOOK_URL` に `@everyone` 付きで通知します。
上位の `webhooks` がある設定では、通知先のないチャンネルがあると起動時にエラーになります。

### Discordメンションの書き方

- **全員にメンション**: `@everyone`
- **オンラインユーザーにメンション**: `@here`
- **特定ロールにメンション**: `<@&ロールID>`
  - ロールIDの取得方法:
    1. Discord開発者モードを有効化
    2. ロールを右クリック → IDをコピー
    3. `<@&コピーしたID>` の形式で設定
- **メンションなし**: `""`（空文字列）

`webhooks` の中で `mention` を省略した場合は、メンションなしになります。

### 通知色のカスタマイズ

埋め込みの色は、`"#FF0000"`（赤）のようなカラーコードで指定します。`#` と6桁の英数字を `"` で囲んでください。
以前の版の書き方（`16711680` のような10進数の整数）も、そのまま使えます。

---

## 設定形式のマイグレーション（v1.2.0以降）

v1.2.0から、より便利な**Webhook中心設定形式**をサポートしました。従来の形式も引き続き使用可能です。

### 新形式（推奨）: Webhook中心設定

1つのWebhookで複数チャンネルを監視する場合に便利です。

#### パターン1: 複数チャンネルを同じWebhookで監視

**旧形式（v1.1.0以前）:**
```json
{
  "channels": [
    {"id": "UCxxx111...", "name": "配信者A", "webhooks": [{"url": "https://...", "mention": "@everyone"}]},
    {"id": "UCxxx222...", "name": "配信者B", "webhooks": [{"url": "https://...", "mention": "@everyone"}]},
    {"id": "UCxxx333...", "name": "配信者C", "webhooks": [{"url": "https://...", "mention": "@everyone"}]}
  ]
}
```

**新形式（v1.2.0以降）:**
```json
{
  "webhooks": [
    {
      "name": "メインサーバー",
      "url": "https://...",
      "mention": "@everyone",
      "channels": ["UCxxx111...", "UCxxx222...", "UCxxx333..."]
    }
  ],
  "channels": [
    {"id": "UCxxx111...", "name": "配信者A"},
    {"id": "UCxxx222...", "name": "配信者B"},
    {"id": "UCxxx333...", "name": "配信者C"}
  ]
}
```

#### パターン2: チャンネルごとに異なるWebhookを使用

```json
{
  "webhooks": [
    {
      "name": "メインサーバー",
      "url": "https://discord.com/api/webhooks/111/aaa",
      "mention": "@everyone",
      "channels": ["UCxxx111...", "UCxxx222..."]
    },
    {
      "name": "サブサーバー",
      "url": "https://discord.com/api/webhooks/222/bbb",
      "mention": "<@&1234567890>",
      "channels": ["UCxxx333...", "UCxxx444..."]
    }
  ],
  "channels": [
    {"id": "UCxxx111...", "name": "配信者A"},
    {"id": "UCxxx222...", "name": "配信者B"},
    {"id": "UCxxx333...", "name": "配信者C"},
    {"id": "UCxxx444...", "name": "配信者D"}
  ]
}
```

#### パターン3: 重複監視（同じチャンネルを複数Webhookで通知）

```json
{
  "webhooks": [
    {
      "name": "メインサーバー",
      "url": "https://discord.com/api/webhooks/111/aaa",
      "channels": ["UCxxx111...", "UCxxx222..."]
    },
    {
      "name": "サブサーバー",
      "url": "https://discord.com/api/webhooks/222/bbb",
      "channels": ["UCxxx222..."]
    }
  ],
  "channels": [
    {"id": "UCxxx111...", "name": "配信者A"},
    {"id": "UCxxx222...", "name": "配信者B"}
  ]
}
```

→ UCxxx222は「メインサーバー」と「サブサーバー」の両方に通知（重複監視）

#### パターン4: 新旧形式の混在

```json
{
  "webhooks": [
    {
      "name": "メインサーバー",
      "url": "https://discord.com/api/webhooks/111/aaa",
      "channels": ["UCxxx111...", "UCxxx222..."]
    }
  ],
  "channels": [
    {"id": "UCxxx111...", "name": "配信者A"},
    {
      "id": "UCxxx222...",
      "name": "配信者B",
      "webhooks": [
        {"url": "https://discord.com/api/webhooks/333/ccc", "mention": "<@&456>"}
      ]
    }
  ]
}
```

→ UCxxx111は「メインサーバー」Webhookで監視
→ UCxxx222は「メインサーバー」+「個別Webhook」の両方で監視（重複監視）

### 注意事項

- **後方互換性**: 旧形式の設定ファイルも引き続き動作します
- **マイグレーション不要**: すぐに移行する必要はありません
- **混在可能**: 新形式と旧形式を同時に使用できます

---

## 使用方法

### 起動

```bash
python main.py
```

起動する前に設定を確かめるには、`--check` を付けます。監視するチャンネル、通知先の数とメンション、間隔、APIの消費の見込みなどを表示して終わります。

```bash
python main.py --check
```

通信、通知、ファイルへの書き込みはしません。設定に間違いがあれば、起動時と同じエラーを表示し、終了コード1で終わります。APIキーやWebhookが実際に使えるかは確かめません。

通知が届くかを確かめるには、`--test-notice` を付けます。`yes` と入力すると、設定したすべての通知先に、テストと分かるメッセージを1通ずつ送ります。設定に `@everyone` などがあっても、メンションは付けません。

```bash
python main.py --test-notice
```

`pip install .` でインストールした場合は、`youtube-monitor` コマンドでも起動できます。
設定、ログ、状態のファイルは実行した場所からの相対パスで読み書きするため、`config/.env` と `config/config.json` があるフォルダーで実行してください。

### 停止

`Ctrl+C` で安全に停止できます。

### ログの確認

- **コンソール**: INFO レベル以上のログを表示
- **ファイル**: `logs/monitor.log` に、`log_level` で選んだレベル以上のログを記録（初期設定は INFO）

ログファイルは10MBごとにローテーションされ、最大5世代まで保存されます。

YouTube APIキーとDiscord Webhookのトークンは、ログでは `***` に置き換わります。

### バックグラウンド実行（常時稼働）

#### Windows: タスクスケジューラ

1. タスクスケジューラを起動
2. **基本タスクの作成**
3. トリガー: **システム起動時**
4. 操作: プログラムは `python`、引数は `main.py`、**開始（オプション）** は `C:\path\to\live_notion_discord`（指定しないと設定ファイルが見つからず、起動できません）

#### Linux/Mac: systemd

`/etc/systemd/system/youtube-monitor.service` を作成:

```ini
[Unit]
Description=YouTube Live Stream Monitor
After=network.target

[Service]
Type=simple
User=your_user
WorkingDirectory=/path/to/live_notion_discord
ExecStart=/usr/bin/python3 main.py
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
```

サービスの有効化と起動:
```bash
sudo systemctl enable youtube-monitor
sudo systemctl start youtube-monitor
sudo systemctl status youtube-monitor
```

---

## API最適化について（v1.1.0の新機能）

### 低コストAPI設計の仕組み

本アプリケーションは**YouTube Data API v3を効率的に使用する独自実装**を採用しています。

#### 一般的な実装方式（多くのボットが使用）
```
search.list(eventType='live')
→ 1チャンネルの1回のチェックで100 units消費
→ 5分間隔 × 24時間 = 28,800 units/日（無料枠10,000を超過）
```

#### 本アプリの効率的実装
```
1. playlistItems.list（アップロード済み動画の最新50件取得）→ 1 unit
2. videos.list（通知済みの配信と合わせて50件までを一括取得し、live判定）→ 1 unit
→ 1チャンネルの1回のチェックで2 units消費
→ 5分間隔 × 24時間 = 576 units/日
```

#### 間隔ごとの消費量

| `check_interval` | 1チャンネルの1日の消費 | 無料枠（10,000 units/日）で監視できる数 |
|------|------|------|
| 60（1分） | 2,880 units | 3チャンネル |
| 120（2分） | 1,440 units | 6チャンネル |
| 300（5分、デフォルト） | 576 units | 17チャンネル |
| 600（10分） | 288 units | 34チャンネル |

失敗時の再試行の分は含みません。無料枠を超える見込みの設定では、起動時に警告をログに出します。

#### この設計のメリット
- ✅ **事前配信枠に対応**: 週初めに7個の配信枠を作成しても検知可能
- ✅ **より正確な開始時刻**: liveStreamingDetails.actualStartTimeを使用
- ✅ **リトライ機能**: ネットワークエラー時の自動再試行（指数バックオフ）

詳細は公式ドキュメント「[クォータの節約](https://developers.google.com/youtube/v3/getting-started#quota)」を参照。

---

## アーキテクチャ

このプロジェクトは**クリーンアーキテクチャ**に準拠して設計されています。

```
┌─────────────────────────────────────────────┐
│         Presentation Layer (CLI)             │  ← ユーザーインターフェース
├─────────────────────────────────────────────┤
│         Application Layer (Use Cases)        │  ← ビジネスロジック
├─────────────────────────────────────────────┤
│         Domain Layer (Entities, Interfaces)  │  ← ドメインモデル（最内層）
├─────────────────────────────────────────────┤
│         Infrastructure Layer (Impl)          │  ← 外部システム実装
└─────────────────────────────────────────────┘

依存の方向: Presentation → Application → Domain ← Infrastructure
```

### ディレクトリ構造

```
live_notion_discord/
├── domain/              # ドメイン層（エンティティ、インターフェース）
│   ├── entities/        # ビジネスオブジェクト
│   ├── value_objects/   # 値オブジェクト
│   └── repositories/    # リポジトリインターフェース（抽象）
├── application/         # アプリケーション層（ユースケース）
│   ├── use_cases/       # ビジネスロジック
│   └── services/        # アプリケーションサービス
├── infrastructure/      # インフラ層（外部システム実装）
│   ├── youtube/         # YouTube API実装
│   ├── discord/         # Discord Webhook実装
│   ├── persistence/     # 状態管理実装
│   └── logging/         # ロギング設定
├── presentation/        # プレゼンテーション層（UI）
│   └── cli/             # CLIコントローラー
├── config/              # 設定ファイル
├── data/                # 状態保存
├── logs/                # ログファイル
├── tests/               # テストコード
└── main.py              # エントリーポイント
```

### 設計原則

1. **依存性逆転の原則**: 内側のレイヤーは外側を知らない
2. **単一責任の原則**: 各クラスは1つの責務のみを持つ
3. **インターフェース分離**: 抽象に依存し、具象実装は注入
4. **テスタビリティ**: モックやスタブでテスト可能

---

## トラブルシューティング

### エラー: "YOUTUBE_API_KEY が設定されていません"

**原因**: `config/.env` にAPIキーが設定されていない

**解決策**:
1. `config/.env` ファイルが存在するか確認
2. `YOUTUBE_API_KEY=your_api_key_here` の形式で設定されているか確認
3. APIキーの前後に余分なスペースがないか確認

### エラー: "config/config.json の○行目か、それより前に書き間違いがあります"

**原因**: `config.json` がJSONの書き方に合っていない

**解決策**: 示された行から上へ順に確認してください。よくある間違いは次のとおりです。
- 項目の間のカンマ（`,`）がない、または最後の項目のあとにカンマがある
- `//` で始まるコメントがある
- `"` や `}`、`]` が閉じていない

### エラー: "不正なチャンネルID形式"

**原因**: チャンネルIDの形式が正しくない

**解決策**:
- チャンネルIDは **UC で始まる24文字** である必要があります
- `?si=` などのパラメータが含まれていないか確認
- @ハンドルやURLは書けません。`python main.py --find-channel "@ハンドル"` でIDを調べてください
- 例: `UCxxxxxxxxxxxxxxxxxxxxxx` （正しい）
- 例: `UCxxxxxxxxxxxxxxxxxxxxxx?si=xxxxx` （誤り）

### エラー: "YouTube API クォータ超過"

**原因**: YouTube Data API v3の無料枠を超過

**詳細**:
- 無料枠: 1日10,000クォータ。太平洋時間の0時（日本時間の夏は16時、冬は17時）に戻り、本アプリはその5分後に自動で再開
- 本アプリの消費は、1チャンネルの1回のチェックで2クォータ
- 1日の消費 = チャンネル数 × 2 × 86,400 ÷ `check_interval`（[間隔ごとの消費量](#間隔ごとの消費量)）

**解決策**:
1. `check_interval` を長くするか、監視チャンネルを減らす
2. Google Cloud Consoleでクォータ使用状況を確認
3. 他のアプリケーションと同じAPIキーを共有していないか確認

### エラー: "チャンネル ○○ の監視中にエラー"

YouTubeで調べられなかった理由と直し方が続きます。監視は止まらず、次のチェックでまた調べます。同じ理由の失敗は、チャンネルの名前をまとめて1回のチェックに1行だけ出します。

APIキーを直したときは、起動し直してください。元のエラーを詳しく見るには、`log_level` を `"DEBUG"` にして `logs/monitor.log` を確認します。

### Discord通知が届かない

`python main.py --test-notice` で、通知先ごとに届くかどうかを確かめられます。

**原因1**: Webhook URLが間違っている
- `config/config.json`（`webhooks` や各チャンネルの設定）と `config/.env` のURLを再確認

**原因2**: Webhookが削除された
- Discordサーバー設定でWebhookが存在するか確認
- 削除されたWebhookには、1つの配信につき3回まで送ります。その後は次の配信まで送りません

**原因3**: Discordの一時的な障害や送信の制限
- 失敗した通知先だけに、次のチェックで送り直します。届くか配信が終わるまで続けます
- 送ったあとに応答がないときは、届いた可能性があるので送り直しません（メンションの繰り返しを防ぐため）。まれに届かないことがあります

**原因4**: ネットワークエラー
- ログファイル `logs/monitor.log` でエラー詳細を確認

### 配信中なのに通知が来ない

**考えられる原因**:
1. **すでに通知済み**: 同じ配信の重複通知は防止されます
2. **チェック間隔**: 次のチェックまで待つ必要があります
3. **APIエラー**: ログでエラーを確認

**確認方法**:
```bash
# ログレベルをDEBUGに変更
# config/config.json の log_level を "DEBUG" に変更
# 再起動してログを確認
```

---

## FAQ

### Q1: YouTube以外の配信プラットフォームに対応していますか？

現在はYouTube専用ですが、クリーンアーキテクチャ設計により拡張は容易です。
`infrastructure/` 配下に新しいリポジトリ実装を追加することで対応可能です。

### Q2: Discordボットとして動作しますか？

いいえ、このアプリケーションはWebhookを使用するため、Discordボットトークンは不要です。
サーバーに常駐させる形式で動作します。

### Q3: 複数のDiscordサーバーに通知できますか？

はい。`config/config.json` の `webhooks` に、通知先を1つずつ加えてください。

### Q4: 配信終了通知にも対応していますか？

現在の実装では配信開始通知のみです。以前の設定例にあった `include_end_notification` を `true` にしても通知は送られず、起動時に警告が出ます。`StreamChangeDetector` の `is_stream_ended` メソッドを活用することで実装可能です。

### Q5: API制限を気にせず使えますか？

デフォルトの5分間隔なら、17チャンネルまで無料枠（1日10,000クォータ）に収まります。
間隔を短くすると監視できる数は減ります。1分間隔では3チャンネルまでです（[間隔ごとの消費量](#間隔ごとの消費量)）。

### Q6: Windowsで動作しますか？

はい、Python 3.10以上がインストールされていれば動作します。

### Q7: Dockerコンテナで動作させられますか？

可能です。Dockerfileは現在含まれていませんが、追加は簡単です。
コントリビューションをお待ちしています。

---

## 開発

### 開発環境のセットアップ

```bash
# 開発用依存関係をインストール
pip install -r requirements-dev.txt
```

### テストの実行

```bash
# ユニットテストを実行
pytest tests/unit/ -v

# 統合テスト（実際のYouTube APIを使用）
# 事前に config/.env に TEST_CHANNEL_ID を設定してください
pytest tests/integration/ -v -m integration

# カバレッジ付き
pytest tests/unit/ --cov=. --cov-report=html

# 特定のテストのみ
pytest tests/unit/test_entities.py
```

`config/.env` か環境変数に `YOUTUBE_API_KEY` があると、`pytest` だけでも統合テストが実際のYouTube APIを使います。使わずに全体を試すには、`pytest -m "not integration"` を実行します。

**統合テストの実行には環境変数が必要です:**

```env
# config/.env に追加
TEST_CHANNEL_ID=UCxxxxxxxxxxxxxxxxxxxxxx
TEST_CHANNEL_NAME=Test Channel Name
```

### コードフォーマット

```bash
# Black でフォーマット（変更したファイルだけ）
black 変更したファイル.py

# Flake8 でリント
flake8 .

# mypy で型チェック
mypy .
```

### ディレクトリ構造の確認

```bash
# プロジェクト構造を確認（tree コマンド）
tree -I "__pycache__|*.pyc|venv|env"
```

---

## コントリビューション

コントリビューションを歓迎します。

プルリクエストを送る前に、以下を確認してください:

1. テストが全て通ること（`pytest`）
2. `flake8 . --select=E9,F63,F7,F82` と `mypy .` でエラーが出ないこと

`black` は既存のコードにも指摘が残っているため、必須ではありません。

詳細は [CONTRIBUTING.md](CONTRIBUTING.md) を参照してください。

### 貢献方法

1. このリポジトリをフォーク
2. フィーチャーブランチを作成 (`git checkout -b feature/amazing-feature`)
3. 変更をコミット (`git commit -m 'feat: add some amazing feature'`)
4. ブランチにプッシュ (`git push origin feature/amazing-feature`)
5. プルリクエストを作成

---

## ライセンス

このプロジェクトはMITライセンスの下で公開されています。
詳細は [LICENSE](LICENSE) ファイルを参照してください。

---

## 謝辞

- [Clean Architecture](https://blog.cleancoder.com/uncle-bob/2012/08/13/the-clean-architecture.html) by Robert C. Martin
- [YouTube Data API v3](https://developers.google.com/youtube/v3)
- [Discord Webhooks](https://discord.com/developers/docs/resources/webhook)

---

## サポート

問題が発生した場合は、[Issue](https://github.com/qua121/live_notion_discord/issues) を作成してください。

---

**Made with QUA for VTuber fans and stream communities**