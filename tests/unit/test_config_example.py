"""設定の見本（config.json.example と README）がそのまま使えることを確かめるテスト"""

import json
import re
from pathlib import Path

from config.settings import Settings

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "config" / "config.json.example"

CHANNEL_ID = "UC1234567890123456789012"
WEBHOOK_URL = "https://discord.com/api/webhooks/1/dummy"


def test_example_loads_after_replacing_placeholders(tmp_path, monkeypatch):
    """見本の仮の値を置き換えるだけで、設定として読み込める"""
    text = EXAMPLE.read_text(encoding="utf-8")
    for placeholder, value in [
        ("UCxxxxxxxxxxxxxxxxxxxxxx", CHANNEL_ID),
        ("https://discord.com/api/webhooks/YOUR_WEBHOOK_ID/YOUR_WEBHOOK_TOKEN", WEBHOOK_URL),
    ]:
        assert placeholder in text
        text = text.replace(placeholder, value)
    config_file = tmp_path / "config.json"
    config_file.write_text(text, encoding="utf-8")

    monkeypatch.setenv("YOUTUBE_API_KEY", "dummy-key")
    monkeypatch.setenv("DISCORD_WEBHOOK_URL", "https://discord.com/api/webhooks/2/dummy")
    settings = Settings.load(str(config_file))

    assert [(str(c.id), [w.url for w in c.webhooks]) for c in settings.channels] == [
        (CHANNEL_ID, [WEBHOOK_URL])
    ]


def test_readme_json_examples_are_valid():
    """README の JSON の例は、貼り付けてそのまま読める"""
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    examples = re.findall(r"```json\n(.*?)```", readme, re.DOTALL)
    assert examples
    for example in examples:
        json.loads(example)
