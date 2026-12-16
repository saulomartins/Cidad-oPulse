from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.config import get_runtime_config
from app.connectors.app_stores import fetch_official_store_ratings, system_has_official_app_stores
from app.models import CitizenReview, Mention, MonitoredSystem
from app.services.gemini_client import call_gemini_interaction, extract_json_payload
from app.services.sentiment import extract_explicit_store_stars
from app.services.temporal import filter_mentions_by_scope, is_store_mention, mention_timestamp

logger = logging.getLogger(__name__)

# In-memory cache keyed by (system_id, source_scope, total_mentions, latest_mention_id, days, use_ai)
_STAR_RATING_CACHE: dict[tuple[int, str, int, int, int | None, bool], dict[str, Any]] = {}


def _mention_to_star_int(m: Mention) -> int:
    """Map an individual mention/comment into an App-Store 1..5 star integer (honoring explicit Play/App Store stars)."""
    explicit = extract_explicit_store_stars(m.title or "", m.content or "")
    if explicit is not None:
        return explicit

    score = float(m.sentiment_score or 0.0)
    sent = (m.sentiment or "neutro").lower()

    if sent == "positivo":
        return 5 if score >= 0.55 else 4
    if sent == "negativo":
        if m.is_crisis_signal or score <= -0.55:
            return 1
        return 2
    # neutro
    if score >= 0.25:
        return 4
    if score <= -0.25:
        return 2
    return 3


def _label_from_stars(stars: float, total: int) -> str:
    if total == 0:
        return "Sem avaliações"
    if stars >= 4.5:
        return "Excelente"
    if stars >= 4.0:
        return "Muito Bom"
    if stars >= 3.3:
        return "Bom com Ressalvas"
    if stars >= 2.5:
        return "Regular"
    if stars >= 1.8:
        return "Atenção"
    return "Crítico"


def _build_deterministic_explanation(
    system_name: str,
    stars: float,
    mentions: list[Mention],
    news_stars: float | None,
    social_stars: float | None,
    posts_stars: float | None = None,
    comments_stars: float | None = None,
    store_stars: float | None = None,
    source_scope: str = "external",
    has_official_app_stores: bool = False,
    official_store_stars: float | None = None,
    official_store_ratings_count: int = 0,
    written_reviews_stars: float | None = None,
) -> tuple[str, str, str, list[str], list[str]]:
    total = len(mentions)
    if total == 0:
        if source_scope == "store" and has_official_app_stores:
            if official_store_stars is not None:
                ratings_str = (
                    f"{official_store_ratings_count:,}".replace(",", ".")
                    if official_store_ratings_count > 0
                    else "histórico"
                )
                return (
                    f"Nas lojas oficiais (Google Play / Apple App Store), {system_name} possui nota acumulada de {official_store_stars:.1f} de 5 estrelas ({ratings_str} avaliações totais). "
                    "Execute uma varredura de sentimento para coletar os comentários escritos recentes das lojas e detalhar elogios e críticas.",
                    f"Nota oficial consolidada de {official_store_stars:.1f}★ nas lojas oficiais ({ratings_str} avaliações).",
                    "Ainda não há comentários escritos recentes coletados das lojas para detalhar críticas pontuais.",
                    [],
                    [],
                )
            return (
                f"{system_name} possui aplicativo vinculado às lojas oficiais (Google Play / Apple App Store), mas ainda não há avaliações coletadas. Execute uma varredura para sincronizar os comentários das lojas.",
                "",
                "",
                [],
                [],
            )
        if source_scope == "store":
            return (
                f"Ainda não há avaliações enviadas na Loja Pública (/avaliar) para {system_name}. Compartilhe o link da loja com usuários para gerar a nota direta do produto.",
                "",
                "",
                [],
                [],
            )
        return (
            f"Ainda não há notícias, publicações ou comentários externos coletados para {system_name}. Execute uma varredura de sentimento para gerar a nota orgânica das redes sociais e imprensa.",
            "",
            "",
            [],
            [],
        )

    pos = [m for m in mentions if m.sentiment == "positivo"]
    neu = [m for m in mentions if m.sentiment == "neutro"]
    neg = [m for m in mentions if m.sentiment == "negativo"]

    pos_pct = round(len(pos) / total * 100)
    neg_pct = round(len(neg) / total * 100)

    if source_scope == "store" and has_official_app_stores:
        ratings_str = (
            f"{official_store_ratings_count:,}".replace(",", ".")
            if official_store_ratings_count > 0
            else f"{total}"
        )
        if official_store_stars is not None:
            parts = [
                f"Nas lojas oficiais (Google Play / Apple App Store), {system_name} registra nota acumulada de {official_store_stars:.1f} de 5 estrelas em {ratings_str} avaliações totais.",
                f"Nos {total} comentário(s) escrito(s) recentes analisados nas lojas ({pos_pct}% positivos, {round(len(neu) / total * 100)}% neutros e {neg_pct}% negativos), a média textual foi de {(written_reviews_stars or stars):.1f}★.",
            ]
        else:
            parts = [
                f"Nas lojas oficiais (Google Play / Apple App Store), {system_name} obteve média de {stars:.1f} de 5 estrelas nos {total} comentário(s) escrito(s) coletado(s) "
                f"({pos_pct}% positivos, {round(len(neu) / total * 100)}% neutros e {neg_pct}% negativos)."
            ]
    elif source_scope == "store":
        parts = [
            f"Na Loja Pública (/avaliar), {system_name} obteve média direta de {stars:.1f} de 5 estrelas em {total} avaliação(ões) "
            f"de usuários autenticados ({pos_pct}% positivas, {round(len(neu) / total * 100)}% neutras e {neg_pct}% negativas)."
        ]
    else:
        parts = [
            f"Nas redes sociais e imprensa (sem influência de lojas), {system_name} recebeu {stars:.1f} de 5 estrelas com base em {total} registro(s) analisado(s) "
            f"({pos_pct}% positivos, {round(len(neu) / total * 100)}% neutros e {neg_pct}% negativos)."
        ]
        breakdown_bits: list[str] = []
        if news_stars is not None:
            breakdown_bits.append(f"notícias/imprensa em {news_stars:.1f}★")
        if posts_stars is not None:
            breakdown_bits.append(f"publicações em redes em {posts_stars:.1f}★")
        if comments_stars is not None:
            breakdown_bits.append(f"comentários nas redes em {comments_stars:.1f}★")
        if breakdown_bits:
            parts.append("Composição da nota: " + ", ".join(breakdown_bits) + ".")
        if source_scope == "all" and store_stars is not None:
            parts.append(f"Na visão de Lojas, a média direta é {store_stars:.1f}★.")

    pos_drivers: list[str] = []
    for m in sorted(pos, key=lambda x: x.sentiment_score, reverse=True)[:3]:
        txt = (m.sentiment_reason or m.summary or m.title).strip()
        if txt and txt not in pos_drivers:
            pos_drivers.append(txt[:180])

    neg_drivers: list[str] = []
    for m in sorted(neg, key=lambda x: x.sentiment_score)[:3]:
        txt = (m.sentiment_reason or m.summary or m.title).strip()
        if txt and txt not in neg_drivers:
            neg_drivers.append(txt[:180])

    positive_summary = (
        f"{len(pos)} registro(s) positivo(s) ({pos_pct}% do total), destacando avanços, utilidade ou elogios ao {system_name}."
        if pos
        else f"Ainda não há notícias ou comentários positivos registrados para {system_name} neste recorte."
    )
    negative_summary = (
        f"{len(neg)} registro(s) negativo(s) ({neg_pct}% do total), concentrando relatos de dificuldades, erros ou críticas ao {system_name}."
        if neg
        else f"Nenhum registro negativo identificado para {system_name} neste recorte."
    )

    return " ".join(parts), positive_summary, negative_summary, pos_drivers, neg_drivers


def _build_official_store_gap_reason(
    system_name: str,
    external_stars: float,
    total_mentions: int,
    pos_count: int,
    neu_count: int,
    neg_count: int,
    opinion_stars: float | None,
    comments_stars: float | None,
    official_store_stars: float | None,
    official_store_ratings_count: int,
) -> tuple[float | None, str]:
    """Explain transparently WHY the Social/Press sentiment score differs from the official Google Play / App Store score."""
    if official_store_stars is None or total_mentions == 0:
        return None, ""

    gap = round(external_stars - official_store_stars, 1)
    neu_pct = round(neu_count / total_mentions * 100)
    neg_pct = round(neg_count / total_mentions * 100)
    ratings_str = (
        f"{official_store_ratings_count:,}".replace(",", ".")
        if official_store_ratings_count > 0
        else "histórico total"
    )

    if abs(gap) < 0.4:
        return (
            gap,
            f"A percepção nas redes sociais e mídia ({external_stars:.1f}★) está alinhada à nota oficial das lojas ({official_store_stars:.1f}★ em {ratings_str} avaliações), indicando consistência entre a satisfação acumulada e o que circula publicamente.",
        )

    reasons: list[str] = []
    if gap < 0:
        reasons.append(
            f"Nas lojas oficiais (Google Play/App Store), {system_name} marca {official_store_stars:.1f}★ ({ratings_str} avaliações históricas, incluindo milhares de notas rápidas de 5★ sem texto), enquanto o recorte de redes sociais e mídia está em {external_stars:.1f}★ (Δ {gap:+.1f}★)."
        )
        if neu_pct >= 25 and opinion_stars is not None and opinion_stars > external_stars + 0.15:
            reasons.append(
                f"Parte relevante dessa diferença vem de {neu_count} item(ns) meramente informativos/tutoriais ({neu_pct}% neutros = 3★), que puxam a média para baixo; considerando apenas opiniões com polaridade positiva ou negativa, a nota sobe para {opinion_stars:.1f}★."
            )
        if neg_count > 0:
            reasons.append(
                f"Além disso, {neg_count} relato(s) negativo(s) ({neg_pct}%) — principalmente em comentários recentes escritos, onde usuários com problemas de acesso/uso tendem a se manifestar mais do que usuários satisfeitos — atuam como radar antecipado de atritos antes de impactarem a nota acumulada da loja."
            )
        elif comments_stars is not None and comments_stars < official_store_stars:
            reasons.append(
                f"Os comentários escritos recentes ({comments_stars:.1f}★) refletem dúvidas e pontos de melhoria pontuais, enquanto a nota da loja reflete a satisfação acumulada da base total."
            )
    else:
        reasons.append(
            f"A repercussão recente nas redes sociais e imprensa ({external_stars:.1f}★) está acima da nota histórica oficial das lojas ({official_store_stars:.1f}★ em {ratings_str} avaliações, Δ {gap:+.1f}★), impulsionada por cobertura positiva recente ({pos_count} positivo(s)), enquanto a loja ainda carrega avaliações mais antigas de versões anteriores."
        )

    return gap, " ".join(reasons)


async def _rate_single_system(
    system: MonitoredSystem,
    mentions: list[Mention],
    review_stars_by_mention_id: dict[int, int],
    runtime_config: dict[str, Any],
    source_scope: str = "external",
    days: int | None = None,
    use_ai: bool = True,
    refresh: bool = False,
    external_ref: dict[str, Any] | None = None,
) -> dict[str, Any]:
    total = len(mentions)
    latest_id = max((m.id for m in mentions), default=0)
    has_official_apps = system_has_official_app_stores(system)
    ext_sig = (external_ref.get("total", 0), external_ref.get("stars", 0.0)) if external_ref else (0, 0.0)
    cache_key = (system.id, source_scope, total, latest_id, days, use_ai, has_official_apps, ext_sig)

    if not refresh and cache_key in _STAR_RATING_CACHE:
        return _STAR_RATING_CACHE[cache_key]

    # 1. Compute exact 1..5 star distribution & channel averages (Notícias vs Posts vs Comentários das Redes vs Loja)
    star_counts = {5: 0, 4: 0, 3: 0, 2: 0, 1: 0}
    news_star_vals: list[int] = []
    social_star_vals: list[int] = []
    posts_star_vals: list[int] = []
    comments_star_vals: list[int] = []
    opinion_star_vals: list[int] = []
    store_star_vals: list[int] = []
    pos_count = 0
    neu_count = 0
    neg_count = 0

    for m in mentions:
        if is_store_mention(m) and m.id in review_stars_by_mention_id:
            s_val = max(1, min(5, int(review_stars_by_mention_id[m.id])))
        else:
            s_val = _mention_to_star_int(m)
        star_counts[s_val] += 1
        if m.sentiment == "positivo":
            pos_count += 1
            opinion_star_vals.append(s_val)
        elif m.sentiment == "negativo":
            neg_count += 1
            opinion_star_vals.append(s_val)
        else:
            neu_count += 1

        if is_store_mention(m):
            store_star_vals.append(s_val)
        elif m.platform in {"news", "web"} and m.content_type != "comment":
            news_star_vals.append(s_val)
        else:
            social_star_vals.append(s_val)
            if m.content_type == "comment":
                comments_star_vals.append(s_val)
            else:
                posts_star_vals.append(s_val)

    distribution = [
        {
            "stars": st,
            "count": star_counts[st],
            "pct": round(star_counts[st] / total * 100, 1) if total else 0.0,
        }
        for st in (5, 4, 3, 2, 1)
    ]

    weighted_sum = sum(st * cnt for st, cnt in star_counts.items())
    math_stars = round(weighted_sum / total, 1) if total else 0.0
    news_stars = round(sum(news_star_vals) / len(news_star_vals), 1) if news_star_vals else None
    social_stars = round(sum(social_star_vals) / len(social_star_vals), 1) if social_star_vals else None
    posts_stars = round(sum(posts_star_vals) / len(posts_star_vals), 1) if posts_star_vals else None
    comments_stars = round(sum(comments_star_vals) / len(comments_star_vals), 1) if comments_star_vals else None
    opinion_stars = round(sum(opinion_star_vals) / len(opinion_star_vals), 1) if opinion_star_vals else None
    store_stars = round(sum(store_star_vals) / len(store_star_vals), 1) if store_star_vals else None
    written_reviews_stars = math_stars if (source_scope == "store" and total > 0) else None

    # Fetch official aggregate store rating (Google Play / App Store) STRICTLY for the Store view!
    # External (Redes Sociais & Imprensa) stays 100% isolated from store scores and store comments.
    official_meta = (
        await fetch_official_store_ratings(system, refresh=refresh)
        if (source_scope == "store" and has_official_apps)
        else {
            "official_store_stars": None,
            "official_store_ratings_count": 0,
            "google_play_stars": None,
            "google_play_ratings_count": 0,
            "apple_store_stars": None,
            "apple_store_ratings_count": 0,
        }
    )

    # Default headline stars: in Store view for official apps, headline score IS the official Google Play / App Store rating
    if source_scope == "store" and has_official_apps and official_meta["official_store_stars"] is not None:
        stars = official_meta["official_store_stars"]
    else:
        stars = math_stars

    rating_reason, positive_summary, negative_summary, pos_drivers, neg_drivers = _build_deterministic_explanation(
        system.name,
        stars,
        mentions,
        news_stars,
        social_stars,
        posts_stars=posts_stars,
        comments_stars=comments_stars,
        store_stars=store_stars,
        source_scope=source_scope,
        has_official_app_stores=has_official_apps,
        official_store_stars=official_meta["official_store_stars"],
        official_store_ratings_count=official_meta["official_store_ratings_count"],
        written_reviews_stars=written_reviews_stars,
    )

    # Explain gap between Redes Sociais & Imprensa (external_ref) and Lojas Oficiais (Google Play / App Store)
    official_store_gap: float | None = None
    official_store_gap_reason = ""
    if source_scope == "store" and has_official_apps and official_meta["official_store_stars"] is not None and external_ref and external_ref.get("total", 0) > 0:
        official_store_gap, official_store_gap_reason = _build_official_store_gap_reason(
            system.name,
            float(external_ref["stars"]),
            int(external_ref["total"]),
            int(external_ref["pos_count"]),
            int(external_ref["neu_count"]),
            int(external_ref["neg_count"]),
            external_ref.get("opinion_stars"),
            external_ref.get("comments_stars"),
            official_meta["official_store_stars"],
            official_meta["official_store_ratings_count"],
        )

    if source_scope == "store":
        analyzed_by = "lojas_oficiais" if (has_official_apps and official_meta["official_store_stars"] is not None) else "nota_direta_loja"
    else:
        analyzed_by = "sentimento_calculado"

    # 2. Gemini AI Synthesis (gives calibrated 1.0..5.0 rating + clear explanation of WHY)
    api_key = runtime_config.get("gemini_api_key", "")
    model = runtime_config.get("gemini_model", "gemini-3.5-flash-lite")

    if use_ai and api_key and total > 0:
        comments = [m for m in mentions if m.content_type == "comment" or m.platform == "app_store"]
        negatives = [m for m in mentions if m.sentiment == "negativo" and m not in comments]
        others = [m for m in mentions if m not in comments and m not in negatives]
        sample = (comments[:24] + negatives[:10] + others[:14])[:45]

        sample_payload = [
            {
                "tipo": (
                    "avaliação loja de apps"
                    if (m.source_connector == "app_stores" or m.platform == "app_store")
                    else (
                        "avaliação loja /avaliar"
                        if is_store_mention(m)
                        else ("comentário" if m.content_type == "comment" else ("notícia" if m.platform == "news" else "post"))
                    )
                ),
                "plataforma": m.platform,
                "estrelas_usuario": review_stars_by_mention_id.get(m.id) if (m.id in review_stars_by_mention_id) else extract_explicit_store_stars(m.title or "", m.content or ""),
                "sentimento": m.sentiment,
                "score": m.sentiment_score,
                "autor": m.author[:40],
                "texto": (m.content or m.title)[:260],
                "motivo": (m.sentiment_reason or m.summary)[:180],
            }
            for m in sample
        ]

        if source_scope == "store" and has_official_apps:
            audience_header = (
                f'ESCOPO METODOLÓGICO: Avalie EXCLUSIVAMENTE as avaliações oficiais nas Lojas de Aplicativos (Google Play Store / Apple App Store) do app "{system.name}". '
                f"Preserve a nota oficial acumulada da loja ({stars:.1f}★) e explique claramente o que os usuários elogiam e criticam nos comentários escritos recentes."
            )
        elif source_scope == "store":
            audience_header = (
                f'ESCOPO METODOLÓGICO: Avalie EXCLUSIVAMENTE as avaliações diretas enviadas por usuários autenticados na Loja Pública (/avaliar) do sistema "{system.name}". '
                f"Mantenha a nota fiel à média matemática exata dada pelos cidadãos ({math_stars:.1f}★) e explique claramente o PORQUÊ dessa nota."
            )
        else:
            audience_header = (
                f'ESCOPO METODOLÓGICO: Avalie EXCLUSIVAMENTE a percepção pública nas Redes Sociais e Imprensa (notícias, portais, posts e comentários em Instagram, Facebook, YouTube, X, Reddit) sobre "{system.name}", '
                f"SEM qualquer influência de comentários das lojas (/avaliar, Google Play ou Apple App Store)."
            )

        ext_ref_line = (
            f"{external_ref['stars']:.1f}★ ({external_ref['total']} registros: {external_ref['pos_count']} positivos, {external_ref['neu_count']} neutros, {external_ref['neg_count']} negativos)"
            if (external_ref and external_ref.get("total", 0) > 0)
            else "sem referência externa"
        )

        prompt = f"""Você é um avaliador sênior de reputação de aplicativos e sistemas públicos (estilo Google Play Store / Apple App Store).
{audience_header}

RESUMO NUMÉRICO DOS DADOS REAIS:
- Total de itens analisados neste escopo: {total} ({pos_count} positivos, {neu_count} neutros, {neg_count} negativos)
- Nota consolidada deste escopo: {stars:.1f}★ (média dos textos analisados: {math_stars:.1f}★ | distribuição: 5★={star_counts[5]}, 4★={star_counts[4]}, 3★={star_counts[3]}, 2★={star_counts[2]}, 1★={star_counts[1]})
- Média em notícias/imprensa: {f"{news_stars:.1f}★ ({len(news_star_vals)} itens)" if news_stars is not None else "sem notícias"}
- Média em publicações de redes sociais: {f"{posts_stars:.1f}★ ({len(posts_star_vals)} posts)" if posts_stars is not None else "sem posts"}
- Média em comentários das redes sociais (IG/FB/YT/X/Reddit): {f"{comments_stars:.1f}★ ({len(comments_star_vals)} comentários)" if comments_stars is not None else "sem comentários"}
- Nota apenas considerando opiniões (excluindo neutros/tutoriais): {f"{opinion_stars:.1f}★ ({len(opinion_star_vals)} itens polarizados)" if opinion_stars is not None else "sem opiniões polarizadas"}
- Nota OFICIAL acumulada nas lojas (Google Play/App Store): {f"{official_meta['official_store_stars']:.1f}★ ({official_meta['official_store_ratings_count']} avaliações totais na loja)" if official_meta['official_store_stars'] is not None else "não aplicável"}
- Referência externa em Redes Sociais & Imprensa (para explicar diferença vs loja): {ext_ref_line}
- Média direta dos comentários coletados na visão de Loja: {f"{store_stars:.1f}★ ({len(store_star_vals)} avaliações)" if store_stars is not None else "não aplicável"}

AMOSTRA DOS RELATOS REAIS:
{json.dumps(sample_payload, ensure_ascii=False)}

REGRAS OBRIGATÓRIAS:
- Dê uma nota coerente entre 1.0 e 5.0 (1 casa decimal). Se for escopo de Loja (store), preserve exatamente {stars:.1f}.
- Em "rating_reason", escreva 3 frases diretas e cristalinas em português explicando EXATAMENTE O PORQUÊ DESSA NOTA: cite os temas concretos encontrados nos relatos (ex.: elogios à praticidade/boletim vs. queixas de login/travamentos/instabilidade).
- Se houver Nota OFICIAL acumulada nas lojas E referência externa em Redes Sociais & Imprensa, preencha "official_store_gap_reason" explicando em 2 a 3 frases objetivas POR QUE existe diferença entre a nota das lojas oficiais e a percepção nas redes/mídia (peso de notícias neutras/informativas, viés de reclamação em redes sociais vs. milhares de cliques 5★ sem texto na loja). Caso contrário retorne "".
- Liste de 1 a 3 "positive_drivers" (fatos concretos que elevaram a nota) e de 0 a 3 "negative_drivers" (críticas reais que puxaram a nota para baixo; se não houver críticas reais, retorne []).

Retorne EXCLUSIVAMENTE um JSON válido:
{{
  "stars": {stars:.1f},
  "rating_label": "Muito Bom",
  "rating_reason": "Explicação clara de 2 a 3 frases dizendo exatamente por que o projeto recebeu essa nota.",
  "positive_summary": "Resumo direto de 1 a 2 frases explicando POR QUE existem relatos positivos (ou diga que não há positivos ainda).",
  "negative_summary": "Resumo direto de 1 a 2 frases explicando POR QUE existem relatos negativos (ou diga que não há negativos registrados).",
  "official_store_gap_reason": "Explicação de 2 a 3 frases sobre por que a nota oficial das lojas difere (ou alinha) da percepção nas redes/mídia, ou vazio se não aplicável.",
  "positive_drivers": ["Ponto positivo concreto 1", "Ponto positivo concreto 2"],
  "negative_drivers": ["Ponto negativo/crítica real 1"]
}}
"""
        output_text, _, error = await asyncio.to_thread(
            call_gemini_interaction,
            api_key,
            prompt,
            model,
            False,
            "Você é um analista sênior de experiência do cidadão e avaliação de apps públicos. Responda apenas em JSON válido.",
        )
        parsed = extract_json_payload(output_text) if output_text else None
        if not error and isinstance(parsed, dict) and parsed.get("rating_reason"):
            if source_scope == "store":
                # Keep exact official store rating (for mobile apps) or exact citizen average (for /avaliar web systems)
                stars = official_meta["official_store_stars"] if (has_official_apps and official_meta["official_store_stars"] is not None) else math_stars
            else:
                try:
                    ai_stars = float(parsed.get("stars", math_stars))
                    clamped = max(1.0, min(5.0, ai_stars))
                    if abs(clamped - math_stars) > 0.65:
                        clamped = max(1.0, min(5.0, math_stars + (0.6 if clamped > math_stars else -0.6)))
                    stars = round(clamped, 1)
                except (TypeError, ValueError):
                    stars = math_stars
            rating_reason = str(parsed.get("rating_reason") or rating_reason).strip()[:700]
            if parsed.get("positive_summary"):
                positive_summary = str(parsed.get("positive_summary")).strip()[:360]
            if parsed.get("negative_summary"):
                negative_summary = str(parsed.get("negative_summary")).strip()[:360]
            if source_scope == "store" and official_meta["official_store_stars"] is not None and external_ref and external_ref.get("total", 0) > 0 and parsed.get("official_store_gap_reason"):
                official_store_gap_reason = str(parsed.get("official_store_gap_reason")).strip()[:650]
            raw_pos = parsed.get("positive_drivers")
            raw_neg = parsed.get("negative_drivers")
            if isinstance(raw_pos, list):
                pos_drivers = [str(x).strip()[:200] for x in raw_pos if str(x).strip()][:3]
            if isinstance(raw_neg, list):
                neg_drivers = [str(x).strip()[:200] for x in raw_neg if str(x).strip()][:3]
            analyzed_by = model

    effective_total = max(total, official_meta["official_store_ratings_count"]) if (source_scope == "store" and has_official_apps) else total
    result = {
        "source_scope": source_scope,
        "system_id": system.id,
        "system_name": system.name,
        "access_scope": getattr(system, "access_scope", "externo") or "externo",
        "citizen_area": system.citizen_area,
        "stars": stars,
        "rating_label": _label_from_stars(stars, effective_total),
        "total_mentions": total,
        "positive_count": pos_count,
        "neutral_count": neu_count,
        "negative_count": neg_count,
        "news_stars": news_stars,
        "news_count": len(news_star_vals),
        "social_stars": social_stars,
        "social_count": len(social_star_vals),
        "posts_stars": posts_stars,
        "posts_count": len(posts_star_vals),
        "comments_stars": comments_stars,
        "comments_count": len(comments_star_vals),
        "opinion_stars": opinion_stars,
        "opinion_count": len(opinion_star_vals),
        "store_stars": store_stars,
        "store_count": len(store_star_vals),
        "has_official_app_stores": has_official_apps,
        "written_reviews_stars": written_reviews_stars,
        "official_store_stars": official_meta["official_store_stars"],
        "official_store_ratings_count": official_meta["official_store_ratings_count"],
        "google_play_stars": official_meta["google_play_stars"],
        "google_play_ratings_count": official_meta["google_play_ratings_count"],
        "apple_store_stars": official_meta["apple_store_stars"],
        "apple_store_ratings_count": official_meta["apple_store_ratings_count"],
        "official_store_gap": official_store_gap,
        "official_store_gap_reason": official_store_gap_reason,
        "star_distribution": distribution,
        "rating_reason": rating_reason,
        "positive_summary": positive_summary,
        "negative_summary": negative_summary,
        "positive_drivers": pos_drivers,
        "negative_drivers": neg_drivers,
        "analyzed_by": analyzed_by,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }

    _STAR_RATING_CACHE[cache_key] = result
    return result


def _summarize_external_ref(mentions: list[Mention]) -> dict[str, Any]:
    """Compute lightweight external (Redes Sociais & Imprensa) star summary for gap comparison on Store view."""
    if not mentions:
        return {"total": 0, "stars": 0.0, "pos_count": 0, "neu_count": 0, "neg_count": 0, "opinion_stars": None, "comments_stars": None}
    vals: list[int] = []
    opinion_vals: list[int] = []
    comment_vals: list[int] = []
    pos_c = neu_c = neg_c = 0
    for m in mentions:
        sv = _mention_to_star_int(m)
        vals.append(sv)
        if m.sentiment == "positivo":
            pos_c += 1
            opinion_vals.append(sv)
        elif m.sentiment == "negativo":
            neg_c += 1
            opinion_vals.append(sv)
        else:
            neu_c += 1
        if m.content_type == "comment":
            comment_vals.append(sv)
    return {
        "total": len(vals),
        "stars": round(sum(vals) / len(vals), 1),
        "pos_count": pos_c,
        "neu_count": neu_c,
        "neg_count": neg_c,
        "opinion_stars": round(sum(opinion_vals) / len(opinion_vals), 1) if opinion_vals else None,
        "comments_stars": round(sum(comment_vals) / len(comment_vals), 1) if comment_vals else None,
    }


async def build_project_star_ratings(
    db: Session,
    system_id: int | None = None,
    days: int | None = None,
    use_ai: bool = True,
    refresh: bool = False,
    source_scope: str = "external",
) -> list[dict[str, Any]]:
    """Compute App-Store-style 5-star reputation ratings for one or all active systems, strictly separated by source_scope."""
    scope = source_scope if source_scope in {"external", "store", "all"} else "external"
    q_sys = db.query(MonitoredSystem).filter(MonitoredSystem.is_active == True)  # noqa: E712
    if system_id is not None:
        q_sys = q_sys.filter(MonitoredSystem.id == system_id)
    systems = q_sys.order_by(MonitoredSystem.id.asc()).all()
    if not systems:
        return []

    runtime_config = get_runtime_config(db)
    cutoff = datetime.now(timezone.utc) - timedelta(days=int(days)) if days else None

    # Map explicit citizen stars from CitizenReview table so store ratings are 100% exact
    rev_q = db.query(CitizenReview.mention_id, CitizenReview.stars).filter(CitizenReview.mention_id.isnot(None))
    if system_id is not None:
        rev_q = rev_q.filter(CitizenReview.system_id == system_id)
    review_stars_map = {int(mid): int(st) for mid, st in rev_q.all() if mid is not None}

    tasks = []
    for sys_obj in systems:
        all_rows = db.query(Mention).filter(Mention.system_id == sys_obj.id).all()
        if cutoff is not None:
            all_rows = [m for m in all_rows if mention_timestamp(m) >= cutoff]
        m_rows = filter_mentions_by_scope(all_rows, scope)

        external_ref = None
        if scope == "store" and system_has_official_app_stores(sys_obj):
            # Official mobile apps show Google Play / Apple App Store reviews exclusively (never /avaliar duplicates)
            m_rows = [m for m in m_rows if m.source_connector == "app_stores" or m.platform == "app_store"]
            external_ref = _summarize_external_ref(filter_mentions_by_scope(all_rows, "external"))

        tasks.append(
            _rate_single_system(
                sys_obj,
                m_rows,
                review_stars_map,
                runtime_config,
                source_scope=scope,
                days=days,
                use_ai=use_ai,
                refresh=refresh,
                external_ref=external_ref,
            )
        )

    ratings = await asyncio.gather(*tasks)
    ratings.sort(
        key=lambda r: (
            r["total_mentions"] > 0 or r["official_store_stars"] is not None,
            r["stars"],
            r["official_store_ratings_count"],
            r["total_mentions"],
        ),
        reverse=True,
    )
    return ratings
