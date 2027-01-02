"""python main.py --test-notice のテスト（Discordには送らない）"""

import json
from unittest.mock import Mock

import pytest
import requests

import main as main_module

ID_1 = "UCaaaaaaaaaaaaaaaaaaaaaa"
ID_2 = "UCbbbbbbbbbbbbbbbbbbbbbb"
TOKEN = "DUMMY-webhook_token"
URL_1 = f"https://discord.com/api/webhooks/111/{TOKEN}"
URL_2 = f"https://discord.com/api/webhooks/222/{TOKEN}"
CONFIG = {
    "webhooks": [
        {"url": URL_1, "mention": "@everyone", "channels": [ID_1, ID_2]},
        {"url": URL_2, "mention": "<@&1>", "channels": [ID_1]},
    ],
    "channels": [{"id": ID_1, "name": "配信者@everyone"}, {"id": ID_2, "name": "配信者B"}],
    "notification": {"color": "#00000A"},
}


@pytest.fixture
def post(monkeypatch):
    """requests.post の代わり"""
    post = Mock(return_value=Mock(status_code=204, text=""))
    monkeypatch.setattr("requests.post", post)
    return post


@pytest.fixture
def run(tmp_path, monkeypatch, capsys, post):
    """answer を入力してコマンドを動かし、(終了コード, 出力) を返す"""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("YOUTUBE_API_KEY", "dummy-key")
    config_file = tmp_path / "config" / "config.json"
    config_file.parent.mkdir()
    # 引数の扱いを壊しても、テストから実際の監視は始めない
    monkeypatch.setattr(main_module, "MonitorController", Mock(side_effect=AssertionError))
    monkeypatch.setattr(main_module, "setup_logging", Mock(side_effect=AssertionError))

    def _run(answer, config=CONFIG, option="--test-notice"):
        config_file.write_text(json.dumps(config), encoding="utf-8")
        monkeypatch.setattr("sys.argv", ["main.py", *option.split()])
        monkeypatch.setattr("builtins.input", Mock(side_effect=[answer]))
        try:
            code = main_module.main()
        except SystemExit as e:
            return e.code, capsys.readouterr().err
        captured = capsys.readouterr()
        assert TOKEN not in captured.out + captured.err
        assert [p for p in tmp_path.rglob("*") if p.is_file()] == [config_file]
        return code, captured.out

    return _run


def test_sends_once_to_each_webhook_without_mention(run, post):
    code, text = run("yes")

    assert code == 0
    assert [call.args[0] for call in post.call_args_list] == [URL_1, URL_2]
    for call in post.call_args_list:
        payload = call.kwargs["json"]
        # 本文にメンションを入れず、Discordにもメンションを働かせないよう指定する
        assert payload["allowed_mentions"] == {"parse": []}
        assert "@" not in payload["content"]
        assert "テスト" in payload["content"]
        assert payload["embeds"][0]["color"] == 10
        assert "image" not in payload["embeds"][0]
    assert "配信者B" in post.call_args_list[0].kwargs["json"]["embeds"][0]["description"]
    assert "配信者B" not in post.call_args_list[1].kwargs["json"]["embeds"][0]["description"]


@pytest.mark.parametrize("answer", ["", "y", "no", "はい", EOFError(), KeyboardInterrupt()])
def test_nothing_is_sent_without_confirmation(run, post, answer):
    code, text = run(answer)
    assert code == 1
    assert "送りませんでした" in text
    post.assert_not_called()


def test_same_url_is_sent_once_but_mistyped_token_is_also_tried(run, post):
    """同じIDでもトークンが違えば別に送る。まとめると、片方の書き間違いに気づけない"""
    webhooks = [
        {"url": URL_1, "channels": [ID_1, ID_2]},
        {"url": f"{URL_1}-typo", "channels": [ID_2]},
    ]
    post.side_effect = [Mock(status_code=204), Mock(status_code=401, text="Invalid Webhook Token")]
    code, text = run("yes", {**CONFIG, "webhooks": webhooks})
    assert [call.args[0] for call in post.call_args_list] == [URL_1, f"{URL_1}-typo"]
    assert code == 1
    assert "通知先1: 送りました" in text
    assert "status=401" in text


@pytest.mark.parametrize(
    "first, message",
    [
        (Mock(status_code=404, text="Unknown Webhook"), "status=404"),
        (requests.ConnectionError(f"url: /api/webhooks/111/{TOKEN}"), "Discordにつながりません"),
        (requests.ReadTimeout("x"), "届いているか見てください"),
    ],
)
def test_failure_is_reported_and_the_rest_is_sent(run, post, first, message):
    post.side_effect = [first, Mock(status_code=204)]
    code, text = run("yes")
    assert code == 1
    assert post.call_count == 2
    assert "通知先1: 届いたことを確かめられませんでした" in text
    assert message in text
    assert "通知先2: 送りました" in text


def test_interrupt_while_sending_stops_quietly(run, post):
    post.side_effect = KeyboardInterrupt
    code, text = run("yes")
    assert code == 1
    assert "中断しました" in text
    assert post.call_count == 1


def test_settings_error_sends_nothing(run, post):
    code, text = run("yes", {"channels": []})
    assert code == 1
    assert "設定エラー" in text
    post.assert_not_called()


def test_cannot_be_combined_with_check(run, post):
    code, _ = run("yes", option="--check --test-notice")
    assert code == 2
    post.assert_not_called()
