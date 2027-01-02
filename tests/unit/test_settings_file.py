"""設定ファイルの保存形式と、JSONの書き間違いを確かめるテスト"""

import json

import pytest

from config.settings import Settings

CHANNEL_ID = "UC" + "x" * 22
URL = "https://discord.com/api/webhooks/123/SecretToken"
CONFIG = json.dumps(
    {"channels": [{"id": CHANNEL_ID, "name": "配信者A", "webhooks": [{"url": URL}]}]},
    ensure_ascii=False,
    indent=2,
)
BOM = b"\xef\xbb\xbf"


@pytest.fixture
def write(tmp_path, monkeypatch):
    """config.json と .env の中身（バイト列）を書き、読み込みに使うフォルダーにする"""
    # 元からない変数も、読み込んだあとで消えるように、いったん設定してから消す
    for name in ("YOUTUBE_API_KEY", "DISCORD_WEBHOOK_URL"):
        monkeypatch.setenv(name, "")
        monkeypatch.delenv(name)
    (tmp_path / "config").mkdir()
    monkeypatch.chdir(tmp_path)

    def _write(config=CONFIG.encode(), env=b"YOUTUBE_API_KEY=dummy\n"):
        (tmp_path / "config" / "config.json").write_bytes(config)
        (tmp_path / "config" / ".env").write_bytes(env)

    return _write


def test_files_saved_with_bom_are_read(write):
    """Windowsのメモ帳などは、ファイルの先頭に目に見えない印（BOM）を付けることがある"""
    write(BOM + CONFIG.encode(), BOM + b"YOUTUBE_API_KEY=dummy\n")

    settings = Settings.load()

    assert settings.youtube_api_key == "dummy"
    assert settings.channels[0].name == "配信者A"


@pytest.mark.parametrize(
    "config, line",
    [
        ('{\n  // コメント\n  "channels": []\n}', 2),
        ('{\n  "log_level": "INFO"\n  "channels": []\n}', 3),
        (CONFIG[:-1], CONFIG.count("\n") + 1),
        ("", 1),
    ],
)
def test_json_mistake_is_shown_with_its_line(write, config, line):
    write(config.encode())

    with pytest.raises(ValueError, match=f"config/config.json の{line}行目.*書き間違い") as error:
        Settings.load()

    assert "SecretToken" not in str(error.value)


@pytest.mark.parametrize("name", ["config/config.json", "config/.env"])
def test_file_not_saved_in_utf8_is_named(write, name):
    if name == "config/.env":
        write(env="# 鍵\nYOUTUBE_API_KEY=dummy\n".encode("cp932"))
    else:
        write(config=CONFIG.encode("cp932"))

    with pytest.raises(ValueError, match=f"{name} .*UTF-8"):
        Settings.load()
