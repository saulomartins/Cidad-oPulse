from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

# Use isolated temp SQLite database for tests
_tmp_dir = tempfile.mkdtemp(prefix="cidadao_pulse_test_")
os.environ["DATABASE_URL"] = f"sqlite:///{(Path(_tmp_dir) / 'test.db').as_posix()}"
os.environ["GEMINI_API_KEY"] = ""

from app.main import app  # noqa: E402


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_health_and_seed(client: TestClient):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"

    systems = client.get("/api/systems").json()
    assert len(systems) >= 2


def test_system_crud_and_awards_radar(client: TestClient):
    payload = {
        "name": "Transparência Obra Cidadã",
        "description": "Sistema sem IA que permite ao cidadão acompanhar obras públicas municipais com fotos e orçamento aberto.",
        "urls": ["https://obrascidada.exemplo.gov.br"],
        "keywords": ["Obra Cidadã", "transparência obras"],
        "stage": "iniciativa",
        "uses_ai": "sem_ia",
        "ai_details": "",
        "citizen_area": "Transparência",
        "target_audience": "Cidadãos e conselhos comunitários",
        "organization_type": "Governo Municipal",
        "country": "Brasil",
        "impact_summary": "Aumento do controle social sobre obras locais.",
        "monitor_sentiment": True,
        "monitor_awards": True,
        "is_active": True,
    }
    created = client.post("/api/systems", json=payload)
    assert created.status_code == 201
    sys_id = created.json()["id"]

    # Run global awards radar for this non-AI initiative system
    scan = client.post(
        "/api/awards/scan",
        json={"system_id": sys_id, "focus_scope": "todos", "include_ai_filter": "auto"},
    )
    assert scan.status_code == 200
    assert scan.json()["status"] == "completed"
    assert scan.json()["new_items"] > 0

    awards = client.get(f"/api/awards?system_id={sys_id}").json()
    assert len(awards) > 0
    # Verify non-AI system does not get AI-only award as top recommendation
    assert awards[0]["ai_requirement"] in {"ambos", "sem_ia"}

    # Update award pipeline status
    award_id = awards[0]["id"]
    patched = client.patch(
        f"/api/awards/{award_id}",
        json={"pipeline_status": "analisando", "user_notes": "Preparar documentação"},
    )
    assert patched.status_code == 200
    assert patched.json()["pipeline_status"] == "analisando"

    # Export Markdown & CSV reports
    md = client.get(f"/api/awards/export/report?format=markdown&system_id={sys_id}")
    assert md.status_code == 200
    assert "Radar Mundial de Premiações" in md.text

    csv_resp = client.get(f"/api/awards/export/report?format=csv&system_id={sys_id}")
    assert csv_resp.status_code == 200
    assert "Prêmio/Concurso" in csv_resp.text

    # Delete test system
    deleted = client.delete(f"/api/systems/{sys_id}")
    assert deleted.status_code == 204


def test_sentiment_overview_and_settings(client: TestClient):
    ov = client.get("/api/sentiment/overview")
    assert ov.status_code == 200
    data = ov.json()
    assert data["total_mentions"] > 0
    assert 0 <= data["sentiment_index"] <= 100

    connectors = client.get("/api/settings/connectors").json()
    ids = {c["id"] for c in connectors}
    assert {"gemini_web", "google_news", "reddit", "youtube", "apify_social", "x_api", "meta_api"} <= ids

    # Update schedule dynamically
    upd = client.put(
        "/api/settings",
        json={"awards_cron_day": "wed", "awards_cron_hour": 9, "sentiment_interval_hours": 6},
    )
    assert upd.status_code == 200
    assert upd.json()["awards_cron_day"] == "wed"
    assert upd.json()["next_awards_run"] is not None


def test_relevance_filter_blocks_false_positives_for_ded_plus():
    import json
    from types import SimpleNamespace
    from app.services.relevance import build_contextual_search_queries, evaluate_mention_relevance

    ded_system = SimpleNamespace(
        name="DED+ (Diário Escolar Digital)",
        description=(
            "O DED+ (Diário Escolar Digital+) é um sistema informatizado da Secretaria de Estado "
            "de Educação de Minas Gerais (SEE/MG), desenvolvido em parceria com a Prodemge, "
            "destinado ao registro de frequência e notas dos estudantes da rede estadual."
        ),
        urls_json=json.dumps([
            "https://dedmais.educacao.mg.gov.br/",
            "https://www.diarioescolardigital.educacao.mg.gov.br/site/",
            "https://www.agenciaminas.mg.gov.br/",
        ]),
        keywords_json=json.dumps([
            "DED+", "DED Mais", "Diário Escolar Digital", "SEE MG", "Prodemge"
        ]),
        citizen_area="Educação",
        organization_type="Governo Estadual",
        target_audience="Professores e estudantes da rede estadual de MG",
    )

    # Queries should anchor short terms like DED+ / DED Mais with context
    queries = build_contextual_search_queries(ded_system)
    assert any("Educação" in q or "Minas Gerais" in q for q, _ in queries)

    # Irrelevant articles MUST be rejected
    futsal_ok, _, _ = evaluate_mention_relevance(
        ded_system,
        title="FOTOS: Em dia de luto, ABC elimina Macau e faz final do Potiguar de Futsal - ge",
        content="Em partida emocionante pelo campeonato Potiguar de Futsal, ABC garante vaga na final.",
        url="https://ge.globo.com/rn/noticia/2016/11/fotos-em-dia-de-luto-abc-elimina-macau-e-faz-final-do-potiguar-de-futsal.html",
        matched_keyword="DED Mais",
    )
    assert futsal_ok is False

    f1_ok, _, _ = evaluate_mention_relevance(
        ded_system,
        title="F1: Qual é o segredo por trás do sistema de direção da Mercedes? - Motorsport.com",
        content="A Mercedes apresentou inovação aerodinâmica e no volante durante os testes de Fórmula 1.",
        url="https://motorsport.uol.com.br/f1/news/mercedes",
        matched_keyword="DED Mais",
    )
    assert f1_ok is False

    # Genuine DED+ / Diário Escolar Digital articles MUST pass
    ded_video_ok, score1, _ = evaluate_mention_relevance(
        ded_system,
        title="DED+ é apresentado em videocast do Centro de Inovação para Educação Brasileira - Consed",
        content="O sistema DED+ de Minas Gerais foi destaque no videocast sobre inovação educacional.",
        url="https://consed.org.br/noticia/ded-mais",
        matched_keyword="DED+",
    )
    assert ded_video_ok is True
    assert score1 >= 0.7

    diario_ok, score2, _ = evaluate_mention_relevance(
        ded_system,
        title="Novas funções no Diário Escolar Digital ampliam apoio à gestão e ao trabalho dos educadores em Minas Gerais",
        content="Secretaria de Educação de MG lança melhorias no Diário Escolar Digital para professores.",
        url="https://agenciaminas.mg.gov.br/noticia/diario-escolar",
        matched_keyword="Diário Escolar Digital",
    )
    assert diario_ok is True
    assert score2 >= 0.85


def test_temporal_analysis_windows(client: TestClient):
    for days, expected_granularity, expected_buckets in [
        (7, "day", 7),
        (14, "day", 14),
        (30, "day", 30),
        (180, "month", 6),
        (365, "month", 12),
    ]:
        resp = client.get(f"/api/sentiment/temporal?days={days}")
        assert resp.status_code == 200
        data = resp.json()
        assert data["period_days"] == days
        assert data["granularity"] == expected_granularity
        assert len(data["series"]) == expected_buckets
        assert [w["days"] for w in data["windows_summary"]] == [7, 14, 30, 180, 365]
        assert {g["group"] for g in data["channel_groups"]} == {"redes_sociais", "internet"}
        assert data["narrative_summary"]


def test_geographic_scope_anchors_queries_and_blocks_other_states(client: TestClient):
    import json
    from types import SimpleNamespace
    from app.services.relevance import build_contextual_search_queries, evaluate_mention_relevance

    # Create municipal/state system via API and verify persistence of state_uf & municipality
    created = client.post(
        "/api/systems",
        json={
            "name": "Diário Escolar Digital",
            "description": "Sistema estadual de acompanhamento escolar.",
            "urls": ["https://dedmais.educacao.mg.gov.br/"],
            "keywords": ["DED+", "Diário Escolar Digital"],
            "stage": "producao",
            "uses_ai": "com_ia",
            "citizen_area": "Educação",
            "organization_type": "Governo Estadual",
            "country": "Brasil",
            "state_uf": "mg",
            "municipality": "",
        },
    )
    assert created.status_code == 201
    body = created.json()
    assert body["state_uf"] == "MG"
    client.delete(f"/api/systems/{body['id']}")

    mg_system = SimpleNamespace(
        name="DED+ (Diário Escolar Digital)",
        description="Sistema da SEE/MG para professores e estudantes.",
        urls_json=json.dumps(["https://dedmais.educacao.mg.gov.br/"]),
        keywords_json=json.dumps(["DED+", "Diário Escolar Digital"]),
        citizen_area="Educação",
        organization_type="Governo Estadual",
        target_audience="Professores e estudantes",
        state_uf="MG",
        municipality="",
    )

    queries = build_contextual_search_queries(mg_system)
    assert any("Minas Gerais" in q and "MG" in q for q, _ in queries)

    # Article about a Diário Escolar Digital in ANOTHER state (Paraná) MUST be rejected!
    other_state_ok, _, reason = evaluate_mention_relevance(
        mg_system,
        title="Governo do Paraná lança novo Diário Escolar Digital para rede paranaense",
        content="A Secretaria de Educação do Paraná anunciou atualização do sistema escolar.",
        url="https://www.aen.pr.gov.br/noticia/diario-escolar",
        matched_keyword="Diário Escolar Digital",
    )
    assert other_state_ok is False
    assert "Paraná" in reason

    # Article about Minas Gerais MUST pass!
    mg_ok, score, _ = evaluate_mention_relevance(
        mg_system,
        title="Minas Gerais amplia recursos do Diário Escolar Digital para professores",
        content="Educadores da rede estadual mineira já podem acessar as novidades do DED+.",
        url="https://agenciaminas.mg.gov.br/noticia/ded",
        matched_keyword="Diário Escolar Digital",
    )
    assert mg_ok is True
    assert score >= 0.9

    # Ensure Portuguese preposition "para" NEVER falsely triggers Pará state conflict!
    preposition_ok, _, _ = evaluate_mention_relevance(
        mg_system,
        title="Diário Escolar Digital+ já está disponível para os professores da rede estadual",
        content="Novo módulo para lançamento de frequência e notas dos estudantes.",
        url="https://consed.org.br/noticia/ded-professores",
        matched_keyword="DED+",
    )
    assert preposition_ok is True


def test_import_instagram_comments_and_problem_diagnostics(client: TestClient):
    systems = client.get("/api/systems").json()
    sys_id = systems[0]["id"]

    # Import realistic Instagram comments (mix of login errors, outage, mobile usability, praise)
    raw_comments = "\n".join([
        "@prof_ana | Não consigo entrar, dá erro no login e senha bloqueada o tempo todo!",
        "@marcos_bh | Sistema fora do ar desde ontem com erro 503 no fechamento do bimestre!",
        "@carla_mg | Muito lento e travando no celular, demora demais para carregar as turmas.",
        "@joao_prof | Onde fica o botão para baixar o relatório de frequência? Alguém sabe?",
        "@lucia_ed | Adorei a nova versão, ficou excelente e bem mais rápida para mim.",
    ])

    imp = client.post(
        "/api/sentiment/import-comments",
        json={
            "system_id": sys_id,
            "platform": "instagram",
            "post_url": "https://www.instagram.com/p/exemplo-ded-2026/",
            "raw_text": raw_comments,
        },
    )
    assert imp.status_code == 200
    imp_data = imp.json()
    assert imp_data["parsed"] == 5
    assert imp_data["saved"] == 5

    # Run problem diagnostics filtered specifically to Instagram & Facebook
    diag = client.get(f"/api/sentiment/problems?system_id={sys_id}&channel_group=instagram_facebook&days=30")
    assert diag.status_code == 200
    d = diag.json()
    assert d["total_comments_analyzed"] >= 5
    assert d["total_friction_mentions"] >= 4
    assert d["problems_count"] >= 3
    assert d["top_complaint_channel"] == "instagram"
    assert d["executive_summary"]
    # Verify each problem cluster includes real evidences with direct URL
    first_prob = d["problems"][0]
    assert first_prob["recommended_action"]
    assert len(first_prob["evidences"]) >= 1
    assert first_prob["evidences"][0]["url"] == "https://www.instagram.com/p/exemplo-ded-2026/"


def test_awards_15_day_deadline_filter_and_geolocation(client: TestClient):
    from datetime import date, timedelta
    from app.database import SessionLocal
    from app.models import AwardOpportunity

    systems = client.get("/api/systems").json()
    sys_id = systems[0]["id"]

    # Insert one expired award, one urgent (<15d) award, and one eligible (>=15d) award
    db = SessionLocal()
    try:
        today = date.today()
        db.add_all([
            AwardOpportunity(
                system_id=sys_id,
                fingerprint="fp-expired-test",
                title="Prêmio Já Encerrado",
                organizer="Org Passada",
                country_region="Brasil",
                country="Brasil",
                city="Brasília",
                latitude=-15.79,
                longitude=-47.88,
                deadline="Encerrado",
                deadline_date=(today - timedelta(days=5)).isoformat(),
                award_status="aberto",
                match_score=95,
            ),
            AwardOpportunity(
                system_id=sys_id,
                fingerprint="fp-too-soon-test",
                title="Prêmio Fecha em 7 Dias",
                organizer="Org Curta",
                country_region="Espanha",
                country="Espanha",
                city="Barcelona",
                latitude=41.38,
                longitude=2.17,
                deadline="Fecha em breve",
                deadline_date=(today + timedelta(days=7)).isoformat(),
                award_status="aberto",
                match_score=94,
            ),
            AwardOpportunity(
                system_id=sys_id,
                fingerprint="fp-eligible-30d-test",
                title="Prêmio Aberto 30 Dias",
                organizer="Org Global",
                country_region="Suíça",
                country="Suíça",
                city="Genebra",
                latitude=46.2044,
                longitude=6.1432,
                deadline="Aberto",
                deadline_date=(today + timedelta(days=30)).isoformat(),
                award_status="aberto",
                match_score=93,
            ),
        ])
        db.commit()
    finally:
        db.close()

    # Default GET /api/awards enforces min_days_ahead=15 and hides expired & <15d awards!
    open_awards = client.get(f"/api/awards?system_id={sys_id}").json()
    titles = {a["title"] for a in open_awards}
    assert "Prêmio Já Encerrado" not in titles
    assert "Prêmio Fecha em 7 Dias" not in titles
    assert "Prêmio Aberto 30 Dias" in titles

    target = next(a for a in open_awards if a["title"] == "Prêmio Aberto 30 Dias")
    assert target["days_remaining"] == 30
    assert target["country"] == "Suíça"
    assert target["city"] == "Genebra"
    assert target["latitude"] is not None and target["longitude"] is not None

    # Marking an award as closed MUST NOT be overwritten when re-running the awards scan!
    closed_patch = client.patch(
        f"/api/awards/{target['id']}",
        json={"award_status": "encerrado", "deadline_source_note": "Marcado como encerrado pelo usuário."},
    )
    assert closed_patch.status_code == 200
    rescan = client.post("/api/awards/scan", json={"system_id": sys_id, "focus_scope": "todos"})
    assert rescan.status_code == 200
    after_titles = {a["title"] for a in client.get(f"/api/awards?system_id={sys_id}").json()}
    assert "Prêmio Aberto 30 Dias" not in after_titles


def test_mention_quality_rejects_corrupted_snippets_sidebar_leaks_and_spam():
    import json
    from types import SimpleNamespace
    from app.services.relevance import evaluate_mention_quality

    ded = SimpleNamespace(
        name="DED+ (Diário Escolar Digital)",
        description="Sistema da SEE/MG para professores e estudantes.",
        urls_json=json.dumps(["https://dedmais.educacao.mg.gov.br/"]),
        keywords_json=json.dumps(["DED+", "Diário Escolar Digital", "DED IA"]),
        citizen_area="Educação",
        organization_type="Governo Estadual",
        target_audience="Professores",
        state_uf="MG",
        municipality="",
    )

    # 1. Corrupted multi-result concatenated DDGS Facebook soup MUST be rejected
    ok1, _ = evaluate_mention_quality(
        source_connector="open_web_social",
        platform="facebook",
        content_type="post",
        title="Diário de Notícias Minas - FacebookContratação Temporária - SEE MG ...PERÍODO DE TAXAÇÃO SEE/MG 2026 - Facebook",
        content="Nov 2, 2026 · DED IA chega... Feb 3, 2026 · *DED IA chega...",
        url="https://www.facebook.com/diariodenoticiasminas/",
        system=ded,
    )
    assert ok1 is False

    # 2. Facebook sidebar leak (URL & title about Teófilo Otoni, unrelated sidebar snippet mentioning DED IA) MUST be rejected
    ok2, _ = evaluate_mention_quality(
        source_connector="open_web_social",
        platform="facebook",
        content_type="post",
        title="Mais... - Secretaria de Educação de Minas Gerais | Facebook",
        content="Nov 10, 2026 · Professor, o Governo de Minas acaba de lançar o DED IA no Diário Escolar Digital (DED+)!",
        url="https://www.facebook.com/secretariadeeducacaomg/posts/mais-investimentos-e-melhorias-em-teofilo-otoni/1585654910259268/",
        system=ded,
    )
    assert ok2 is False

    # 3. Corrupted concatenated YouTube search result MUST be rejected
    ok3, _ = evaluate_mention_quality(
        source_connector="open_web_social",
        platform="youtube",
        content_type="post",
        title="NOVO DIÁRIO DIGITAL ESCOLAR 2024 ...How to close the semester in DED+ MG",
        content="Feb 27, 2024 · Tutorial... Apr 17, 2024 · How to close...",
        url="https://www.youtube.com/watch?v=qNIT3bK4Uuc",
        system=ded,
    )
    assert ok3 is False

    # 4. Clean single YouTube video with direct watch URL MUST pass
    ok4, _ = evaluate_mention_quality(
        source_connector="open_web_social",
        platform="youtube",
        content_type="post",
        title="Como acessar o Aprender Já MG na plataforma Plurall pelo seu DED+",
        content="Mar 26, 2026 · Passo a passo para entrar na plataforma pelo seu DED+.",
        url="https://www.youtube.com/watch?v=U1w5_4GunBM",
        system=ded,
    )
    assert ok4 is True

    # 5. Engagement-bait spam comment on Apify MUST be rejected, while real user comment MUST pass
    ok5, _ = evaluate_mention_quality(
        source_connector="apify_social",
        platform="instagram",
        content_type="comment",
        title="Comentário de bonjesuense",
        content="Aumente o seu engajamento! Marque 5 amigos nos comentários. Conheça nossos parceiros!",
        url="https://www.instagram.com/p/DfkWaG3PRPA/c/123",
        system=ded,
    )
    assert ok5 is False

    ok6, _ = evaluate_mention_quality(
        source_connector="apify_social",
        platform="instagram",
        content_type="comment",
        title="Comentário de gabi1409",
        content="Gostei demais do DED IA! Desenvolvido pelos servidores da SEEMG!",
        url="https://www.instagram.com/p/DfkWaG3PRPA/c/456",
        system=ded,
    )
    assert ok6 is True

    # 6. Off-topic government/salary hijacking comments and empty/emoji reactions MUST be rejected
    for off_topic_text in [
        "Gostaria de aproveitar para questionar sobre o pagamento do piso salarial aos professores. Existe um fundo específico para isso. Não tem razão para não pagar.",
        "E as condições de salário? Saneamento básico? Condições para alunos TEA ? Isso é uma piada de pessimo gosto!",
        "Sério ?",
        "É pra rir?",
        "👏👏👏👏",
    ]:
        ok_off, _ = evaluate_mention_quality(
            source_connector="apify_social",
            platform="instagram",
            content_type="comment",
            title="Comentário off-topic",
            content=off_topic_text,
            url="https://www.instagram.com/p/DfkWaG3PRPA/c/999",
            system=ded,
        )
        assert ok_off is False, f"Expected off-topic comment to be rejected: {off_topic_text}"

    # 7. Genuine product/tool feedback comments MUST pass even without repeating the full system name
    for valid_comment in [
        "Toda ferramenta que for para ajudar na execução do trabalho é bem vinda",
        "o DED é bom mas precisa de melhorias !! Porque não investir primeiro em melhorar aplicativo?",
        "Como tudo que vem da SEE e da Prodemge, não funciona!!!",
    ]:
        ok_valid, _ = evaluate_mention_quality(
            source_connector="apify_social",
            platform="instagram",
            content_type="comment",
            title="Comentário válido",
            content=valid_comment,
            url="https://www.instagram.com/p/DfkWaG3PRPA/c/888",
            system=ded,
        )
        assert ok_valid is True, f"Expected valid comment to pass: {valid_comment}"


def test_database_url_normalization_and_optional_password_auth(client: TestClient, monkeypatch):
    from app.database import normalize_database_url

    assert normalize_database_url("postgres://u:p@host/db") == "postgresql+psycopg://u:p@host/db"
    assert normalize_database_url("postgresql://u:p@host/db?sslmode=require") == (
        "postgresql+psycopg://u:p@host/db?sslmode=require"
    )
    assert normalize_database_url("sqlite:///data.db") == "sqlite:///data.db"

    # Without APP_PASSWORD, auth is disabled (defaults to Admin Local)
    monkeypatch.delenv("APP_PASSWORD", raising=False)
    st_open = client.get("/api/auth/status").json()
    assert st_open["auth_required"] is False
    assert st_open["authenticated"] is True
    assert st_open["role"] == "admin"

    # With APP_PASSWORD enabled, API endpoints require login token
    monkeypatch.setenv("APP_PASSWORD", "super-secret-2026")
    st_locked = client.get("/api/auth/status").json()
    assert st_locked["auth_required"] is True
    assert st_locked["authenticated"] is False

    # Health check remains public; /api/systems returns 401 without token
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/systems").status_code == 401

    # Wrong password rejected
    assert client.post("/api/auth/login", json={"password": "wrong"}).status_code == 401

    # Right admin password returns valid admin session token
    login_resp = client.post("/api/auth/login", json={"password": "super-secret-2026"})
    assert login_resp.status_code == 200
    admin_token = login_resp.json()["token"]
    assert admin_token
    assert login_resp.json()["role"] == "admin"

    admin_headers = {"Authorization": f"Bearer {admin_token}"}
    assert client.get("/api/systems", headers=admin_headers).status_code == 200
    assert client.get("/api/systems", headers={"X-App-Password": "super-secret-2026"}).status_code == 200

    # Admin creates a read-only ("viewer") guest token with a friendly custom word
    create_viewer = client.post(
        "/api/auth/tokens",
        json={
            "label": "Diretoria SEE-MG",
            "role": "viewer",
            "expires_in_days": 30,
            "custom_token": "educacao2026",
        },
        headers=admin_headers,
    )
    assert create_viewer.status_code == 201
    viewer_data = create_viewer.json()
    viewer_raw_token = viewer_data["token"]
    assert viewer_raw_token == "educacao2026"

    # Also verify auto-generated friendly token format (word-1234)
    auto_tok = client.post(
        "/api/auth/tokens",
        json={"label": "Equipe Auto", "role": "viewer", "expires_in_days": 7},
        headers=admin_headers,
    )
    assert auto_tok.status_code == 201
    assert "-" in auto_tok.json()["token"]
    client.delete(f"/api/auth/tokens/{auto_tok.json()['id']}", headers=admin_headers)

    # Guest logs in using the cp_ token
    guest_login = client.post("/api/auth/login", json={"password": viewer_raw_token})
    assert guest_login.status_code == 200
    assert guest_login.json()["role"] == "viewer"
    assert guest_login.json()["label"] == "Diretoria SEE-MG"

    viewer_headers = {"Authorization": f"Bearer {viewer_raw_token}"}
    # Viewer CAN read dashboards/systems/awards, CANNOT mutate or access settings/tokens
    assert client.get("/api/systems", headers=viewer_headers).status_code == 200
    assert client.get("/api/awards", headers=viewer_headers).status_code == 200
    assert client.get("/api/settings", headers=viewer_headers).status_code == 403
    assert client.get("/api/auth/tokens", headers=viewer_headers).status_code == 403
    assert client.post("/api/systems", json={"name": "Hack"}, headers=viewer_headers).status_code == 403

    # Admin revokes the viewer token -> immediately loses access (401)
    assert client.delete(f"/api/auth/tokens/{viewer_data['id']}", headers=admin_headers).status_code == 204
    assert client.get("/api/systems", headers=viewer_headers).status_code == 401

    # Admin configures Google (Gmail) Login via access-config endpoint
    upd = client.put(
        "/api/auth/access-config",
        json={
            "google_client_id": "test-client-id.apps.googleusercontent.com",
            "admin_google_emails": "admin@gmail.com",
            "allowed_google_emails": "gestor@gmail.com",
        },
        headers=admin_headers,
    )
    assert upd.status_code == 200
    assert client.get("/api/auth/status").json()["google_enabled"] is True

    # Mock Google ID token verification for admin, guest, and unauthorized email
    import app.main as main_mod

    async def fake_verify(cred: str, cid: str):
        return {"email": cred, "email_verified": "true", "aud": cid}

    monkeypatch.setattr(main_mod, "_verify_google_id_token", fake_verify)

    g_admin = client.post("/api/auth/google", json={"credential": "admin@gmail.com"})
    assert g_admin.status_code == 200
    assert g_admin.json()["role"] == "admin"
    assert client.get("/api/settings", headers={"Authorization": f"Bearer {g_admin.json()['token']}"}).status_code == 200

    g_guest = client.post("/api/auth/google", json={"credential": "gestor@gmail.com"})
    assert g_guest.status_code == 200
    assert g_guest.json()["role"] == "viewer"
    assert client.get("/api/systems", headers={"Authorization": f"Bearer {g_guest.json()['token']}"}).status_code == 200
    assert client.get("/api/settings", headers={"Authorization": f"Bearer {g_guest.json()['token']}"}).status_code == 403

    g_denied = client.post("/api/auth/google", json={"credential": "estranho@gmail.com"})
    assert g_denied.status_code == 403

    # Even without APP_PASSWORD, having admin_google_emails set strictly enforces login (no local bypass!)
    monkeypatch.delenv("APP_PASSWORD", raising=False)
    assert client.get("/api/auth/status").json()["auth_required"] is True
    assert client.get("/api/systems").status_code == 401

    # Re-authenticate via Google (now signed without APP_PASSWORD) and clean up auth settings
    g_admin2 = client.post("/api/auth/google", json={"credential": "admin@gmail.com"})
    assert g_admin2.status_code == 200
    assert (
        client.put(
            "/api/auth/access-config",
            json={"clear_app_password": True, "google_client_id": "", "admin_google_emails": "", "allowed_google_emails": ""},
            headers={"Authorization": f"Bearer {g_admin2.json()['token']}"},
        ).status_code
        == 200
    )


def test_project_star_ratings_endpoint(client: TestClient):
    resp = client.get("/api/sentiment/star-ratings?use_ai=false")
    assert resp.status_code == 200
    ratings = resp.json()
    assert len(ratings) >= 1
    first = ratings[0]
    assert 0.0 <= first["stars"] <= 5.0
    assert first["rating_label"]
    assert first["rating_reason"]
    assert [b["stars"] for b in first["star_distribution"]] == [5, 4, 3, 2, 1]
    assert sum(b["count"] for b in first["star_distribution"]) == first["total_mentions"]


def test_public_citizen_store_reviews_feed_sentiment_and_isolate_admin(client: TestClient, monkeypatch):
    # Even when management panel is strictly locked with APP_PASSWORD, /api/public/* stays accessible!
    monkeypatch.setenv("APP_PASSWORD", "admin-only-pass-2026")
    assert client.get("/api/systems").status_code == 401

    pub_systems = client.get("/api/public/systems")
    assert pub_systems.status_code == 200
    sys_list = pub_systems.json()
    assert len(sys_list) >= 1
    target_sys = sys_list[0]

    # 1. Citizen registers with normal email + password
    reg = client.post(
        "/api/public/auth/register",
        json={"name": "Maria Professora", "email": "maria.prof@escola.mg.gov.br", "password": "minhasenha123"},
    )
    assert reg.status_code == 201
    cit_token = reg.json()["token"]
    assert cit_token.startswith("cit_")

    # Security boundary: citizen token MUST NOT access management /api/systems or /api/settings!
    cit_headers = {"Authorization": f"Bearer {cit_token}"}
    assert client.get("/api/systems", headers=cit_headers).status_code == 401
    assert client.get("/api/settings", headers=cit_headers).status_code == 401

    # 2. Citizen submits a 2-star negative bug review -> automatically feeds sentiment Mention!
    rev = client.post(
        f"/api/public/systems/{target_sys['id']}/reviews",
        json={
            "stars": 2,
            "category": "bug",
            "comment": "O aplicativo trava muito na tela de lançamento de notas e dá erro no login.",
        },
        headers=cit_headers,
    )
    assert rev.status_code == 201
    rev_data = rev.json()
    assert rev_data["stars"] == 2
    assert rev_data["sentiment"] == "negativo"

    # 3. Verify strict methodological separation:
    #    - Store detail reflects PURELY citizen reviews (not mixed with external press/social)
    #    - External scope (default!) MUST NOT be contaminated by store reviews
    #    - Store scope MUST contain the review & exact star average
    detail = client.get(f"/api/public/systems/{target_sys['slug']}", headers=cit_headers).json()
    assert detail["citizen_reviews_count"] == 1
    assert detail["total_evaluations"] == 1
    assert detail["stars"] == 2.0
    assert detail["my_review"]["id"] == rev_data["id"]

    admin_login = client.post("/api/auth/login", json={"password": "admin-only-pass-2026"}).json()
    admin_headers = {"Authorization": f"Bearer {admin_login['token']}"}

    # External scope MUST exclude portal_cidadao (zero contamination!)
    ext_mentions = client.get(
        f"/api/sentiment/mentions?system_id={target_sys['id']}&source_scope=external",
        headers=admin_headers,
    ).json()
    assert not any(m["source_connector"] == "portal_cidadao" for m in ext_mentions)

    # Store scope MUST contain Maria's review ONLY
    store_mentions = client.get(
        f"/api/sentiment/mentions?system_id={target_sys['id']}&source_scope=store",
        headers=admin_headers,
    ).json()
    assert any(m["source_connector"] == "portal_cidadao" and m["author"] == "Maria Professora" for m in store_mentions)
    assert all(m["source_connector"] == "portal_cidadao" for m in store_mentions)

    # Overview, Temporal, Problems & Star Ratings separated cleanly between external vs store
    store_ov = client.get(
        f"/api/sentiment/overview?system_id={target_sys['id']}&source_scope=store",
        headers=admin_headers,
    ).json()
    assert store_ov["source_scope"] == "store"
    assert store_ov["total_mentions"] == 1
    assert store_ov["negative_count"] == 1

    store_stars = client.get(
        f"/api/sentiment/star-ratings?system_id={target_sys['id']}&source_scope=store&use_ai=false",
        headers=admin_headers,
    ).json()
    assert len(store_stars) == 1
    assert store_stars[0]["source_scope"] == "store"
    assert store_stars[0]["stars"] == 2.0
    assert store_stars[0]["store_count"] == 1
    assert store_stars[0]["news_count"] == 0
    assert store_stars[0]["social_count"] == 0

    ext_stars = client.get(
        f"/api/sentiment/star-ratings?system_id={target_sys['id']}&source_scope=external&use_ai=false",
        headers=admin_headers,
    ).json()
    assert len(ext_stars) == 1
    assert ext_stars[0]["source_scope"] == "external"
    assert ext_stars[0]["store_count"] == 0

    store_temp = client.get(
        f"/api/sentiment/temporal?system_id={target_sys['id']}&days=30&source_scope=store",
        headers=admin_headers,
    ).json()
    assert store_temp["source_scope"] == "store"
    assert store_temp["current"]["total_mentions"] == 1

    store_probs = client.get(
        f"/api/sentiment/problems?system_id={target_sys['id']}&source_scope=store&use_ai=false",
        headers=admin_headers,
    ).json()
    assert store_probs["source_scope"] == "store"
    assert store_probs["total_mentions_analyzed"] == 1
    assert store_probs["problems_count"] >= 1

    # 4. Citizen can also sign in with ANY Gmail via /api/public/auth/google
    import app.routers.public_store as pub_mod

    monkeypatch.setenv("GOOGLE_CLIENT_ID", "pub-client-id.apps.googleusercontent.com")

    async def fake_pub_google(cred: str, cid: str):
        return {"email": "cidadao.qualquer@gmail.com", "name": "João Cidadão", "email_verified": "true", "aud": cid, "sub": "g123"}

    monkeypatch.setattr(pub_mod, "_verify_public_google_token", fake_pub_google)
    g_cit = client.post("/api/public/auth/google", json={"credential": "fake-id-token"})
    assert g_cit.status_code == 200
    assert g_cit.json()["user"]["provider"] == "google"
    assert client.get("/api/systems", headers={"Authorization": f"Bearer {g_cit.json()['token']}"}).status_code == 401

    # 5. Admin sees the review in management view & publishes an official reply (visible on /avaliar!)
    mgmt_list = client.get(f"/api/sentiment/citizen-reviews?system_id={target_sys['id']}", headers=admin_headers)
    assert mgmt_list.status_code == 200
    assert mgmt_list.json()["pending_reply"] >= 1

    # Non-admin guest token MUST NOT be allowed to reply (403)
    guest_tok_resp = client.post(
        "/api/auth/tokens",
        json={"label": "Leitor", "role": "viewer", "custom_token": "LEITOR2026"},
        headers=admin_headers,
    )
    assert guest_tok_resp.status_code == 201
    guest_headers = {"Authorization": "Bearer LEITOR2026"}
    assert client.get("/api/sentiment/citizen-reviews", headers=guest_headers).status_code == 200
    assert (
        client.post(
            f"/api/sentiment/citizen-reviews/{rev_data['id']}/reply",
            json={"reply": "Tentativa indevida"},
            headers=guest_headers,
        ).status_code
        == 403
    )
    client.delete(f"/api/auth/tokens/{guest_tok_resp.json()['id']}", headers=admin_headers)

    # Admin publishes official reply -> appears immediately on public store detail!
    rep = client.post(
        f"/api/sentiment/citizen-reviews/{rev_data['id']}/reply",
        json={"reply": "Olá Maria! Já estamos corrigindo a instabilidade no login.", "author": "Equipe SEE-MG"},
        headers=admin_headers,
    )
    assert rep.status_code == 200
    assert rep.json()["admin_reply"] == "Olá Maria! Já estamos corrigindo a instabilidade no login."
    assert rep.json()["admin_reply_author"] == "Equipe SEE-MG"

    detail_with_reply = client.get(f"/api/public/systems/{target_sys['slug']}", headers=cit_headers).json()
    assert detail_with_reply["my_review"]["admin_reply"] == "Olá Maria! Já estamos corrigindo a instabilidade no login."

    # 6. Citizen deletes their own review -> synced mention is also removed cleanly
    assert client.delete(f"/api/public/reviews/{rev_data['id']}", headers=cit_headers).status_code == 204
    mentions_after = client.get(
        f"/api/sentiment/mentions?system_id={target_sys['id']}&source_scope=store",
        headers=admin_headers,
    ).json()
    assert not any(m["source_connector"] == "portal_cidadao" and m["author"] == "Maria Professora" for m in mentions_after)

    # 7. External (Gmail/Apple/Local) vs Internal (SEG.ID) access control on /avaliar
    int_sys_resp = client.post(
        "/api/systems",
        json={
            "name": "Portal Interno RH Corporativo",
            "description": "Sistema de uso interno do órgão para servidores.",
            "access_scope": "interno",
            "stage": "producao",
            "uses_ai": "sem_ia",
            "citizen_area": "Serviços Públicos Digitais",
        },
        headers=admin_headers,
    )
    assert int_sys_resp.status_code == 201
    int_sys = int_sys_resp.json()
    assert int_sys["access_scope"] == "interno"

    # External citizen MUST see internal system as locked and receive 403 on review attempt
    int_detail_for_citizen = client.get(f"/api/public/systems/{int_sys['slug']}", headers=cit_headers).json()
    assert int_detail_for_citizen["access_scope"] == "interno"
    assert int_detail_for_citizen["locked"] is True
    assert int_detail_for_citizen["can_review"] is False
    assert (
        client.post(
            f"/api/public/systems/{int_sys['id']}/reviews",
            json={"stars": 4, "category": "geral", "comment": "Tentativa de cidadão externo em sistema interno."},
            headers=cit_headers,
        ).status_code
        == 403
    )

    # SEG.ID user registers & logs in -> unlocks internal system and posts review; blocked (403) on external system!
    seg_reg = client.post(
        "/api/public/auth/segid",
        json={
            "identifier": "servidor.interno@prodemge.gov.br",
            "name": "Carlos Servidor",
            "password": "segidpassword123",
            "mode": "register",
        },
    )
    assert seg_reg.status_code == 200
    assert seg_reg.json()["user"]["provider"] == "segid"
    seg_headers = {"Authorization": f"Bearer {seg_reg.json()['token']}"}

    int_detail_for_segid = client.get(f"/api/public/systems/{int_sys['slug']}", headers=seg_headers).json()
    assert int_detail_for_segid["locked"] is False
    assert int_detail_for_segid["can_review"] is True

    seg_rev = client.post(
        f"/api/public/systems/{int_sys['id']}/reviews",
        json={"stars": 5, "category": "elogio", "comment": "Sistema interno muito rápido e prático no dia a dia do órgão."},
        headers=seg_headers,
    )
    assert seg_rev.status_code == 201

    # SEG.ID session MUST NOT review external-citizen system (403)
    assert (
        client.post(
            f"/api/public/systems/{target_sys['id']}/reviews",
            json={"stars": 5, "category": "geral", "comment": "Tentativa SEG.ID em sistema externo."},
            headers=seg_headers,
        ).status_code
        == 403
    )

    # Management filter by access_scope=interno finds Carlos's review cleanly
    mgmt_int = client.get("/api/sentiment/citizen-reviews?access_scope=interno", headers=admin_headers).json()
    assert mgmt_int["total"] == 1
    assert mgmt_int["reviews"][0]["author_provider"] == "segid"
    assert mgmt_int["reviews"][0]["system_access_scope"] == "interno"

    # Cleanup test internal system
    assert client.delete(f"/api/systems/{int_sys['id']}", headers=admin_headers).status_code == 204


def test_app_store_connector_youtube_parser_and_reanalyze_endpoint(client: TestClient):
    from app.connectors import get_connector_registry
    from app.connectors.app_stores import _extract_store_ids_from_urls
    from app.connectors.open_web_social import _collect_comment_payloads, _extract_youtube_video_id
    from app.models import MonitoredSystem
    from app.services.sentiment import analyze_sentiment_lexicon, extract_explicit_store_stars

    # 1. App Store connector registered & free (no key required)
    registry = get_connector_registry()
    assert "app_stores" in registry
    assert registry["app_stores"].requires_key is False

    fake_sys = MonitoredSystem(
        name="Minha Escola MG",
        urls_json='["https://play.google.com/store/apps/details?id=br.gov.mg.educacao.minhaescola&hl=pt_BR", "https://apps.apple.com/br/app/minha-escola-mg/id1481234567"]',
    )
    play_ids, apple_ids = _extract_store_ids_from_urls(fake_sys)
    assert play_ids == ["br.gov.mg.educacao.minhaescola"]
    assert apple_ids == ["1481234567"]

    # 2. Explicit store stars detected and reflected in sentiment + reason
    assert extract_explicit_store_stars("Avaliação 1★ na Google Play", "[Nota Google Play: 1/5★] App trava ao abrir") == 1
    sent = analyze_sentiment_lexicon(
        "Avaliação 1★ na Google Play — Minha Escola MG",
        "[Nota Google Play: 1/5★] Não consigo entrar, fica travando na tela de login.",
    )
    assert sent["sentiment"] == "negativo"
    assert sent["sentiment_score"] == -1.0
    assert "1★" in sent["sentiment_reason"]

    # 3. YouTube video ID & modern/legacy comment payload parsers
    assert _extract_youtube_video_id("https://www.youtube.com/watch?v=U1w5_4GunBM&t=10s") == "U1w5_4GunBM"
    assert _extract_youtube_video_id("https://youtu.be/U1w5_4GunBM") == "U1w5_4GunBM"
    parsed_comments: list[dict[str, str]] = []
    _collect_comment_payloads(
        {
            "mutations": [
                {
                    "payload": {
                        "commentEntityPayload": {
                            "properties": {"content": {"content": "O aplicativo facilitou muito a consulta do boletim!"}, "publishedTime": "há 2 semanas"},
                            "author": {"displayName": "@mae_bh"},
                        }
                    }
                }
            ]
        },
        parsed_comments,
    )
    assert len(parsed_comments) == 1
    assert parsed_comments[0]["author"] == "@mae_bh"

    # 4. Star ratings return news / posts / comments split + positive/negative 'why' summaries + /reanalyze works
    ratings = client.get("/api/sentiment/star-ratings?use_ai=false").json()
    assert len(ratings) >= 1
    assert "posts_count" in ratings[0]
    assert "comments_count" in ratings[0]
    assert "positive_summary" in ratings[0]
    assert "negative_summary" in ratings[0]

    re_resp = client.post("/api/sentiment/reanalyze?only_missing_reason=true")
    assert re_resp.status_code == 200
    assert "reanalyzed" in re_resp.json()

    # 5. Regression guard: web-only system (SIMADE) MUST NEVER absorb Play/App Store links/reviews
    #    OR articles whose primary subject is a sibling system (Minha Escola MG)!
    import asyncio
    from app.connectors.app_stores import AppStoreReviewsConnector
    from app.services.relevance import evaluate_mention_quality, is_app_title_matching_system

    simade = MonitoredSystem(
        id=101,
        name="SIMADE",
        description="Sistema Mineiro de Administração Escolar da SEE-MG",
        state_uf="MG",
        urls_json='["https://www.simadeweb.educacao.mg.gov.br/"]',
        keywords_json='["SIMADE", "SEE-MG", "Educação MG"]',
    )
    minha_escola = MonitoredSystem(
        id=102,
        name="Minha Escola MG",
        description="Aplicativo oficial da SEE-MG para alunos e responsáveis acompanharem boletim.",
        state_uf="MG",
        urls_json='["https://play.google.com/store/apps/details?id=br.gov.mg.prodemge.minhaescola"]',
    )

    # 5a. AppStoreReviewsConnector MUST return [] immediately for web-only SIMADE (no store URL registered)
    assert asyncio.run(AppStoreReviewsConnector().collect(simade, {})) == []

    # 5b. Even if Gemini/Web returns an Apple/Google store URL tagged as "news" or "web" with "SIMADE" in title -> REJECTED!
    ok_store_leak_apple, _ = evaluate_mention_quality(
        source_connector="gemini_web",
        platform="news",
        content_type="mention",
        title="SIMADE — App na Apple App Store",
        content="Aplicativo Minha Escola MG integrado ao SIMADE na Apple App Store.",
        url="https://apps.apple.com/br/app/minha-escola-mg/id1481234567",
        system=simade,
        other_systems=[minha_escola],
    )
    assert ok_store_leak_apple is False

    ok_store_leak_play, _ = evaluate_mention_quality(
        source_connector="open_web_social",
        platform="web",
        content_type="mention",
        title="Minha Escola MG - Apps no Google Play",
        content="Consulta integrada ao SIMADE.",
        url="https://play.google.com/store/apps/details?id=br.gov.mg.prodemge.minhaescola",
        system=simade,
        other_systems=[minha_escola],
    )
    assert ok_store_leak_play is False

    # 5c. News article whose TITLE is about Minha Escola MG (sibling system) MUST NOT be attached to SIMADE!
    ok_sibling_news, _ = evaluate_mention_quality(
        source_connector="google_news",
        platform="news",
        content_type="mention",
        title="Aplicativo Minha Escola MG ganha atualização na Google Play e App Store",
        content="O aplicativo Minha Escola MG, integrado ao SIMADE da SEE-MG, facilita o acesso ao boletim.",
        url="https://agenciaminas.mg.gov.br/noticia/minha-escola-mg-atualizacao",
        system=simade,
        other_systems=[minha_escola],
    )
    assert ok_sibling_news is False

    # 5d. Meanwhile, Minha Escola MG WITH its dedicated google_play_url field MUST pass cleanly!
    minha_escola_dedicated = MonitoredSystem(
        id=103,
        name="Minha Escola MG",
        description="Aplicativo oficial da SEE-MG.",
        state_uf="MG",
        urls_json="[]",
        google_play_url="https://play.google.com/store/apps/details?id=br.gov.mg.prodemge.minhaescola",
        apple_store_url="https://apps.apple.com/br/app/minha-escola-mg/id1481234567",
    )
    ok_right_store, _ = evaluate_mention_quality(
        source_connector="app_stores",
        platform="app_store",
        content_type="comment",
        title="Avaliação 5★ na Google Play — Minha Escola MG",
        content="[Nota Google Play: 5/5★] Aplicativo ótimo para ver notas da escola.",
        url="https://play.google.com/store/apps/details?id=br.gov.mg.prodemge.minhaescola&hl=pt_BR",
        system=minha_escola_dedicated,
        other_systems=[simade],
    )
    assert ok_right_store is True

    # 5e. Still verify strict app-title helper rejects out-of-state apps
    ok_other_state, _ = is_app_title_matching_system(
        app_title="Minha Escola SP",
        app_context="Secretaria da Educação do Estado de São Paulo",
        app_url="https://play.google.com/store/apps/details?id=br.gov.sp.educacao.minhaescola",
        system=minha_escola,
    )
    assert ok_other_state is False

    # 6. Official Store (4.5★) vs Social/Press (3.4★) gap explanation & neutral transparency
    from app.services.star_rating import _build_official_store_gap_reason

    gap, reason = _build_official_store_gap_reason(
        system_name="Minha Escola MG",
        external_stars=3.4,
        total_mentions=20,
        pos_count=6,
        neu_count=10,
        neg_count=4,
        opinion_stars=4.0,
        comments_stars=3.1,
        official_store_stars=4.5,
        official_store_ratings_count=12500,
    )
    assert gap == -1.1
    assert "4.5★" in reason
    assert "3.4★" in reason
    assert "neutros" in reason.lower()
    assert "4.0★" in reason


def test_official_app_store_isolation_and_public_store_review_block(client: TestClient, monkeypatch):
    from datetime import datetime, timezone
    import app.routers.public_store as pub_mod
    import app.services.star_rating as sr_mod
    from app.database import SessionLocal
    from app.models import Mention

    # Clear APP_PASSWORD if left over and mock official store aggregate score (4.5★)
    monkeypatch.delenv("APP_PASSWORD", raising=False)

    async def fake_official_meta(system, refresh=False):
        return {
            "official_store_stars": 4.5,
            "official_store_ratings_count": 12500,
            "google_play_stars": 4.5,
            "google_play_ratings_count": 10000,
            "apple_store_stars": 4.6,
            "apple_store_ratings_count": 2500,
        }

    monkeypatch.setattr(sr_mod, "fetch_official_store_ratings", fake_official_meta)
    monkeypatch.setattr(pub_mod, "fetch_official_store_ratings", fake_official_meta)

    # 1. Create a mobile app system with Google Play & Apple App Store links
    gp_url = "https://play.google.com/store/apps/details?id=br.gov.mg.prodemge.minhaescola&hl=pt_BR"
    ap_url = "https://apps.apple.com/br/app/minha-escola-mg/id1481234567"
    created = client.post(
        "/api/systems",
        json={
            "name": "Minha Escola MG Mobile Test",
            "description": "App oficial para acompanhamento escolar.",
            "access_scope": "externo",
            "google_play_url": gp_url,
            "apple_store_url": ap_url,
            "citizen_area": "Educação",
        },
    )
    assert created.status_code == 201
    app_sys = created.json()
    sys_id = app_sys["id"]

    # 2. Seed 2 external items (news neutral + Instagram negative) + 1 Google Play 5★ review
    db = SessionLocal()
    try:
        now = datetime.now(timezone.utc)
        db.add_all([
            Mention(
                system_id=sys_id,
                content_hash=f"test-news-{sys_id}",
                source_connector="google_news",
                platform="news",
                content_type="mention",
                title="Tutorial de uso do Minha Escola MG Mobile Test",
                content="Saiba como consultar o boletim escolar pelo aplicativo.",
                url="https://agenciaminas.mg.gov.br/noticia/minha-escola-tutorial",
                author="Agência Minas",
                published_at=now,
                sentiment="neutro",
                sentiment_score=0.0,
                confidence=0.9,
                summary="Tutorial informativo sobre o app.",
                sentiment_reason="Matéria meramente informativa.",
            ),
            Mention(
                system_id=sys_id,
                content_hash=f"test-ig-{sys_id}",
                source_connector="apify_social",
                platform="instagram",
                content_type="comment",
                title="Comentário no Instagram",
                content="Não consigo entrar no aplicativo hoje, dá erro de login!",
                url="https://www.instagram.com/p/test-minha-escola/c/1",
                author="@responsavel_mg",
                published_at=now,
                sentiment="negativo",
                sentiment_score=-0.75,
                confidence=0.95,
                summary="Reclamação de erro no login.",
                sentiment_reason="Usuário relata falha de login.",
            ),
            Mention(
                system_id=sys_id,
                content_hash=f"test-play-{sys_id}",
                source_connector="app_stores",
                platform="app_store",
                content_type="comment",
                title="Avaliação 5★ na Google Play — Minha Escola MG Mobile Test",
                content="[Nota Google Play: 5/5★] Aplicativo excelente para acompanhar as notas!",
                url=gp_url,
                author="Ana Paula (Google Play)",
                published_at=now,
                sentiment="positivo",
                sentiment_score=1.0,
                confidence=0.98,
                summary="Elogio 5★ na Google Play.",
                sentiment_reason="Avaliação máxima na loja oficial.",
            ),
        ])
        db.commit()
    finally:
        db.close()

    # 3. External scope (Redes Sociais & Imprensa) MUST NOT contain app_stores and MUST NOT be inflated by the 5★ store review!
    ext_mentions = client.get(f"/api/sentiment/mentions?system_id={sys_id}&source_scope=external").json()
    assert len(ext_mentions) == 2
    assert all(m["source_connector"] != "app_stores" and m["platform"] != "app_store" for m in ext_mentions)

    ext_ov = client.get(f"/api/sentiment/overview?system_id={sys_id}&source_scope=external").json()
    assert ext_ov["total_mentions"] == 2
    assert ext_ov["positive_count"] == 0
    assert ext_ov["negative_count"] == 1

    ext_stars = client.get(f"/api/sentiment/star-ratings?system_id={sys_id}&source_scope=external&use_ai=false").json()
    assert len(ext_stars) == 1
    assert ext_stars[0]["total_mentions"] == 2
    assert ext_stars[0]["official_store_stars"] is None
    assert ext_stars[0]["stars"] <= 2.5

    # 4. Store scope MUST carry the official 4.5★ store rating + the collected Google Play review + gap explanation!
    store_mentions = client.get(f"/api/sentiment/mentions?system_id={sys_id}&source_scope=store").json()
    assert len(store_mentions) == 1
    assert store_mentions[0]["source_connector"] == "app_stores"

    store_stars = client.get(f"/api/sentiment/star-ratings?system_id={sys_id}&source_scope=store&use_ai=false").json()
    assert len(store_stars) == 1
    assert store_stars[0]["has_official_app_stores"] is True
    assert store_stars[0]["stars"] == 4.5
    assert store_stars[0]["official_store_stars"] == 4.5
    assert store_stars[0]["official_store_ratings_count"] == 12500
    assert store_stars[0]["written_reviews_stars"] == 5.0
    assert store_stars[0]["official_store_gap"] is not None
    assert store_stars[0]["official_store_gap_reason"]

    # 5. Public store (/avaliar) displays official 4.5★ & Play reviews read-only AND BLOCKS comment submission (403)!
    pub_detail = client.get(f"/api/public/systems/{app_sys['slug']}").json()
    assert pub_detail["has_official_app_stores"] is True
    assert pub_detail["can_review"] is False
    assert pub_detail["locked"] is False
    assert pub_detail["stars"] == 4.5
    assert pub_detail["total_evaluations"] == 12500
    assert pub_detail["google_play_url"] == gp_url
    assert pub_detail["apple_store_url"] == ap_url
    assert len(pub_detail["reviews"]) == 1
    assert pub_detail["reviews"][0]["author_provider"] == "google_play"
    assert pub_detail["reviews"][0]["stars"] == 5

    # Register a citizen and verify POST /reviews returns 403 Forbidden for mobile apps
    reg = client.post(
        "/api/public/auth/register",
        json={"name": "Pedro Teste", "email": "pedro.mobile.block@example.com", "password": "password123"},
    )
    assert reg.status_code == 201
    cit_headers = {"Authorization": f"Bearer {reg.json()['token']}"}
    blocked = client.post(
        f"/api/public/systems/{sys_id}/reviews",
        json={"stars": 5, "category": "elogio", "comment": "Tentativa de comentar app oficial no /avaliar."},
        headers=cit_headers,
    )
    assert blocked.status_code == 403
    assert "lojas oficiais" in blocked.json()["detail"].lower()

    # Cleanup
    assert client.delete(f"/api/systems/{sys_id}").status_code == 204


def test_compound_service_name_and_instagram_portal_discovery():
    from types import SimpleNamespace
    from app.connectors.social_paid import extract_clean_hashtags
    from app.services.relevance import (
        build_contextual_search_queries,
        evaluate_mention_quality,
        evaluate_mention_relevance,
    )

    portal_veiculo = SimpleNamespace(
        id=201,
        name="Portal Cidadão – Transferência de Propriedade de Veículo",
        description="Serviço digital do Governo de Minas Gerais (CET-MG / Prodemge) no Portal Cidadão para transferência de propriedade de veículos.",
        urls_json='["https://cidadao.mg.gov.br/"]',
        keywords_json="[]",
        citizen_area="Trânsito e Mobilidade",
        organization_type="Governo Estadual",
        target_audience="Motoristas e proprietários de veículos",
        state_uf="MG",
        municipality="",
    )

    # 1. Contextual queries must combine brand + subject naturally (not just generic "Portal Cidadão" alone)
    queries = build_contextual_search_queries(portal_veiculo, max_queries=6)
    q_texts = [q for q, _ in queries]
    assert any("Portal Cidadão" in q and "Transferência" in q for q in q_texts)
    assert any("Portal do Cidadão" in q and "Veículo" in q for q in q_texts)

    # 2. Real Instagram post from a local MG news portal (@portal_campo_belo) whose title has only the page name
    #    and caption mentions "Portal do Cidadão" + "transferência de propriedade de veículos" MUST PASS!
    ig_url = "https://www.instagram.com/portal_campo_belo/p/DExample12345/"
    ig_title = "Portal Campo Belo (@portal_campo_belo) • Instagram photos and videos"
    ig_caption = (
        "Novidade para motoristas de Campo Belo e Minas Gerais! A transferência de propriedade de veículos "
        "já pode ser iniciada de forma digital pelo Portal do Cidadão MG."
    )
    ok_q, q_reason = evaluate_mention_quality(
        source_connector="open_web_social",
        platform="instagram",
        content_type="post",
        title=ig_title,
        content=ig_caption,
        url=ig_url,
        system=portal_veiculo,
    )
    assert ok_q is True, f"Instagram post should pass quality check: {q_reason}"

    ok_rel, score, r_reason = evaluate_mention_relevance(
        portal_veiculo,
        title=ig_title,
        content=ig_caption,
        url=ig_url,
    )
    assert ok_rel is True, f"Instagram post should pass relevance check: {r_reason}"
    assert score >= 0.72

    # 3. Regional news with plural/natural phrasing ("transferência de veículos" + "Portal do Cidadão") MUST PASS
    ok_news, _, _ = evaluate_mention_relevance(
        portal_veiculo,
        title="Transferência de veículos agora pode ser feita online pelo Portal do Cidadão em Minas",
        content="Serviço digital da CET-MG facilita a compra e venda de automóveis sem burocracia.",
        url="https://portalcampobelo.com.br/noticia/transferencia-veiculos-digital",
    )
    assert ok_news is True

    # 4. Unrelated "Portal do Cidadão" news (vacinação/IPTU, no vehicle transfer) MUST BE REJECTED
    ok_unrelated, _, _ = evaluate_mention_relevance(
        portal_veiculo,
        title="Portal do Cidadão abre agendamento para vacinação contra gripe em Minas Gerais",
        content="Moradores podem agendar a dose anual da vacina pelo Portal Cidadão MG.",
        url="https://agenciaminas.mg.gov.br/noticia/vacinacao-portal-cidadao",
    )
    assert ok_unrelated is False

    # 5. Out-of-state vehicle transfer news (São Paulo, Detran-PR, Curitiba, @detransp)
    #    AND generic nationwide videos with ZERO Minas Gerais confirmation MUST BE REJECTED!
    ok_sp, _, _ = evaluate_mention_relevance(
        portal_veiculo,
        title="Transferência de propriedade de veículos pelo Portal do Cidadão em São Paulo",
        content="Detran-SP libera serviço digital para motoristas paulistas.",
        url="https://g1.globo.com/sp/sao-paulo/noticia/transferencia-veiculo-sp.ghtml",
    )
    assert ok_sp is False

    ok_pr, _, _ = evaluate_mention_relevance(
        portal_veiculo,
        title="Transferência de propriedade de veículo digital pelo Detran-PR",
        content="Saiba como fazer a transferência de veículos online em Curitiba sem ir ao posto.",
        url="https://www.instagram.com/detranpr/p/DOutOfState1/",
        author="@detranpr",
    )
    assert ok_pr is False

    ok_generic_br, _, _ = evaluate_mention_relevance(
        portal_veiculo,
        title="Como fazer transferência de propriedade de veículo online pelo Portal do Cidadão",
        content="Passo a passo para transferir seu carro 100% digital pelo celular.",
        url="https://www.youtube.com/watch?v=GenericBr123",
        author="Despachante Brasil",
    )
    assert ok_generic_br is False

    # 5b. Local MG Instagram handle (@portal_campo_belo) confirms MG even when caption omits "MG",
    #     AND real MG YouTube video ("Veículo não aparece no MG cidadão") PASSES cleanly!
    ok_cb_handle, _, _ = evaluate_mention_relevance(
        portal_veiculo,
        title="Portal Campo Belo no Instagram",
        content="Transferência de propriedade de veículos já pode ser feita online pelo Portal do Cidadão.",
        url="https://www.instagram.com/portal_campo_belo/p/DCampoBelo99/",
        author="@portal_campo_belo",
    )
    assert ok_cb_handle is True

    ok_mg_yt, _, _ = evaluate_mention_relevance(
        portal_veiculo,
        title="Transferência de veículos online (Veículo não aparece no MG cidadão)",
        content="Veja o que fazer quando a transferência de veículo não aparece no aplicativo MG Cidadão.",
        url="https://www.youtube.com/watch?v=Cyf4TO9-jl4",
        author="Canal Dicas MG",
    )
    assert ok_mg_yt is True

    # 6. Hashtags extracted for Apify must be clean & realistic (<= 24 chars)
    tags = extract_clean_hashtags(portal_veiculo)
    assert "portalcidadao" in tags
    assert all(len(t) <= 24 for t in tags)

    # 7. Brazilian DDD area code validation (e.g. "Chave PIX: 15 98835 6377" -> DDD 15 = SP -> REJECTED for MG!)
    #    AND auto-inference of state_uf="MG" even when system.state_uf was left blank!
    from app.services.relevance import extract_brazilian_ddd_states, infer_system_state_uf

    ddds_sp = extract_brazilian_ddd_states("Colabore! Chave PIX: 15 98835 6377 — transferência de veículo online")
    assert ("15", "SP") in ddds_sp

    ddds_mg = extract_brazilian_ddd_states("Dúvidas pelo WhatsApp (31) 99999-1234 ou https://wa.me/5535998887777")
    assert ("31", "MG") in ddds_mg
    assert ("35", "MG") in ddds_mg

    # Even if user forgot to set state_uf="MG", URL cidadao.mg.gov.br / description auto-infers "MG"!
    portal_veiculo_blank_uf = SimpleNamespace(
        id=202,
        name="Portal Cidadão – Transferência de Propriedade de Veículo",
        description="Serviço digital da CET-MG / Prodemge em Minas Gerais para transferência de propriedade de veículo.",
        urls_json='["https://cidadao.mg.gov.br/"]',
        keywords_json="[]",
        citizen_area="Trânsito e Mobilidade",
        organization_type="Governo Estadual",
        target_audience="Motoristas",
        state_uf="",
        municipality="",
    )
    assert infer_system_state_uf(portal_veiculo_blank_uf) == "MG"

    # Real failing video from user: "Um ERRO TERRÍVEL que muitos cometem na Transferência de Veiculo Online" (DDD 15 -> SP)
    ok_ddd15, _, reason_ddd15 = evaluate_mention_relevance(
        portal_veiculo_blank_uf,
        title="Um ERRO TERRÍVEL que muitos cometem na Transferência de Veiculo Online",
        content="Na venda de veiculo online pela carteira digital de transito... Chave PIX: 15 98835 6377",
        url="https://www.youtube.com/watch?v=t5pU0wJYD1Q",
        author="Instante Volante",
    )
    assert ok_ddd15 is False
    assert "DDD 15" in reason_ddd15 or "São Paulo" in reason_ddd15

    # Real failing video #2: Detran-SP / Poupatempo in full description MUST be rejected!
    ok_poupatempo, _, reason_poupa = evaluate_mention_relevance(
        portal_veiculo_blank_uf,
        title="COMO FAZER TRANSFERÊNCIA DE VEÍCULO PELO APP CNH DIGITAL?",
        content="NOVA TRANSFERÊNCIA DIGITAL DE VEÍCULOS DO DETRAN-SP. Não precisa agendar no Poupatempo.",
        url="https://www.youtube.com/watch?v=XBA2Pav6yGE",
        author="PC DICAS",
    )
    assert ok_poupatempo is False
    assert "São Paulo" in reason_poupa


def test_youtube_comments_parent_title_context_and_direct_url_extraction(client: TestClient, monkeypatch):
    from datetime import datetime, timezone
    import app.routers.sentiment as sent_router_mod
    import app.services.monitor_runner as runner_mod
    from app.connectors.base import CollectedMention
    from app.services.relevance import evaluate_comment_relevance

    monkeypatch.delenv("APP_PASSWORD", raising=False)
    systems = client.get("/api/systems").json()
    sys_id = systems[0]["id"]

    # 1. Verify realistic YouTube comments (like those from watch?v=Cyf4TO9-jl4) pass comment relevance
    yt_comments_samples = [
        "Aconteceu comigo também vendi uma moto ficou tudo certo, mas a moto não aparece no App MG",
        "Obrigado pelas dicas, estou com esse problema e já mandei os tickets conforme você sugeriu",
        "infelizmente não tem como preencher o formulario pelo site do detran. Complicado demais",
        "Eu cansei disso! Direto acontece isso cmg",
    ]
    for sample_txt in yt_comments_samples:
        ok, reason = evaluate_comment_relevance(None, sample_txt)
        assert ok is True, f"YouTube comment should pass: {sample_txt} ({reason})"

    # 2. Verify POST /api/sentiment/fetch-post-comments handles YouTube URLs FREE (no APIFY_TOKEN)
    #    AND forwards parent_post_title into analyze_mentions_batch so AI keeps context-dependent comments!
    captured_inputs: list[dict] = []

    async def fake_fetch_yt(video_url, system, max_comments=45):
        return [
            CollectedMention(
                source_connector="open_web_social",
                platform="youtube",
                content_type="comment",
                parent_post_url="https://www.youtube.com/watch?v=Cyf4TO9-jl4",
                title="Comentário de @jonatham.felipe (YouTube)",
                content="Eu cansei disso! Direto acontece isso cmg",
                url="https://www.youtube.com/watch?v=Cyf4TO9-jl4",
                author="@jonatham.felipe",
                matched_keyword="Comentário YouTube",
                published_at=datetime.now(timezone.utc),
                bypass_relevance=True,
                extra={"parent_title": "Transferência de veículos online (Veículo não aparece no MG cidadão)"},
            )
        ]

    async def fake_analyze(sys_name, sys_desc, items, cfg, system_location=""):
        captured_inputs.extend(items)
        return [
            {
                "is_relevant": True,
                "sentiment": "negativo",
                "sentiment_score": -0.8,
                "confidence": 0.9,
                "topics": ["bug/estabilidade"],
                "summary": "Frustração recorrente com falha na transferência online.",
                "sentiment_reason": "Cidadão relata que o problema acontece repetidamente.",
                "evidence_quote": "Eu cansei disso! Direto acontece isso cmg",
                "is_crisis_signal": False,
                "analyzed_by": "test-ai",
            }
            for _ in items
        ]

    monkeypatch.setattr(sent_router_mod, "fetch_youtube_public_comments", fake_fetch_yt)
    monkeypatch.setattr(runner_mod, "analyze_mentions_batch", fake_analyze)

    resp = client.post(
        "/api/sentiment/fetch-post-comments",
        json={
            "system_id": sys_id,
            "post_url": "https://www.youtube.com/watch?v=Cyf4TO9-jl4",
            "max_comments": 40,
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["extracted"] == 1
    assert data["saved"] == 1
    assert len(captured_inputs) == 1
    assert captured_inputs[0]["parent_post_title"] == "Transferência de veículos online (Veículo não aparece no MG cidadão)"














