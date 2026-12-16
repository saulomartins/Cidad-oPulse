from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from datetime import datetime, timezone
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx

from app.connectors.base import BaseConnector, CollectedMention
from app.services.relevance import (
    is_app_title_matching_system,
    strip_html,
)

logger = logging.getLogger(__name__)

# 6-hour in-memory TTL cache for official store ratings keyed by (tuple(play_ids), tuple(apple_ids))
_OFFICIAL_STORE_CACHE: dict[tuple[tuple[str, ...], tuple[str, ...]], tuple[float, dict[str, Any]]] = {}
_OFFICIAL_STORE_TTL_SECONDS = 6 * 3600


def _extract_store_ids_from_urls(system) -> tuple[list[str], list[str]]:
    """Extract explicit Google Play package IDs and Apple App Store numeric IDs from dedicated fields and urls_json."""
    urls: list[str] = []
    gp_url = (getattr(system, "google_play_url", "") or "").strip()
    ap_url = (getattr(system, "apple_store_url", "") or "").strip()
    if gp_url:
        urls.append(gp_url)
    if ap_url:
        urls.append(ap_url)
    try:
        urls.extend(str(u) for u in json.loads(system.urls_json or "[]") if str(u).strip())
    except json.JSONDecodeError:
        pass

    play_ids: list[str] = []
    apple_ids: list[str] = []

    for raw in urls:
        u = str(raw).strip()
        if not u:
            continue
        low = u.lower()
        if "play.google.com/store/apps/details" in low:
            qs = parse_qs(urlparse(u).query)
            pkg = (qs.get("id") or [""])[0].strip()
            if pkg and re.fullmatch(r"[A-Za-z0-9._-]+", pkg) and pkg not in play_ids:
                play_ids.append(pkg)
        elif "apps.apple.com" in low or "itunes.apple.com" in low:
            m = re.search(r"/id(\d{6,15})", low)
            if m and m.group(1) not in apple_ids:
                apple_ids.append(m.group(1))

    return play_ids, apple_ids


def get_official_store_urls(system) -> tuple[str, str]:
    """Return canonical (google_play_url, apple_store_url) for a system from dedicated fields or urls_json."""
    gp_url = (getattr(system, "google_play_url", "") or "").strip()
    ap_url = (getattr(system, "apple_store_url", "") or "").strip()
    play_ids, apple_ids = _extract_store_ids_from_urls(system)
    if not gp_url and play_ids:
        gp_url = f"https://play.google.com/store/apps/details?id={play_ids[0]}&hl=pt_BR"
    if not ap_url and apple_ids:
        ap_url = f"https://apps.apple.com/br/app/id{apple_ids[0]}"
    return gp_url, ap_url


def system_has_official_app_stores(system) -> bool:
    """Return True if the system explicitly declares a Google Play Store or Apple App Store app link."""
    play_ids, apple_ids = _extract_store_ids_from_urls(system)
    return bool(play_ids or apple_ids)


def _fetch_google_play_meta_sync(pkg: str) -> tuple[float | None, int]:
    """Fetch official aggregate star score and total ratings count from Google Play (free, no key)."""
    try:
        from google_play_scraper import app as gp_app
    except ImportError:
        return None, 0
    try:
        info = gp_app(pkg, lang="pt", country="br") or {}
        score = info.get("score")
        ratings = int(info.get("ratings") or info.get("reviews") or 0)
        if score is not None and float(score) > 0:
            return round(float(score), 1), ratings
    except Exception as exc:
        logger.warning("Google Play metadata fetch failed (%s): %s", pkg, exc)
    return None, 0


async def _fetch_apple_meta(client: httpx.AsyncClient, app_id: str) -> tuple[float | None, int]:
    """Fetch official aggregate star score and total ratings count from Apple iTunes Lookup API (free, no key)."""
    try:
        resp = await client.get("https://itunes.apple.com/lookup", params={"id": app_id, "country": "br"})
        if resp.status_code != 200:
            return None, 0
        results = resp.json().get("results") or []
        if not results:
            return None, 0
        info = results[0]
        score = info.get("averageUserRating") or info.get("averageUserRatingForCurrentVersion")
        ratings = int(info.get("userRatingCount") or info.get("userRatingCountForCurrentVersion") or 0)
        if score is not None and float(score) > 0:
            return round(float(score), 1), ratings
    except Exception as exc:
        logger.warning("Apple App Store metadata fetch failed (%s): %s", app_id, exc)
    return None, 0


async def fetch_official_store_ratings(system, refresh: bool = False) -> dict[str, Any]:
    """
    Fetch official aggregate star ratings (including all historical ratings without text)
    from Google Play Store and Apple App Store ONLY for systems that explicitly register store URLs.
    """
    empty = {
        "official_store_stars": None,
        "official_store_ratings_count": 0,
        "google_play_stars": None,
        "google_play_ratings_count": 0,
        "apple_store_stars": None,
        "apple_store_ratings_count": 0,
    }
    play_ids, apple_ids = _extract_store_ids_from_urls(system)
    if not play_ids and not apple_ids:
        return empty

    cache_key = (tuple(play_ids), tuple(apple_ids))
    now_ts = time.time()
    if not refresh and cache_key in _OFFICIAL_STORE_CACHE:
        cached_at, cached_val = _OFFICIAL_STORE_CACHE[cache_key]
        if now_ts - cached_at < _OFFICIAL_STORE_TTL_SECONDS:
            return cached_val

    gp_stars: float | None = None
    gp_count = 0
    ap_stars: float | None = None
    ap_count = 0

    async with httpx.AsyncClient(timeout=12.0, follow_redirects=True) as client:
        gp_task = (
            asyncio.to_thread(_fetch_google_play_meta_sync, play_ids[0])
            if play_ids
            else asyncio.sleep(0, result=(None, 0))
        )
        ap_task = (
            _fetch_apple_meta(client, apple_ids[0])
            if apple_ids
            else asyncio.sleep(0, result=(None, 0))
        )
        (gp_stars, gp_count), (ap_stars, ap_count) = await asyncio.gather(gp_task, ap_task)

    weighted_num = 0.0
    weighted_den = 0
    if gp_stars is not None:
        w = max(1, gp_count)
        weighted_num += gp_stars * w
        weighted_den += w
    if ap_stars is not None:
        w = max(1, ap_count)
        weighted_num += ap_stars * w
        weighted_den += w

    combined_stars = round(weighted_num / weighted_den, 1) if weighted_den > 0 else None
    combined_count = gp_count + ap_count

    res = {
        "official_store_stars": combined_stars,
        "official_store_ratings_count": combined_count,
        "google_play_stars": gp_stars,
        "google_play_ratings_count": gp_count,
        "apple_store_stars": ap_stars,
        "apple_store_ratings_count": ap_count,
    }
    _OFFICIAL_STORE_CACHE[cache_key] = (now_ts, res)
    return res


async def _discover_apple_app_id(client: httpx.AsyncClient, system) -> tuple[str | None, str]:
    """Safely auto-discover an Apple App Store ID ONLY when the app's own title strictly matches system.name."""
    raw_name = (system.name or "").strip()
    name_parts = [p.strip(" ()[]-") for p in re.split(r"[()–—|]+", raw_name) if len(p.strip(" ()[]-")) >= 4]
    candidates = name_parts[:2] or ([raw_name] if len(raw_name) >= 4 else [])
    for term in candidates:
        clean_term = term.strip()
        if len(clean_term) < 4:
            continue
        try:
            resp = await client.get(
                "https://itunes.apple.com/search",
                params={"term": clean_term, "country": "br", "entity": "software", "limit": 5},
            )
            if resp.status_code != 200:
                continue
            for app in resp.json().get("results", []):
                track_name = str(app.get("trackName") or "").strip()
                seller = str(app.get("sellerName") or "").strip()
                desc = str(app.get("description") or "")[:500]
                track_url = str(app.get("trackViewUrl") or "")
                track_id = str(app.get("trackId") or "").strip()
                if not track_id or not track_name:
                    continue
                ok_match, reason = is_app_title_matching_system(
                    app_title=track_name,
                    app_context=f"{seller} {desc}",
                    app_url=track_url,
                    system=system,
                )
                if ok_match:
                    logger.info("Apple App Store matched '%s' (%s) for %s: %s", track_name, track_id, system.name, reason)
                    return track_id, track_name
        except Exception as exc:
            logger.warning("Apple App Store search failed (%s): %s", clean_term, exc)
    return None, ""


async def _fetch_apple_reviews(
    client: httpx.AsyncClient,
    app_id: str,
    app_label: str,
    system,
    max_reviews: int = 35,
) -> list[CollectedMention]:
    """Fetch recent public reviews from Apple's official iTunes RSS JSON feed (free, no key)."""
    mentions: list[CollectedMention] = []
    seen: set[str] = set()
    store_url = f"https://apps.apple.com/br/app/id{app_id}"

    for page in (1, 2):
        if len(mentions) >= max_reviews:
            break
        rss_url = f"https://itunes.apple.com/br/rss/customerreviews/page={page}/id={app_id}/sortBy=mostRecent/json"
        try:
            resp = await client.get(rss_url)
            if resp.status_code != 200:
                break
            entries = resp.json().get("feed", {}).get("entry", [])
            if not isinstance(entries, list):
                break
            for entry in entries:
                if not isinstance(entry, dict) or "im:rating" not in entry:
                    continue
                rating_raw = str(entry.get("im:rating", {}).get("label", "")).strip()
                title = strip_html(str(entry.get("title", {}).get("label", "")))
                body = strip_html(str(entry.get("content", {}).get("label", "")))
                author = strip_html(str(entry.get("author", {}).get("name", {}).get("label", "Usuário App Store")))
                updated_raw = str(entry.get("updated", {}).get("label", ""))
                entry_id = str(entry.get("id", {}).get("label", ""))

                full_body = f"{title}. {body}".strip(". ").strip() if title and title.lower() not in body.lower() else (body or title)
                if len(full_body) < 6:
                    continue
                dedup_key = entry_id or f"{author}|{full_body[:100]}"
                if dedup_key in seen:
                    continue
                seen.add(dedup_key)

                pub_dt = datetime.now(timezone.utc)
                if updated_raw:
                    try:
                        pub_dt = datetime.fromisoformat(updated_raw.replace("Z", "+00:00"))
                    except ValueError:
                        pass

                star_prefix = f"[Nota App Store: {rating_raw}/5★] " if rating_raw.isdigit() else ""
                mentions.append(
                    CollectedMention(
                        source_connector="app_stores",
                        platform="app_store",
                        content_type="comment",
                        parent_post_url=store_url,
                        title=f"Avaliação {rating_raw}★ na Apple App Store — {app_label or system.name}",
                        content=f"{star_prefix}{full_body}"[:2000],
                        url=store_url,
                        author=f"{author} (App Store)"[:180],
                        matched_keyword=f"Apple App Store ({rating_raw}★)",
                        published_at=pub_dt,
                        bypass_relevance=True,
                    )
                )
                if len(mentions) >= max_reviews:
                    break
        except Exception as exc:
            logger.warning("Apple RSS review fetch failed (app_id=%s, page=%s): %s", app_id, page, exc)
            break

    return mentions


def _fetch_google_play_reviews_sync(
    system,
    explicit_pkg_ids: list[str],
    max_reviews: int = 35,
) -> list[CollectedMention]:
    """Fetch public Google Play Store reviews via google-play-scraper (free, no key)."""
    try:
        from google_play_scraper import Sort, reviews as gp_reviews, search as gp_search
    except ImportError:
        logger.info("google-play-scraper not installed; skipping Google Play Store reviews.")
        return []

    pkg_targets: list[tuple[str, str]] = [(pkg, system.name) for pkg in explicit_pkg_ids]

    # Auto-discover Android app package ONLY when the app's own title strictly matches system.name
    if not pkg_targets:
        raw_name = (system.name or "").strip()
        name_parts = [p.strip(" ()[]-") for p in re.split(r"[()–—|]+", raw_name) if len(p.strip(" ()[]-")) >= 4]
        search_terms = name_parts[:2] or ([raw_name] if len(raw_name) >= 4 else [])
        for term in search_terms:
            if len(term.strip()) < 4:
                continue
            try:
                found = gp_search(term.strip(), n_hits=5, lang="pt", country="br") or []
                for app in found:
                    pkg = str(app.get("appId") or "").strip()
                    title = str(app.get("title") or "").strip()
                    dev = str(app.get("developer") or "").strip()
                    desc = str(app.get("description") or "")[:500]
                    if not pkg or not title:
                        continue
                    store_url = f"https://play.google.com/store/apps/details?id={pkg}"
                    ok_match, reason = is_app_title_matching_system(
                        app_title=title,
                        app_context=f"{dev} {desc}",
                        app_url=store_url,
                        system=system,
                    )
                    if ok_match:
                        logger.info("Google Play matched '%s' (%s) for %s: %s", title, pkg, system.name, reason)
                        pkg_targets.append((pkg, title))
                        break
                if pkg_targets:
                    break
            except Exception as exc:
                logger.warning("Google Play search failed (%s): %s", term, exc)

    mentions: list[CollectedMention] = []
    for pkg, app_label in pkg_targets[:2]:
        store_url = f"https://play.google.com/store/apps/details?id={pkg}&hl=pt_BR"
        try:
            result_list, _ = gp_reviews(
                pkg,
                lang="pt",
                country="br",
                sort=Sort.NEWEST,
                count=max_reviews,
            )
            for rev in result_list or []:
                body = strip_html(str(rev.get("content") or ""))
                if len(body) < 6:
                    continue
                score_val = int(rev.get("score") or 0)
                author = str(rev.get("userName") or "Usuário Google Play").strip()
                rev_at = rev.get("at")
                if isinstance(rev_at, datetime):
                    pub_dt = rev_at if rev_at.tzinfo else rev_at.replace(tzinfo=timezone.utc)
                else:
                    pub_dt = datetime.now(timezone.utc)

                star_prefix = f"[Nota Google Play: {score_val}/5★] " if 1 <= score_val <= 5 else ""
                mentions.append(
                    CollectedMention(
                        source_connector="app_stores",
                        platform="app_store",
                        content_type="comment",
                        parent_post_url=store_url,
                        title=f"Avaliação {score_val}★ na Google Play — {app_label}",
                        content=f"{star_prefix}{body}"[:2000],
                        url=store_url,
                        author=f"{author} (Google Play)"[:180],
                        matched_keyword=f"Google Play ({score_val}★)",
                        published_at=pub_dt,
                        bypass_relevance=True,
                    )
                )
        except Exception as exc:
            logger.warning("Google Play reviews fetch failed (%s): %s", pkg, exc)

    return mentions[:max_reviews]


class AppStoreReviewsConnector(BaseConnector):
    id = "app_stores"
    name = "Google Play & Apple App Store (Avaliações Reais)"
    category = "lojas_de_apps"
    description = (
        "Coleta avaliações e comentários reais (1 a 5 estrelas) da Google Play Store e Apple App Store "
        "EXCLUSIVAMENTE para sistemas que possuam o link oficial da loja cadastrado em URLs do Sistema."
    )
    requires_key = False
    env_var = ""
    platforms = ["app_store"]

    async def collect(
        self,
        system,
        runtime_config: dict[str, Any],
        max_results: int = 35,
        lookback_days: int = 365,
    ) -> list[CollectedMention]:
        # STRICT POLICY: Only collect mobile store reviews when the system explicitly registers
        # its official play.google.com or apps.apple.com URL in urls_json.
        # Web-only systems (e.g. SIMADE) will NEVER receive reviews from other apps.
        play_ids, apple_ids = _extract_store_ids_from_urls(system)
        if not play_ids and not apple_ids:
            return []

        mentions: list[CollectedMention] = []

        async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as client:
            tasks = []
            for aid in apple_ids[:2]:
                tasks.append(
                    _fetch_apple_reviews(client, aid, system.name, system, max_reviews=max(30, min(50, max_results)))
                )
            if play_ids:
                tasks.append(
                    asyncio.to_thread(
                        _fetch_google_play_reviews_sync,
                        system,
                        play_ids,
                        max(40, min(60, max_results + 15)),
                    )
                )
            results = await asyncio.gather(*tasks, return_exceptions=True)
            for batch in results:
                if isinstance(batch, list):
                    mentions.extend(batch)

        return mentions[: max_results * 2]
