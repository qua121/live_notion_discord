"""python main.py --find-channel のテスト（通信は模擬の応答に差し替える）"""

import json
from unittest.mock import Mock
from urllib.parse import parse_qs, urlsplit

import httplib2
import pytest

import main as main_module

ID = "UCaaaaaaaaaaaaaaaaaaaaaa"
API_KEY = "DUMMY-api_key"
FOUND = {"items": [{"id": ID, "snippet": {"title": "配信者A"}}]}


@pytest.fixture
def run(tmp_path, monkeypatch, capsys):
    """answer を API の応答にして動かし、(終了コード, 出力, API に送った条件の一覧) を返す"""
    monkeypatch.chdir(tmp_path)  # config.json はまだない
    monkeypatch.setenv("YOUTUBE_API_KEY", API_KEY)
    # 引数の扱いを壊しても、テストから実際の監視は始めない
    monkeypatch.setattr(main_module, "MonitorController", Mock(side_effect=AssertionError))
    monkeypatch.setattr(main_module, "setup_logging", Mock(side_effect=AssertionError))

    def _run(text, answer=FOUND, status=200):
        queries = []

        def request(self, uri, *args, **kwargs):
            if isinstance(answer, Exception):
                raise answer
            assert urlsplit(uri).path == "/youtube/v3/channels"
            queries.append({k: v[0] for k, v in parse_qs(urlsplit(uri).query).items()})
            headers = {"status": status, "content-type": "application/json"}
            return (
                httplib2.Response(headers),
                (answer if isinstance(answer, str) else json.dumps(answer)).encode(),
            )

        monkeypatch.setattr(httplib2.Http, "request", request)
        monkeypatch.setattr("sys.argv", ["main.py", "--find-channel", text])
        code = main_module.main()
        captured = capsys.readouterr()
        assert API_KEY not in captured.out + captured.err
        assert list(tmp_path.rglob("*")) == []
        return code, captured.out, queries

    return _run


@pytest.mark.parametrize(
    "text, condition",
    [
        ("@name", {"forHandle": "@name"}),
        ("name.x-1", {"forHandle": "@name.x-1"}),  # PowerShell では、" がないと @ を渡せない
        (" ＠名前 ", {"forHandle": "@名前"}),
        ("https://www.youtube.com/@name/streams?si=x", {"forHandle": "@name"}),
        ("youtube.com/%40%E5%90%8D", {"forHandle": "@名"}),
        ("https://m.youtube.com/channel/" + ID + "?si=x", {"id": ID}),
        (ID, {"id": ID}),
    ],
)
def test_shows_id_with_one_call(run, text, condition):
    code, output, queries = run(text)
    assert code == 0
    assert "配信者A" in output
    assert ID in output
    assert len(queries) == 1
    assert {k: v for k, v in queries[0].items() if k in ("forHandle", "id")} == condition


@pytest.mark.parametrize("answer", [{}, {"items": []}])
def test_unknown_channel(run, answer):
    code, output, _ = run("@nobody", answer)
    assert code == 1
    assert "見つかりませんでした" in output


@pytest.mark.parametrize(
    "text", ["", "@", "a b", "https://youtu.be/abc", "https://www.youtube.com/watch?v=abc"]
)
def test_other_text_is_rejected_without_call(run, text):
    code, output, queries = run(text)
    assert code == 1
    assert "@ハンドルか、チャンネルのURL" in output
    assert queries == []


@pytest.mark.parametrize(
    "answer, status, message",
    [
        (
            {"error": {"message": "x", "errors": [{"reason": "quotaExceeded"}]}},
            403,
            "1日の割り当てを使い切りました",
        ),
        (OSError("x"), 0, "YouTubeにつながりません"),
        ("<html>login</html>", 200, "想定外の応答"),
    ],
)
def test_api_failure_is_explained_without_key(run, caplog, answer, status, message):
    code, output, _ = run("@name", answer, status)
    assert code == 1
    assert "YouTubeで調べられませんでした" in output
    assert message in output
    assert "HttpError" not in output
    assert caplog.messages == []  # ライブラリの英語の警告も出さない


@pytest.mark.parametrize("path", ["c/Name", "user/Name", "user/Name/videos"])
def test_old_url_forms_are_explained_without_call(run, path):
    code, output, queries = run(f"https://www.youtube.com/{path}")
    assert code == 1
    assert "/c/ や /user/ のURLからは調べられません" in output
    assert queries == []


def test_api_key_is_required(run, monkeypatch):
    monkeypatch.setenv("YOUTUBE_API_KEY", "")
    code, output, queries = run("@name")
    assert code == 1
    assert "YOUTUBE_API_KEY が設定されていません" in output
    assert queries == []


@pytest.mark.parametrize("value", ["@name", "https://www.youtube.com/@name"])
def test_handle_in_settings_is_explained(tmp_path, monkeypatch, capsys, value):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("YOUTUBE_API_KEY", API_KEY)
    monkeypatch.setenv("DISCORD_WEBHOOK_URL", "https://discord.com/api/webhooks/1/dummy")
    (tmp_path / "config").mkdir()
    config = {"channels": [{"id": value}]}
    (tmp_path / "config" / "config.json").write_text(json.dumps(config), encoding="utf-8")
    monkeypatch.setattr("sys.argv", ["main.py", "--check"])

    assert main_module.main() == 1
    output = capsys.readouterr().out
    assert "不正なチャンネルID形式" in output
    assert "--find-channel" in output
