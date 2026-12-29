"""README のリポジトリ内リンクの先があることを確かめるテスト"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_relative_links_exist():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    links = re.findall(r"\]\((?!https?://|#)([^)]+)\)", readme)
    assert links
    assert [link for link in links if not (ROOT / link).exists()] == []


def test_repository_urls_point_to_this_repository():
    """見本の持ち主や、以前の名前のままだと、クローンも issue の報告もできない"""
    names = ["README.md", "CONTRIBUTING.md", "CHANGELOG.md", "pyproject.toml"]
    text = "\n".join((ROOT / name).read_text(encoding="utf-8") for name in names)
    urls = re.findall(r"github\.com/([\w-]+/[\w-]*(?:discord|bot)[\w-]*)", text)

    # YOUR_USERNAME は、フォークした人が自分の名前に置き換える所だけに使う
    assert set(urls) == {"qua121/live_notion_discord", "YOUR_USERNAME/live_notion_discord"}
    assert urls.count("YOUR_USERNAME/live_notion_discord") == 1
