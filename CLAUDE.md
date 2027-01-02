# 引き継ぎメモ(Claude 向け)

YouTube の配信開始を調べ、Discord の Webhook に通知する常駐プログラム。名前に notion とあるが、Notion とは連携していない。開発者は1人(くあ)で、返答や文書は日本語。使い方と設計は README.md にある。ここには、ほかの文書だけでは分からないことを書く。

## 始める前に
進み具合はこの文書に書かない。GitHub の開いている PR と issue が最新の状態。先に PR を見る。

- issue の行番号は、書いた時点のコミットのもの。今のコードとはずれていることがある。

## 動かし方
Python 3.10 以上。

```bash
pip install -r requirements.txt -r requirements-dev.txt
python -m pytest -m "not integration"     # キーは不要。-m を付けないと、環境変数か config/.env に YOUTUBE_API_KEY があるとき、統合テストが実際の YouTube に通信する
flake8 . --select=E9,F63,F7,F82           # CI で必ず通す検査
mypy .                                    # これも CI で必ず通す
python main.py --check                    # 設定を読んで内容を表示する。通信も通知もしない
python main.py                            # 実際に通知が送られる。config/.env と config/config.json が必要
```

- 設定は `config/config.json.example` をコピーして作る。JSON なのでコメントは書けない。
- `python main.py --find-channel` は、実際の YouTube API を1 unit 使う。設定に @ハンドルを書けるようにはしない。ハンドルは変えられるので別人のものになりうるし、起動のたびに通信が要ると、つながらないときに監視を始められない。
- `python main.py --test-notice` は、確認の入力のあと、設定した Webhook にテストのメッセージ(メンションなし)を実際に送る。くあに確かめずに実行しない。
- `tests/integration/test_youtube_stream_repository_mocked.py` は、統合テストと同じ内容をモックの API で動かす。`Channel` などの引数を変えたら、ここで気づける。
- CI は main への push と PR で動く。Windows、macOS、Linux と Python 3.10〜3.13 の組み合わせ。mypy と pip-audit(依存の脆弱性)も、エラーがあれば失敗する。

## 処理の流れ
`main.py` が部品を組み立てる → `MonitorController` が `check_interval` 秒(既定は300)ごとに呼ぶ → `MonitorStreamsUseCase` が YouTube を調べる → `StreamChangeDetector` が未通知の配信かを判定 → Discord に通知し、`data/state.json` に保存する。

- `data/state.json` には、チャンネルごとに通知済みの動画 ID の一覧を保存する。API エラーの回は状態を変えない。変えると、続いている配信を再び通知してしまう。
- 1つの通知先にでも届いた動画は、通知済みとして `notified_video_ids` に入れる。届いていない通知先は `webhook_failures` に Webhook の ID と、404 などで拒否された回数だけを保存する(トークンは保存しない)。YouTube の応答から抜けた動画は、終わったとは限らないので残す(10件まで)。項目を足すときは、以前の版が読んでも動くように、今ある項目の名前と意味を変えない。
- API の消費は、1チャンネルの1回のチェックで 2 units。無料枠は1日 10,000 units。どちらの API も1回に50件まで取れるので、件数を増やさずに調べる動画を選ぶ。呼び出しを増やすときは、`monitor_controller.py` の `UNITS_PER_CHECK` と README の表も直す。
- YouTube のエラーの説明は `infrastructure/youtube/error_messages.py` にまとめる。use case は説明が同じ失敗を1行にまとめるので、説明にチャンネル名を入れない。
- 上位の `webhooks` がある設定で通知先のないチャンネルは、起動時のエラーにする。書き忘れで意図しない `@everyone` を送らないため。

設定には新旧の形式がある。上位の `webhooks` に書くのが新しい形式で、`channels[].mention` などの古い形式も読めるようにしてある。設計の判断は WEBHOOK_CENTRIC_IMPLEMENTATION.md。

## 次にすることの案
開いている issue を先に見る。issue になっていないものは次のとおり。

- 配信終了の通知は未対応。加えるなら新しい機能なので、先にくあに確かめる
- バージョンの表記が、`pyproject.toml` と CHANGELOG は 1.0.0、README は v1.2.0 で合っていない。リリースするときにくあに確かめる
- 設定の読み込み中に出る警告は、ログの設定より先に出るため `logs/monitor.log` に残らない

## 守ること
- 直すときは、先に失敗するテストを書き、失敗するのを確かめてから直す(テスト駆動)。画面の見た目など、テストにしにくいものは、確かめ方を PR に書く。
- 依存の向きは外側から domain へ。use case は抽象(`domain/repositories/`)だけを知る。
- テストで実際の YouTube と Discord に通信しない。
- 公開リポジトリなので、API キー、Webhook の URL、メールアドレス、パソコンのユーザー名を含むパスを、コード、コミット、issue、PR に書かない。ログや設定ファイルも貼らない。コミットの作者は GitHub の noreply アドレスにする。
- 追加の費用はかけない。くあのパソコンやアカウントを使うときは、先に聞く。
- 小さな修正は、マージまで Claude の判断で進めてよい。リリース、公開設定の変更、削除、後戻りできない変更や大きな仕様変更は、先にくあに確かめる。

## まだ確かめていないこと
実際の YouTube と Discord を使った動作。くあがこのプログラムを今も動かしているか、どこで動かしているか。
