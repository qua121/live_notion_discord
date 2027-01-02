"""python main.py --check と、コマンドの引数のテスト（通信なし）"""

import io
import json
import logging
import socket
import sys
from pathlib import Path

import pytest

import main as main_module

ROOT = Path(__file__).resolve().parents[2]
ID_1 = "UCaaaaaaaaaaaaaaaaaaaaaa"
ID_2 = "UCbbbbbbbbbbbbbbbbbbbbbb"
API_KEY = "DUMMY-api_key"
TOKEN = "DUMMY-webhook_token"
URL_1 = f"https://discord.com/api/webhooks/111/{TOKEN}"
URL_2 = f"https://discord.com/api/webhooks/222/{TOKEN}"


@pytest.fixture
def run(tmp_path, monkeypatch, capsys):
    """設定を一時フォルダーに置いてコマンドを動かし、(終了コード, 出力) を返す"""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("YOUTUBE_API_KEY", API_KEY)
    monkeypatch.delenv("DISCORD_WEBHOOK_URL", raising=False)

    def no_network(*args, **kwargs):
        raise AssertionError("通信しようとした")

    monkeypatch.setattr(socket, "socket", no_network)
    monkeypatch.setattr(socket, "getaddrinfo", no_network)
    # 引数の扱いを壊しても、テストから実際の監視は始めない
    monkeypatch.setattr(main_module, "MonitorController", no_network)
    monkeypatch.setattr(main_module, "setup_logging", no_network)
    config_file = tmp_path / "config" / "config.json"
    config_file.parent.mkdir()

    def _run(config=None, *options):
        if config is not None:
            config_file.write_text(json.dumps(config), encoding="utf-8")
        monkeypatch.setattr("sys.argv", ["main.py", *(options or ["--check"])])
        code: object
        try:
            code = main_module.main()
        except SystemExit as e:
            code = e.code
        captured = capsys.readouterr()
        # 何も書き込まず、秘密の値も出さない
        files = [p for p in tmp_path.rglob("*") if p.is_file()]
        assert files == ([config_file] if config_file.exists() else [])
        text = captured.out + captured.err
        for secret in (API_KEY, TOKEN):
            assert secret not in text
        return code, text

    return _run


def config_with(**values):
    return {
        "webhooks": [{"url": URL_1, "channels": [ID_1]}],
        "channels": [{"id": ID_1, "name": "配信者A"}],
        **values,
    }


def test_shows_what_will_happen(run):
    code, text = run(
        {
            "check_interval": 600,
            "webhooks": [
                {"url": URL_1, "mention": "@everyone", "channels": [ID_1, ID_2]},
                {"url": URL_2, "channels": [ID_1]},
            ],
            "channels": [{"id": ID_1, "name": "配信者A"}, {"id": ID_2, "name": "配信者B"}],
            "notification": {"color": "#00ff0a", "show_thumbnail": False},
        }
    )

    assert code == 0
    for line in [
        "監視するチャンネル: 2件",
        f"  - 配信者A ({ID_1}): 通知先 2件（@everyone、メンションなし）",
        f"  - 配信者B ({ID_2}): 通知先 1件（@everyone）",
        "チェック間隔: 600秒（10分）",
        "YouTube APIの消費: 1日に約576 units（無料枠 10,000 units の約6%）",
        "サムネイル画像: 付けない",
        "通知の色: #00FF0A",
    ]:
        assert line in text.splitlines()
    assert "注意" not in text


@pytest.mark.parametrize("interval, label", [(60, "60秒（1分）"), (90, "90秒")])
def test_interval_is_shown_in_minutes_when_exact(run, interval, label):
    _, text = run(config_with(check_interval=interval))
    assert f"チェック間隔: {label}" in text.splitlines()


@pytest.mark.parametrize(
    "config, message",
    [
        (
            config_with(
                check_interval=60,
                channels=[{"id": f"UC{i:022}", "webhooks": [{"url": URL_1}]} for i in range(3)]
                + [{"id": ID_1}],
            ),
            "無料枠の10,000 unitsを超える見込みです",
        ),
        (
            {"channels": [{"id": "UC" + "x" * 22, "webhooks": [{"url": URL_1}]}]},
            "チャンネルIDが見本のままです",
        ),
        (
            config_with(webhooks=[{"url": URL_1, "mention": "everyone", "channels": [ID_1]}]),
            "メンションとして働かない文字です: everyone",
        ),
    ],
)
def test_suspicious_settings_are_pointed_out(run, config, message):
    code, text = run(config)
    assert code == 0
    assert any(line.startswith("注意: ") and message in line for line in text.splitlines())


@pytest.mark.parametrize("mention", ["", None, "@here", "<@&123>", "<@123> 始まったよ"])
def test_usable_mentions_are_not_pointed_out(run, mention):
    _, text = run(config_with(webhooks=[{"url": URL_1, "mention": mention, "channels": [ID_1]}]))
    assert "注意" not in text


@pytest.mark.parametrize(
    "config, message",
    [
        (None, "設定ファイルが見つかりません"),
        (config_with(check_interval=1), "check_interval は 60 以上"),
        (config_with(webhooks=[{"url": URL_1}]), "Webhook: webhooks[0]"),
    ],
)
def test_settings_error_is_the_same_as_at_startup(run, config, message):
    code, text = run(config)
    assert code == 1
    assert "設定エラー: " in text
    assert message in text


def test_webhook_url_in_wrong_place_is_not_shown(run):
    code, text = run({"channels": [{"id": URL_1, "webhooks": [{"url": URL_1}]}]})
    assert code == 1
    assert "不正なチャンネルID形式" in text


def test_unused_webhook_is_pointed_out_without_url(run, caplog):
    webhooks = [{"url": URL_1, "channels": [ID_1]}, {"url": URL_2, "channels": []}]
    code, text = run(config_with(webhooks=webhooks))
    assert code == 0
    assert "Webhook 'webhooks[1]' は 監視対象チャンネルが設定されていません" in caplog.text
    assert "/webhooks/" not in caplog.text


@pytest.mark.parametrize(
    "config",
    [
        config_with(
            webhooks=[
                {"url": URL_1, "channels": [ID_1]},
                {"name": URL_2, "url": URL_2, "channels": []},
            ]
        ),
        {"channels": [{"id": ID_1, "name": URL_1}]},
    ],
)
def test_warning_before_logging_setup_does_not_show_token(run, monkeypatch, config):
    """ログの設定より先に出る警告でも、名前に貼られたURLのトークンを伏せる"""
    monkeypatch.setenv("DISCORD_WEBHOOK_URL", URL_1)
    monkeypatch.setattr(logging.lastResort, "formatter", None)
    with monkeypatch.context() as m:
        m.setattr(logging.getLogger(), "handlers", [])  # pytest のハンドラーを外す
        code, text = run(config)  # トークンが出ないことは run が確かめる
    assert code == 0
    assert "/***" in text


def test_webhook_url_in_channel_name_is_hidden_in_report(run):
    code, text = run(config_with(channels=[{"id": ID_1, "name": URL_1}]))
    assert code == 0
    assert "  - https://discord.com/api/webhooks/111/*** (" in text


def test_characters_the_output_cannot_show_do_not_stop_check(run, monkeypatch):
    """Windowsで出力をファイルに保存すると、文字コードは cp932 になり、絵文字を書けない"""
    stdout = io.TextIOWrapper(io.BytesIO(), encoding="cp932")
    with monkeypatch.context() as m:
        m.setattr(sys, "stdout", stdout)
        code, _ = run(config_with(channels=[{"id": ID_1, "name": "配信者🎤"}]))
    assert code == 0
    stdout.seek(0)
    assert "配信者? (" in stdout.read()


def test_sample_api_key_is_an_error(run, monkeypatch):
    example = (ROOT / "config" / ".env.example").read_text(encoding="utf-8")
    sample = example.split("YOUTUBE_API_KEY=")[1].splitlines()[0]
    monkeypatch.setenv("YOUTUBE_API_KEY", sample)
    code, text = run(config_with())
    assert code == 1
    assert "YOUTUBE_API_KEY が見本のままです" in text


def test_help_explains_options(run):
    code, text = run(None, "--help")
    assert code == 0
    assert "--check" in text


@pytest.mark.parametrize("option", ["--chekc", "--ch", "check"])
def test_unknown_option_fails(run, option):
    code, text = run(config_with(), option)
    assert code == 2
    assert option in text
