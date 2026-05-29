import requests
import base64
from token_manager import get_active_token, rotate_token

BASE = "https://ensembledata.com/apis"
MAX_RETRIES = None  

def _short_id_from_sec_uid(sec_uid: str) -> str:
    if not sec_uid:
        return "N/A"
    try:
        cleaned = sec_uid.replace("-", "+").replace("_", "/")
        padding = (4 - len(cleaned) % 4) % 4
        cleaned += "=" * padding
        decoded = base64.b64decode(cleaned)
        result = base64.b64encode(decoded).decode("utf-8").replace("=", "")
        return result[:12]
    except:
        return sec_uid[-12:] if len(sec_uid) >= 12 else sec_uid


def _api_get(url, params: dict, notify_rotate=None) -> dict:
    from token_manager import load_tokens
    total = len(load_tokens())

    for attempt in range(total):
        token = get_active_token()
        params["token"] = token
        try:
            r = requests.get(url, params=params, timeout=20)
            r.raise_for_status()
            data = r.json()
            if isinstance(data, dict) and data.get("status") in ("error", "fail"):
                raise ValueError(f"API error: {data}")
            return data
        except Exception as e:
            new_token = rotate_token()
            if notify_rotate:
                notify_rotate(new_token, attempt + 1, str(e))
            if attempt == total - 1:
                raise RuntimeError(f"Все токены исчерпаны. Последняя ошибка: {e}")


def get_user_info(username: str, notify_rotate=None) -> dict:
    data_raw = _api_get(f"{BASE}/tt/user/info", {"username": username}, notify_rotate)
    data = data_raw.get("data", {})
    user = data.get("user", data)
    stats = data.get("stats", {})

    if not user.get("createTime") and not user.get("create_time"):
        try:
            alt_raw = _api_get(
                f"{BASE}/tt/user/info",
                {"username": username, "alternative_method": "true"},
                notify_rotate
            )
            alt_data = alt_raw.get("data", {})
            alt_user = alt_data.get("user", alt_data)
            if alt_user.get("createTime") or alt_user.get("create_time"):
                user = alt_user
                stats = alt_data.get("stats", stats)
        except:
            pass

    create_time = 0
    for field in ["createTime", "create_time", "createTimestamp", "create_time_ms"]:
        val = user.get(field) or stats.get(field) or data.get(field)
        if val:
            create_time = int(val)
            break

    if create_time > 1_000_000_000_000:
        create_time //= 1000
    elif create_time == 0:
        create_time = 1577836800

    uid = user.get("id") or user.get("uid", "N/A")
    sec_uid = user.get("secUid") or user.get("sec_uid", "")

    bio_link = None
    bio_link_data = user.get("bioLink") or {}
    if isinstance(bio_link_data, dict):
        bio_link = bio_link_data.get("link")

    return {
        "uid": uid,
        "sec_uid": sec_uid,
        "short_id": _short_id_from_sec_uid(sec_uid),
        "create_time": create_time,
        "region": user.get("region") or user.get("account_region", "N/A"),
        "language": user.get("language", "N/A"),
        "is_business": bool(user.get("commerceUserInfo") or user.get("isCommerce") or user.get("bizAccountType")),
        "bio_link": bio_link,
        "followers": user.get("followerCount") or stats.get("followerCount", 0),
        "video_count": user.get("videoCount") or user.get("aweme_count") or stats.get("videoCount", 0),
        "warnings": 0,
        "total_views": 0, "total_likes": 0, "total_comments": 0,
        "total_shares": 0, "total_saves": 0,
    }


def get_user_posts(username: str, sec_uid: str, count: int = 10, notify_rotate=None) -> list:
    resp = _api_get(
        f"{BASE}/tt/user/posts",
        {"username": username, "depth": max(1, (count + 9) // 10)},
        notify_rotate
    )
    raw_posts = resp.get("data", []) if isinstance(resp, dict) else resp

    posts = []
    for item in raw_posts[:count]:
        pid = str(item.get("aweme_id", ""))
        author = item.get("author", {})
        uname = author.get("unique_id", username)

        images = (item.get("image_post_info") or {}).get("images", [])
        aweme_type = item.get("aweme_type", 0)

        if len(images) > 1:
            ptype = "carousel"
        elif images or aweme_type in (150, 2):
            ptype = "image"
        else:
            ptype = "video"

        url = f"https://www.tiktok.com/@{uname}/{'photo' if ptype != 'video' else 'video'}/{pid}"
        stats = item.get("statistics", {})
        views = stats.get("play_count") or stats.get("view_count", 0)

        posts.append({
            "id": pid,
            "type": ptype,
            "url": url,
            "create_time": item.get("create_time", 0),
            "geo": item.get("region", "N/A"),
            "shadow_ban": item.get("forYou") is False or (views > 10000 and stats.get("digg_count", 0) / (views or 1) < 0.001),
            "views": views,
            "likes": stats.get("digg_count", 0),
            "comments": stats.get("comment_count", 0),
            "shares": stats.get("share_count", 0),
            "saves": stats.get("collect_count", 0),
            "pinned": item.get("is_top", 0) == 1,
        })
    return posts


def aggregate_stats(posts: list) -> dict:
    return {
        "total_views": sum(p.get("views", 0) for p in posts),
        "total_likes": sum(p.get("likes", 0) for p in posts),
        "total_comments": sum(p.get("comments", 0) for p in posts),
        "total_shares": sum(p.get("shares", 0) for p in posts),
        "total_saves": sum(p.get("saves", 0) for p in posts),
        "warnings": sum(1 for p in posts if p.get("shadow_ban")),
    }