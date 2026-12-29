"""状態ファイルの読み書きのテスト。

状態を失うと、配信中のチャンネルの開始通知がもう一度送られる。
"""

import json
from datetime import datetime
from unittest.mock import patch

import pytest

from application.dto.stream_state_dto import StreamStateDto
from domain.value_objects.channel_id import ChannelId
from infrastructure.persistence.json_state_repository import (
    JsonStateRepository,
    StateRepositoryError,
)

CHANNEL_A = ChannelId("UCaaaaaaaaaaaaaaaaaaaaaa")
CHANNEL_B = ChannelId("UCbbbbbbbbbbbbbbbbbbbbbb")


def make_state(video_id: str) -> StreamStateDto:
    return StreamStateDto(
        is_live=True,
        notified_video_ids=[video_id],
        last_checked=datetime(2026, 1, 1),
        last_notified=datetime(2026, 1, 1),
    )


@pytest.fixture
def path(tmp_path):
    return tmp_path / "data" / "state.json"


def backup_of(path):
    return path.with_name("state.json.broken")


def test_saved_state_is_restored_after_restart(path):
    JsonStateRepository(str(path)).save_state(CHANNEL_A, make_state("a"))

    assert JsonStateRepository(str(path)).get_state(CHANNEL_A) == make_state("a")


def test_failed_save_keeps_previous_file(path):
    """書き込みの途中で止まっても、前の状態ファイルが残る"""
    repository = JsonStateRepository(str(path))
    repository.save_state(CHANNEL_A, make_state("a"))

    def write_half(data, file, **kwargs):
        file.write('{"UCaaaa')
        raise OSError("disk full")

    with patch.object(json, "dump", side_effect=write_half):
        with pytest.raises(StateRepositoryError):
            repository.save_state(CHANNEL_B, make_state("b"))

    assert JsonStateRepository(str(path)).get_state(CHANNEL_A) == make_state("a")
    assert [p.name for p in path.parent.iterdir()] == ["state.json"]


def test_one_broken_entry_does_not_discard_other_channels(path):
    JsonStateRepository(str(path)).save_state(CHANNEL_A, make_state("a"))
    data = json.loads(path.read_text(encoding="utf-8"))
    data[str(CHANNEL_B)] = {"is_live": True}
    content = json.dumps(data)
    path.write_text(content, encoding="utf-8")

    repository = JsonStateRepository(str(path))

    assert repository.get_state(CHANNEL_A) == make_state("a")
    assert repository.get_state(CHANNEL_B) is None
    assert backup_of(path).read_text(encoding="utf-8") == content


@pytest.mark.parametrize("content", ["", '{"UCaaaa', "[]", "null"])
def test_unreadable_file_starts_empty_and_can_save(path, content):
    path.parent.mkdir()
    path.write_text(content, encoding="utf-8")

    repository = JsonStateRepository(str(path))
    assert repository.get_state(CHANNEL_A) is None

    repository.save_state(CHANNEL_A, make_state("a"))
    assert JsonStateRepository(str(path)).get_state(CHANNEL_A) == make_state("a")
    assert backup_of(path).read_text(encoding="utf-8") == content


def test_only_latest_broken_file_is_kept(path):
    path.parent.mkdir()
    for content in ("{1", "{2"):
        path.write_text(content, encoding="utf-8")
        JsonStateRepository(str(path))

    assert backup_of(path).read_text(encoding="utf-8") == "{2"
    assert sorted(p.name for p in path.parent.iterdir()) == ["state.json", "state.json.broken"]


def test_healthy_file_leaves_no_backup(path):
    JsonStateRepository(str(path)).save_state(CHANNEL_A, make_state("a"))
    JsonStateRepository(str(path)).save_state(CHANNEL_A, make_state("b"))

    assert not backup_of(path).exists()


def test_starts_even_if_backup_fails(path, caplog):
    path.parent.mkdir()
    path.write_text("{", encoding="utf-8")

    with patch("shutil.copyfile", side_effect=OSError("disk full")):
        repository = JsonStateRepository(str(path))

    assert repository.get_state(CHANNEL_A) is None
    assert "控えを残せませんでした" in caplog.text
