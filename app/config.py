import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = os.environ.get("APARTIO_SECRET_KEY", "dev-secret-change-me")

# PostgreSQL ya da (yerel kullanım için) açıkça verilen SQLite. Varsayılan yok: env yüklenmeden çalıştırılan
# script sessizce başka bir veritabanına yazmasın diye erken ve gürültülü patlar.
DATABASE_URL = os.environ.get("DATABASE_URL", "")
if not DATABASE_URL:
    raise RuntimeError(
        "DATABASE_URL tanımlı değil. Sunucuda script çalıştırmadan önce:\n"
        "  cd /projects/ApartIo && set -a && source .env.prod && set +a\n"
        "Yerelde: export DATABASE_URL=sqlite:///apartio.db"
    )
if not DATABASE_URL.startswith(("postgresql://", "postgresql+", "sqlite:///")):
    raise RuntimeError(
        f"DATABASE_URL PostgreSQL ya da sqlite:/// olmalı (verilen: {DATABASE_URL.split(':', 1)[0]}://…)"
    )

SESSION_COOKIE = "apartio_session"
SESSION_MAX_AGE = 60 * 60 * 24 * 7  # 7 gün

UPLOAD_DIR = BASE_DIR / "uploads"
MAX_UPLOAD_SIZE = 10 * 1024 * 1024  # 10 MB

# Otomatik borç hatırlatma zamanlayıcısı (testlerde "0" ile kapatılır)
REMINDERS_ENABLED = os.environ.get("APARTIO_REMINDERS", "1") == "1"
