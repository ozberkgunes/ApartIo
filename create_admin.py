"""Hesap sahibini (bütün siteleri gören süper yönetici) oluşturur. Çalıştırma: python create_admin.py

Tablolar yoksa oluşturur (create_all), ardından interaktif olarak e-posta,
ad soyad ve şifre sorup tek bir süper yönetici kaydeder. Site yöneticilerini o hesap uygulamadan ekler. Demo verisi basmaz.
E-posta zaten kayıtlıysa o hesabın parolasını yeniler (parolasını unutan yönetici için).
"""

import getpass

from sqlalchemy import select

from app import models
from app.auth import hash_password, password_error, set_password
from app.database import Base, SessionLocal, engine


def main() -> None:
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        email = input("Yönetici e-posta: ").strip().lower()
        if not email or "@" not in email:
            print("Geçerli bir e-posta girin.")
            return
        existing = db.scalar(select(models.User).where(models.User.email == email))
        if existing:
            if input(f"{email} zaten kayıtlı. Parolası yenilensin mi? (e/h): ").strip().lower() != "e":
                print("İşlem yapılmadı.")
                return
        else:
            full_name = input("Ad Soyad: ").strip()
        password = getpass.getpass("Şifre: ")
        password2 = getpass.getpass("Şifre (tekrar): ")
        if password != password2:
            print("Şifreler eşleşmiyor, işlem yapılmadı.")
            return
        if error := password_error(password):
            print(error)
            return

        if existing:
            set_password(existing, password)
            db.commit()
            print(f"Parola yenilendi: {email}")
            return

        admin = models.User(
            email=email, full_name=full_name or "Site Yöneticisi",
            role=models.ROLE_SITE_MANAGER, password_hash=hash_password(password),
            is_superadmin=True, is_owner=True,
        )
        db.add(admin)
        db.commit()
        print(f"Süper yönetici oluşturuldu: {email}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
