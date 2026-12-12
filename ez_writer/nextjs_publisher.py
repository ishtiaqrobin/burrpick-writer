"""
Next.js (BurrPick) API Publisher Module for burrpick-writer.

Centralizes all communication with the BurrPick Next.js Full-Stack API (/api/v1/*):
- GET  /api/v1/health      (connection test)
- GET  /api/v1/categories  (list categories)
- POST /api/v1/categories  (get or create category)
- POST /api/v1/media       (upload WebP image to Cloudflare R2 -> media.burrpick.com)
- POST /api/v1/posts       (publish/draft/schedule structured SEO post to D1)
"""

import os
import re
import time
import random
import threading
from datetime import datetime, timedelta
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

from image_utils import add_exif_metadata

DEFAULT_SITE_URL = "https://burrpick.com"

# Thread-safe in-memory cache mapping media_id -> public R2 URL (https://media.burrpick.com/...)
_MEDIA_URL_LOCK = threading.Lock()
_MEDIA_URL_CACHE = {}

ASIN_RE = re.compile(r"^[A-Z0-9]{10}$", re.IGNORECASE)
YOUTUBE_ID_PATTERNS = [
    re.compile(r"youtube(?:-nocookie)?\.com/embed/([a-zA-Z0-9_-]{6,20})", re.IGNORECASE),
    re.compile(r"youtube\.com/watch\?[^\"'<\s]*\bv=([a-zA-Z0-9_-]{6,20})", re.IGNORECASE),
    re.compile(r"youtu\.be/([a-zA-Z0-9_-]{6,20})", re.IGNORECASE),
    re.compile(r"youtube\.com/shorts/([a-zA-Z0-9_-]{6,20})", re.IGNORECASE),
]


def _noop_log(msg):
    print(msg)


def get_nextjs_site_config(config):
    """
    Resolve the active Next.js (BurrPick) site configuration from app_config.
    Returns dict: {'name': str, 'url': str, 'api_key': str}
    """
    if not isinstance(config, dict):
        return {"name": "BurrPick", "url": DEFAULT_SITE_URL, "api_key": ""}

    sites = config.get("nextjs_sites")
    selected_idx = config.get("selected_nextjs_site", 0)

    if isinstance(sites, list) and sites:
        try:
            idx = int(selected_idx)
        except (TypeError, ValueError):
            idx = 0
        site = sites[idx] if 0 <= idx < len(sites) else sites[0]
        return {
            "name": (site.get("name") or "BurrPick").strip(),
            "url": (site.get("url") or "").strip().rstrip("/"),
            "api_key": (site.get("api_key") or "").strip(),
        }

    # Graceful fallback if legacy config has not yet been migrated
    wp_sites = config.get("wp_sites")
    if isinstance(wp_sites, list) and wp_sites:
        try:
            idx = int(config.get("selected_wp_site", 0))
        except (TypeError, ValueError):
            idx = 0
        site = wp_sites[idx] if 0 <= idx < len(wp_sites) else wp_sites[0]
        return {
            "name": (site.get("name") or "BurrPick").strip(),
            "url": (site.get("url") or "").strip().rstrip("/"),
            "api_key": (site.get("api_key") or site.get("app_password") or "").strip(),
        }

    return {"name": "BurrPick", "url": DEFAULT_SITE_URL, "api_key": ""}


def _build_auth_headers(api_key, content_type_json=False):
    headers = {
        "Authorization": f"Bearer {api_key.strip()}",
        "Accept": "application/json",
        "User-Agent": "BurrPick-Writer/3.33",
    }
    if content_type_json:
        headers["Content-Type"] = "application/json"
    return headers


def test_nextjs_connection(site_url, api_key, timeout=15):
    """
    Test connectivity and Bearer API key validity via GET /api/v1/health.
    Returns dict: {'success': bool, 'message': str, 'site': str|None, 'version': str|None}
    """
    clean_url = (site_url or "").strip().rstrip("/")
    clean_key = (api_key or "").strip()

    if not clean_url:
        return {"success": False, "message": "Site URL is required (e.g. https://burrpick.com)"}
    if not clean_url.startswith(("http://", "https://")):
        return {"success": False, "message": "Site URL must start with https:// or http://"}
    if not clean_key:
        return {"success": False, "message": "API Key (Bearer token) is required"}

    endpoint = f"{clean_url}/api/v1/health"
    try:
        resp = requests.get(endpoint, headers=_build_auth_headers(clean_key), timeout=timeout)
        if resp.status_code == 200:
            data = resp.json()
            site_name = data.get("site") or clean_url
            version = data.get("version") or "1.0.0"
            return {
                "success": True,
                "message": f"Connected to {site_name} (API v{version})",
                "site": site_name,
                "version": version,
            }
        elif resp.status_code == 401:
            return {"success": False, "message": "Authentication failed (401): Invalid or revoked API Key"}
        elif resp.status_code == 404:
            return {"success": False, "message": f"Endpoint not found (404): {endpoint}"}
        else:
            err_detail = ""
            try:
                err_json = resp.json()
                err_detail = err_json.get("error", {}).get("message") or resp.text[:160]
            except Exception:
                err_detail = resp.text[:160]
            return {"success": False, "message": f"HTTP {resp.status_code}: {err_detail}"}
    except requests.exceptions.Timeout:
        return {"success": False, "message": f"Connection timed out contacting {endpoint}"}
    except requests.exceptions.RequestException as e:
        return {"success": False, "message": f"Connection error: {str(e)[:180]}"}


def list_categories(config, timeout=15):
    """Fetch categories from GET /api/v1/categories."""
    site = get_nextjs_site_config(config)
    if not site["url"] or not site["api_key"]:
        return []
    try:
        resp = requests.get(
            f"{site['url']}/api/v1/categories",
            headers=_build_auth_headers(site["api_key"]),
            timeout=timeout,
        )
        if resp.status_code == 200:
            data = resp.json()
            return data.get("categories", [])
    except Exception:
        pass
    return []


def get_or_create_category(category_name, config, log_message=None):
    """
    Get or create a category on BurrPick via POST /api/v1/categories.
    Returns category ID (int) or None.
    """
    log = log_message or _noop_log
    clean_name = (category_name or "").strip()
    if not clean_name:
        return None

    site = get_nextjs_site_config(config)
    if not site["url"] or not site["api_key"]:
        log("   ⚠️ Next.js site URL or API Key not configured")
        return None

    try:
        resp = requests.post(
            f"{site['url']}/api/v1/categories",
            headers=_build_auth_headers(site["api_key"], content_type_json=True),
            json={"name": clean_name},
            timeout=20,
        )
        if resp.status_code in (200, 201):
            cat = resp.json()
            cat_id = cat.get("id")
            log(f"      📁 Category synced: {cat.get('name', clean_name)} (ID: {cat_id})")
            return cat_id
        log(f"      ⚠️ Category sync failed for '{clean_name}': HTTP {resp.status_code}")
        return None
    except Exception as e:
        log(f"      ⚠️ Category sync error for '{clean_name}': {str(e)[:120]}")
        return None


def register_media_url(media_id, media_url):
    """Store media_id -> public R2 URL in cache."""
    if media_id is not None and media_url:
        with _MEDIA_URL_LOCK:
            _MEDIA_URL_CACHE[media_id] = media_url
            _MEDIA_URL_CACHE[str(media_id)] = media_url


def get_media_url(media_id, config=None):
    """Return cached Cloudflare R2 URL for an uploaded media ID (or pass through if already URL)."""
    if not media_id:
        return ""
    if isinstance(media_id, str) and media_id.startswith(("http://", "https://")):
        return media_id
    with _MEDIA_URL_LOCK:
        return _MEDIA_URL_CACHE.get(media_id) or _MEDIA_URL_CACHE.get(str(media_id)) or ""


def upload_image_bytes(
    image_bytes,
    filename,
    config,
    log_message=None,
    alt_text=None,
    metadata_text=None,
    optimize=True,
    timeout=45,
):
    """
    Optimize an image to WebP and upload to Cloudflare R2 via POST /api/v1/media.
    Returns dict {'id': int, 'key': str, 'url': str} or None.
    """
    log = log_message or _noop_log
    if not image_bytes:
        return None

    site = get_nextjs_site_config(config)
    if not site["url"] or not site["api_key"]:
        log("      ⚠️ Next.js site URL or API Key not configured for media upload")
        return None

    try:
        payload_bytes = image_bytes
        if optimize:
            payload_bytes = add_exif_metadata(image_bytes, metadata_text or alt_text)

        base_name = os.path.splitext(os.path.basename(filename or "image"))[0]
        safe_base = re.sub(r"[^a-zA-Z0-9_-]+", "-", base_name).strip("-") or "image"
        upload_filename = f"{safe_base[:64]}.webp"

        clean_alt = (alt_text or metadata_text or safe_base.replace("-", " ")).strip()[:250]

        files = {"file": (upload_filename, payload_bytes, "image/webp")}
        form_data = {"alt": clean_alt}

        resp = requests.post(
            f"{site['url']}/api/v1/media",
            headers=_build_auth_headers(site["api_key"]),
            files=files,
            data=form_data,
            timeout=timeout,
        )

        if resp.status_code in (200, 201):
            res_json = resp.json()
            media_id = res_json.get("id")
            media_url = res_json.get("url", "")
            media_key = res_json.get("key", "")
            if media_id is not None and media_url:
                register_media_url(media_id, media_url)
            log(f"      ✅ Uploaded to R2: {upload_filename} -> {media_url}")
            return {"id": media_id, "key": media_key, "url": media_url}

        err_msg = resp.text[:180]
        try:
            err_msg = resp.json().get("error", {}).get("message") or err_msg
        except Exception:
            pass
        log(f"      ⚠️ R2 media upload failed: HTTP {resp.status_code} - {err_msg}")
        return None
    except Exception as e:
        log(f"      ⚠️ R2 media upload error: {str(e)[:150]}")
        return None


def upload_image_file(
    image_path_or_filename,
    config,
    log_message=None,
    metadata_text=None,
    alt_text=None,
    optimize=True,
):
    """
    Read a local image file (absolute path or relative to ez_writer/images/)
    and upload it to Cloudflare R2 via /api/v1/media.
    Returns dict {'id': int, 'key': str, 'url': str} or None.
    """
    log = log_message or _noop_log
    if not image_path_or_filename:
        return None

    if os.path.exists(image_path_or_filename):
        full_path = image_path_or_filename
    else:
        script_dir = os.path.dirname(os.path.abspath(__file__))
        full_path = os.path.join(script_dir, "images", image_path_or_filename)

    if not os.path.exists(full_path):
        log(f"      ⚠️ Local image file not found: {image_path_or_filename}")
        return None

    try:
        with open(full_path, "rb") as f:
            raw_bytes = f.read()
        return upload_image_bytes(
            raw_bytes,
            filename=os.path.basename(full_path),
            config=config,
            log_message=log,
            alt_text=alt_text or metadata_text,
            metadata_text=metadata_text,
            optimize=optimize,
        )
    except Exception as e:
        log(f"      ⚠️ Error reading local image {image_path_or_filename}: {str(e)[:120]}")
        return None


def upload_image_from_url(
    image_url,
    filename,
    config,
    log_message=None,
    metadata_text=None,
    alt_text=None,
    optimize=True,
):
    """Download an image from a remote URL and upload it to Cloudflare R2."""
    log = log_message or _noop_log
    if not image_url:
        return None
    try:
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        }
        resp = requests.get(image_url, headers=headers, timeout=30)
        if resp.status_code != 200 or not resp.content:
            log(f"      ⚠️ Failed to download image from URL: HTTP {resp.status_code}")
            return None
        return upload_image_bytes(
            resp.content,
            filename=filename or "product-image.webp",
            config=config,
            log_message=log,
            alt_text=alt_text or metadata_text,
            metadata_text=metadata_text,
            optimize=optimize,
        )
    except Exception as e:
        log(f"      ⚠️ Image download/upload error: {str(e)[:150]}")
        return None


def extract_youtube_video_id(text):
    """Extract YouTube video ID from an iframe, URL, or raw ID."""
    if not text or not isinstance(text, str):
        return None
    stripped = text.strip()
    if re.fullmatch(r"[a-zA-Z0-9_-]{6,20}", stripped):
        return stripped
    for pattern in YOUTUBE_ID_PATTERNS:
        m = pattern.search(stripped)
        if m:
            return m.group(1)
    return None


def _strip_html_text(html_fragment):
    if not html_fragment:
        return ""
    soup = BeautifulSoup(html_fragment, "html.parser")
    return re.sub(r"\s+", " ", soup.get_text(" ")).strip()


def _parse_rating(val):
    """Normalize rating from float, int, or Amazon text ('4.7 out of 5 stars') to 1.0..5.0."""
    if val is None or val == "":
        return None
    if isinstance(val, (int, float)):
        num = float(val)
    else:
        m = re.search(r"(\d+(?:\.\d+)?)", str(val))
        if not m:
            return None
        num = float(m.group(1))
    if 1.0 <= num <= 5.0:
        return round(num, 1)
    if 5.0 < num <= 10.0:
        return round(num / 2.0, 1)
    return None


def build_products_payload(products, uploaded_url_map=None):
    """
    Normalize scraped product dicts from any generator module into BurrPick's
    `products[]` structured schema for Quick Verdict, Sticky CTA, and JSON-LD.
    """
    if not products:
        return []
    url_map = uploaded_url_map or {}
    normalized = []
    seen_asins = set()

    for idx, prod in enumerate(products):
        if not isinstance(prod, dict):
            continue
        asin = str(prod.get("asin") or "").strip().upper()
        if not ASIN_RE.match(asin) or asin in seen_asins:
            continue
        seen_asins.add(asin)

        name = str(prod.get("short_title") or prod.get("name") or prod.get("title") or "").strip()
        if not name:
            continue

        # Resolve uploaded R2 image URL if available
        img_key = prod.get("image") or prod.get("image_path") or ""
        img_url = url_map.get(img_key) or prod.get("r2_image_url") or prod.get("imageUrl") or None
        if not img_url and isinstance(prod.get("image_url"), str) and prod["image_url"].startswith("http"):
            # Only use already-hosted URLs if no R2 upload exists
            img_url = prod["image_url"]

        affiliate_url = (
            prod.get("affiliateUrl")
            or prod.get("affiliate_url")
            or prod.get("affiliate_link")
            or prod.get("link")
            or None
        )
        if affiliate_url and not str(affiliate_url).startswith(("http://", "https://")):
            affiliate_url = None

        rating = _parse_rating(prod.get("rating") or prod.get("stars") or prod.get("score"))
        badge = prod.get("badge") or prod.get("award") or ("Best Overall" if idx == 0 and len(products) > 1 else None)
        brand = prod.get("brand") or None

        pros = [str(p).strip() for p in (prod.get("pros") or []) if str(p).strip()]
        cons = [str(c).strip() for c in (prod.get("cons") or []) if str(c).strip()]

        specs = {}
        raw_specs = prod.get("specs") or prod.get("specifications")
        if isinstance(raw_specs, dict):
            for k, v in raw_specs.items():
                if str(k).strip() and v is not None and str(v).strip():
                    specs[str(k).strip()] = str(v).strip()

        item = {
            "asin": asin,
            "name": name[:300],
            "brand": str(brand).strip()[:120] if brand else None,
            "badge": str(badge).strip()[:80] if badge else None,
            "rating": rating,
            "imageUrl": img_url,
            "affiliateUrl": affiliate_url,
            "pros": pros,
            "cons": cons,
            "specs": specs,
        }
        normalized.append(item)

    return normalized


def prepare_html_for_nextjs(raw_html, featured_image_url=None, extract_faqs=True):
    """
    Clean and enrich generated HTML for BurrPick Next.js:
    - Extracts YouTube video ID from any <iframe> and removes the raw iframe wrapper
      so BurrPick renders LiteYouTubeCard + VideoObject JSON-LD cleanly.
    - Strips duplicate inline "Table of Contents" div (BurrPick auto-renders sticky TOC).
    - Strips duplicate prepended featured image if it matches featured_image_url
      (BurrPick renders the hero image with fetchPriority="high").
    - Upgrades all Amazon affiliate links to target="_blank" rel="nofollow sponsored noopener"
      and maps CTA buttons / tables to semantic .abw-* classes (safe for Light & Dark Mode).
    - Removes legacy inline onmouseover/onmouseout handlers and script tags.
    - Extracts structured FAQs when present (and deduplicates the raw FAQ section).

    Returns dict:
        {
            'content_html': str,
            'youtube_video_id': str | None,
            'faqs': list[dict],
            'excerpt': str,
        }
    """
    if not raw_html:
        return {"content_html": "", "youtube_video_id": None, "faqs": [], "excerpt": ""}

    # 1. Capture YouTube video ID before stripping iframes
    youtube_video_id = extract_youtube_video_id(raw_html)

    soup = BeautifulSoup(raw_html, "html.parser")

    # 2. Remove <script> and <style> tags (Next.js strips them anyway)
    for bad_tag in soup.find_all(["script", "style"]):
        bad_tag.decompose()

    # 3. Remove YouTube <iframe> tags and empty wrapper divs around them
    for iframe in soup.find_all("iframe"):
        parent = iframe.parent
        iframe.decompose()
        # Walk up up to 2 wrapper divs if they now have no meaningful text/images
        for _ in range(2):
            if parent and parent.name == "div":
                text_left = parent.get_text(" ", strip=True)
                has_img = parent.find("img") is not None
                if not has_img and (not text_left or len(text_left) < 40 and "video" in text_left.lower()):
                    next_parent = parent.parent
                    parent.decompose()
                    parent = next_parent
                else:
                    break
            else:
                break

    # 4. Strip duplicate inline Table of Contents box (BurrPick renders sticky TOC automatically)
    for div in list(soup.find_all("div")):
        h = div.find(["h2", "h3", "p", "strong"])
        if h:
            h_txt = h.get_text(" ", strip=True).lower()
            if "table of contents" in h_txt or h_txt in ("contents", "📑 contents"):
                if div.find("ul") or div.find("ol"):
                    div.decompose()

    # 5. Strip duplicate leading featured image wrapper if it matches featured_image_url
    if featured_image_url:
        first_el = next((el for el in soup.contents if getattr(el, "name", None)), None)
        if first_el and first_el.name in ("div", "figure", "p"):
            imgs = first_el.find_all("img")
            if len(imgs) == 1 and imgs[0].get("src") == featured_image_url:
                if not first_el.get_text(" ", strip=True):
                    first_el.decompose()

    # 6. Normalize Amazon links, CTA buttons, tables, images, and strip JS event attributes
    for tag in soup.find_all(True):
        for attr in list(tag.attrs.keys()):
            if attr.lower().startswith("on"):
                del tag.attrs[attr]

    for a in soup.find_all("a", href=True):
        href = a.get("href", "")
        if re.search(r"(?:amazon\.(?:com|co\.uk|ca)|amzn\.to)", href, re.IGNORECASE):
            a["target"] = "_blank"
            a["rel"] = ["nofollow", "sponsored", "noopener"]
            style_str = str(a.get("style", ""))
            link_text = a.get_text(" ", strip=True).lower()
            is_cta = (
                "background" in style_str.lower()
                or any(
                    phrase in link_text
                    for phrase in ("check price", "view on amazon", "buy on amazon", "see on amazon")
                )
            )
            if is_cta:
                existing_classes = list(a.get("class") or [])
                if "abw-cta-btn" not in existing_classes:
                    existing_classes.append("abw-cta-btn")
                a["class"] = existing_classes
                if "style" in a.attrs:
                    del a.attrs["style"]

    for table in soup.find_all("table"):
        existing_classes = list(table.get("class") or [])
        if "abw-table" not in existing_classes:
            existing_classes.append("abw-table")
        table["class"] = existing_classes
        if "style" in table.attrs:
            del table.attrs["style"]
        parent = table.parent
        parent_classes = list(parent.get("class") or []) if parent and parent.name == "div" else []
        if "abw-table-wrap" not in parent_classes:
            wrapper = soup.new_tag("div", attrs={"class": "abw-table-wrap"})
            table.wrap(wrapper)

    for img in soup.find_all("img"):
        if not img.get("loading"):
            img["loading"] = "lazy"
        if not img.get("decoding"):
            img["decoding"] = "async"

    cleaned_html = str(soup)

    # 7. Extract structured FAQs from FAQ section (and remove duplicate block)
    faqs = []
    if extract_faqs:
        faq_heading_re = re.compile(
            r"<h2\b[^>]*>(?:(?!</?h2\b)[\s\S])*?(?:frequently\s+asked\s+questions|\bfaq(?:s)?\b)(?:(?!</?h2\b)[\s\S])*?</h2>",
            re.IGNORECASE,
        )
        m_head = faq_heading_re.search(cleaned_html)
        if m_head:
            start_idx = m_head.start()
            after_head = m_head.end()
            rest = cleaned_html[after_head:]
            next_h2 = re.search(r"<h2\b[^>]*>", rest, re.IGNORECASE)
            section_html = rest[: next_h2.start()] if next_h2 else rest
            end_idx = after_head + next_h2.start() if next_h2 else len(cleaned_html)

            h3_re = re.compile(
                r"<h3\b[^>]*>([\s\S]*?)</h3>([\s\S]*?)(?=<h3\b[^>]*>|$)",
                re.IGNORECASE,
            )
            for m_q in h3_re.finditer(section_html):
                q_text = re.sub(r"^\d+[\).\s]+", "", _strip_html_text(m_q.group(1))).strip()
                a_text = _strip_html_text(m_q.group(2)).strip()
                if len(q_text) >= 3 and len(a_text) >= 3:
                    faqs.append({"question": q_text[:500], "answer": a_text[:4000]})

            if faqs:
                cleaned_html = (cleaned_html[:start_idx] + cleaned_html[end_idx:]).strip()

    # 8. Build clean excerpt from first meaningful paragraph
    excerpt = ""
    soup_final = BeautifulSoup(cleaned_html, "html.parser")
    for p in soup_final.find_all("p"):
        txt = re.sub(r"\s+", " ", p.get_text(" ")).strip()
        if len(txt) >= 40:
            excerpt = txt[:260]
            break
    if not excerpt:
        excerpt = _strip_html_text(cleaned_html)[:220]

    return {
        "content_html": cleaned_html.strip(),
        "youtube_video_id": youtube_video_id,
        "faqs": faqs,
        "excerpt": excerpt,
    }


def _normalize_status_and_timestamp(status, scheduled_time, log_message=None):
    """Map writer status + datetime to BurrPick status ('draft'|'published'|'scheduled') + Unix seconds."""
    log = log_message or _noop_log
    raw = (status or "draft").strip().lower()

    if raw in ("schedule", "future", "scheduled"):
        dt = None
        if isinstance(scheduled_time, datetime):
            dt = scheduled_time
        elif isinstance(scheduled_time, str) and scheduled_time.strip():
            try:
                dt = datetime.fromisoformat(scheduled_time.strip().replace("Z", "+00:00"))
            except Exception:
                dt = None
        elif isinstance(scheduled_time, (int, float)) and scheduled_time > 0:
            return "scheduled", int(scheduled_time)

        now = datetime.now()
        if dt is None:
            dt = now + timedelta(minutes=5)
            log(f"   ℹ️ Scheduling fallback used: {dt.strftime('%Y-%m-%d %H:%M:%S')}")
        else:
            # Make naive comparison safe if dt is timezone-aware
            compare_now = datetime.now(dt.tzinfo) if dt.tzinfo else now
            if dt <= compare_now:
                dt = compare_now + timedelta(minutes=5)

        return "scheduled", int(dt.timestamp())

    if raw in ("publish", "published"):
        return "published", None

    return "draft", None


def make_clean_slug(text):
    return re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")[:200]


def publish_post(
    *,
    title,
    content_html,
    post_type,
    config,
    status="draft",
    scheduled_time=None,
    categories=None,
    slug=None,
    keyword=None,
    excerpt=None,
    seo_title=None,
    seo_description=None,
    featured_image_url=None,
    featured_image_alt=None,
    youtube_video_id=None,
    rating=None,
    verdict_summary=None,
    products=None,
    faqs=None,
    log_message=None,
    delay_min=0.5,
    delay_max=1.5,
):
    """
    Publish a structured SEO post to BurrPick via POST /api/v1/posts.

    Returns dict {'id', 'slug', 'routePrefix', 'status', 'url', 'title'} on success,
    or None on failure.
    """
    log = log_message or _noop_log
    site = get_nextjs_site_config(config)

    if not site["url"] or not site["api_key"]:
        log("   ❌ Next.js site URL or API Key missing. Configure it in Settings -> Next.js Sites.")
        return None

    clean_title = (title or "").strip()
    if len(clean_title) < 5:
        clean_title = (keyword or "Untitled Guide").strip()

    # Clean HTML, fix affiliate rels, extract YouTube ID and FAQs
    prepared = prepare_html_for_nextjs(
        content_html,
        featured_image_url=featured_image_url,
        extract_faqs=(not faqs),
    )

    final_html = prepared["content_html"]
    final_yt_id = extract_youtube_video_id(youtube_video_id) or prepared["youtube_video_id"]
    final_faqs = faqs if faqs else prepared["faqs"]
    final_excerpt = (excerpt or seo_description or prepared["excerpt"] or "").strip()[:600] or None

    # SEO title & description (keep concise for SERP CTR)
    final_seo_title = (seo_title or clean_title).strip()[:120]
    final_seo_desc = (seo_description or final_excerpt or clean_title).strip()[:320]
    final_focus_kw = (keyword or "").strip()[:120] or None

    final_slug = make_clean_slug(slug or clean_title)
    final_status, published_at = _normalize_status_and_timestamp(status, scheduled_time, log)

    cat_names = []
    if categories:
        for c in categories:
            if isinstance(c, str) and c.strip():
                cat_names.append(c.strip())

    payload = {
        "title": clean_title[:300],
        "slug": final_slug,
        "postType": post_type,
        "contentHtml": final_html,
        "excerpt": final_excerpt,
        "categories": cat_names,
        "featuredImageUrl": featured_image_url or None,
        "featuredImageAlt": (featured_image_alt or clean_title)[:250] if featured_image_url else None,
        "youtubeVideoId": final_yt_id or None,
        "seoTitle": final_seo_title,
        "seoDescription": final_seo_desc,
        "focusKeyword": final_focus_kw,
        "status": final_status,
        "publishedAt": published_at,
        "rating": _parse_rating(rating),
        "verdictSummary": (verdict_summary or "").strip()[:1500] or None,
        "products": products or [],
        "faqs": final_faqs or [],
    }

    # Brief polite API pacing if configured
    if delay_max and delay_max > 0:
        pause = random.uniform(max(0.0, float(delay_min or 0)), min(float(delay_max), 3.0))
        if pause > 0.2:
            log(f"   ⏳ API pacing delay: {pause:.1f}s")
            time.sleep(pause)

    log(
        f"   📨 Sending to {site['name']} ({site['url']}): "
        f"type='{post_type}', status='{final_status}', "
        f"products={len(payload['products'])}, faqs={len(payload['faqs'])}"
        + (f", youtube={final_yt_id}" if final_yt_id else "")
    )

    try:
        resp = requests.post(
            f"{site['url']}/api/v1/posts",
            headers=_build_auth_headers(site["api_key"], content_type_json=True),
            json=payload,
            timeout=60,
        )

        if resp.status_code in (200, 201):
            data = resp.json()
            post_url = data.get("url", "")
            post_id = data.get("id", 0)
            log(f"   ✅ Published to {site['name']}: ID {post_id} -> {post_url}")
            return {
                "id": post_id,
                "slug": data.get("slug", final_slug),
                "routePrefix": data.get("routePrefix", ""),
                "status": data.get("status", final_status),
                "url": post_url,
                "title": clean_title,
            }

        err_text = resp.text[:300]
        try:
            err_json = resp.json()
            err_text = f"{err_json.get('error', {}).get('message', '')} {err_json.get('error', {}).get('details', '')}"[:300]
        except Exception:
            pass
        log(f"   ❌ Next.js API error ({resp.status_code}): {err_text}")
        return None
    except Exception as e:
        log(f"   ❌ Next.js API request error: {str(e)}")
        return None
