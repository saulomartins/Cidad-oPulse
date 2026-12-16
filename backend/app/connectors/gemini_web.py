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

        prompt = f"""Você é um analista de monitoramento digital e reputação de sistemas públicos/cívicos.
Pesquise na internet e em páginas públicas de redes sociais (notícias, portais, Reclame Aqui, YouTube, X/Twitter, Instagram, Facebook, LinkedIn, Reddit e fóruns) por menções reais publicadas nos {window_text} sobre o sistema abaixo.

SISTEMA MONITORADO:
- Nome: {system.name}
- Descrição: {system.description}
- Esfera / Organização: {system.organization_type}
- Localização / Jurisdição: {location_str}
- URLs oficiais: {", ".join(all_urls_display) if all_urls_display else "Não informadas"}
- Palavras-chave / aliases: {", ".join(terms)}

INSTRUÇÕES IMPORTANTES:
1. Busque menções reais e recentes (elogios, reclamações, notícias positivas, críticas, problemas técnicos, discussões em redes sociais ou fóruns) cujo ASSUNTO PRINCIPAL seja ESTRITAMENTE "{system.name}" ({system.citizen_area}, {system.organization_type}).
2. Busque de forma EQUILIBRADA: traga tanto notícias/publicações positivas quanto reclamações, críticas, relatos de erros/lentidão e discussões de usuários reais (não apenas comunicados oficiais!).
3. {store_instruction}
4. DESCARTE completamente matérias ou páginas cujo foco seja OUTRO sistema/aplicativo do mesmo órgão (ex.: não atribua páginas do Minha Escola MG, Conexão Escola ou outros apps ao {system.name} só porque o texto menciona integração) ou outro estado/país.
5. NUNCA invente URLs ou menções fictícias. Retorne apenas resultados reais encontrados na busca com links diretos reais.
6. Retorne EXCLUSIVAMENTE um JSON válido com a estrutura:
{{
  "mentions": [
    {{
      "title": "Título curto ou resumo da postagem/matéria",
      "content": "Trecho relevante da opinião, notícia ou avaliação do cidadão",
      "url": "https://url-real-encontrada",
      "platform": "web|news|x|instagram|facebook|linkedin|youtube|reddit|reclame_aqui|app_store|forum",
      "author": "Nome do portal, canal ou autor",
      "matched_keyword": "palavra-chave ou URL correspondente",
      "published_at": "YYYY-MM-DD ou vazio se desconhecida"
    }}
  ]
}}
Retorne até {min(max_results, 25)} menções mais relevantes e diversas (misturando notícias, discussões/reclamações reais e publicações em redes sociais).
"""

        output_text, grounding_urls, error = await asyncio.to_thread(
            call_gemini_interaction,
            api_key,
            prompt,
            model,
            True,
            "Responda somente em JSON válido em português do Brasil, baseando-se exclusivamente em resultados reais do Google Search.",
        )

        if error or not output_text:
            logger.warning("GeminiWebSearchConnector error: %s", error)
            return []

        payload = extract_json_payload(output_text)
        raw_items = []
        if isinstance(payload, dict):
            raw_items = payload.get("mentions", [])
        elif isinstance(payload, list):
            raw_items = payload

        mentions: list[CollectedMention] = []
        for idx, item in enumerate(raw_items[:max_results]):
            if not isinstance(item, dict):
                continue
            url = str(item.get("url", "")).strip()
            if not url and idx < len(grounding_urls):
                url = grounding_urls[idx].get("url", "")
            title = str(item.get("title", "")).strip()
            content = str(item.get("content", "")).strip()
            if not title and not content:
                continue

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
            } else infer_platform_from_url(url, "web")

            mentions.append(
                CollectedMention(
                    source_connector=self.id,
                    platform=platform,
                    title=(title or content[:100])[:480],
                    content=(content or title)[:2000],
                    url=url[:990],
                    author=str(item.get("author", "Web"))[:180],
                    matched_keyword=str(item.get("matched_keyword", terms[0] if terms else system.name))[:180],
                    published_at=pub_dt,
                )
            )

        return mentions
