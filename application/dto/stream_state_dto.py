"""配信状態データ転送オブジェクト"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional


@dataclass
class StreamStateDto:
    """配信状態を表すDTO（レイヤー間のデータ転送用）"""

    is_live: bool
    notified_video_ids: List[str]  # 開始を通知済みで、終わったと分かっていない動画のID
    last_checked: datetime
    last_notified: Optional[datetime]
    # まだ届いていない通知先。動画ID → Webhook ID → 拒否された回数
    webhook_failures: Dict[str, Dict[str, int]] = field(default_factory=dict)

    def to_dict(self) -> dict:
        """辞書形式に変換（JSON保存用）"""
        data = {
            "is_live": self.is_live,
            "notified_video_ids": self.notified_video_ids,
            "last_checked": self.last_checked.isoformat(),
            "last_notified": self.last_notified.isoformat() if self.last_notified else None,
        }
        if self.webhook_failures:
            data["webhook_failures"] = self.webhook_failures
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "StreamStateDto":
        """辞書形式から復元（JSON読み込み用）"""
        if "notified_video_ids" in data:
            notified_video_ids = data["notified_video_ids"]
        else:
            # 以前の形式: 動画IDを1つだけ保存していた
            notified_video_ids = [data["video_id"]] if data.get("video_id") else []

        return cls(
            is_live=data["is_live"],
            notified_video_ids=notified_video_ids,
            last_checked=datetime.fromisoformat(data["last_checked"]),
            last_notified=(
                datetime.fromisoformat(data["last_notified"]) if data.get("last_notified") else None
            ),
            webhook_failures={
                video_id: {webhook_id: int(count) for webhook_id, count in failures.items()}
                for video_id, failures in data.get("webhook_failures", {}).items()
            },
        )
