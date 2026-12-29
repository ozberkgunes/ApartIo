"""Parola deneme sınırı. Hesap ve IP yalnız özet olarak, en fazla bir gün saklanır."""

import hashlib
import hmac
from datetime import datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from ..config import SECRET_KEY
from ..models import LoginAttempt
from .people import normalize_phone

WINDOW = timedelta(minutes=15)
KEEP = timedelta(days=1)
PAIR_LIMIT = 5  # aynı kişi, aynı bağlantı
ACCOUNT_LIMIT = 50  # aynı kişi, farklı bağlantılar
IP_LIMIT = 50  # aynı bağlantı, farklı kişiler (bir apartman aynı interneti kullanabilir)
BLOCKED_MESSAGE = "Çok fazla deneme yapıldı. 15 dakika sonra tekrar deneyin."


def account_key(identifier: str) -> str:
    """Aynı telefonun farklı yazılışları tek hesap sayılır."""
    identifier = identifier.strip().lower()
    return identifier if "@" in identifier else normalize_phone(identifier) or identifier


def _digest(value: str) -> str:
    return hmac.new(SECRET_KEY.encode(), value.encode(), hashlib.sha256).hexdigest()


def client_ip(request) -> str:
    return request.client.host if request.client else ""


def _count(db: Session, since: datetime, *conditions) -> int:
    return db.scalar(
        select(func.count()).select_from(LoginAttempt).where(LoginAttempt.created_at > since, *conditions)
    )


def is_blocked(db: Session, account: str, ip: str) -> bool:
    since = datetime.now() - WINDOW
    same_account, same_ip = LoginAttempt.account == _digest(account), LoginAttempt.ip == _digest(ip)
    return (
        _count(db, since, same_account, same_ip) >= PAIR_LIMIT
        or _count(db, since, same_account) >= ACCOUNT_LIMIT
        or _count(db, since, same_ip) >= IP_LIMIT
    )


def _drop_old(db: Session) -> None:
    db.execute(delete(LoginAttempt).where(LoginAttempt.created_at < datetime.now() - KEEP))


def record(db: Session, account: str, ip: str) -> None:
    _drop_old(db)
    db.add(LoginAttempt(account=_digest(account), ip=_digest(ip)))
    db.commit()


def clear(db: Session, account: str, ip: str) -> None:
    _drop_old(db)
    db.execute(delete(LoginAttempt).where(LoginAttempt.account == _digest(account), LoginAttempt.ip == _digest(ip)))
    db.commit()


def seen_within(db: Session, account: str, period: timedelta) -> bool:
    return _count(db, datetime.now() - period, LoginAttempt.account == _digest(account)) > 0
