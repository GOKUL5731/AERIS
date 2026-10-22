"""Public, attributed visual references for screen-grounded drawing."""
import json
import os
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen


COMMONS_API = "https://commons.wikimedia.org/w/api.php"
MAX_IMAGE_BYTES = 6 * 1024 * 1024


def _open_json(url, opener):
    response = opener(Request(url, headers={"User-Agent": "AERIS-local/1.0"}), timeout=12)
    return json.loads(response.read(MAX_IMAGE_BYTES + 1).decode("utf-8"))


def _validate_query(query):
    query = " ".join(str(query).split()).strip()
    if not 2 <= len(query) <= 120 or "://" in query:
        raise ValueError("Reference query must be a short visual subject")
    return query


def _download_image(image_url, allowed_hosts, opener):
    parsed = urlparse(image_url)
    if parsed.scheme != "https" or parsed.hostname not in allowed_hosts:
        raise ValueError("Reference image host is not trusted")
    response = opener(Request(image_url, headers={"User-Agent": "AERIS-local/1.0"}), timeout=18)
    content_type = response.headers.get_content_type()
    data = response.read(MAX_IMAGE_BYTES + 1)
    if content_type not in {"image/jpeg", "image/png", "image/webp"} or not data or len(data) > MAX_IMAGE_BYTES:
        raise ValueError("Reference image response was invalid or too large")
    return data, content_type


def find_google_reference_image(query, api_key, engine_id, opener=urlopen):
    query = _validate_query(query)
    params = urlencode({"key": api_key, "cx": engine_id, "q": query, "searchType": "image",
                        "safe": "active", "imgType": "photo", "num": 5})
    payload = _open_json("https://customsearch.googleapis.com/customsearch/v1?" + params, opener)
    for item in payload.get("items", []):
        image = item.get("image", {})
        thumbnail = image.get("thumbnailLink")
        if not thumbnail:
            continue
        try:
            data, mime = _download_image(thumbnail, {f"encrypted-tbn{i}.gstatic.com" for i in range(4)}, opener)
        except ValueError:
            continue
        return {"bytes": data, "mime": mime, "title": item.get("title", ""),
                "image_url": item.get("link", ""), "source_page": image.get("contextLink", ""),
                "license": "unknown", "artist": item.get("displayLink", "unknown"), "search_provider": "google"}
    raise ValueError("Google image search returned no usable reference")


def find_commons_reference_image(query, opener=urlopen):
    query = _validate_query(query)
    params = urlencode({
        "action": "query", "format": "json", "generator": "search",
        "gsrsearch": query, "gsrnamespace": 6,
        "gsrlimit": 8, "prop": "imageinfo",
        "iiprop": "url|mime|size|extmetadata", "iiurlwidth": 1200,
    })
    payload = _open_json(COMMONS_API + "?" + params, opener)
    pages = payload.get("query", {}).get("pages", {})
    candidates = []
    for page in pages.values():
        info = (page.get("imageinfo") or [{}])[0]
        mime = str(info.get("mime", ""))
        width, height = int(info.get("width", 0)), int(info.get("height", 0))
        image_url = info.get("thumburl") or info.get("url")
        if mime not in {"image/jpeg", "image/png", "image/webp"} or width < 200 or height < 200:
            continue
        if (not image_url or urlparse(image_url).scheme != "https"
                or urlparse(image_url).hostname not in {"upload.wikimedia.org", "thumb.wikimedia.org"}):
            continue
        candidates.append((page, info, image_url))
    if not candidates:
        raise ValueError("No suitable public reference image was found")
    page, info, image_url = candidates[0]
    data, content_type = _download_image(image_url, {"upload.wikimedia.org", "thumb.wikimedia.org"}, opener)
    metadata = info.get("extmetadata", {})
    return {
        "bytes": data,
        "mime": content_type,
        "title": page.get("title", ""),
        "image_url": image_url,
        "source_page": info.get("descriptionurl", ""),
        "license": (metadata.get("LicenseShortName") or {}).get("value", "unknown"),
        "artist": (metadata.get("Artist") or {}).get("value", "unknown"),
        "search_provider": "wikimedia_commons",
    }


def find_reference_image(query, opener=urlopen):
    api_key = os.environ.get("GOOGLE_CSE_API_KEY", "").strip()
    engine_id = os.environ.get("GOOGLE_CSE_ID", "").strip()
    if api_key and engine_id:
        return find_google_reference_image(query, api_key, engine_id, opener)
    return find_commons_reference_image(query, opener)
