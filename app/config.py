import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

# Bütün ayarlar tek dosyada: .env (örnek: .env.example). Render'da aynı dosya "Secret Files" ile verilir.
# Ortamda zaten tanımlı değişken dosyadakini ezer; testler ve systemd buna dayanır.
for _env_file in (BASE_DIR / ".env", Path("/etc/secrets/.env")):
    load_dotenv(_env_file, override=False, interpolate=False)

SECRET_KEY = os.environ.get("APARTIO_SECRET_KEY") or "dev-secret-change-me"
if os.environ.get("RENDER") and SECRET_KEY == "dev-secret-change-me":
    raise RuntimeError("APARTIO_SECRET_KEY tanımlı değil. .env dosyasına ekleyin (openssl rand -hex 32).")

# PostgreSQL ya da (yerel kullanım için) açıkça verilen SQLite. Varsayılan yok: ayarsız çalıştırılan
# script sessizce başka bir veritabanına yazmasın diye erken ve gürültülü patlar.
DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
if not DATABASE_URL:
    raise RuntimeError(
        "DATABASE_URL tanımlı değil. .env.example dosyasını .env adıyla kopyalayıp doldurun "
        "(Render'da: Environment > Secret Files, dosya adı .env)."
    )
# Barındırıcılar postgres:// ya da postgresql:// verir; kurulu sürücü psycopg 3
for _prefix in ("postgres://", "postgresql://"):
    if DATABASE_URL.startswith(_prefix):
        DATABASE_URL = "postgresql+psycopg://" + DATABASE_URL.removeprefix(_prefix)
if not DATABASE_URL.startswith(("postgresql+", "sqlite:///")):
    raise RuntimeError(
        f"DATABASE_URL PostgreSQL ya da sqlite:/// olmalı (verilen: {DATABASE_URL.split(':', 1)[0]}://…)"
    )

# https bilgisini iletmesine güvenilen ara sunucular (davet bağlantıları https:// ile başlasın diye)
TRUSTED_PROXIES = os.environ.get("FORWARDED_ALLOW_IPS") or "127.0.0.1"

SESSION_COOKIE = "apartio_session"
SESSION_MAX_AGE = 60 * 60 * 24 * 7  # 7 gün

# KVKK aydınlatma metni ve gizlilik politikasında görünür; eksik olan sayfada "doldurulacak" diye işaretlenir
DATA_CONTROLLER = {
    "unvan": os.environ.get("APARTIO_KVKK_UNVAN", "").strip(),
    "adres": os.environ.get("APARTIO_KVKK_ADRES", "").strip(),
    "eposta": os.environ.get("APARTIO_KVKK_EPOSTA", "").strip(),
    "sunucu": os.environ.get("APARTIO_KVKK_SUNUCU", "").strip(),
}

# Telefona anlık bildirim anahtarı; boşsa özellik kapalıdır (app/services/push.py)
PUSH_KEY = os.environ.get("APARTIO_PUSH_KEY", "").strip()

UPLOAD_DIR = BASE_DIR / "uploads"
MAX_UPLOAD_SIZE = 10 * 1024 * 1024  # 10 MB

# Otomatik borç hatırlatma zamanlayıcısı (testlerde "0" ile kapatılır)
REMINDERS_ENABLED = os.environ.get("APARTIO_REMINDERS", "1") == "1"
