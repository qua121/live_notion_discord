# 引き継ぎメモ(Claude 向け)

YouTube の配信開始を調べ、Discord の Webhook に通知する常駐プログラム。名前に notion とあるが、Notion とは連携していない。開発者は1人(くあ)で、返答や文書は日本語。使い方と設計は README.md にある。ここには、ほかの文書だけでは分からないことを書く。

## 始める前に
進み具合はこの文書に書かない。GitHub の開いている PR と issue が最新の状態。先に PR を見る。

- PR #1(動きを変えない整理と、テスト31件の追加)が開いていれば、マージするかをくあに確かめてから直し始める。`config/settings.py`、`presentation/cli/monitor_controller.py`、`infrastructure/youtube/youtube_stream_repository.py` を大きく変えるため、順番を間違えると競合する。
- issue の行番号は main のコミット `164645f` のもの。PR #1 のマージ後はずれる。

## 動かし方
Python 3.10 以上。

```bash
pip install -r requirements.txt -r requirements-dev.txt
python -m pytest                          # キーは不要。統合テスト6件は API キーがないとスキップされる
flake8 . --select=E9,F63,F7,F82           # CI で必ず通す検査
python main.py                            # 実際に通知が送られる。config/.env と config/config.json が必要
```

- `config/config.json.example` には `//` のコメントがあり、コピーしただけでは起動できない(#2)。コメントを消して使う。
- `test_notification.py` は自動テストではない。実行すると、設定した Webhook に `@everyone` 付きの通知を実際に送る。確認のために実行しない。
- `check_interval` を変えても、間隔は5分のまま(#5)。README の「1分間隔」は今の動きと違う。
- CI は main への push と PR で動く。Windows、macOS、Linux と Python 3.10〜3.12 の組み合わせ。

## 処理の流れ
`main.py` が部品を組み立てる → `MonitorController` が5分ごとに呼ぶ → `MonitorStreamsUseCase` が YouTube を調べる → `StreamChangeDetector` が前回との違いを判定 → Discord に通知し、`data/state.json` に保存する。

設定には新旧の形式がある。上位の `webhooks` に書くのが新しい形式で、`channels[].mention` などの古い形式も読めるようにしてある。経緯は WEBHOOK_CENTRIC_IMPLEMENTATION.md。

## 次にすることの案
1. PR #1 の扱いを決める
2. 起動できない問題: #2 設定の見本、#7 省略できるはずの項目、#4 `pip install .`
3. 通知の正しさ: #10 二重の開始通知
4. 設定が効かない問題: #5 間隔、#6 使われていない項目。間隔を設定どおりにするか、5分固定にして設定を消すかを、先にくあに聞く。短くするなら API の割り当ても計算し直す
5. 残り: #3 統合テスト、#8 エラー文、#9 README のリンク切れ

## 守ること
- 依存の向きは外側から domain へ。use case は抽象(`domain/repositories/`)だけを知る。
- テストで実際の YouTube と Discord に通信しない。
- 公開リポジトリなので、API キー、Webhook の URL、メールアドレス、パソコンのユーザー名を含むパスを、コード、コミット、issue、PR に書かない。ログや設定ファイルも貼らない。コミットの作者は GitHub の noreply アドレスにする。
- 追加の費用はかけない。くあのパソコンやアカウントを使うときは、先に聞く。
- main へのマージ、リリース、公開設定の変更は、くあが決める。

## まだ確かめていないこと
実際の YouTube と Discord を使った動作。くあがこのプログラムを今も動かしているか、どこで動かしているか。
