"""@ハンドルやURLから、YouTubeのチャンネルを探す"""

import re
from typing import Dict, Optional, Tuple
from urllib.parse import unquote

from googleapiclient.discovery import build

from domain.value_objects.channel_id import ChannelId
from infrastructure.youtube.error_messages import require_api_response

_CHANNEL_URL_PATTERN = re.compile(
    r"(?:https?://)?(?:(?:www|m|music)\.)?youtube\.com/(?:channel/)?((?:@|%40|UC)[^\s/?#]+)"
)
_OLD_URL_PATTERN = re.compile(r"(?:https?://)?(?:(?:www|m|music)\.)?youtube\.com/(?:c|user)/")
# 使える文字は言語ごとに違うので、細かくは調べず YouTube に任せる
_HANDLE_PATTERN = re.compile(r"@?([^\s/?#@]+)")


def find_channel(api_key: str, text: str) -> Optional[Tuple[str, str]]:
    """
    チャンネルを探す（channels.list を1回、1 unit）

    Args:
        api_key: YouTube Data API v3のAPIキー
        text: @ハンドル（@は省略可）、チャンネルのURL、チャンネルID

    Returns:
        チャンネルIDと名前。見つからなければNone

    Raises:
        ValueError: text がどの形でもない場合
    """
    condition = _parse(text)
    youtube = build("youtube", "v3", developerKey=api_key)
    response = require_api_response(youtube.channels().list(part="snippet", **condition).execute())
    items = response.get("items")
    return (items[0]["id"], items[0]["snippet"]["title"]) if items else None


def _parse(text: str) -> Dict[str, str]:
    """channels.list に渡す条件にする"""
    text = text.strip().replace("＠", "@")  # 日本語入力のままでも使えるようにする
    if _OLD_URL_PATTERN.match(text):
        raise ValueError(
            "/c/ や /user/ のURLからは調べられません。"
            "ブラウザでそのページを開き、表示される @ハンドルを指定してください"
        )
    url = _CHANNEL_URL_PATTERN.match(text)
    if url:
        text = unquote(url[1])
    if ChannelId.PATTERN.fullmatch(text):
        return {"id": text}
    handle = _HANDLE_PATTERN.fullmatch(text)
    if not handle:
        raise ValueError(
            "@ハンドルか、チャンネルのURL（https://www.youtube.com/@ハンドル など）を"
            "指定してください"
        )
    return {"forHandle": f"@{handle[1]}"}
