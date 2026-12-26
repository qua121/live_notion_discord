"""README のリポジトリ内リンクの先があることを確かめるテスト"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_relative_links_exist():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    links = re.findall(r"\]\((?!https?://|#)([^)]+)\)", readme)
    assert links
    assert [link for link in links if not (ROOT / link).exists()] == []
