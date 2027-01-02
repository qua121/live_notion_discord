# Changelog

このファイルは、プロジェクトの注目すべきすべての変更を記録します。

フォーマットは [Keep a Changelog](https://keepachangelog.com/ja/1.0.0/) に基づいており、
このプロジェクトは [セマンティックバージョニング](https://semver.org/lang/ja/) に準拠しています。

## [Unreleased]

### Added
- `notification.color` に `"#FF0000"` のようなカラーコードを書けるように変更。これまでの整数も使えます
- 起動する前に設定を確かめる `python main.py --check` を追加。監視する内容とAPIの消費の見込みを表示し、通信も通知もしません
- 設定した通知先に、メンションなしのテストのメッセージを送る `python main.py --test-notice` を追加。送る前に確認します
- @ハンドルやURLからチャンネルIDを調べる `python main.py --find-channel "@ハンドル"` を追加。調べられないときは、理由と直し方を日本語で表示します

### Removed
- `test_notification.py` は何も送らず、案内だけを表示するように変更。`@everyone` 付きで送っていたため、代わりに `python main.py --test-notice` を使ってください

### Changed
- **⚠️ `check_interval` の設定が効くようになりました**。これまでは値に関係なく5分間隔でした。`60` を設定している場合、更新後は1分間隔になり、YouTube APIの消費が5倍になります。今までと同じ動きにするには `300` に変えてください
- `check_interval` を省略したときの値を60から300に変更し、60未満や整数以外の値は起動時のエラーに変更
- YouTube APIの1日の消費量が無料枠を超える見込みの設定では、起動時に警告を表示
- 未対応の `include_end_notification` を設定例から削除し、`true` にすると警告を表示
- 設定の間違いを起動時に「設定エラー」として示すように変更。`notification.color`（カラーコードか、0から16777215までの整数）、`notification.show_thumbnail`（trueかfalse）、`log_level` に使えない値があると起動しません
- `mention` が文字列でない設定と、`YOUTUBE_API_KEY` が見本のままの設定を、起動時のエラーに変更。これまでは起動しても通知できませんでした
- 知らないオプションを付けて起動するとエラーになるように変更
- 環境変数 `DISCORD_WEBHOOK_URL` は、使う設定のときだけ必須に変更
- `canary.discord.com` と `ptb.discord.com` のWebhook URLに対応

### Fixed
- 複数のWebhookの一部だけ失敗したとき、失敗した通知先だけに次のチェックで送り直すように修正。これまでは二度と届きませんでした。削除されたWebhookなどに3回拒否されたら、その配信の通知はあきらめます。送ったあとに応答がないときは、届いた可能性があるので送り直しません
- 配信中の動画が、APIの応答から一時的に抜けても、もう一度通知しないように修正
- 調べる動画を最新20件から50件に増やし、通知済みの配信は50件より後ろに下がっても追い続けるように修正。1回のチェックの消費は2 unitsのままです
- YouTube APIの割り当てを使い切ったあと、割り当てが戻る太平洋時間の0時（日本時間の夏は16時、冬は17時）の5分後に再開するように修正。これまでは18時まで待っていました
- 割り当ての回復を待つ間も、Ctrl+C を押すと数秒で終わるように修正。これまでは最大60秒かかりました
- `high` サイズのサムネイルがない配信も、別のサイズか画像なしで通知するように修正
- Discordの送信の制限（429）で待つ時間が5秒以内なら、その場で1回送り直すように修正
- `notification.show_thumbnail` を `false` にすると、通知にサムネイル画像を付けないように修正
- `data/state.json` の保存中に止まっても、前の状態を失わないように修正。失うと、配信中の開始通知がもう一度送られていました
- `config/config.json` と `config/.env` が「BOM付きのUTF-8」で保存されていても読めるように修正。Windowsのメモ帳などで付くことがあり、`config.json` は起動時のエラーになっていました
- `config/config.json` の書き間違いを、行番号と直し方の例を付けて日本語で示すように修正
- 監視中にYouTubeやDiscordで失敗したときのログを、理由と直し方の分かる日本語の1行に変更。これまでは、つながらない間、チャンネルごとに長い英語のエラーが毎回出ていました。元のエラーは `log_level` が `DEBUG` のときに `logs/monitor.log` に残ります
- 起動時のエラーと設定の読み込みのログに、Webhook のURLが出ることがある問題を修正
- ログの書き込みに失敗したときにコンソールへ出る内容でも、APIキーとWebhookのトークンを伏せるように修正
- `data/state.json` が読めないときは、上書きする前に `data/state.json.broken` に控えを残すように修正

### 予定されている機能
- 英語版ドキュメント
- Dockerサポート
- 配信終了通知

---

## [1.0.0] - 2026-01-21

### Added

#### コアアーキテクチャ
- クリーンアーキテクチャに基づいた初期実装
- Domain層: エンティティと値オブジェクト
- Application層: ユースケースとアプリケーションサービス
- Infrastructure層: YouTube API、Discord Webhook、JSON状態管理
- Presentation層: CLIコントローラー

#### 機能
- YouTube配信の自動監視
- 複数チャンネルの同時監視
- Discord Webhookによるリッチな通知（Embed形式）
- 配信状態の永続化（重複通知防止）
- カスタマイズ可能な設定（チェック間隔、メンション、通知色）

#### ドキュメント
- 包括的なREADME
- アーキテクチャ図
- セットアップガイド
- トラブルシューティングセクション
- FAQ

#### テスト
- エンティティのユニットテスト
- StreamChangeDetectorのユニットテスト
- pytest設定

#### CI/CD
- GitHub Actionsワークフロー
- 自動テスト実行
- コードフォーマットチェック（Black）
- Lintチェック（Flake8）
- 型チェック（mypy）
- セキュリティスキャン（Safety）

#### OSS準備
- MIT License
- Code of Conduct
- Contributing Guide
- Security Policy
- Issue Templates（Bug Report, Feature Request）
- Pull Request Template

#### 設定管理
- 環境変数による秘密情報管理（.env）
- JSON設定ファイル（config.json）
- ログローテーション機能

### Dependencies
- requests >= 2.31.0
- google-api-python-client >= 2.100.0
- python-dotenv >= 1.0.0

### Development Dependencies
- pytest >= 7.4.0
- pytest-cov >= 4.1.0
- pytest-mock >= 3.11.1
- black >= 23.7.0
- flake8 >= 6.1.0
- mypy >= 1.5.0

---

## バージョニングルール

- **MAJOR**: 後方互換性のない変更
- **MINOR**: 後方互換性のある機能追加
- **PATCH**: 後方互換性のあるバグ修正

## カテゴリ

- `Added`: 新機能
- `Changed`: 既存機能の変更
- `Deprecated`: 今後削除予定の機能
- `Removed`: 削除された機能
- `Fixed`: バグ修正
- `Security`: セキュリティ関連の修正
