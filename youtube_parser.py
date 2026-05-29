import requests
import re
from datetime import datetime, timedelta

YOUTUBE_API_KEY = "апиключ"
BASE = "https://www.googleapis.com/youtube/v3"


def _parse_duration(iso: str) -> str:
    if not iso:
        return "N/A"
    match = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso)
    if not match:
        return iso
    h = int(match.group(1) or 0)
    m = int(match.group(2) or 0)
    s = int(match.group(3) or 0)
    if h:
        return f"{h:02d}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


def _extract_links(text: str) -> list:
    if not text:
        return []
    found = []
    patterns = {
        "Telegram": r"t\.me/[\w\-]+",
        "Instagram": r"instagram\.com/[\w\.]+",
        "Twitter": r"twitter\.com/[\w]+",
        "TikTok": r"tiktok\.com/@[\w\.]+",
        "VK": r"vk\.com/[\w\.]+",
        "Discord": r"discord\.(gg|com)/[\w]+",
        "Twitch": r"twitch\.tv/[\w]+",
    }
    for name, pattern in patterns.items():
        if re.search(pattern, text, re.IGNORECASE):
            found.append(name)
    return found


def _resolve_channel_id(handle_or_id: str) -> str:
    if handle_or_id.startswith("UC"):
        return handle_or_id
    handle = handle_or_id.lstrip("@")
    r = requests.get(f"{BASE}/search", params={
        "part": "snippet",
        "q": handle,
        "type": "channel",
        "maxResults": 1,
        "key": YOUTUBE_API_KEY,
    }, timeout=15)
    r.raise_for_status()
    items = r.json().get("items", [])
    if items:
        return items[0]["snippet"]["channelId"]
    r2 = requests.get(f"{BASE}/channels", params={
        "part": "id",
        "forHandle": f"@{handle}",
        "key": YOUTUBE_API_KEY,
    }, timeout=15)
    r2.raise_for_status()
    items2 = r2.json().get("items", [])
    if items2:
        return items2[0]["id"]
    return ""


def get_channel_info(handle_or_id: str) -> dict:
    channel_id = _resolve_channel_id(handle_or_id)
    if not channel_id:
        return {}

    r = requests.get(f"{BASE}/channels", params={
        "part": "snippet,statistics,brandingSettings,status,topicDetails,contentDetails",
        "id": channel_id,
        "key": YOUTUBE_API_KEY,
    }, timeout=15)
    r.raise_for_status()
    items = r.json().get("items", [])
    if not items:
        return {}

    ch = items[0]
    snip = ch.get("snippet", {})
    stats = ch.get("statistics", {})
    branding = ch.get("brandingSettings", {}).get("channel", {})
    status = ch.get("status", {})
    topics = ch.get("topicDetails", {})

    description = snip.get("description", "")
    links = _extract_links(description)

    country = snip.get("country", "N/A")
    published_at = snip.get("publishedAt", "")
    create_ts = 0
    if published_at:
        try:
            dt = datetime.strptime(published_at, "%Y-%m-%dT%H:%M:%SZ")
            create_ts = int(dt.timestamp())
        except:
            pass

    topic_categories = topics.get("topicCategories", [])
    topic_names = [t.split("/")[-1].replace("_", " ") for t in topic_categories]

    keywords = branding.get("keywords", "")

    return {
        "channel_id": channel_id,
        "title": snip.get("title", "N/A"),
        "handle": snip.get("customUrl", f"@{handle_or_id}"),
        "description": description,
        "country": country,
        "create_time": create_ts,
        "published_at_raw": published_at,
        "subscribers": int(stats.get("subscriberCount", 0)),
        "video_count": int(stats.get("videoCount", 0)),
        "total_views_channel": int(stats.get("viewCount", 0)),
        "is_verified": status.get("madeForKids") is not None,
        "made_for_kids": status.get("madeForKids", False),
        "long_uploads_status": status.get("longUploadsStatus", "N/A"),
        "links": links,
        "topics": topic_names,
        "keywords": keywords,
        "uploads_playlist": ch.get("contentDetails", {}).get("relatedPlaylists", {}).get("uploads", ""),
    }


def get_channel_videos(channel_info: dict, count: int = 10) -> list:
    playlist_id = channel_info.get("uploads_playlist", "")
    if not playlist_id:
        return []

    video_ids = []
    page_token = None
    while len(video_ids) < count:
        params = {
            "part": "contentDetails",
            "playlistId": playlist_id,
            "maxResults": min(50, count - len(video_ids)),
            "key": YOUTUBE_API_KEY,
        }
        if page_token:
            params["pageToken"] = page_token
        r = requests.get(f"{BASE}/playlistItems", params=params, timeout=15)
        r.raise_for_status()
        data = r.json()
        for item in data.get("items", []):
            vid = item["contentDetails"]["videoId"]
            video_ids.append(vid)
        page_token = data.get("nextPageToken")
        if not page_token:
            break

    if not video_ids:
        return []

    r2 = requests.get(f"{BASE}/videos", params={
        "part": "snippet,statistics,contentDetails,status",
        "id": ",".join(video_ids),
        "key": YOUTUBE_API_KEY,
    }, timeout=20)
    r2.raise_for_status()

    posts = []
    for item in r2.json().get("items", []):
        snip = item.get("snippet", {})
        stats = item.get("statistics", {})
        cd = item.get("contentDetails", {})
        st = item.get("status", {})

        vid_id = item["id"]
        duration_iso = cd.get("duration", "")
        duration_str = _parse_duration(duration_iso)

        is_short = False
        try:
            match = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", duration_iso)
            if match:
                h = int(match.group(1) or 0)
                m = int(match.group(2) or 0)
                s = int(match.group(3) or 0)
                total_sec = h * 3600 + m * 60 + s
                is_short = total_sec <= 60
        except:
            pass

        is_livestream = snip.get("liveBroadcastContent") == "none" and cd.get("contentDetails", {})
        live_content = snip.get("liveBroadcastContent", "none")
        was_live = cd.get("contentDetails", {}).get("projection") == "rectangular" and "PT" not in duration_iso

        if live_content == "live" or "PT" not in duration_iso and "H" in duration_iso and int(re.search(r"(\d+)H", duration_iso).group(1) if re.search(r"(\d+)H", duration_iso) else "0") >= 1:
            ptype = "stream"
        elif is_short:
            ptype = "short"
        else:
            ptype = "video"

        published_at = snip.get("publishedAt", "")
        create_ts = 0
        if published_at:
            try:
                dt = datetime.strptime(published_at, "%Y-%m-%dT%H:%M:%SZ")
                create_ts = int(dt.timestamp())
            except:
                pass

        age_restricted = cd.get("contentRating", {}).get("ytRating") == "ytAgeRestricted"
        made_for_kids = st.get("madeForKids", False)

        restriction = "N/A"
        if age_restricted:
            restriction = "18+"
        elif made_for_kids:
            restriction = "Kids"
        else:
            restriction = "Нет"

        views = int(stats.get("viewCount", 0))
        likes = int(stats.get("likeCount", 0))
        comments_count = int(stats.get("commentCount", 0))

        posts.append({
            "id": vid_id,
            "type": ptype,
            "url": f"https://www.youtube.com/watch?v={vid_id}",
            "short_url": f"https://youtu.be/{vid_id}",
            "title": snip.get("title", ""),
            "create_time": create_ts,
            "duration": duration_str,
            "restriction": restriction,
            "views": views,
            "likes": likes,
            "comments": comments_count,
            "pinned": False,
        })

    return posts


def aggregate_yt_stats(posts: list) -> dict:
    return {
        "total_views": sum(p.get("views", 0) for p in posts),
        "total_likes": sum(p.get("likes", 0) for p in posts),
        "total_comments": sum(p.get("comments", 0) for p in posts),
    }
