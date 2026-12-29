"""実行中にできるファイルが、公開リポジトリに入らないことのテスト"""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

pytestmark = pytest.mark.skipif(
    shutil.which("git") is None or not (ROOT / ".git").exists(), reason="Gitの作業フォルダーではない"
)


@pytest.mark.parametrize(
    "path",
    [
        "config/.env",
        "config/config.json",
        "data/state.json",
        "data/state.json.tmp",
        "data/state.json.broken",
        "logs/monitor.log",
        "logs/monitor.log.1",
    ],
)
def test_runtime_files_are_ignored(path):
    result = subprocess.run(["git", "check-ignore", "-q", path], cwd=ROOT)
    assert result.returncode == 0
