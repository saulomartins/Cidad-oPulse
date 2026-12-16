from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timezone
from typing import Any

from app.connectors.base import (
    BaseConnector,
    CollectedMention,
    extract_search_terms,
    infer_platform_from_url,
)
from app.services.gemini_client import call_gemini_interaction, extract_json_payload

logger = logging.getLogger(__name__)


class GeminiWebSearchConnector(BaseConnector):
    id = "gemini_web"
    name = "Gemini Web & Social Grounding"
    category = "ia_busca_web"
    description = (
        "Usa a Gemini API (gemini-4-hydrogen) com Google Search Grounding para varrer toda a internet: "
        "notícias, portais, Reclame Aqui, lojas de apps, fóruns e menções públicas em redes sociais (X, Instagram, Facebook, LinkedIn, YouTube, TikTok)."
    )
    requires_key = True
    env_var = "GEMINI_API_KEY"
    platforms = ["web", "news", "x", "instagram", "facebook", "linkedin", "youtube", "reclame_aqui", "app_store"]

    async def collect(
        self,
        system,
        runtime_config: dict[str, Any],
        max_results: int = 20,
        lookback_days: int = 365,
    ) -> list[CollectedMention]:
        api_key = runtime_config.get("gemini_api_key", "")
        if not api_key:
            return []

        model = runtime_config.get("gemini_model", "gemini-4-hydrogen")
        terms = extract_search_terms(system)
        try:
            urls = json.loads(system.urls_json or "[]")
        except json.JSONDecodeError:
            urls = []

        window_text = (
            f"últimos {lookback_days} dias"
            if lookback_days <= 30
            else ("últimos 6 meses" if lookback_days <= 185 else "último 1 ano")
        )

        location_parts = [p for p in [getattr(system, "municipality", ""), getattr(system, "state_uf", ""), system.country] if p]
        location_str = " / ".join(location_parts) or system.country

        gp_url = (getattr(system, "google_play_url", "") or "").strip()
        ap_url = (getattr(system, "apple_store_url", "") or "").strip()
        store_urls = [u for u in [gp_url, ap_url] if u]
        has_store_url = bool(store_urls) or any(
            any(dom in str(u).lower() for dom in ("play.google.com", "apps.apple.com", "itunes.apple.com"))
            for u in urls
        )
        all_urls_display = list(dict.fromkeys(urls + store_urls))
        store_instruction = (
            f"Inclua avaliações da Google Play / Apple App Store APENAS das URLs oficiais cadastradas ({', '.join(store_urls or urls)})."
            if has_store_url
            else f'ATENÇÃO: "{system.name}" NÃO possui aplicativo cadastrado na Google Play ou Apple App Store. NUNCA retorne links ou páginas de play.google.com ou apps.apple.com (mesmo que outro app do mesmo órgão cite "{system.name}" na descrição!).'
        )

        news_prompt = f"""Você é um analista de monitoramento digital e reputação de sistemas públicos/cívicos.
Pesquise na internet por NOTÍCIAS, MATÉRIAS EM PORTAIS REGIONAIS/LOCAIS (inclusive jornais do interior e da capital), blogs, Reclame Aqui, fóruns e discussões de cidadãos publicadas nos {window_text} sobre o sistema abaixo.

SISTEMA MONITORADO:
- Nome: {system.name}
- Descrição: {system.description}
- Esfera / Organização: {system.organization_type}
- Localização / Jurisdição: {location_str}
- URLs oficiais: {", ".join(all_urls_display) if all_urls_display else "Não informadas"}
- Palavras-chave / aliases: {", ".join(terms)}

INSTRUÇÕES IMPORTANTES:
1. Busque tanto pelo nome exato "{system.name}" quanto por variações naturais usadas pela imprensa e pelos cidadãos (ex.: "Portal do Cidadão" vs "Portal Cidadão", singular/plural e termos do serviço prestado).
2. Priorize MATÉRIAS JORNALÍSTICAS, PORTAIS LOCAIS/REGIONAIS DE NOTÍCIAS, reclamações, críticas, relatos de problemas e elogios reais — NÃO retorne apenas páginas estáticas de serviço `.gov.br`.
3. {store_instruction}
4. REGRA GEOGRÁFICA OBRIGATÓRIA: Este sistema pertence EXCLUSIVAMENTE a {location_str}. Retorne SOMENTE matérias que comprovadamente tratem de {location_str} (governo estadual, órgãos locais ou cidades de {location_str}). DESCARTE matérias genéricas nacionais sem vínculo com {location_str}, de outros estados (ex.: SP, RJ, PR, BA, GO, RS, CE, DF) ou de outro sistema.
5. NUNCA invente URLs ou menções fictícias. Retorne apenas resultados reais encontrados no Google Search com links diretos reais.
6. Retorne EXCLUSIVAMENTE um JSON válido com a estrutura:
{{
  "mentions": [
    {{
      "title": "Título da matéria ou postagem",
      "content": "Resumo fiel da notícia, reclamação ou elogio do cidadão",
      "url": "https://url-real-encontrada",
      "platform": "news|web|reclame_aqui|forum|reddit",
      "author": "Nome do portal, jornal ou autor",
      "matched_keyword": "palavra-chave correspondente",
      "published_at": "YYYY-MM-DD ou vazio se desconhecida"
    }}
  ]
}}
Retorne até {min(max_results, 18)} matérias e discussões reais mais relevantes.
"""

        social_prompt = f"""Você é um investigador de redes sociais especializado em monitoramento de serviços públicos no Brasil.
Use o Google Search para pesquisar ESPECIFICAMENTE publicações, reels e vídeos públicos em REDES SOCIAIS — especialmente **Instagram (`site:instagram.com`)**, **Facebook (`site:facebook.com`)**, **YouTube (`site:youtube.com`)**, **X/Twitter (`site:x.com`)** e **TikTok (`site:tiktok.com`)** — publicados nos {window_text} sobre o sistema abaixo.

SISTEMA MONITORADO:
- Nome: {system.name}
- Descrição: {system.description}
- Esfera / Organização: {system.organization_type}
- Localização / Jurisdição: {location_str}
- Palavras-chave / aliases: {", ".join(terms)}

INSTRUÇÕES IMPORTANTES:
1. Busque posts e reels no Instagram (inclusive de portais de notícias locais/regionais no Instagram, contas de cidades, perfis governamentais e criadores), publicações no Facebook e vídeos no YouTube usando o nome "{system.name}" e variações naturais do serviço (sem exigir frase exata rígida).
2. Retorne APENAS links diretos reais de publicações/reels/vídeos (`/p/`, `/reel/`, `/posts/`, `watch?v=`, `/status/`). NUNCA invente links.
3. {store_instruction}
4. REGRA GEOGRÁFICA OBRIGATÓRIA: Este sistema pertence EXCLUSIVAMENTE a {location_str}. Só inclua posts/reels/vídeos que comprovadamente sejam de {location_str} (perfis de cidades/portais locais, órgãos estaduais ou menção explícita a {location_str}). DESCARTE qualquer publicação de outros estados (ex.: Detran-SP, PR, BA, RJ, GO, RS, etc.) ou genérica sem vínculo com {location_str}.
5. Retorne EXCLUSIVAMENTE um JSON válido com a estrutura:
{{
  "mentions": [
    {{
      "title": "Título ou chamada do post/reel/vídeo",
      "content": "Trecho da legenda, descrição ou comentários encontrados sobre o sistema",
      "url": "https://www.instagram.com/... ou link direto real do post/vídeo",
      "platform": "instagram|facebook|youtube|x|tiktok",
      "author": "@perfil ou nome da página/canal",
      "matched_keyword": "palavra-chave correspondente",
      "published_at": "YYYY-MM-DD ou vazio se desconhecida"
    }}
  ]
}}
Retorne até {min(max_results, 18)} publicações reais em redes sociais (priorizando Instagram, Facebook e YouTube).
"""

        (news_out, news_urls, news_err), (soc_out, soc_urls, soc_err) = await asyncio.gather(
            asyncio.to_thread(
                call_gemini_interaction,
                api_key,
                news_prompt,
                model,
                True,
                "Responda somente em JSON válido em português do Brasil, baseando-se exclusivamente em resultados reais do Google Search.",
            ),
            asyncio.to_thread(
                call_gemini_interaction,
                api_key,
                social_prompt,
                model,
                True,
                "Responda somente em JSON válido em português do Brasil, priorizando links reais de Instagram, Facebook, YouTube e X encontrados no Google Search.",
            ),
        )

        mentions: list[CollectedMention] = []
        seen_urls: set[str] = set()

        for output_text, grounding_urls, error, default_plat in (
            (soc_out, soc_urls, soc_err, "instagram"),
            (news_out, news_urls, news_err, "news"),
        ):
            if error or not output_text:
                if error:
                    logger.warning("GeminiWebSearchConnector pass error (%s): %s", default_plat, error)
                continue

            payload = extract_json_payload(output_text)
            raw_items = []
            if isinstance(payload, dict):
                raw_items = payload.get("mentions", [])
            elif isinstance(payload, list):
                raw_items = payload

            for idx, item in enumerate(raw_items[:max_results]):
                if not isinstance(item, dict):
                    continue
                url = str(item.get("url", "")).strip()
                if not url and idx < len(grounding_urls):
                    url = grounding_urls[idx].get("url", "")
                if url and url in seen_urls:
                    continue
                title = str(item.get("title", "")).strip()
                content = str(item.get("content", "")).strip()
                if not title and not content:
                    continue
                if url:
                    seen_urls.add(url)

                pub_dt = None
                raw_pub = str(item.get("published_at", "")).strip()
                if raw_pub:
                    try:
                        pub_dt = datetime.fromisoformat(raw_pub[:10]).replace(tzinfo=timezone.utc)
                    except ValueError:
                        pub_dt = None

                raw_platform = str(item.get("platform", "")).strip().lower()
                platform = raw_platform if raw_platform in {
                    "web", "news", "x", "instagram", "facebook", "linkedin",
                    "youtube", "tiktok", "reddit", "reclame_aqui", "app_store", "forum"
                } else infer_platform_from_url(url, default_plat)

                content_type = "post" if platform in {"instagram", "facebook", "x", "linkedin", "youtube", "tiktok"} else "mention"

                mentions.append(
                    CollectedMention(
                        source_connector=self.id,
                        platform=platform,
                        content_type=content_type,
                        parent_post_url=url[:990] if content_type == "post" else "",
                        title=(title or content[:100])[:480],
                        content=(content or title)[:2000],
                        url=url[:990],
                        author=str(item.get("author", "Web"))[:180],
                        matched_keyword=str(item.get("matched_keyword", terms[0] if terms else system.name))[:180],
                        published_at=pub_dt,
                    )
                )

        return mentions[:max_results]
