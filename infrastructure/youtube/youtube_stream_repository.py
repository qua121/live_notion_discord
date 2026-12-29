"""YouTube Data API v3を使用した配信情報取得実装

StreamRepositoryインターフェースの具象実装

コスト最適化版:
- search.list (100 units) → playlistItems.list (1 unit) + videos.list (1 unit)
- 合計コスト: 2 units/回（1/50に削減）
"""

from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple, TypeVar
import logging
import math
import time
from datetime import datetime, timedelta
import pytz
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from domain.entities.channel import Channel
from domain.entities.stream import Stream
from domain.repositories.stream_repository import LiveStreams, QuotaExceededError, StreamRepository
from domain.value_objects.stream_status import StreamStatus

logger = logging.getLogger(__name__)

PACIFIC = pytz.timezone("America/Los_Angeles")


class RepositoryError(Exception):
    """リポジトリエラー"""

    pass


T = TypeVar("T")


class YouTubeStreamRepository(StreamRepository):
    """YouTube APIを使用した配信情報取得の実装（コスト最適化版）"""

    # 1回に調べる動画の数。どちらのAPIも、1回（1 unit）で取得できるのは50件まで
    MAX_VIDEOS = 50

    # リトライ設定
    MAX_RETRIES = 3
    RETRY_BACKOFF_BASE = 2  # 秒
    NON_RETRYABLE_STATUSES = (400, 403, 404)

    # クォータが戻るのが少し遅れたときに、次の日まで待つのを防ぐ余裕
    QUOTA_RESET_MARGIN = timedelta(minutes=5)

    def __init__(self, api_key: str):
        """
        Args:
            api_key: YouTube Data API v3のAPIキー
        """
        self._youtube = build("youtube", "v3", developerKey=api_key)

    @classmethod
    def _calculate_wait_until_quota_reset(cls) -> int:
        """
        クォータが戻るまでの待機時間（秒）を計算

        クォータは太平洋時間の0時に戻る。日本時間では夏は16時、冬は17時。

        Returns:
            太平洋時間の次の0時に、余裕を足した時刻までの秒数
        """
        now = datetime.now(PACIFIC)
        # 0時を過ぎた直後にまだ戻っていなければ、同じ日の余裕の時刻まで待つ
        day = (now - cls.QUOTA_RESET_MARGIN).date() + timedelta(days=1)
        midnight = PACIFIC.localize(datetime(day.year, day.month, day.day))
        return math.ceil((midnight + cls.QUOTA_RESET_MARGIN - now).total_seconds())

    def _retry_on_error(self, func: Callable[[], T], operation_name: str) -> T:
        """
        エラー時に指数バックオフでリトライする

        Args:
            func: 実行する関数
            operation_name: 操作名（ログ用）

        Returns:
            関数の実行結果

        Raises:
            QuotaExceededError: クォータ超過エラーの場合
            RepositoryError: その他のエラーでリトライ回数を超えた場合
        """
        last_error: Optional[Exception] = None

        for attempt in range(self.MAX_RETRIES):
            try:
                return func()
            except Exception as e:
                if isinstance(e, HttpError):
                    self._raise_if_not_retryable(e, operation_name)
                    failure = "失敗"
                else:
                    failure = "で予期しないエラー"

                last_error = e
                wait_time = self.RETRY_BACKOFF_BASE**attempt
                logger.warning(
                    f"{operation_name} {failure} (試行 {attempt + 1}/{self.MAX_RETRIES}): {e}. "
                    f"{wait_time}秒後にリトライします..."
                )
                if attempt < self.MAX_RETRIES - 1:
                    time.sleep(wait_time)

        # 全リトライ失敗
        raise RepositoryError(
            f"{operation_name} が{self.MAX_RETRIES}回のリトライ後も失敗しました: {last_error}"
        ) from last_error

    def _raise_if_not_retryable(self, error: HttpError, operation_name: str) -> None:
        """
        リトライしても回復しないHTTPエラーなら例外を送出する（500番台などは何もしない）

        Raises:
            QuotaExceededError: クォータ超過エラーの場合
            RepositoryError: 400、403（権限エラーなど）、404の場合
        """
        if self._is_quota_exceeded(error):
            wait_seconds = self._calculate_wait_until_quota_reset()
            logger.error(
                f"YouTube APIクォータ超過を検出しました。割り当てが戻るまで待機します"
                f"（約{wait_seconds // 3600}時間{(wait_seconds % 3600) // 60}分）"
            )
            raise QuotaExceededError(
                f"クォータ超過。割り当てが戻るまで{wait_seconds}秒待機が必要です", wait_seconds
            )

        if error.resp.status in self.NON_RETRYABLE_STATUSES:
            raise RepositoryError(f"YouTube API エラー ({operation_name}): {error}") from error

    @staticmethod
    def _is_quota_exceeded(error: HttpError) -> bool:
        """クォータ超過による403エラーかどうか"""
        if error.resp.status != 403:
            return False
        # 本文に errors の一覧がないと、error_details は文字列になる
        error_details = getattr(error, "error_details", [])
        if not isinstance(error_details, list):
            return False
        return any(
            isinstance(detail, dict) and detail.get("reason") == "quotaExceeded"
            for detail in error_details
        )

    def _get_uploads_playlist_id(self, channel_id: str) -> str:
        """
        チャンネルIDからアップロードプレイリストIDを生成

        YouTubeの仕様: チャンネルID "UC..." → アップロードプレイリストID "UU..."
        (最初の'C'を'U'に置換)

        Args:
            channel_id: YouTubeチャンネルID

        Returns:
            アップロードプレイリストID
        """
        if channel_id.startswith("UC"):
            return "UU" + channel_id[2:]
        else:
            # 非標準的なチャンネルIDの場合はエラー
            raise RepositoryError(f"非標準的なチャンネルID形式: {channel_id}")

    def get_live_streams(
        self, channel: Channel, known_video_ids: Sequence[str] = ()
    ) -> LiveStreams:
        """
        チャンネルの配信中の動画をすべて取得

        コスト最適化版:
        1. playlistItems.list で最新N件の動画IDを取得 (1 unit)
        2. known_video_ids と合わせて50件までを videos.list で一括取得し、
           liveBroadcastContent='live'をチェック (1 unit)
        合計: 2 units/回
        """
        try:
            recent_ids = self._fetch_recent_video_ids(channel)
            # 重複を除き、配信中だった動画を優先する
            video_ids = list(dict.fromkeys([*known_video_ids, *recent_ids]))[: self.MAX_VIDEOS]
            if not video_ids:
                logger.debug(f"動画なし: {channel.name}")
                return LiveStreams([])

            streams: List[Stream] = []
            failures: List[Tuple[str, Exception]] = []

            videos = self._fetch_videos(video_ids, channel)
            for video in videos:
                try:
                    if video["snippet"].get("liveBroadcastContent", "none") == "live":
                        stream = self._to_live_stream(video)
                        logger.debug(f"配信中: {channel.name} - {stream.title}")
                        streams.append(stream)
                except Exception as e:
                    failures.append((video.get("id", ""), e))

            if failures and not streams:
                # 未配信と区別できないため、エラーとして扱う
                raise failures[0][1]

            for video_id, error in failures:
                logger.error(
                    f"動画の情報を読み取れないため飛ばします "
                    f"({channel.name}, ID: {video_id}): {error}"
                )
            if not streams:
                logger.debug(f"配信なし: {channel.name}")

            unreadable_ids = [video_id for video_id, _ in failures]
            # 応答にない動画は、終わったとは限らない
            found_ids = {video.get("id") for video in videos}
            unreadable_ids += [v for v in known_video_ids if v not in found_ids]
            return LiveStreams(streams, unreadable_ids)

        except (QuotaExceededError, RepositoryError):
            # 分類済みのエラーはそのまま再送出
            raise

        except Exception as e:
            logger.error(f"予期しないエラー ({channel.name}): {e}", exc_info=True)
            raise RepositoryError(f"配信情報取得エラー: {e}") from e

    def _fetch_recent_video_ids(self, channel: Channel) -> List[str]:
        """playlistItems.list で最新N件の動画IDを取得 (1 unit)"""
        uploads_playlist_id = self._get_uploads_playlist_id(str(channel.id))

        response = self._retry_on_error(
            lambda: self._youtube.playlistItems()
            .list(
                part="contentDetails",
                playlistId=uploads_playlist_id,
                maxResults=self.MAX_VIDEOS,
            )
            .execute(),
            f"playlistItems.list ({channel.name})",
        )
        return [item["contentDetails"]["videoId"] for item in response.get("items") or []]

    def _fetch_videos(self, video_ids: List[str], channel: Channel) -> List[Dict[str, Any]]:
        """videos.list で動画情報を一括取得 (1 unit)"""
        response = self._retry_on_error(
            lambda: self._youtube.videos()
            .list(part="snippet,liveStreamingDetails,status", id=",".join(video_ids))
            .execute(),
            f"videos.list ({channel.name})",
        )
        videos: List[Dict[str, Any]] = response.get("items", [])
        return videos

    @staticmethod
    def _to_live_stream(video: Dict[str, Any]) -> Stream:
        """videos.list の1件（配信中）を Stream に変換"""
        snippet = video["snippet"]
        status = video.get("status", {})
        video_id = video["id"]
        title = snippet.get("title", "")

        # プライバシー情報もログに残す
        logger.info(
            f"配信検出: {title} (ID: {video_id}) - "
            f"Privacy: {status.get('privacyStatus', 'unknown')}, "
            f"MadeForKids: {status.get('madeForKids', False)}"
        )

        # TODO: メンバー限定配信の判定ロジック（Phase 2で検討）
        # if privacy_status == "unlisted" or ... :
        #     logger.warning(f"メンバー限定配信の可能性: {title}")

        # 実際の開始時刻がなければ公開日時を使用
        started_at = (
            video.get("liveStreamingDetails", {}).get("actualStartTime") or snippet["publishedAt"]
        )

        # high がない動画もあるため、ほかのサイズも探す。なければ画像なしで通知する
        thumbnails = snippet.get("thumbnails", {})
        sizes = ("high", "standard", "maxres", "medium", "default")
        thumbnail_url = next((thumbnails[s]["url"] for s in sizes if s in thumbnails), "")

        return Stream(
            video_id=video_id,
            title=title,
            thumbnail_url=thumbnail_url,
            started_at=datetime.fromisoformat(started_at.replace("Z", "+00:00")),
            status=StreamStatus.LIVE,
        )
