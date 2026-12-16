from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
from datetime import datetime, timezone
from typing import Any

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.config import env_settings, get_runtime_config
from app.connectors.app_stores import (
    fetch_official_store_ratings,
    get_official_store_urls,
    system_has_official_app_stores,
)
from app.database import get_db
from app.models import AppSetting, CitizenReview, CitizenUser, Mention, MonitoredSystem
from app.services.sentiment import analyze_mentions_batch, extract_explicit_store_stars
from app.services.star_rating import _STAR_RATING_CACHE, _label_from_stars, _mention_to_star_int

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/public", tags=["public-store"])


def _get_public_oauth_config(db: Session) -> dict[str, str]:
    cfg = {
        "google_client_id": (os.getenv("GOOGLE_CLIENT_ID") or env_settings.google_client_id or "").strip(),
        "apple_client_id": (os.getenv("APPLE_CLIENT_ID") or env_settings.apple_client_id or "").strip(),
        "segid_issuer_url": (os.getenv("SEGID_ISSUER_URL") or env_settings.segid_issuer_url or "").strip(),
        "segid_client_id": (os.getenv("SEGID_CLIENT_ID") or env_settings.segid_client_id or "").strip(),
        "segid_allowed_domains": (os.getenv("SEGID_ALLOWED_DOMAINS") or env_settings.segid_allowed_domains or "").strip(),
        "app_password": (os.getenv("APP_PASSWORD") or env_settings.app_password or "").strip(),
    }
    rows = db.query(AppSetting).filter(AppSetting.key.in_(list(cfg.keys()))).all()
    for r in rows:
        if not cfg[r.key] and (r.value or "").strip():
            cfg[r.key] = r.value.strip()
    return cfg


def _is_segid_user(user: CitizenUser | None) -> bool:
    return bool(user is not None and (user.provider or "").lower() == "segid")


def _can_review_system(user: CitizenUser | None, sys_obj: MonitoredSystem) -> tuple[bool, str]:
    """Enforce strict store access rules:
    - Mobile app systems with official Google Play / Apple App Store links -> reviews disabled on /avaliar (redirect to official stores)
    - 'interno' systems (uso interno do órgão) -> ONLY users logged in via SEG.ID
    - 'externo' systems (uso externo / cidadão) -> users logged in via Google (Gmail), Apple or Conta Cadastrada
    """
    if system_has_official_app_stores(sys_obj):
        return (
            False,
            "Este projeto já possui aplicativo oficial na Google Play / Apple App Store. Para evitar duplicidade, deixe sua avaliação diretamente nas lojas oficiais.",
        )

    scope = (getattr(sys_obj, "access_scope", "externo") or "externo").lower()
    if scope == "interno":
        if _is_segid_user(user):
            return True, ""
        return (
            False,
            "Este é um sistema de uso interno do órgão. Faça login com sua conta institucional SEG.ID para acessar e avaliar.",
        )
    # externo
    if user is None:
        return (
            False,
            "Faça login com Google (Gmail), Apple ou sua conta cadastrada para avaliar este sistema externo.",
        )
    if _is_segid_user(user):
        return (
            False,
            "Sua sessão SEG.ID dá acesso exclusivo aos sistemas internos do órgão. Para avaliar sistemas externos ao cidadão, entre com Google (Gmail), Apple ou conta cadastrada.",
        )
    return True, ""


def _citizen_signing_secret(db: Session) -> str:
    cfg = _get_public_oauth_config(db)
    base = cfg["app_password"] or cfg["google_client_id"] or "cidadao-pulse-public-store-v1"
    return f"citizen-portal::{base}"


def _sign_citizen_token(user: CitizenUser, secret: str) -> str:
    payload = f"{user.id}|{user.email}|{user.provider}".encode("utf-8")
    b64 = base64.urlsafe_b64encode(payload).decode("ascii")
    sig = hmac.new(secret.encode("utf-8"), f"cit:{b64}".encode("utf-8"), hashlib.sha256).hexdigest()
    return f"cit_{b64}.{sig}"


def _verify_citizen_token(token: str, secret: str) -> tuple[int, str, str] | None:
    if not token.startswith("cit_") or "." not in token:
        return None
    body, sig = token[4:].split(".", 1)
    expected = hmac.new(secret.encode("utf-8"), f"cit:{body}".encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        return None
    try:
        decoded = base64.urlsafe_b64decode(body.encode("ascii")).decode("utf-8")
        uid_s, email, provider = decoded.split("|", 2)
        return int(uid_s), email, provider
    except Exception:
        return None


def _hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("ascii"), 120_000)
    return f"pbkdf2_sha256${salt}${dk.hex()}"


def _verify_password(password: str, stored_hash: str) -> bool:
    if not stored_hash or not stored_hash.startswith("pbkdf2_sha256$"):
        return False
    try:
        _, salt, hex_dk = stored_hash.split("$", 2)
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("ascii"), 120_000)
        return hmac.compare_digest(dk.hex(), hex_dk)
    except Exception:
        return False


def _get_current_citizen(request: Request, db: Session) -> CitizenUser | None:
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.lower().startswith("bearer "):
        return None
    raw = auth_header[7:].strip()
    verified = _verify_citizen_token(raw, _citizen_signing_secret(db))
    if not verified:
        return None
    uid, _, _ = verified
    return db.query(CitizenUser).filter(CitizenUser.id == uid).first()


def _require_citizen(request: Request, db: Session = Depends(get_db)) -> CitizenUser:
    user = _get_current_citizen(request, db)
    if not user:
        raise HTTPException(
            status_code=401,
            detail="Faça login com Google (Gmail), Apple ou sua conta cadastrada para enviar sua avaliação.",
        )
    return user


def _serialize_citizen(user: CitizenUser) -> dict[str, Any]:
    return {
        "id": user.id,
        "name": user.name,
        "email": user.email,
        "provider": user.provider,
        "avatar_url": user.avatar_url,
    }


def _serialize_review(rev: CitizenReview, current_user_id: int | None = None) -> dict[str, Any]:
    author_name = rev.user.name if rev.user else "Cidadão"
    provider = rev.user.provider if rev.user else "local"
    return {
        "id": rev.id,
        "system_id": rev.system_id,
        "author_name": author_name,
        "author_provider": provider,
        "stars": rev.stars,
        "category": rev.category,
        "comment": rev.comment,
        "sentiment": rev.sentiment,
        "sentiment_reason": rev.sentiment_reason,
        "admin_reply": rev.admin_reply or "",
        "admin_reply_author": rev.admin_reply_author or "",
        "admin_replied_at": rev.admin_replied_at.isoformat() if rev.admin_replied_at else None,
        "is_mine": current_user_id is not None and rev.user_id == current_user_id,
        "created_at": rev.created_at.isoformat() if rev.created_at else None,
        "updated_at": rev.updated_at.isoformat() if rev.updated_at else None,
    }


def _serialize_app_store_mention_as_review(m: Mention) -> dict[str, Any]:
    """Serialize a collected Google Play / Apple App Store mention as a read-only storefront review item."""
    author_raw = (m.author or "Usuário da Loja").strip()
    low_url = (m.url or "").lower()
    low_author = author_raw.lower()
    if "play.google.com" in low_url or "google play" in low_author:
        provider = "google_play"
        author_name = re.sub(r"\s*\(Google Play\)\s*$", "", author_raw, flags=re.IGNORECASE).strip() or "Usuário Google Play"
    else:
        provider = "apple_store"
        author_name = re.sub(r"\s*\(App Store\)\s*$", "", author_raw, flags=re.IGNORECASE).strip() or "Usuário App Store"

    stars = extract_explicit_store_stars(m.title or "", m.content or "")
    if stars is None:
        stars = _mention_to_star_int(m)

    # Strip the internal "[Nota Google Play: 5/5★] " prefix for cleaner display on /avaliar
    clean_comment = re.sub(r"^\[Nota\s+[^\]]+\]\s*", "", (m.content or m.title or "").strip()).strip()
    dt = m.published_at or m.collected_at
    return {
        "id": -int(m.id),
        "system_id": m.system_id,
        "author_name": author_name,
        "author_provider": provider,
        "stars": int(stars),
        "category": "loja_oficial",
        "comment": clean_comment,
        "sentiment": m.sentiment,
        "sentiment_reason": m.sentiment_reason or "",
        "admin_reply": "",
        "admin_reply_author": "",
        "admin_replied_at": None,
        "is_mine": False,
        "created_at": dt.isoformat() if dt else None,
        "updated_at": dt.isoformat() if dt else None,
    }


async def _compute_public_system_stats(
    db: Session,
    sys_obj: MonitoredSystem,
    current_user: CitizenUser | None = None,
) -> dict[str, Any]:
    """Compute public storefront star average & 5..1 distribution:
    - For mobile app systems with official Google Play / Apple App Store URLs: displays the official store rating & collected app store reviews (read-only; commenting disabled on /avaliar).
    - For web-only systems (no official mobile app): displays direct CitizenReview entries from /avaliar.
    Strictly isolated from external social media / press mentions.
    """
    access_scope = (getattr(sys_obj, "access_scope", "externo") or "externo").lower()
    has_official_apps = system_has_official_app_stores(sys_obj)
    gp_url, ap_url = get_official_store_urls(sys_obj)
    is_segid = _is_segid_user(current_user)
    locked = (not has_official_apps) and ((access_scope == "interno" and not is_segid) or (access_scope == "externo" and is_segid))
    can_review, lock_reason = _can_review_system(current_user, sys_obj)

    try:
        urls = json.loads(sys_obj.urls_json or "[]")
    except json.JSONDecodeError:
        urls = []

    if has_official_apps:
        official_meta = await fetch_official_store_ratings(sys_obj)
        app_mentions = (
            db.query(Mention)
            .filter(
                Mention.system_id == sys_obj.id,
                or_(Mention.source_connector == "app_stores", Mention.platform == "app_store"),
            )
            .order_by(Mention.published_at.desc(), Mention.collected_at.desc())
            .all()
        )
        star_counts = {5: 0, 4: 0, 3: 0, 2: 0, 1: 0}
        star_vals: list[int] = []
        for m in app_mentions:
            st = extract_explicit_store_stars(m.title or "", m.content or "")
            if st is None:
                st = _mention_to_star_int(m)
            st = max(1, min(5, int(st)))
            star_counts[st] += 1
            star_vals.append(st)

        written_total = len(star_vals)
        written_avg = round(sum(star_vals) / written_total, 1) if written_total else 0.0
        headline_stars = (
            official_meta["official_store_stars"]
            if official_meta["official_store_stars"] is not None
            else written_avg
        )
        total_evals = (
            official_meta["official_store_ratings_count"]
            if official_meta["official_store_ratings_count"] > 0
            else written_total
        )
        distribution = [
            {
                "stars": st,
                "count": star_counts[st],
                "pct": round(star_counts[st] / written_total * 100, 1) if written_total else 0.0,
            }
            for st in (5, 4, 3, 2, 1)
        ]

        return {
            "id": sys_obj.id,
            "name": sys_obj.name,
            "slug": sys_obj.slug,
            "description": sys_obj.description,
            "access_scope": access_scope,
            "has_official_app_stores": True,
            "google_play_url": gp_url,
            "apple_store_url": ap_url,
            "official_store_stars": official_meta["official_store_stars"],
            "official_store_ratings_count": official_meta["official_store_ratings_count"],
            "google_play_stars": official_meta["google_play_stars"],
            "google_play_ratings_count": official_meta["google_play_ratings_count"],
            "apple_store_stars": official_meta["apple_store_stars"],
            "apple_store_ratings_count": official_meta["apple_store_ratings_count"],
            "locked": False,
            "can_review": False,
            "lock_reason": lock_reason,
            "citizen_area": sys_obj.citizen_area,
            "organization_type": sys_obj.organization_type,
            "state_uf": sys_obj.state_uf,
            "municipality": sys_obj.municipality,
            "stage": sys_obj.stage,
            "uses_ai": sys_obj.uses_ai,
            "urls": urls[:4],
            "stars": headline_stars,
            "rating_label": _label_from_stars(headline_stars, total_evals),
            "total_evaluations": total_evals,
            "citizen_reviews_count": written_total,
            "citizen_avg_stars": written_avg if written_total else None,
            "star_distribution": distribution,
        }

    reviews = (
        db.query(CitizenReview)
        .filter(CitizenReview.system_id == sys_obj.id)
        .order_by(CitizenReview.updated_at.desc())
        .all()
    )

    star_counts = {5: 0, 4: 0, 3: 0, 2: 0, 1: 0}
    for r in reviews:
        st = max(1, min(5, int(r.stars)))
        star_counts[st] += 1

    total_reviews = len(reviews)
    avg_stars = round(sum(r.stars for r in reviews) / total_reviews, 1) if total_reviews else 0.0
    citizen_avg = avg_stars if total_reviews else None

    distribution = [
        {
            "stars": st,
            "count": star_counts[st],
            "pct": round(star_counts[st] / total_reviews * 100, 1) if total_reviews else 0.0,
        }
        for st in (5, 4, 3, 2, 1)
    ]

    return {
        "id": sys_obj.id,
        "name": sys_obj.name,
        "slug": sys_obj.slug,
        "description": sys_obj.description,
        "access_scope": access_scope,
        "has_official_app_stores": False,
        "google_play_url": "",
        "apple_store_url": "",
        "official_store_stars": None,
        "official_store_ratings_count": 0,
        "google_play_stars": None,
        "google_play_ratings_count": 0,
        "apple_store_stars": None,
        "apple_store_ratings_count": 0,
        "locked": locked,
        "can_review": can_review,
        "lock_reason": lock_reason if locked else "",
        "citizen_area": sys_obj.citizen_area,
        "organization_type": sys_obj.organization_type,
        "state_uf": sys_obj.state_uf,
        "municipality": sys_obj.municipality,
        "stage": sys_obj.stage,
        "uses_ai": sys_obj.uses_ai,
        "urls": [] if (access_scope == "interno" and not is_segid) else urls[:4],
        "stars": avg_stars,
        "rating_label": _label_from_stars(avg_stars, total_reviews),
        "total_evaluations": total_reviews,
        "citizen_reviews_count": total_reviews,
        "citizen_avg_stars": citizen_avg,
        "star_distribution": distribution,
    }


def _invalidate_star_cache_for_system(system_id: int) -> None:
    keys_to_drop = [k for k in list(_STAR_RATING_CACHE.keys()) if k[0] == system_id]
    for k in keys_to_drop:
        _STAR_RATING_CACHE.pop(k, None)


# ============================================================
# Public Store Config & Citizen Auth Endpoints
# ============================================================
@router.get("/config")
def get_public_store_config(db: Session = Depends(get_db)):
    cfg = _get_public_oauth_config(db)
    segid_oidc = bool(cfg["segid_issuer_url"] and cfg["segid_client_id"])
    return {
        "app_name": env_settings.app_name,
        "google_enabled": bool(cfg["google_client_id"]),
        "google_client_id": cfg["google_client_id"],
        "apple_enabled": bool(cfg["apple_client_id"]),
        "apple_client_id": cfg["apple_client_id"],
        "segid_enabled": True,
        "segid_mode": "oidc" if segid_oidc else "homologacao",
        "segid_issuer_url": cfg["segid_issuer_url"],
        "segid_allowed_domains": cfg["segid_allowed_domains"],
    }


class CitizenRegisterRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    email: str = Field(..., min_length=5, max_length=180)
    password: str = Field(..., min_length=6, max_length=120)


class CitizenLoginRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=180)
    password: str = Field(..., min_length=1, max_length=120)


class CitizenOAuthRequest(BaseModel):
    credential: str
    name: str | None = None


class SegIdAuthRequest(BaseModel):
    identifier: str = Field(..., min_length=3, max_length=180, description="E-mail institucional ou matrícula/MASP SEG.ID")
    password: str = Field(..., min_length=4, max_length=120)
    name: str | None = Field(default=None, max_length=120)
    mode: str = Field(default="login", pattern="^(login|register)$")


@router.post("/auth/register", status_code=201)
def register_citizen(payload: CitizenRegisterRequest, db: Session = Depends(get_db)):
    email = payload.email.strip().lower()
    if "@" not in email or "." not in email.split("@")[-1]:
        raise HTTPException(status_code=400, detail="Informe um endereço de e-mail válido.")

    existing = db.query(CitizenUser).filter(CitizenUser.email == email).first()
    if existing:
        if existing.provider != "local":
            raise HTTPException(
                status_code=409,
                detail=f"Este e-mail já está cadastrado via {existing.provider.upper()}. Use o botão correspondente para entrar.",
            )
        raise HTTPException(status_code=409, detail="Este e-mail já possui conta. Faça login com sua senha.")

    user = CitizenUser(
        email=email,
        name=payload.name.strip(),
        provider="local",
        password_hash=_hash_password(payload.password),
        last_login_at=datetime.now(timezone.utc),
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    token = _sign_citizen_token(user, _citizen_signing_secret(db))
    return {"user": _serialize_citizen(user), "token": token}


@router.post("/auth/login")
def login_citizen(payload: CitizenLoginRequest, db: Session = Depends(get_db)):
    email = payload.email.strip().lower()
    user = db.query(CitizenUser).filter(CitizenUser.email == email).first()
    if not user or not _verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="E-mail ou senha incorretos.")

    user.last_login_at = datetime.now(timezone.utc)
    db.commit()
    token = _sign_citizen_token(user, _citizen_signing_secret(db))
    return {"user": _serialize_citizen(user), "token": token}


async def _verify_public_google_token(credential: str, expected_client_id: str) -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.get(
            "https://oauth2.googleapis.com/tokeninfo",
            params={"id_token": credential},
        )
    if resp.status_code != 200:
        raise HTTPException(status_code=401, detail="Token do Google inválido ou expirado.")
    info = resp.json()
    if info.get("aud") != expected_client_id:
        raise HTTPException(status_code=401, detail="Token do Google não pertence a esta aplicação.")
    if str(info.get("email_verified", "")).lower() != "true":
        raise HTTPException(status_code=401, detail="E-mail da conta Google não verificado.")
    return info


@router.post("/auth/google")
async def login_citizen_google(payload: CitizenOAuthRequest, db: Session = Depends(get_db)):
    cfg = _get_public_oauth_config(db)
    client_id = cfg["google_client_id"]
    if not client_id:
        raise HTTPException(status_code=400, detail="Login com Google (Gmail) não configurado.")

    info = await _verify_public_google_token((payload.credential or "").strip(), client_id)
    email = str(info.get("email") or "").strip().lower()
    name = str(info.get("name") or email.split("@")[0]).strip()
    avatar = str(info.get("picture") or "").strip()
    sub = str(info.get("sub") or "").strip()

    user = db.query(CitizenUser).filter(CitizenUser.email == email).first()
    if user:
        user.last_login_at = datetime.now(timezone.utc)
        if avatar and not user.avatar_url:
            user.avatar_url = avatar
        if name and len(name) >= 2:
            user.name = name
    else:
        user = CitizenUser(
            email=email,
            name=name[:150],
            provider="google",
            provider_sub=sub,
            avatar_url=avatar,
            last_login_at=datetime.now(timezone.utc),
        )
        db.add(user)
    db.commit()
    db.refresh(user)

    token = _sign_citizen_token(user, _citizen_signing_secret(db))
    return {"user": _serialize_citizen(user), "token": token}


def _decode_jwt_payload_unverified(jwt_token: str) -> dict[str, Any]:
    parts = (jwt_token or "").split(".")
    if len(parts) != 3:
        raise HTTPException(status_code=401, detail="Token da Apple inválido.")
    padded = parts[1] + "=" * (-len(parts[1]) % 4)
    try:
        return json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
    except Exception as exc:
        raise HTTPException(status_code=401, detail="Não foi possível ler o token da Apple.") from exc


@router.post("/auth/apple")
async def login_citizen_apple(payload: CitizenOAuthRequest, db: Session = Depends(get_db)):
    cfg = _get_public_oauth_config(db)
    apple_client_id = cfg["apple_client_id"]
    if not apple_client_id:
        raise HTTPException(
            status_code=400,
            detail="Login com Apple ainda não foi configurado (defina APPLE_CLIENT_ID nas variáveis de ambiente).",
        )

    claims = _decode_jwt_payload_unverified((payload.credential or "").strip())
    if claims.get("iss") != "https://appleid.apple.com" or claims.get("aud") != apple_client_id:
        raise HTTPException(status_code=401, detail="Token da Apple inválido para esta aplicação.")
    exp = int(claims.get("exp") or 0)
    if exp and exp < int(datetime.now(timezone.utc).timestamp()):
        raise HTTPException(status_code=401, detail="Token da Apple expirado.")

    email = str(claims.get("email") or "").strip().lower()
    sub = str(claims.get("sub") or "").strip()
    if not email:
        if not sub:
            raise HTTPException(status_code=401, detail="Não foi possível identificar a conta Apple.")
        email = f"{sub[:18]}@privaterelay.appleid.com"

    display_name = (payload.name or email.split("@")[0]).strip()[:150]
    user = db.query(CitizenUser).filter(CitizenUser.email == email).first()
    if user:
        user.last_login_at = datetime.now(timezone.utc)
    else:
        user = CitizenUser(
            email=email,
            name=display_name,
            provider="apple",
            provider_sub=sub,
            last_login_at=datetime.now(timezone.utc),
        )
        db.add(user)
    db.commit()
    db.refresh(user)

    token = _sign_citizen_token(user, _citizen_signing_secret(db))
    return {"user": _serialize_citizen(user), "token": token}


@router.post("/auth/segid")
def login_citizen_segid(payload: SegIdAuthRequest, db: Session = Depends(get_db)):
    """Authenticate internal corporate/agency users via SEG.ID (ready for OIDC SSO, active in homologation mode)."""
    cfg = _get_public_oauth_config(db)
    raw_id = payload.identifier.strip().lower()
    # Accept corporate email OR MASP/matrícula (normalized into @seg.id internal identity)
    if "@" in raw_id:
        email = raw_id
    else:
        clean_mat = "".join(ch for ch in raw_id if ch.isalnum() or ch in {".", "-", "_"})
        if len(clean_mat) < 3:
            raise HTTPException(status_code=400, detail="Informe um e-mail institucional ou matrícula/MASP válido do SEG.ID.")
        email = f"{clean_mat}@seg.id"

    allowed_domains_raw = cfg.get("segid_allowed_domains", "")
    if allowed_domains_raw and "@" in raw_id:
        allowed = [d.strip().lower().lstrip("@") for d in allowed_domains_raw.split(",") if d.strip()]
        domain = email.split("@", 1)[-1]
        if allowed and domain not in allowed:
            raise HTTPException(
                status_code=403,
                detail=f"Domínio institucional não autorizado para SEG.ID. Permitidos: {', '.join(allowed)}.",
            )

    existing = db.query(CitizenUser).filter(CitizenUser.email == email).first()
    if payload.mode == "register":
        if existing:
            if existing.provider != "segid":
                raise HTTPException(
                    status_code=409,
                    detail="Este e-mail já pertence a uma conta externa (cidadão). Use um e-mail corporativo ou matrícula SEG.ID.",
                )
            raise HTTPException(status_code=409, detail="Esta conta SEG.ID já existe. Use a aba 'Entrar com SEG.ID'.")
        display_name = (payload.name or email.split("@")[0]).strip()[:150]
        if len(display_name) < 2:
            raise HTTPException(status_code=400, detail="Informe seu nome completo para o primeiro acesso SEG.ID.")
        user = CitizenUser(
            email=email,
            name=display_name,
            provider="segid",
            provider_sub=f"segid:{email}",
            password_hash=_hash_password(payload.password),
            last_login_at=datetime.now(timezone.utc),
        )
        db.add(user)
        db.commit()
        db.refresh(user)
    else:
        if not existing or existing.provider != "segid" or not _verify_password(payload.password, existing.password_hash):
            raise HTTPException(
                status_code=401,
                detail="Credenciais SEG.ID inválidas. Se for seu primeiro acesso em homologação, clique em 'Primeiro acesso SEG.ID'.",
            )
        existing.last_login_at = datetime.now(timezone.utc)
        db.commit()
        user = existing

    token = _sign_citizen_token(user, _citizen_signing_secret(db))
    return {"user": _serialize_citizen(user), "token": token}


@router.get("/auth/me")
def get_citizen_me(request: Request, db: Session = Depends(get_db)):
    user = _get_current_citizen(request, db)
    return {"authenticated": user is not None, "user": _serialize_citizen(user) if user else None}


# ============================================================
# Public Storefront Catalog & Citizen Review Submission
# ============================================================
@router.get("/systems")
async def list_public_systems(request: Request, db: Session = Depends(get_db)):
    current_user = _get_current_citizen(request, db)
    systems = (
        db.query(MonitoredSystem)
        .filter(MonitoredSystem.is_active == True)  # noqa: E712
        .order_by(MonitoredSystem.id.asc())
        .all()
    )
    results = []
    for s in systems:
        results.append(await _compute_public_system_stats(db, s, current_user=current_user))
    return results


@router.get("/systems/{slug_or_id}")
async def get_public_system_detail(slug_or_id: str, request: Request, db: Session = Depends(get_db)):
    sys_obj = None
    if slug_or_id.isdigit():
        sys_obj = (
            db.query(MonitoredSystem)
            .filter(MonitoredSystem.id == int(slug_or_id), MonitoredSystem.is_active == True)  # noqa: E712
            .first()
        )
    if not sys_obj:
        sys_obj = (
            db.query(MonitoredSystem)
            .filter(MonitoredSystem.slug == slug_or_id, MonitoredSystem.is_active == True)  # noqa: E712
            .first()
        )
    if not sys_obj:
        raise HTTPException(status_code=404, detail="Sistema não encontrado na loja pública.")

    current_user = _get_current_citizen(request, db)
    current_uid = current_user.id if current_user else None

    data = await _compute_public_system_stats(db, sys_obj, current_user=current_user)

    # Mobile app projects with official stores display their Google Play / Apple App Store reviews read-only
    if data["has_official_app_stores"]:
        app_mentions = (
            db.query(Mention)
            .filter(
                Mention.system_id == sys_obj.id,
                or_(Mention.source_connector == "app_stores", Mention.platform == "app_store"),
            )
            .order_by(Mention.published_at.desc(), Mention.collected_at.desc())
            .limit(60)
            .all()
        )
        data["reviews"] = [_serialize_app_store_mention_as_review(m) for m in app_mentions]
        data["my_review"] = None
        return data

    # Protect internal corporate reviews: hide reviews unless authenticated via SEG.ID!
    if data["access_scope"] == "interno" and not _is_segid_user(current_user):
        data["reviews"] = []
        data["my_review"] = None
        return data

    reviews = (
        db.query(CitizenReview)
        .filter(CitizenReview.system_id == sys_obj.id)
        .order_by(CitizenReview.updated_at.desc())
        .all()
    )
    data["reviews"] = [_serialize_review(r, current_uid) for r in reviews]
    data["my_review"] = next((r for r in data["reviews"] if r["is_mine"]), None)
    return data


class SubmitReviewRequest(BaseModel):
    stars: int = Field(..., ge=1, le=5)
    category: str = Field(default="geral", pattern="^(elogio|sugestao|bug|acesso|geral)$")
    comment: str = Field(..., min_length=5, max_length=2000)


@router.post("/systems/{system_id}/reviews", status_code=201)
async def submit_citizen_review(
    system_id: int,
    payload: SubmitReviewRequest,
    user: CitizenUser = Depends(_require_citizen),
    db: Session = Depends(get_db),
):
    sys_obj = (
        db.query(MonitoredSystem)
        .filter(MonitoredSystem.id == system_id, MonitoredSystem.is_active == True)  # noqa: E712
        .first()
    )
    if not sys_obj:
        raise HTTPException(status_code=404, detail="Sistema não encontrado.")

    allowed, reason = _can_review_system(user, sys_obj)
    if not allowed:
        raise HTTPException(status_code=403, detail=reason)

    comment_text = payload.comment.strip()
    stars = int(payload.stars)
    category = payload.category

    # Run sentiment analysis (Gemini AI or lexicon fallback) immediately!
    runtime_config = get_runtime_config(db)
    analyzed_list = await analyze_mentions_batch(
        sys_obj.name,
        sys_obj.description,
        [
            {
                "platform": "portal_cidadao",
                "content_type": "comment",
                "title": f"Avaliação {stars}★ de {user.name} ({category})",
                "content": f"[Nota: {stars}/5 estrelas | Categoria: {category}] {comment_text}",
            }
        ],
        runtime_config,
    )
    sent = analyzed_list[0] if analyzed_list else {
        "sentiment": "positivo" if stars >= 4 else ("negativo" if stars <= 2 else "neutro"),
        "sentiment_score": round((stars - 3) / 2.0, 2),
        "confidence": 0.9,
        "topics": [category],
        "summary": comment_text[:180],
        "sentiment_reason": f"Avaliação direta de {stars} estrela(s) enviada pelo cidadão.",
        "evidence_quote": comment_text[:220],
        "is_crisis_signal": False,
        "analyzed_by": "portal_cidadao",
    }

    # Align extreme star ratings cleanly with sentiment score if lexicon missed nuance
    star_score = round((stars - 3) / 2.0, 2)
    final_sentiment = sent.get("sentiment", "neutro")
    final_score = float(sent.get("sentiment_score", star_score))
    if stars == 5 and final_sentiment == "neutro":
        final_sentiment = "positivo"
        final_score = max(final_score, 0.75)
    elif stars == 1 and final_sentiment == "neutro":
        final_sentiment = "negativo"
        final_score = min(final_score, -0.75)

    # Blend topics with category
    topics = list(dict.fromkeys([*(sent.get("topics") or []), f"nota-{stars}-estrelas", category]))[:4]
    mention_hash = hashlib.sha256(f"portal_cidadao|{sys_obj.id}|user:{user.id}".encode("utf-8")).hexdigest()
    now = datetime.now(timezone.utc)

    # Upsert CitizenReview + synced Mention for sentiment analytics
    existing_review = (
        db.query(CitizenReview)
        .filter(CitizenReview.system_id == sys_obj.id, CitizenReview.user_id == user.id)
        .first()
    )

    mention_obj = None
    if existing_review and existing_review.mention_id:
        mention_obj = db.query(Mention).filter(Mention.id == existing_review.mention_id).first()
    if not mention_obj:
        mention_obj = (
            db.query(Mention)
            .filter(Mention.system_id == sys_obj.id, Mention.content_hash == mention_hash)
            .first()
        )

    mention_title = f"Avaliação {stars}★ de {user.name} — {sys_obj.name}"
    public_url = f"/avaliar/{sys_obj.slug}"

    if mention_obj:
        mention_obj.title = mention_title
        mention_obj.content = comment_text
        mention_obj.author = user.name
        mention_obj.published_at = now
        mention_obj.sentiment = final_sentiment
        mention_obj.sentiment_score = round(final_score, 2)
        mention_obj.confidence = float(sent.get("confidence", 0.9))
        mention_obj.topics_json = json.dumps(topics, ensure_ascii=False)
        mention_obj.summary = str(sent.get("summary") or comment_text[:180])
        mention_obj.sentiment_reason = str(
            sent.get("sentiment_reason") or f"Avaliação direta de {stars}★ enviada pelo cidadão no portal."
        )
        mention_obj.evidence_quote = str(sent.get("evidence_quote") or comment_text[:220])
        mention_obj.is_crisis_signal = bool(sent.get("is_crisis_signal", False))
        mention_obj.analyzed_by = str(sent.get("analyzed_by") or "portal_cidadao")
        mention_obj.collected_at = now
    else:
        mention_obj = Mention(
            system_id=sys_obj.id,
            content_hash=mention_hash,
            source_connector="portal_cidadao",
            platform="portal_cidadao",
            content_type="comment",
            parent_post_url=public_url,
            title=mention_title,
            content=comment_text,
            url=public_url,
            author=user.name,
            matched_keyword=f"Avaliação Loja ({stars}★)",
            published_at=now,
            sentiment=final_sentiment,
            sentiment_score=round(final_score, 2),
            confidence=float(sent.get("confidence", 0.9)),
            topics_json=json.dumps(topics, ensure_ascii=False),
            summary=str(sent.get("summary") or comment_text[:180]),
            sentiment_reason=str(
                sent.get("sentiment_reason") or f"Avaliação direta de {stars}★ enviada pelo cidadão no portal."
            ),
            evidence_quote=str(sent.get("evidence_quote") or comment_text[:220]),
            is_crisis_signal=bool(sent.get("is_crisis_signal", False)),
            analyzed_by=str(sent.get("analyzed_by") or "portal_cidadao"),
        )
        db.add(mention_obj)
        db.flush()

    if existing_review:
        existing_review.stars = stars
        existing_review.category = category
        existing_review.comment = comment_text
        existing_review.sentiment = final_sentiment
        existing_review.sentiment_reason = mention_obj.sentiment_reason
        existing_review.mention_id = mention_obj.id
        existing_review.updated_at = now
        review_obj = existing_review
    else:
        review_obj = CitizenReview(
            system_id=sys_obj.id,
            user_id=user.id,
            mention_id=mention_obj.id,
            stars=stars,
            category=category,
            comment=comment_text,
            sentiment=final_sentiment,
            sentiment_reason=mention_obj.sentiment_reason,
        )
        db.add(review_obj)

    db.commit()
    db.refresh(review_obj)
    _invalidate_star_cache_for_system(sys_obj.id)

    return _serialize_review(review_obj, user.id)


@router.delete("/reviews/{review_id}", status_code=204)
def delete_own_citizen_review(
    review_id: int,
    user: CitizenUser = Depends(_require_citizen),
    db: Session = Depends(get_db),
):
    rev = (
        db.query(CitizenReview)
        .filter(CitizenReview.id == review_id, CitizenReview.user_id == user.id)
        .first()
    )
    if not rev:
        raise HTTPException(status_code=404, detail="Avaliação não encontrada.")

    sys_id = rev.system_id
    if rev.mention_id:
        db.query(Mention).filter(Mention.id == rev.mention_id).delete(synchronize_session=False)
    db.delete(rev)
    db.commit()
    _invalidate_star_cache_for_system(sys_id)
    return Response(status_code=204)
