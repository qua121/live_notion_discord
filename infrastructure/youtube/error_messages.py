"""YouTube APIのエラーを、利用者が次にすることの分かる文にする"""

import http.client
import json
import ssl
from typing import Any, Dict, Set

import httplib2
from googleapiclient.errors import HttpError

_NETWORK_ERRORS = (httplib2.HttpLib2Error, http.client.HTTPException, OSError)


class UnexpectedResponseError(Exception):
    """成功の応答なのに、中身がAPIの形ではない（ネットワークの認証画面など）"""


# 認証画面などが UTF-8 でないときは、googleapiclient が読み取りに失敗する
_UNEXPECTED_RESPONSES = (UnexpectedResponseError, UnicodeDecodeError)


def require_api_response(response: Any) -> Dict[str, Any]:
    """応答がAPIの形であることを確かめて返す

    JSONでない本文は、googleapiclient が文字列のまま返す。
    """
    if not isinstance(response, dict):
        raise UnexpectedResponseError("応答がJSONではありません")
    return response


def error_reasons(error: HttpError) -> Set[str]:
    """エラーの本文にある reason をすべて取り出す

    error.error_details は errors と details の片方しか持たないため、本文から読む。
    """
    body = _error_body(error)
    items = [*_as_list(body.get("errors")), *_as_list(body.get("details"))]
    return {str(item["reason"]) for item in items if isinstance(item, dict) and "reason" in item}


def is_outage(error: Exception) -> bool:
    """APIやネットワークの障害か。そうでなければ、プログラムの間違いの見込み"""
    return isinstance(error, (HttpError, *_UNEXPECTED_RESPONSES, *_NETWORK_ERRORS))


def explain_error(error: Exception) -> str:
    """エラーの意味と直し方を1行で説明する"""
    if isinstance(error, HttpError):
        return _explain_http_error(error)
    if isinstance(error, _UNEXPECTED_RESPONSES):
        return (
            "YouTubeから想定外の応答が返りました。"
            "ネットワークの認証画面やプロキシが間に入っていないか確かめてください"
        )
    if isinstance(error, ssl.SSLCertVerificationError):
        return (
            "YouTubeの証明書を確かめられません。"
            "パソコンの日時と、プロキシやセキュリティソフトの設定を確かめてください"
        )
    if isinstance(error, _NETWORK_ERRORS):
        return (
            "YouTubeにつながりません。インターネットの接続を確かめてください"
            f"（{type(error).__name__}）"
        )
    return f"予期しないエラーです（{' '.join(repr(error).split())}）"


def _explain_http_error(error: HttpError) -> str:
    status = error.resp.status
    reasons = error_reasons(error)
    if "quotaExceeded" in reasons:
        return "YouTube APIの1日の割り当てを使い切りました。日本時間の16時（冬は17時）に戻ります"
    if "API_KEY_INVALID" in reasons:
        return (
            "APIキーが正しくないか、期限切れです。"
            "config/.env の YOUTUBE_API_KEY を直して、実行し直してください"
        )
    if reasons & {"accessNotConfigured", "SERVICE_DISABLED"}:
        return (
            "YouTube Data API v3 が有効になっていません。"
            "Google Cloud Console で有効にして、数分待ってください"
        )
    if any(reason.startswith("API_KEY_") and reason.endswith("_BLOCKED") for reason in reasons):
        return (
            "APIキーの制限のため使えません。"
            "Google Cloud Console で、キーに付けた制限を確かめてください"
        )
    if status == 404:
        return (
            "チャンネルが見つかりません。設定のチャンネルIDを確かめてください"
            "（公開している動画が1本もないときも、こうなることがあります）"
        )
    if status >= 500:
        return f"YouTubeが一時的に応答できません（HTTP {status}）。しばらく待ってください"

    message = " ".join(str(_error_body(error).get("message", "")).split())
    return f"YouTube APIがエラーを返しました（HTTP {status}{f': {message}' if message else ''}）"


def _error_body(error: HttpError) -> Dict[str, Any]:
    """エラーの本文の error の部分。APIの形でなければ空"""
    try:
        body = json.loads(error.content)
    except ValueError:
        return {}
    detail = body.get("error") if isinstance(body, dict) else None
    return detail if isinstance(detail, dict) else {}


def _as_list(value: Any) -> list:
    return value if isinstance(value, list) else []
