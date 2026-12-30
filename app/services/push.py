"""Telefona anlık bildirim (web push). APARTIO_PUSH_KEY boşsa kapalıdır.

Kilit ekranında görünen metin geneldir: tutar, kişi adı ve başlık gönderilmez, ayrıntı girişten sonra açılır.
Yeni anahtar: .venv/bin/python -m app.services.push
"""

import base64
import json
import logging
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from urllib.parse import urlsplit

from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from fastapi import Request
from itsdangerous import BadSignature, URLSafeSerializer
from py_vapid import Vapid
from pywebpush import WebPushException, webpush
from sqlalchemy import delete, select
from sqlalchemy.orm import Session, object_session

from .. import config, database
from ..models import Notification, PushDevice, User

COOKIE = "apartio_cihaz"  # bu tarayıcının kaydı: çıkışta silinir, başkası girerse sahibi değişmez
COOKIE_MAX_AGE = 60 * 60 * 24 * 365
MAX_DEVICES = 10  # kişi başına
KINDS = {  # bildirimin bağlantısı → (ayar adı, kilit ekranındaki metin)
    "debts": ("Borçlar", "Borçlarınızla ilgili yeni bildiriminiz var"),
    "tickets": ("Talepler", "Bir taleple ilgili yeni bildiriminiz var"),
    "messages": ("Mesajlar", "Yeni mesajınız var"),
    "announcements": ("Duyurular", "Yeni duyuru var"),
}
OTHER_TEXT = "Yeni bildiriminiz var"
# Sunucu yalnız bilinen bildirim servislerine istek atar; adres tarayıcıdan geldiği için denetlenir
HOSTS = ("fcm.googleapis.com", "push.apple.com", "push.services.mozilla.com", "notify.windows.com")

_cookie = URLSafeSerializer(config.SECRET_KEY, salt="push-device")
_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="push")
log = logging.getLogger("apartio.push")


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _raw(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


@lru_cache
def public_key(private: str) -> str:
    key = Vapid.from_string(private).public_key
    return _b64(key.public_bytes(Encoding.X962, PublicFormat.UncompressedPoint))


def valid_subscription(endpoint: str, p256dh: str, auth: str) -> bool:
    try:
        url = urlsplit(endpoint)
        host, port = url.hostname or "", url.port
        keys_ok = len(_raw(p256dh)) == 65 and len(_raw(auth)) == 16
    except ValueError:
        return False
    known = any(host == h or host.endswith("." + h) for h in HOSTS)
    return keys_ok and known and url.scheme == "https" and port in (None, 443) and len(endpoint) <= 700


def current_device(db: Session, request: Request) -> PushDevice | None:
    try:
        return db.get(PushDevice, _cookie.loads(request.cookies.get(COOKIE, "")))
    except BadSignature:
        return None


def save_device(db: Session, user: User, endpoint: str, p256dh: str, auth: str, kinds: list[str]) -> str:
    """Cihazı kişiye bağlar, tarayıcıda saklanacak çerez değerini döner."""
    device = db.scalar(select(PushDevice).where(PushDevice.endpoint == endpoint)) or PushDevice(endpoint=endpoint)
    device.user_id, device.p256dh, device.auth = user.id, p256dh, auth
    device.kinds, device.session_version = ",".join(kinds), user.session_version
    db.add(device)
    db.flush()
    old = db.scalars(
        select(PushDevice.id).where(PushDevice.user_id == user.id, PushDevice.id != device.id)
        .order_by(PushDevice.id.desc()).offset(MAX_DEVICES - 1)
    ).all()
    db.execute(delete(PushDevice).where(PushDevice.id.in_(old)))
    db.commit()
    return _cookie.dumps(device.id)


def follow_session(request: Request, user: User) -> None:
    """Oturum açılınca: aynı kişiyse cihaz yeni oturuma bağlanır, başka biriyse eski kayıt silinir."""
    db = object_session(user)
    device = current_device(db, request)
    if device is None:
        return
    if device.user_id == user.id:
        device.session_version = user.session_version
    else:
        db.delete(device)
    db.commit()


def forget_device(db: Session, request: Request) -> None:
    device = current_device(db, request)
    if device is not None:
        db.delete(device)
        db.commit()


def send(db: Session, notifications: list[Notification]) -> None:
    """Gönderimi arka plana bırakır; hata olursa işlem etkilenmez."""
    if not config.PUSH_KEY or not notifications:
        return
    by_user: dict[int, list[PushDevice]] = {}
    for device in db.scalars(
        select(PushDevice).join(User, PushDevice.user_id == User.id).where(
            PushDevice.user_id.in_([n.user_id for n in notifications]),
            User.is_active.is_(True),
            PushDevice.session_version == User.session_version,  # parola değişti: eski cihaz susar
        )
    ):
        by_user.setdefault(device.user_id, []).append(device)
    for n in notifications:
        kind = (n.link or "").strip("/").split("/")[0]
        text = KINDS[kind][1] if kind in KINDS else OTHER_TEXT
        data = json.dumps({"body": text, "link": f"/notifications/{n.id}/go"})
        for d in by_user.get(n.user_id, []):
            if kind not in KINDS or kind in d.kinds.split(","):
                _pool.submit(_deliver, d.id, d.endpoint, d.p256dh, d.auth, data)


def _deliver(device_id: int, endpoint: str, p256dh: str, auth: str, data: str) -> None:
    try:
        webpush(
            {"endpoint": endpoint, "keys": {"p256dh": p256dh, "auth": auth}},
            data,
            vapid_private_key=config.PUSH_KEY,
            vapid_claims={"sub": "mailto:" + (config.DATA_CONTROLLER["eposta"] or "yonetim@example.com")},
            ttl=60 * 60 * 24,
            timeout=10,
        )
    except WebPushException as exc:
        status = exc.response.status_code if exc.response is not None else None
        if status not in (404, 410):
            log.warning("Bildirim gönderilemedi (%s)", status)
            return
        with database.SessionLocal() as db:  # uygulama kaldırılmış ya da izin geri alınmış
            db.execute(delete(PushDevice).where(PushDevice.id == device_id))
            db.commit()
    except Exception as exc:  # ağ hatası; adres kayda yazılmaz
        log.warning("Bildirim gönderilemedi (%s)", type(exc).__name__)


if __name__ == "__main__":
    _key = Vapid()
    _key.generate_keys()
    print("APARTIO_PUSH_KEY=" + _b64(_key.private_key.private_numbers().private_value.to_bytes(32, "big")))
