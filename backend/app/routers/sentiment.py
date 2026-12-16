from __future__ import annotations

import asyncio
import csv
import io
import json
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.config import get_runtime_config
from app.connectors.base import CollectedMention
from app.connectors.open_web_social import (
    _extract_youtube_video_id,
    fetch_youtube_public_comments,
    fetch_youtube_video_description,
)
from app.connectors.social_paid import ApifySocialConnector
from app.database import get_db
from app.models import CitizenReview, Mention, MonitoredSystem
from app.schemas import (
    FetchPostCommentsRequest,
    ImportCommentsRequest,
    JobRunOut,
    MentionOut,
    ProblemDiagnosticsOut,
    ProjectStarRatingOut,
    ScanRequest,
    SentimentOverview,
    SentimentTrendPoint,
    TemporalAnalysisOut,
)
from app.services.gemini_client import call_gemini_interaction
from app.services.monitor_runner import ingest_collected_mentions, run_sentiment_scan
from app.services.problem_analytics import build_problem_diagnostics
from app.services.relevance import evaluate_mention_quality, evaluate_mention_relevance, strip_html
from app.services.sentiment import analyze_mentions_batch
from app.services.star_rating import _STAR_RATING_CACHE, build_project_star_ratings
from app.services.temporal import build_temporal_analysis, filter_mentions_by_scope, mention_timestamp

router = APIRouter(prefix="/api/sentiment", tags=["sentiment"])


def _serialize_mention(m: Mention, system_map: dict[int, str]) -> MentionOut:
    try:
        topics = json.loads(m.topics_json or "[]")
    except json.JSONDecodeError:
        topics = []
    return MentionOut(
        id=m.id,
        system_id=m.system_id,
        system_name=system_map.get(m.system_id, ""),
        source_connector=m.source_connector,
        platform=m.platform,
        content_type=getattr(m, "content_type", "mention") or "mention",
        parent_post_url=getattr(m, "parent_post_url", "") or "",
        title=m.title,
        content=m.content,
        url=m.url,
        author=m.author,
        matched_keyword=m.matched_keyword,
        published_at=m.published_at,
        sentiment=m.sentiment,
        sentiment_score=m.sentiment_score,
        confidence=m.confidence,
        topics=topics,
        summary=m.summary,
        sentiment_reason=getattr(m, "sentiment_reason", "") or "",
        evidence_quote=getattr(m, "evidence_quote", "") or "",
        is_crisis_signal=m.is_crisis_signal,
        analyzed_by=m.analyzed_by,
        collected_at=m.collected_at,
    )


@router.get("/overview", response_model=SentimentOverview)
def get_sentiment_overview(
    system_id: int | None = Query(default=None),
    days: int | None = Query(default=None, ge=1, le=730),
    source_scope: str = Query(default="external", pattern="^(external|store|all)$"),
    db: Session = Depends(get_db),
):
    q = db.query(Mention)
    if system_id is not None:
        q = q.filter(Mention.system_id == system_id)
    mentions = filter_mentions_by_scope(q.order_by(Mention.collected_at.asc()).all(), source_scope)
    if days is not None:
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        mentions = [m for m in mentions if mention_timestamp(m) >= cutoff]

    total = len(mentions)
    pos = sum(1 for m in mentions if m.sentiment == "positivo")
    neu = sum(1 for m in mentions if m.sentiment == "neutro")
    neg = sum(1 for m in mentions if m.sentiment == "negativo")
    crisis = sum(1 for m in mentions if m.is_crisis_signal)
    avg_score = round(sum(m.sentiment_score for m in mentions) / total, 2) if total else 0.0
    sentiment_index = int(round(((avg_score + 1.0) / 2.0) * 100)) if total else 50

    platform_counter: Counter[str] = Counter()
    topic_counter: Counter[str] = Counter()
    by_day: dict[str, dict] = defaultdict(lambda: {"positivo": 0, "neutro": 0, "negativo": 0, "scores": []})

    for m in mentions:
        platform_counter[m.platform] += 1
        try:
            for t in json.loads(m.topics_json or "[]"):
                topic_counter[str(t)] += 1
        except json.JSONDecodeError:
            pass
        dt = m.published_at or m.collected_at
        day_key = dt.strftime("%Y-%m-%d") if dt else "N/A"
        by_day[day_key][m.sentiment] += 1
        by_day[day_key]["scores"].append(m.sentiment_score)

    trend = [
        SentimentTrendPoint(
            date=day,
            positivo=vals["positivo"],
            neutro=vals["neutro"],
            negativo=vals["negativo"],
            avg_score=round(sum(vals["scores"]) / len(vals["scores"]), 2),
        )
        for day, vals in sorted(by_day.items())[-14:]
    ]

    return SentimentOverview(
        source_scope=source_scope,
        total_mentions=total,
        positive_count=pos,
        neutral_count=neu,
        negative_count=neg,
        crisis_count=crisis,
        avg_score=avg_score,
        sentiment_index=sentiment_index,
        by_platform=[{"platform": k, "count": v} for k, v in platform_counter.most_common(10)],
        top_topics=[{"topic": k, "count": v} for k, v in topic_counter.most_common(10)],
        trend=trend,
    )


@router.get("/temporal", response_model=TemporalAnalysisOut)
def get_temporal_analysis(
    system_id: int | None = Query(default=None),
    days: int = Query(default=30, ge=1, le=730),
    source_scope: str = Query(default="external", pattern="^(external|store|all)$"),
    db: Session = Depends(get_db),
):
    return build_temporal_analysis(db, system_id=system_id, days=days, source_scope=source_scope)


@router.get("/mentions", response_model=list[MentionOut])
def list_mentions(
    system_id: int | None = Query(default=None),
    sentiment: str | None = Query(default=None),
    platform: str | None = Query(default=None),
    source_scope: str = Query(default="external", pattern="^(external|store|all)$"),
    days: int | None = Query(default=None, ge=1, le=730),
    crisis_only: bool = Query(default=False),
    search: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    q = db.query(Mention)
    if system_id is not None:
        q = q.filter(Mention.system_id == system_id)
    if source_scope == "external":
        q = q.filter(
            Mention.source_connector.notin_(["portal_cidadao", "app_stores"]),
            Mention.platform.notin_(["portal_cidadao", "app_store"]),
        )
    elif source_scope == "store":
        q = q.filter(
            (Mention.source_connector.in_(["portal_cidadao", "app_stores"]))
            | (Mention.platform.in_(["portal_cidadao", "app_store"]))
        )
    if sentiment:
        q = q.filter(Mention.sentiment == sentiment)
    if platform:
        q = q.filter(Mention.platform == platform)
    if crisis_only:
        q = q.filter(Mention.is_crisis_signal == True)  # noqa: E712

    rows = q.order_by(Mention.collected_at.desc()).limit(limit * 2 if days else limit).all()
    if days is not None:
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        rows = [r for r in rows if mention_timestamp(r) >= cutoff]
    rows.sort(key=mention_timestamp, reverse=True)
    rows = rows[:limit]
    if search:
        s_lower = search.lower()
        rows = [
            r for r in rows
            if s_lower in r.title.lower()
            or s_lower in r.content.lower()
            or s_lower in r.summary.lower()
            or s_lower in r.author.lower()
        ]

    system_map = {s.id: s.name for s in db.query(MonitoredSystem.id, MonitoredSystem.name).all()}
    return [_serialize_mention(r, system_map) for r in rows]


@router.post("/scan", response_model=JobRunOut)
async def trigger_sentiment_scan(payload: ScanRequest, db: Session = Depends(get_db)):
    job = await run_sentiment_scan(
        db,
        system_id=payload.system_id,
        connector_ids=payload.connectors,
        lookback_days=payload.lookback_days or 365,
        trigger="manual",
    )
    return job


@router.post("/cleanup-irrelevant")
async def cleanup_irrelevant_mentions(
    system_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
):
    """Re-evaluate saved mentions (hydrating short YouTube descriptions to detect out-of-state DDDs/agencies) and remove false positives."""
    q = db.query(Mention)
    if system_id is not None:
        q = q.filter(Mention.system_id == system_id)
    mentions = q.all()
    all_systems = db.query(MonitoredSystem).all()
    systems_by_id = {s.id: s for s in all_systems}

    # Hydrate full descriptions for existing YouTube videos that only saved a 1-line snippet,
    # so out-of-state DDDs (e.g. DDD 15) or agencies (Detran-SP / Poupatempo) are detected and removed!
    yt_short = [
        m for m in mentions
        if m.source_connector != "seed"
        and m.platform == "youtube"
        and (m.content_type or "mention") != "comment"
        and m.url
        and len(m.content or "") < 400
    ]
    if yt_short:
        sem = asyncio.Semaphore(6)

        async def _hydrate_db_yt(m: Mention) -> None:
            async with sem:
                full_desc = await fetch_youtube_video_description(m.url)
                if full_desc and len(full_desc) > len(m.content or ""):
                    m.content = full_desc[:2000]

        await asyncio.gather(*(_hydrate_db_yt(m) for m in yt_short[:30]), return_exceptions=True)

    removed = 0
    cleaned_html = 0
    removed_parent_urls: set[tuple[int, str]] = set()
    for m in mentions:
        if m.source_connector == "seed":
            continue
        sys_obj = systems_by_id.get(m.system_id)
        if not sys_obj:
            continue
        other_systems = [s for s in all_systems if s.id != sys_obj.id]

        new_title = strip_html(m.title)
        new_content = strip_html(m.content)
        if new_title != m.title or new_content != m.content:
            m.title = new_title
            m.content = new_content
            cleaned_html += 1

        ok_quality, _ = evaluate_mention_quality(
            source_connector=m.source_connector,
            platform=m.platform,
            content_type=m.content_type or "mention",
            title=m.title,
            content=m.content,
            url=m.url or m.parent_post_url or "",
            system=sys_obj,
            other_systems=other_systems,
        )
        if not ok_quality:
            if m.content_type != "comment" and m.url:
                removed_parent_urls.add((m.system_id, m.url))
            db.delete(m)
            removed += 1
            continue

        # Direct comments extracted from an already-relevant post/app (via Apify/Meta/YouTube/App Stores/Storefront)
        # do not need to repeat the system name inside every short reply.
        if m.content_type == "comment" and m.source_connector in {
            "apify_social",
            "meta_api",
            "youtube",
            "open_web_social",
            "app_stores",
            "manual_import",
            "portal_cidadao",
        }:
            continue

        is_rel, _, _ = evaluate_mention_relevance(
            sys_obj,
            title=m.title,
            content=m.content,
            url=m.url,
            matched_keyword=m.matched_keyword,
            author=m.author,
        )
        if not is_rel:
            if m.content_type != "comment" and m.url:
                removed_parent_urls.add((m.system_id, m.url))
            db.delete(m)
            removed += 1

    # Cascade-remove child comments belonging to any parent video/post removed above (e.g. out-of-state videos)
    if removed_parent_urls:
        for sys_id_rm, purl_rm in removed_parent_urls:
            child_rows = (
                db.query(Mention)
                .filter(
                    Mention.system_id == sys_id_rm,
                    Mention.content_type == "comment",
                    Mention.parent_post_url == purl_rm,
                )
                .all()
            )
            for child in child_rows:
                db.delete(child)
                removed += 1

    db.commit()
    if removed > 0:
        if system_id is not None:
            for k in [key for key in list(_STAR_RATING_CACHE.keys()) if key[0] == system_id]:
                _STAR_RATING_CACHE.pop(k, None)
        else:
            _STAR_RATING_CACHE.clear()
    return {
        "evaluated": len(mentions),
        "removed": removed,
        "cleaned_html": cleaned_html,
    }


@router.post("/reanalyze")
async def reanalyze_mentions_sentiment(
    system_id: int | None = Query(default=None),
    only_missing_reason: bool = Query(default=False),
    db: Session = Depends(get_db),
):
    """Re-run AI sentiment analysis on existing mentions to ensure every item has a crisp 'por que da nota'."""
    runtime_config = get_runtime_config(db)
    q_sys = db.query(MonitoredSystem).filter(MonitoredSystem.is_active == True)  # noqa: E712
    if system_id is not None:
        q_sys = q_sys.filter(MonitoredSystem.id == system_id)
    systems = q_sys.all()

    updated = 0
    for sys_obj in systems:
        m_rows = db.query(Mention).filter(Mention.system_id == sys_obj.id).all()
        if only_missing_reason:
            m_rows = [
                m for m in m_rows
                if not (m.sentiment_reason or "").strip() or m.analyzed_by == "lexicon"
            ]
        if not m_rows:
            continue
        inputs = [
            {
                "platform": m.platform,
                "content_type": m.content_type or "mention",
                "title": m.title,
                "content": m.content,
            }
            for m in m_rows
        ]
        analyzed = await analyze_mentions_batch(sys_obj.name, sys_obj.description, inputs, runtime_config)
        for m, sent in zip(m_rows, analyzed):
            m.sentiment = sent["sentiment"]
            m.sentiment_score = sent["sentiment_score"]
            m.confidence = sent["confidence"]
            m.topics_json = json.dumps(sent["topics"], ensure_ascii=False)
            m.summary = sent["summary"]
            m.sentiment_reason = sent.get("sentiment_reason", "")
            m.evidence_quote = sent.get("evidence_quote", "")
            m.is_crisis_signal = sent["is_crisis_signal"]
            m.analyzed_by = sent["analyzed_by"]
            updated += 1

        for k in [key for key in list(_STAR_RATING_CACHE.keys()) if key[0] == sys_obj.id]:
            _STAR_RATING_CACHE.pop(k, None)

    db.commit()
    return {"reanalyzed": updated, "systems": len(systems)}


@router.get("/problems", response_model=ProblemDiagnosticsOut)
async def get_problem_diagnostics(
    system_id: int | None = Query(default=None),
    days: int | None = Query(default=365, ge=1, le=730),
    channel_group: str = Query(default="all", pattern="^(all|instagram_facebook|redes_sociais|internet|portal_cidadao)$"),
    source_scope: str = Query(default="external", pattern="^(external|store|all)$"),
    use_ai: bool = Query(default=True),
    db: Session = Depends(get_db),
):
    return await build_problem_diagnostics(
        db,
        system_id=system_id,
        days=days,
        channel_group=channel_group,
        use_ai=use_ai,
        source_scope=source_scope,
    )


@router.get("/star-ratings", response_model=list[ProjectStarRatingOut])
async def get_project_star_ratings(
    system_id: int | None = Query(default=None),
    days: int | None = Query(default=None, ge=1, le=730),
    source_scope: str = Query(default="external", pattern="^(external|store|all)$"),
    use_ai: bool = Query(default=True),
    refresh: bool = Query(default=False),
    db: Session = Depends(get_db),
):
    return await build_project_star_ratings(
        db,
        system_id=system_id,
        days=days,
        use_ai=use_ai,
        refresh=refresh,
        source_scope=source_scope,
    )


def _parse_comment_lines(raw_text: str) -> list[tuple[str, str]]:
    """Parse comments from 'Author | Comment', CSV (author,comment), or plain one-per-line text."""
    lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip()]
    if not lines:
        return []

    # Check if looks like CSV with header
    first_low = lines[0].lower()
    if ("," in lines[0] or ";" in lines[0]) and any(
        h in first_low for h in ("comment", "coment", "texto", "message", "mensagem", "text")
    ):
        delimiter = ";" if lines[0].count(";") > lines[0].count(",") else ","
        reader = csv.DictReader(io.StringIO("\n".join(lines)), delimiter=delimiter)
        parsed: list[tuple[str, str]] = []
        for row in reader:
            norm_row = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
            text = (
                norm_row.get("comment")
                or norm_row.get("comentario")
                or norm_row.get("comentário")
                or norm_row.get("text")
                or norm_row.get("texto")
                or norm_row.get("message")
                or norm_row.get("mensagem")
                or ""
            )
            author = (
                norm_row.get("author")
                or norm_row.get("autor")
                or norm_row.get("username")
                or norm_row.get("usuario")
                or norm_row.get("usuário")
                or "Usuário"
            )
            if text:
                parsed.append((author, text))
        if parsed:
            return parsed

    result: list[tuple[str, str]] = []
    for ln in lines:
        if "|" in ln:
            parts = ln.split("|", 1)
            author = parts[0].strip() or "Usuário"
            text = parts[1].strip()
        elif ":" in ln and len(ln.split(":", 1)[0]) <= 32 and ln.split(":", 1)[0].startswith("@"):
            parts = ln.split(":", 1)
            author = parts[0].strip()
            text = parts[1].strip()
        else:
            author = "Cidadão / Usuário"
            text = ln
        if len(text) >= 3:
            result.append((author, text))
    return result


@router.post("/import-comments")
async def import_social_comments(payload: ImportCommentsRequest, db: Session = Depends(get_db)):
    """Import comments pasted or exported from Instagram/Facebook/other networks and analyze sentiment & pain points."""
    system = db.query(MonitoredSystem).filter(MonitoredSystem.id == payload.system_id).first()
    if not system:
        raise HTTPException(status_code=404, detail="Sistema não encontrado")

    entries = _parse_comment_lines(payload.raw_text)
    if not entries:
        raise HTTPException(status_code=400, detail="Nenhum comentário válido encontrado no texto enviado.")

    now = datetime.now(timezone.utc)
    post_url = payload.post_url.strip()
    collected = [
        CollectedMention(
            source_connector="manual_import",
            platform=payload.platform,
            content_type="comment",
            parent_post_url=post_url,
            title=f"Comentário de {author} ({payload.platform.upper()})",
            content=text[:2000],
            url=post_url,
            author=author[:180],
            matched_keyword=f"Comentário {payload.platform}",
            published_at=now,
            bypass_relevance=True,
        )
        for author, text in entries[:150]
    ]

    runtime_config = get_runtime_config(db)
    saved, _filtered, crises = await ingest_collected_mentions(db, system, collected, runtime_config)
    return {
        "parsed": len(entries),
        "saved": saved,
        "duplicates_skipped": max(0, len(collected) - saved),
        "crisis_signals": len(crises),
    }


@router.post("/fetch-post-comments")
async def fetch_post_comments(payload: FetchPostCommentsRequest, db: Session = Depends(get_db)):
    """Extract public comments directly from a YouTube video URL (free) or an Instagram/Facebook post URL (Apify)."""
    system = db.query(MonitoredSystem).filter(MonitoredSystem.id == payload.system_id).first()
    if not system:
        raise HTTPException(status_code=404, detail="Sistema não encontrado")

    post_url = payload.post_url.strip()
    runtime_config = get_runtime_config(db)

    # Free direct YouTube comment extraction (no API key or Apify needed!)
    if _extract_youtube_video_id(post_url):
        collected = await fetch_youtube_public_comments(
            post_url, system, max_comments=payload.max_comments
        )
        saved, _filtered, crises = await ingest_collected_mentions(db, system, collected, runtime_config)
        return {
            "extracted": len(collected),
            "saved": saved,
            "crisis_signals": len(crises),
        }

    if not runtime_config.get("apify_token"):
        raise HTTPException(
            status_code=400,
            detail="Para Instagram/Facebook, configure o APIFY_TOKEN em Conectores & Acessos (ou cole um link do YouTube para extração gratuita, ou use a aba 'Importar Texto / CSV').",
        )

    apify = ApifySocialConnector()
    collected = await apify.collect_comments_from_post_url(
        post_url, system, runtime_config, max_comments=payload.max_comments
    )
    saved, _filtered, crises = await ingest_collected_mentions(db, system, collected, runtime_config)
    return {
        "extracted": len(collected),
        "saved": saved,
        "crisis_signals": len(crises),
    }


@router.delete("/mentions/{mention_id}", status_code=204)
def delete_mention(mention_id: int, db: Session = Depends(get_db)):
    obj = db.query(Mention).filter(Mention.id == mention_id).first()
    if obj:
        db.delete(obj)
        db.commit()
    return None


# ============================================================
# Management View for Public Store Citizen Reviews & Official Replies
# ============================================================
class AdminReplyRequest(BaseModel):
    reply: str = Field(..., min_length=2, max_length=2000)
    author: str = Field(default="Equipe Oficial", max_length=120)


def _serialize_mgmt_review(
    rev: CitizenReview,
    sys_map: dict[int, tuple[str, str, str]],
    include_email: bool = False,
) -> dict:
    sys_name, sys_slug, sys_access_scope = sys_map.get(rev.system_id, (f"Sistema #{rev.system_id}", "", "externo"))
    return {
        "id": rev.id,
        "system_id": rev.system_id,
        "system_name": sys_name,
        "system_slug": sys_slug,
        "system_access_scope": sys_access_scope,
        "author_name": rev.user.name if rev.user else "Cidadão",
        "author_email": (rev.user.email if (include_email and rev.user) else ""),
        "author_provider": rev.user.provider if rev.user else "local",
        "stars": rev.stars,
        "category": rev.category,
        "comment": rev.comment,
        "sentiment": rev.sentiment,
        "sentiment_reason": rev.sentiment_reason,
        "admin_reply": rev.admin_reply or "",
        "admin_reply_author": rev.admin_reply_author or "",
        "admin_replied_at": rev.admin_replied_at.isoformat() if rev.admin_replied_at else None,
        "created_at": rev.created_at.isoformat() if rev.created_at else None,
        "updated_at": rev.updated_at.isoformat() if rev.updated_at else None,
    }


@router.get("/citizen-reviews")
def list_management_citizen_reviews(
    request: Request,
    system_id: int | None = Query(default=None),
    access_scope: str | None = Query(default=None, pattern="^(all|externo|interno)$"),
    replied: str | None = Query(default=None, pattern="^(all|pending|replied)$"),
    stars: int | None = Query(default=None, ge=1, le=5),
    db: Session = Depends(get_db),
):
    sys_map = {
        s.id: (s.name, s.slug, getattr(s, "access_scope", "externo") or "externo")
        for s in db.query(MonitoredSystem).all()
    }

    q = db.query(CitizenReview)
    if system_id is not None:
        q = q.filter(CitizenReview.system_id == system_id)
    all_rows = q.order_by(CitizenReview.updated_at.desc()).all()

    if access_scope in {"externo", "interno"}:
        all_rows = [r for r in all_rows if sys_map.get(r.system_id, ("", "", "externo"))[2] == access_scope]

    total = len(all_rows)
    replied_count = sum(1 for r in all_rows if (r.admin_reply or "").strip())
    pending_count = total - replied_count
    avg_stars = round(sum(r.stars for r in all_rows) / total, 1) if total else 0.0

    filtered = all_rows
    if replied == "pending":
        filtered = [r for r in filtered if not (r.admin_reply or "").strip()]
    elif replied == "replied":
        filtered = [r for r in filtered if (r.admin_reply or "").strip()]
    if stars is not None:
        filtered = [r for r in filtered if r.stars == stars]

    is_admin = getattr(request.state, "auth_role", "admin") == "admin"

    return {
        "total": total,
        "pending_reply": pending_count,
        "replied": replied_count,
        "avg_stars": avg_stars,
        "reviews": [_serialize_mgmt_review(r, sys_map, include_email=is_admin) for r in filtered],
    }


@router.post("/citizen-reviews/{review_id}/reply")
def reply_citizen_review(
    review_id: int,
    payload: AdminReplyRequest,
    db: Session = Depends(get_db),
):
    rev = db.query(CitizenReview).filter(CitizenReview.id == review_id).first()
    if not rev:
        raise HTTPException(status_code=404, detail="Avaliação não encontrada.")

    rev.admin_reply = payload.reply.strip()
    rev.admin_reply_author = (payload.author or "Equipe Oficial").strip()[:120]
    rev.admin_replied_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(rev)

    sys_map = {
        s.id: (s.name, s.slug, getattr(s, "access_scope", "externo") or "externo")
        for s in db.query(MonitoredSystem).all()
    }
    return _serialize_mgmt_review(rev, sys_map, include_email=True)


@router.delete("/citizen-reviews/{review_id}/reply", status_code=204)
def delete_citizen_review_reply(review_id: int, db: Session = Depends(get_db)):
    rev = db.query(CitizenReview).filter(CitizenReview.id == review_id).first()
    if not rev:
        raise HTTPException(status_code=404, detail="Avaliação não encontrada.")
    rev.admin_reply = ""
    rev.admin_reply_author = ""
    rev.admin_replied_at = None
    db.commit()
    return None


@router.post("/citizen-reviews/{review_id}/suggest-reply")
async def suggest_citizen_review_reply(review_id: int, db: Session = Depends(get_db)):
    rev = db.query(CitizenReview).filter(CitizenReview.id == review_id).first()
    if not rev:
        raise HTTPException(status_code=404, detail="Avaliação não encontrada.")
    sys_obj = db.query(MonitoredSystem).filter(MonitoredSystem.id == rev.system_id).first()
    sys_name = sys_obj.name if sys_obj else "nosso sistema"
    author_first = (rev.user.name.split()[0] if (rev.user and rev.user.name) else "cidadão")

    runtime_config = get_runtime_config(db)
    api_key = runtime_config.get("gemini_api_key", "")
    model = runtime_config.get("gemini_model", "gemini-3.5-flash-lite")

    if api_key:
        prompt = f"""Escreva uma resposta oficial curta, educada, empática e institucional em português do Brasil (2 a 4 frases, sem inventar prazos ou dados falsos) para a avaliação abaixo recebida na loja pública do sistema "{sys_name}".

Autor: {author_first}
Nota dada: {rev.stars} de 5 estrelas
Categoria: {rev.category}
Comentário do usuário: "{rev.comment}"

Retorne APENAS o texto da resposta oficial pronta para publicação (sem aspas em volta e sem markdown)."""
        text_out, _, err = await asyncio.to_thread(
            call_gemini_interaction,
            api_key,
            prompt,
            model,
            False,
            "Você é o responsável pelo atendimento oficial ao cidadão de sistemas públicos digitais. Seja respeitoso, claro e objetivo.",
        )
        if not err and text_out and len(text_out.strip()) >= 15:
            return {"suggested_reply": text_out.strip()[:1200], "generated_by": model}

    # Clean deterministic fallback
    if rev.stars >= 4:
        fallback = (
            f"Olá, {author_first}! Muito obrigado pela sua avaliação de {rev.stars} estrelas sobre o {sys_name}. "
            f"Ficamos felizes em saber que a ferramenta está ajudando no seu dia a dia e seguimos trabalhando para evoluir cada vez mais."
        )
    else:
        fallback = (
            f"Olá, {author_first}! Agradecemos por compartilhar seu relato sobre o {sys_name}. "
            f"Sua observação já foi registrada pela nossa equipe técnica para análise e priorização de melhorias no atendimento."
        )
    return {"suggested_reply": fallback, "generated_by": "modelo_padrao"}
