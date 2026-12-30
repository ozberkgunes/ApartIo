import hashlib
import secrets
from datetime import datetime, timedelta

import bcrypt
from fastapi import Depends, HTTPException, Request
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models
from .config import SECRET_KEY, SESSION_COOKIE, SESSION_MAX_AGE
from .database import get_db
from .services import push
from .services.people import normalize_phone


class AuthRedirect(Exception):
    """Oturum yoksa /login'e yönlendirilir (main.py'deki handler yakalar)."""


_serializer = URLSafeTimedSerializer(SECRET_KEY, salt="apartio-session")


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, password_hash: str | None) -> bool:
    if not password_hash:  # hesabını henüz açmamış kişi
        return False
    try:
        return bcrypt.checkpw(password.encode(), password_hash.encode())
    except ValueError:
        return False


INVITE_VALID_DAYS = 7
PASSWORD_MIN_LENGTH = 8


def password_error(password: str) -> str | None:
    if len(password) < PASSWORD_MIN_LENGTH:
        return f"Parola en az {PASSWORD_MIN_LENGTH} karakter olmalı."
    if len(password.encode()) > 72:  # bcrypt sınırı
        return "Parola çok uzun."
    return None


def set_password(user: models.User, password: str) -> None:
    """Parolayı yazar; kişinin açık oturumları ve bekleyen parola bağlantısı geçersizleşir."""
    user.password_hash = hash_password(password)
    user.invite_token_hash = None
    user.invite_expires_at = None
    end_sessions(user)


def end_sessions(user: models.User) -> None:
    user.session_version = (user.session_version or 0) + 1


def users_by_identifier(db: Session, identifier: str) -> list[models.User]:
    """E-posta ya da telefonu tutan açık hesaplar; aynı telefonu birden çok kişi paylaşabilir."""
    identifier = identifier.strip()
    q = select(models.User).where(models.User.is_active.is_(True))
    if "@" in identifier:
        q = q.where(models.User.email == identifier.lower())
    else:
        phone = normalize_phone(identifier)
        if phone is None:
            return []
        q = q.where(models.User.phone == phone)
    return list(db.scalars(q))


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_invite(user: models.User) -> str:
    """Tek kullanımlık bağlantı anahtarı üretir; kişinin önceki bağlantısı geçersizleşir."""
    token = secrets.token_urlsafe(32)
    user.invite_token_hash = _token_hash(token)
    user.invite_expires_at = datetime.now() + timedelta(days=INVITE_VALID_DAYS)
    return token


def find_invited_user(db: Session, token: str) -> models.User | None:
    user = db.scalar(select(models.User).where(models.User.invite_token_hash == _token_hash(token)))
    return user if user and user.is_active and user.invite_pending else None


def set_session_cookie(response, user: models.User, request: Request) -> None:
    push.follow_session(request, user)
    response.set_cookie(
        SESSION_COOKIE,
        create_session_token(user),
        max_age=SESSION_MAX_AGE,
        httponly=True,
        samesite="lax",
        secure=request.url.scheme == "https",  # yerelde http ile de çalışsın
    )


def create_session_token(user: models.User) -> str:
    return _serializer.dumps({"uid": user.id, "v": user.session_version})


def get_current_user(request: Request, db: Session = Depends(get_db)) -> models.User:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise AuthRedirect()
    try:
        data = _serializer.loads(token, max_age=SESSION_MAX_AGE)
    except (BadSignature, SignatureExpired):
        raise AuthRedirect()
    user = db.get(models.User, data.get("uid"))
    if user is None or not user.is_active or data.get("v", 0) != user.session_version:
        raise AuthRedirect()
    return user


def optional_user(request: Request, db: Session = Depends(get_db)) -> models.User | None:
    try:
        return get_current_user(request, db)
    except AuthRedirect:
        return None


def require_role(*roles: str):
    def dependency(user: models.User = Depends(get_current_user)) -> models.User:
        if user.role not in roles:
            raise HTTPException(status_code=403, detail="Bu sayfaya erişim yetkiniz yok.")
        return user

    return dependency
