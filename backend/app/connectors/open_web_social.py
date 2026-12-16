from __future__ import annotations

import asyncio
import json
import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlparse

import httpx

from app.connectors.base import (
    BaseConnector,
    CollectedMention,
    infer_platform_from_url,
)
from app.services.relevance import (
    build_system_profile_tokens,
    evaluate_comment_relevance,
    evaluate_mention_quality,
    strip_html,
)

logger = logging.getLogger(__name__)


def _parse_relative_pt_date(label: str) -> datetime:
    """Parse Portuguese/English YouTube relative timestamps (e.g. 'há 7 meses', '3 weeks ago')."""
    now = datetime.now(timezone.utc)
    low = (label or "").lower()
    m = re.search(r"(\d+)\s*(minuto|hora|dia|semana|m[eê]s|ano|minute|hour|day|week|month|year)", low)
    if not m:
        return now
    qty = int(m.group(1))
    unit = m.group(2)
    if unit.startswith(("minuto", "minute")):
        return now - timedelta(minutes=qty)
    if unit.startswith(("hora", "hour")):
        return now - timedelta(hours=qty)
    if unit.startswith(("dia", "day")):
        return now - timedelta(days=qty)
    if unit.startswith(("semana", "week")):
        return now - timedelta(weeks=qty)
    if unit.startswith(("m", "month")):
        return now - timedelta(days=qty * 30)
    if unit.startswith(("ano", "year")):
        return now - timedelta(days=qty * 365)
    return now


async def fetch_youtube_video_description(
    video_url: str,
    client: httpx.AsyncClient | None = None,
) -> str:
    """Fetch the full public description (shortDescription) of a YouTube video so state/DDD signals are never missed."""
    vid = _extract_youtube_video_id(video_url)
    if not vid:
        return ""
    watch_url = f"https://www.youtube.com/watch?v={vid}"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
        "Accept-Language": "pt-BR,pt;q=0.9",
    }
    try:
        if client is not None:
            resp = await client.get(watch_url)
        else:
            async with httpx.AsyncClient(timeout=10.0, follow_redirects=True, headers=headers) as owned:
                resp = await owned.get(watch_url)
        if resp.status_code != 200:
            return ""
        m = re.search(r'"shortDescription":"((?:\\.|[^"\\])*)"', resp.text)
        if not m:
            return ""
        desc = json.loads(f'"{m.group(1)}"')
        return strip_html(str(desc or ""))[:2000]
    except Exception:
        return ""


async def _search_youtube_public(query: str, max_items: int = 8) -> list[dict[str, Any]]:
    """
    Fetch clean, direct YouTube video results from YouTube's public search page
    and hydrate their full descriptions so geographic/DDD validation inspects the real description.
    """
    if not query:
        return []
    results: list[dict[str, Any]] = []
    try:
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept-Language": "pt-BR,pt;q=0.9",
        }
        async with httpx.AsyncClient(timeout=15.0, follow_redirects=True, headers=headers) as client:
            resp = await client.get(
                "https://www.youtube.com/results",
                params={"search_query": query},
            )
            if resp.status_code != 200:
                return []
            m = re.search(r"var ytInitialData = (\{.*?\});</script>", resp.text)
            if not m:
                return []
            data = json.loads(m.group(1))
            sections = (
                data.get("contents", {})
                .get("twoColumnSearchResultsRenderer", {})
                .get("primaryContents", {})
                .get("sectionListRenderer", {})
                .get("contents", [])
            )
            seen_ids: set[str] = set()
            for sec in sections:
                for item in sec.get("itemSectionRenderer", {}).get("contents", []):
                    v = item.get("videoRenderer")
                    if not isinstance(v, dict):
                        continue
                    vid = str(v.get("videoId") or "").strip()
                    if not vid or vid in seen_ids:
                        continue
                    seen_ids.add(vid)
                    title = "".join(t.get("text", "") for t in v.get("title", {}).get("runs", [])).strip()
                    channel = "".join(t.get("text", "") for t in v.get("ownerText", {}).get("runs", [])).strip()
                    pub_label = str(v.get("publishedTimeText", {}).get("simpleText") or "")
                    snippets = [
                        "".join(r.get("text", "") for r in sn.get("snippetText", {}).get("runs", []))
                        for sn in (v.get("detailedMetadataSnippets") or [])
                    ]
                    desc = " ".join(s.strip() for s in snippets if s.strip())
                    results.append(
                        {
                            "title": strip_html(title),
                            "body": strip_html(desc or title),
                            "url": f"https://www.youtube.com/watch?v={vid}",
                            "author_override": channel or "YouTube",
                            "published_at": _parse_relative_pt_date(pub_label),
                            "matched_keyword": f"{query} (YouTube)",
                            "hint_platform": "youtube",
                        }
                    )
                    if len(results) >= max_items:
                        break
                if len(results) >= max_items:
                    break

            # Hydrate full descriptions in parallel (catches out-of-state DDDs like DDD 15 or Detran-SP hidden beyond the 1-line snippet!)
            if results:
                sem = asyncio.Semaphore(6)

                async def _hydrate(row: dict[str, Any]) -> None:
                    async with sem:
                        full_desc = await fetch_youtube_video_description(row["url"], client=client)
                        if full_desc and len(full_desc) > len(row["body"]):
                            row["body"] = full_desc

                await asyncio.gather(*(_hydrate(r) for r in results), return_exceptions=True)
    except Exception as exc:
        logger.warning("Direct YouTube public search failed (%s): %s", query[:80], exc)
    return results


def _extract_youtube_video_id(url: str) -> str | None:
    if not url:
        return None
    m = re.search(r"(?:v=|youtu\.be/|/shorts/)([A-Za-z0-9_-]{11})", url)
    return m.group(1) if m else None


def _find_comments_continuation(obj: Any) -> str | None:
    """Recursively find YouTube's comment-item-section continuation token inside ytInitialData."""
    if isinstance(obj, dict):
        if obj.get("sectionIdentifier") == "comment-item-section":
            for item in obj.get("contents") or []:
                tok = (
                    item.get("continuationItemRenderer", {})
                    .get("continuationEndpoint", {})
                    .get("continuationCommand", {})
                    .get("token")
                )
                if tok:
                    return str(tok)
        if obj.get("targetId") == "comments-section":
            for item in obj.get("contents") or []:
                tok = (
                    item.get("continuationItemRenderer", {})
                    .get("continuationEndpoint", {})
                    .get("continuationCommand", {})
                    .get("token")
                )
                if tok:
                    return str(tok)
        for v in obj.values():
            found = _find_comments_continuation(v)
            if found:
                return found
    elif isinstance(obj, list):
        for elem in obj:
            found = _find_comments_continuation(elem)
            if found:
                return found
    return None


def _collect_comment_payloads(obj: Any, out: list[dict[str, str]]) -> None:
    """Extract both modern YouTube commentEntityPayload and legacy commentRenderer entries."""
    if isinstance(obj, dict):
        if "commentEntityPayload" in obj and isinstance(obj["commentEntityPayload"], dict):
            payload = obj["commentEntityPayload"]
            props = payload.get("properties") or {}
            author_obj = payload.get("author") or {}
            text = str((props.get("content") or {}).get("content") or "").strip()
            author = str(author_obj.get("displayName") or "Usuário YouTube").strip()
            pub = str(props.get("publishedTime") or "")
            if text:
                out.append({"text": text, "author": author, "published": pub})
        elif "commentRenderer" in obj and isinstance(obj["commentRenderer"], dict):
            cr = obj["commentRenderer"]
            runs = (cr.get("contentText") or {}).get("runs") or []
            text = "".join(str(r.get("text", "")) for r in runs).strip()
            author = str((cr.get("authorText") or {}).get("simpleText") or "Usuário YouTube").strip()
            pub_runs = (cr.get("publishedTimeText") or {}).get("runs") or []
            pub = "".join(str(r.get("text", "")) for r in pub_runs).strip()
            if text:
                out.append({"text": text, "author": author, "published": pub})
        for v in obj.values():
            _collect_comment_payloads(v, out)
    elif isinstance(obj, list):
        for elem in obj:
            _collect_comment_payloads(elem, out)


async def fetch_youtube_public_comments(
    video_url: str,
    system,
    max_comments: int = 25,
) -> list[CollectedMention]:
    """Fetch public user comments directly from a YouTube video without requiring a YouTube API key."""
    vid = _extract_youtube_video_id(video_url)
    if not vid:
        return []

    watch_url = f"https://www.youtube.com/watch?v={vid}"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
        "Accept-Language": "pt-BR,pt;q=0.9",
    }
    mentions: list[CollectedMention] = []
    try:
        async with httpx.AsyncClient(timeout=18.0, follow_redirects=True, headers=headers) as client:
            resp = await client.get(watch_url)
            if resp.status_code != 200:
                return []
            html_body = resp.text
            # Extract parent video title so AI sentiment analysis knows the exact video context for each comment
            parent_title = ""
            meta_t = re.search(r'<meta\s+name="title"\s+content="([^"]+)"', html_body)
            if meta_t:
                parent_title = strip_html(meta_t.group(1))
            else:
                tag_t = re.search(r"<title>(.*?)</title>", html_body, flags=re.IGNORECASE | re.DOTALL)
                if tag_t:
                    parent_title = re.sub(r"\s*-\s*YouTube\s*$", "", strip_html(tag_t.group(1)), flags=re.IGNORECASE).strip()

            key_m = re.search(r'"INNERTUBE_API_KEY":"([^"]+)"', html_body)
            ver_m = re.search(r'"INNERTUBE_CLIENT_VERSION":"([^"]+)"', html_body)
            init_m = re.search(r"var ytInitialData = (\{.*?\});</script>", html_body)
            if not (key_m and init_m):
                return []

            api_key = key_m.group(1)
            client_ver = ver_m.group(1) if ver_m else "2.20250101.00.00"
            init_data = json.loads(init_m.group(1))
            token = _find_comments_continuation(init_data)
            if not token:
                return []

            raw_comments: list[dict[str, str]] = []
            cur_token: str | None = token
            for _page in range(3):
                if not cur_token or len(raw_comments) >= max_comments * 2:
                    break
                next_resp = await client.post(
                    f"https://www.youtube.com/youtubei/v1/next?key={api_key}",
                    json={
                        "context": {
                            "client": {
                                "clientName": "WEB",
                                "clientVersion": client_ver,
                                "hl": "pt",
                                "gl": "BR",
                            }
                        },
                        "continuation": cur_token,
                    },
                )
                if next_resp.status_code != 200:
                    break
                page_json = next_resp.json()
                _collect_comment_payloads(page_json, raw_comments)
                # Look for next-page continuation token inside response
                next_tok = None
                for ep in (page_json.get("onResponseReceivedEndpoints") or []):
                    items = (
                        ep.get("reloadContinuationItemsCommand", {}).get("continuationItems")
                        or ep.get("appendContinuationItemsAction", {}).get("continuationItems")
                        or []
                    )
                    for it in items:
                        tok_cand = (
                            it.get("continuationItemRenderer", {})
                            .get("continuationEndpoint", {})
                            .get("continuationCommand", {})
                            .get("token")
                        )
                        if tok_cand:
                            next_tok = str(tok_cand)
                cur_token = next_tok if next_tok and next_tok != cur_token else None

            seen_texts: set[str] = set()
            for c in raw_comments:
                text = strip_html(c.get("text", ""))
                if not text or text.lower() in seen_texts:
                    continue
                seen_texts.add(text.lower())
                ok_comment, _ = evaluate_comment_relevance(system, text)
                if not ok_comment:
                    continue
                author = strip_html(c.get("author") or "Usuário YouTube")[:180]
                mentions.append(
                    CollectedMention(
                        source_connector="open_web_social",
                        platform="youtube",
                        content_type="comment",
                        parent_post_url=watch_url,
                        title=f"Comentário de {author} (YouTube)",
                        content=text[:2000],
                        url=watch_url,
                        author=author,
                        matched_keyword=f"Comentário YouTube ({system.name})",
                        published_at=_parse_relative_pt_date(c.get("published", "")),
                        bypass_relevance=True,
                        extra={"parent_title": parent_title} if parent_title else {},
                    )
                )
                if len(mentions) >= max_comments:
                    break
    except Exception as exc:
        logger.warning("Public YouTube comments fetch failed (%s): %s", watch_url, exc)

    return mentions


def _timelimit_from_days(lookback_days: int) -> str | None:
    if lookback_days <= 7:
        return "w"
    if lookback_days <= 31:
        return "m"
    if lookback_days <= 366:
        return "y"
    return None


def _extract_author_from_url(url: str, platform: str) -> str:
    try:
        parsed = urlparse(url)
        parts = [p for p in parsed.path.split("/") if p]
        if platform == "instagram" and parts and parts[0] not in {"p", "reel", "reels", "explore", "stories"}:
            return f"@{parts[0]}"
        if platform == "facebook" and parts and parts[0] not in {"posts", "watch", "photo", "share", "groups"}:
            return parts[0]
        if platform == "x" and parts and parts[0] not in {"i", "search", "hashtag"}:
            return f"@{parts[0]}"
        if platform == "youtube":
            return "YouTube"
        return parsed.netloc.replace("www.", "") or platform
    except Exception:
        return platform


def _parse_video_date(raw: Any) -> datetime:
    if not raw:
        return datetime.now(timezone.utc)
    try:
        dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return datetime.now(timezone.utc)


def _run_ddgs_queries_sync(
    queries: list[tuple[str, str, str]],
    video_query: str,
    primary_label: str,
    timelimit: str | None,
    per_query_limit: int = 5,
) -> list[dict[str, Any]]:
    """Run polite public web/social & video queries using DDGS synchronously inside a worker thread."""
    from ddgs import DDGS

    results: list[dict[str, Any]] = []
    seen_urls: set[str] = set()

    with DDGS() as ddgs:
        # 1. Structured Video/Reel Search (returns clean YouTube + Instagram permalinks & real dates!)
        if video_query:
            try:
                vids = ddgs.videos(
                    video_query,
                    region="br-pt",
                    safesearch="moderate",
                    timelimit=timelimit,
                    max_results=8,
                )
                for v in vids or []:
                    href = str(v.get("content") or v.get("href") or "").strip()
                    if not href or href in seen_urls:
                        continue
                    seen_urls.add(href)
                    pub_name = str(v.get("uploader") or v.get("publisher") or "").strip()
                    results.append(
                        {
                            "title": strip_html(str(v.get("title") or "")),
                            "body": strip_html(str(v.get("description") or v.get("title") or "")),
                            "url": href,
                            "author_override": pub_name,
                            "published_at": _parse_video_date(v.get("published")),
                            "matched_keyword": f"{primary_label} (Vídeo/Reel)",
                            "hint_platform": infer_platform_from_url(href, default="youtube"),
                        }
                    )
            except Exception as exc:
                logger.warning("DDGS videos query failed (%s): %s", video_query[:80], exc)

        # 2. Public Web & Social text search
        for query_str, label, hint_platform in queries:
            try:
                rows = ddgs.text(
                    query_str,
                    region="br-pt",
                    safesearch="moderate",
                    timelimit=timelimit,
                    max_results=per_query_limit,
                )
                for r in rows or []:
                    href = str(r.get("href") or r.get("link") or "").strip()
                    if not href or href in seen_urls:
                        continue
                    seen_urls.add(href)
                    results.append(
                        {
                            "title": strip_html(str(r.get("title") or "")),
                            "body": strip_html(str(r.get("body") or r.get("snippet") or "")),
                            "url": href,
                            "matched_keyword": label,
                            "hint_platform": hint_platform,
                        }
                    )
            except Exception as exc:
                logger.warning("DDGS query failed (%s): %s", query_str[:80], exc)

    return results


class OpenWebSocialConnector(BaseConnector):
    id = "open_web_social"
    name = "Busca Aberta Redes Sociais & Web (Gratuito)"
    category = "redes_sociais"
    description = (
        "Varre posts, vídeos e páginas públicas no Instagram, Facebook, YouTube, X, LinkedIn, "
        "Reclame Aqui e web aberta gratuitamente (sem precisar de cartão ou API paga)."
    )
    requires_key = False
    env_var = ""
    platforms = ["instagram", "facebook", "youtube", "x", "linkedin", "reclame_aqui", "web"]

    async def collect(
        self,
        system,
        runtime_config: dict[str, Any],
        max_results: int = 18,
        lookback_days: int = 365,
    ) -> list[CollectedMention]:
        profile = build_system_profile_tokens(system)
        strong = profile["strong_phrases"][:2]
        short = profile["short_identity"][:2]
        name_parts = profile.get("name_parts", [])
        subject_display = profile.get("subject_display_words", [])
        brand_variants = profile.get("brand_variants", [])
        identity_terms = strong or short or [system.name]

        geo_terms = profile.get("geo_terms", [])
        geo_single = geo_terms[0] if geo_terms else ""
        geo_uf = profile.get("state_uf", "")
        geo_anchor = ""
        if geo_terms:
            geo_parts = [f'"{g}"' if " " in g else g for g in geo_terms[:2]]
            geo_anchor = f" ({' OR '.join(geo_parts)})" if len(geo_parts) > 1 else f" {geo_parts[0]}"

        is_compound_service = len(name_parts) >= 2 and len(subject_display) >= 2
        if is_compound_service:
            brand_label = name_parts[0]
            subj_words = " ".join(subject_display[:3])
            subj_pair = " ".join([subject_display[0], subject_display[-1]])
            primary_label = f"{brand_label} {subj_pair}"
            clean_natural = f'"{brand_label}" {subj_pair}'
            alt_natural = f'"{brand_variants[0]}" {subj_pair}' if brand_variants else f"{brand_label} {subj_words}"
            already_has_geo = any(g.lower() in primary_label.lower() for g in geo_terms if g)
            geo_suffix = f" {geo_uf or geo_single}" if (geo_uf or geo_single) and not already_has_geo else ""
            video_query = f"{brand_label} {subj_words}{geo_suffix}".strip()

            queries: list[tuple[str, str, str]] = [
                # Clean, simple Instagram queries anchored to the configured state/MG (captures local MG portals like @portal_campo_belo!)
                (f"site:instagram.com {clean_natural}{geo_suffix}", f"{primary_label} (Instagram)", "instagram"),
                (f"site:instagram.com {alt_natural}{geo_suffix}", f"{primary_label} (Instagram)", "instagram"),
                (f"site:instagram.com {subj_words}{geo_suffix}", f"{subj_words} (Instagram)", "instagram"),
                (f"site:instagram.com/p/ {subj_pair}{geo_suffix}", f"{subj_pair} (Instagram Posts)", "instagram"),
                (f"site:instagram.com/reel/ {subj_pair}{geo_suffix}", f"{subj_pair} (Instagram Reels)", "instagram"),
                # Facebook, YouTube & Regional News / Web
                (f"site:facebook.com {clean_natural}{geo_suffix}", f"{primary_label} (Facebook)", "facebook"),
                (f"site:facebook.com {subj_words}{geo_suffix}", f"{subj_words} (Facebook)", "facebook"),
                (f"site:youtube.com {clean_natural}{geo_suffix}", f"{primary_label} (YouTube)", "youtube"),
                (f"{clean_natural}{geo_suffix}", f"{primary_label} (Matérias & Web)", "web"),
                (f"{alt_natural}{geo_suffix}", f"{primary_label} (Matérias & Web)", "web"),
                (f"{subj_words}{geo_suffix} (portal OR digital OR online OR detran OR cet)", f"{subj_words} (Notícias/Web)", "web"),
                (f"site:reclameaqui.com.br {clean_natural}{geo_suffix}", f"{primary_label} (Reclame Aqui)", "reclame_aqui"),
                (f"(site:x.com OR site:linkedin.com OR site:tiktok.com) {subj_words}{geo_suffix}", f"{primary_label} (X/LinkedIn/TikTok)", "web"),
            ]
        else:
            # Classic branded system (e.g. "DED+", "SIMADE", "Minha Escola MG")
            id_clause = (
                f"({' OR '.join(f'\"{t}\"' for t in identity_terms[:2])})"
                if len(identity_terms) > 1
                else f'"{identity_terms[0]}"'
            )
            primary_label = identity_terms[0]
            primary_low = primary_label.lower()
            already_has_geo = any(g.lower() in primary_low for g in geo_terms if g)
            effective_geo = "" if already_has_geo else geo_anchor
            geo_short = "" if already_has_geo else (f" {geo_uf or geo_single}" if (geo_uf or geo_single) else "")
            video_query = f"{primary_label} {geo_terms[0]}" if (geo_terms and not already_has_geo) else primary_label

            queries = [
                (f'site:instagram.com "{primary_label}"{geo_short}', f"{primary_label} (Instagram)", "instagram"),
                (f'site:instagram.com/p/ "{primary_label}"', f"{primary_label} (Instagram Posts)", "instagram"),
                (f"site:instagram.com {id_clause}{effective_geo}", f"{primary_label} (Instagram)", "instagram"),
                (f'site:facebook.com "{primary_label}"{geo_short}', f"{primary_label} (Facebook)", "facebook"),
                (f"site:youtube.com {id_clause}{effective_geo}", f"{primary_label} (YouTube)", "youtube"),
                (f'"{primary_label}"{effective_geo} (youtube OR instagram OR facebook OR tiktok)', f"{primary_label} (Redes Sociais)", "web"),
                (f"site:reclameaqui.com.br {id_clause}{effective_geo}", f"{primary_label} (Reclame Aqui)", "reclame_aqui"),
                (f"(site:x.com OR site:linkedin.com OR site:tiktok.com) {id_clause}{effective_geo}", f"{primary_label} (X/LinkedIn/TikTok)", "web"),
                (f"{id_clause}{effective_geo} (reclamação OR erro OR lentidão OR avaliação OR opinião OR elogio)", f"{primary_label} (Opiniões Web)", "web"),
            ]

        timelimit = _timelimit_from_days(lookback_days) if lookback_days <= 31 else None
        yt_queries = [video_query]
        if is_compound_service:
            # Also search YouTube with a shorter natural subject query (e.g. "Transferência Veículo MG")
            # so citizen videos like "Transferência de veículos online (Veículo não aparece no MG cidadão)" are found!
            short_yt = f"{subj_pair}{geo_suffix}".strip()
            if short_yt and short_yt.lower() != video_query.lower():
                yt_queries.append(short_yt)

        yt_tasks = [_search_youtube_public(q, max_items=15) for q in yt_queries]
        gathered = await asyncio.gather(
            *yt_tasks,
            asyncio.to_thread(_run_ddgs_queries_sync, queries, video_query, primary_label, timelimit, 12),
        )
        yt_rows: list[dict[str, Any]] = []
        for batch in gathered[:-1]:
            yt_rows.extend(batch)
        ddgs_rows = gathered[-1]
        seen_all: set[str] = set()
        raw_rows: list[dict[str, Any]] = []
        for row in yt_rows + ddgs_rows:
            u = row.get("url", "")
            if u and u not in seen_all:
                seen_all.add(u)
                raw_rows.append(row)

        mentions: list[CollectedMention] = []
        now = datetime.now(timezone.utc)
        for row in raw_rows:
            if len(mentions) >= max_results:
                break
            url = row["url"]
            platform = infer_platform_from_url(url, default=row["hint_platform"])
            author = row.get("author_override") or _extract_author_from_url(url, platform)
            title = row["title"] or f"Publicação sobre {system.name}"
            content = row["body"] or title
            content_type = "post" if platform in {"instagram", "facebook", "x", "linkedin", "youtube"} else "mention"
            pub_dt = row.get("published_at") or now

            ok_quality, quality_reason = evaluate_mention_quality(
                source_connector=self.id,
                platform=platform,
                content_type=content_type,
                title=title,
                content=content,
                url=url,
                system=system,
            )
            if not ok_quality:
                logger.info("Skipped low-trust web search result (%s): %s", url[:80], quality_reason)
                continue

            mentions.append(
                CollectedMention(
                    source_connector=self.id,
                    platform=platform,
                    content_type=content_type,
                    parent_post_url=url if content_type == "post" else "",
                    title=title[:480],
                    content=content[:2000],
                    url=url[:990],
                    author=author[:180],
                    matched_keyword=row["matched_keyword"][:180],
                    published_at=pub_dt,
                )
            )

        return mentions
