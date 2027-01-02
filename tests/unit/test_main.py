"""main.py の組み立てと終了コードのテスト（通信なし）"""

import json
from unittest.mock import patch

import pytest

import main as main_module

CHANNEL = "UCaaaaaaaaaaaaaaaaaaaaaa"


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    """設定ファイルを置いた一時フォルダーで動かす。実際のキーと Webhook は使わない"""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sys.argv", ["main.py"])
    monkeypatch.setenv("YOUTUBE_API_KEY", "dummy-key")
    monkeypatch.setenv("DISCORD_WEBHOOK_URL", "https://discord.com/api/webhooks/1/a")
    (tmp_path / "config").mkdir()
    config = {
        "check_interval": 600,
        "channels": [{"id": CHANNEL, "name": "テスト"}],
        "notification": {"color": 123, "show_thumbnail": False},
    }
    (tmp_path / "config" / "config.json").write_text(json.dumps(config), encoding="utf-8")
    with patch.object(main_module, "setup_logging"), patch(
        "infrastructure.youtube.youtube_stream_repository.build"
    ):
        yield tmp_path


def test_settings_reach_each_part(workspace):
    with patch.object(main_module, "MonitorController") as controller, patch.object(
        main_module, "DiscordNotificationGateway"
    ) as gateway:
        assert main_module.main() == 0

    assert controller.call_args.kwargs["check_interval"] == 600
    assert [str(c.id) for c in controller.call_args.kwargs["channels"]] == [CHANNEL]
    gateway.assert_called_once_with(color=123, show_thumbnail=False)
    controller.return_value.start.assert_called_once_with()


def test_invalid_settings_exit_with_error(workspace, capsys):
    (workspace / "config" / "config.json").unlink()

    assert main_module.main() == 1
    assert "設定エラー" in capsys.readouterr().out


@pytest.mark.parametrize("error, code", [(KeyboardInterrupt(), 0), (RuntimeError("x"), 1)])
def test_exit_code_when_monitoring_stops(workspace, error, code):
    with patch.object(main_module, "MonitorController") as controller:
        controller.return_value.start.side_effect = error
        assert main_module.main() == code
