"""Aylık Ödeme Takip Dosyasi_Yeni.xlsx'ten iki takip sayfasını veritabanına aktarır.

Çalıştırma: DATABASE_URL export edip `python import_takip.py`.
İdempotenttir: ikinci çalıştırmada mevcut kayıtlar atlanır.

Yalnız iki sayfa işlenir (diğer sayfalar kapsam dışı):
- DEMIRBAS_TAKIP       → AİDAT: sabit 10.000₺, Temmuz/Ağustos/Eylül 2026 taksitleri
                         (4000/3000/3000); dönem başına DuesDefinition + aidat borç/ödemesi.
- AIDAT_DOGALGAZ_TAKIP → DOĞALGAZ: aylık 1500₺ avans (dogalgaz_avans, malike faturalanır)
                         + 1500 dışı gerçek fatura tutarları (dogalgaz).

Not: sayfa isimleri yanıltıcıdır; kategori eşlemesi kullanıcının tanımına göredir.
Not: blok/daire her zaman etiket kolonundan çözülür (BLOK kolonu güvenilmez).
Not: Excel başlıklarındaki 2024 tarihleri bayattır; import_excel.YEAR_OVERRIDE ile 2026'ya çevrilir.
"""

import sys
from datetime import date
from decimal import Decimal

from sqlalchemy import select

from app import models
from app.auth import hash_password
from app.database import Base, SessionLocal, engine
from import_excel import (
    month_column_pairs,
    month_end,
    parse_money,
    parse_unit_label,
    slug_email,
)

EXCEL_PATH = "Aylık Ödeme Takip Dosyasi_Yeni.xlsx"
SITE_NAME = "Troaspark Sitesi"
OWNER_PASSWORD = "demo1234"
SITE_OPENED = date(2026, 6, 1)
GAS_ADVANCE = Decimal("1500")  # bu tutar aylık doğalgaz avansı; diğer tutarlar gerçek fatura


def main() -> None:
    try:
        from openpyxl import load_workbook
    except ImportError:
        sys.exit("openpyxl gerekli: .venv/bin/pip install -r requirements.txt")

    excel_path = sys.argv[1] if len(sys.argv) > 1 else EXCEL_PATH
    Base.metadata.create_all(bind=engine)
    wb = load_workbook(excel_path, data_only=True)
    db = SessionLocal()
    stats = {"apartment": 0, "user": 0, "occupancy": 0, "debt": 0, "payment": 0, "dues": 0}

    try:
        # --- Site + bloklar ---
        site = db.scalar(select(models.Site).where(models.Site.name == SITE_NAME))
        if site is None:
            site = models.Site(name=SITE_NAME)
            db.add(site)
            db.flush()
        blocks: dict[str, models.Block] = {}
        for letter in ("A", "B", "C"):
            block = db.scalar(
                select(models.Block).where(
                    models.Block.site_id == site.id, models.Block.name == f"{letter} Blok"
                )
            )
            if block is None:
                block = models.Block(site_id=site.id, name=f"{letter} Blok")
                db.add(block)
                db.flush()
            blocks[letter] = block

        apartments: dict[tuple[str, int], models.Apartment] = {}
        for apartment in db.scalars(
            select(models.Apartment)
            .join(models.Block)
            .where(models.Block.site_id == site.id)
        ):
            letter = apartment.block.name[0]
            apartments[(letter, int(apartment.number))] = apartment

        def get_or_create_apartment(letter: str, number: int) -> models.Apartment:
            key = (letter, number)
            if key not in apartments:
                apartment = models.Apartment(
                    block_id=blocks[letter].id, floor_no=0, number=str(number)
                )
                db.add(apartment)
                db.flush()
                apartments[key] = apartment
                stats["apartment"] += 1
            return apartments[key]

        # --- Kullanıcılar (malik/kiracı) ---
        password_hash = hash_password(OWNER_PASSWORD)
        users_by_name: dict[str, models.User] = {}
        for user in db.scalars(select(models.User)):
            users_by_name[user.full_name.strip().casefold()] = user

        def get_or_create_user(full_name: str, phone=None) -> models.User:
            key = full_name.strip().casefold()
            if key not in users_by_name:
                user = models.User(
                    email=slug_email(full_name),
                    full_name=full_name.strip(),
                    phone=str(phone).strip() if phone else None,
                    role=models.ROLE_RESIDENT,
                    password_hash=password_hash,
                )
                db.add(user)
                db.flush()
                users_by_name[key] = user
                stats["user"] += 1
            return users_by_name[key]

        def ensure_occupancy(apartment: models.Apartment, user: models.User, occ_type: str):
            exists = db.scalar(
                select(models.Occupancy).where(
                    models.Occupancy.apartment_id == apartment.id,
                    models.Occupancy.user_id == user.id,
                    models.Occupancy.type == occ_type,
                    models.Occupancy.end_date.is_(None),
                )
            )
            if exists is None:
                db.add(
                    models.Occupancy(
                        apartment_id=apartment.id, user_id=user.id, type=occ_type,
                        start_date=SITE_OPENED,
                    )
                )
                stats["occupancy"] += 1

        existing_debts: set[tuple[int, str, str]] = {
            (d.apartment_id, d.category, d.description)
            for d in db.scalars(
                select(models.Debt)
                .join(models.Apartment)
                .join(models.Block)
                .where(models.Block.site_id == site.id)
            )
        }

        def add_debt(apartment, category, description, amount, due, paid, dues_id=None):
            key = (apartment.id, category, description)
            if key in existing_debts:
                return
            debt = models.Debt(
                apartment_id=apartment.id,
                dues_id=dues_id,
                description=description,
                amount=amount,
                due_date=due,
                category=category,
                bill_to_owner=category in models.OWNER_BILLED_CATEGORIES,
            )
            db.add(debt)
            db.flush()
            existing_debts.add(key)
            stats["debt"] += 1
            if paid:
                db.add(
                    models.Payment(
                        debt_id=debt.id, amount=paid, paid_at=due, method="transfer"
                    )
                )
                stats["payment"] += 1
                if paid >= amount:
                    debt.status = models.DEBT_PAID
                elif paid > 0:
                    debt.status = models.DEBT_PARTIAL

        # --- DEMIRBAS_TAKIP → aidat (malik/kiracı + dönem tanımı + borç/ödeme) ---
        ws = wb["DEMIRBAS_TAKIP"]
        header = [c.value for c in ws[1]]
        pairs = month_column_pairs(header, ws.max_column)

        dues_by_period: dict[str, models.DuesDefinition] = {}
        for dues in db.scalars(
            select(models.DuesDefinition).where(
                models.DuesDefinition.site_id == site.id,
                models.DuesDefinition.is_surcharge.is_(False),
            )
        ):
            dues_by_period[dues.period] = dues

        def get_or_create_dues(period: str, amount: Decimal) -> models.DuesDefinition:
            if period not in dues_by_period:
                dues = models.DuesDefinition(
                    site_id=site.id,
                    block_id=None,
                    period=period,
                    amount=amount,
                    due_date=month_end(period),
                    description=f"{period} aidatı",
                )
                db.add(dues)
                db.flush()
                dues_by_period[period] = dues
                stats["dues"] += 1
            return dues_by_period[period]

        for row in ws.iter_rows(min_row=3, values_only=True):
            unit = parse_unit_label(row[1])
            if unit is None:
                continue
            apartment = get_or_create_apartment(*unit)
            owner_name = str(row[6] or "").strip()
            if owner_name and owner_name.casefold() != "kapıcı dairesi":
                owner = get_or_create_user(owner_name, phone=row[7])
                ensure_occupancy(apartment, owner, models.OCC_OWNER)
                tenant_name = str(row[8] or "").strip()
                if tenant_name:
                    tenant = get_or_create_user(tenant_name, phone=row[9])
                    ensure_occupancy(apartment, tenant, models.OCC_TENANT)
            for period, tah_idx, ode_idx in pairs:
                amount = parse_money(row[tah_idx])
                if amount is None:
                    continue
                dues = get_or_create_dues(period, amount)
                add_debt(
                    apartment,
                    models.DEBT_CAT_AIDAT,
                    f"{period} aidatı",
                    amount,
                    dues.due_date,
                    parse_money(row[ode_idx]),
                    dues_id=dues.id,
                )

        # --- AIDAT_DOGALGAZ_TAKIP → doğalgaz (1500 avans, diğerleri gerçek fatura) ---
        ws = wb["AIDAT_DOGALGAZ_TAKIP"]
        header = [c.value for c in ws[1]]
        pairs = month_column_pairs(header, ws.max_column)
        for row in ws.iter_rows(min_row=3, values_only=True):
            unit = parse_unit_label(row[1])
            if unit is None:
                continue
            apartment = get_or_create_apartment(*unit)
            for period, tah_idx, ode_idx in pairs:
                amount = parse_money(row[tah_idx])
                if amount is None:
                    continue
                if amount == GAS_ADVANCE:
                    category = models.DEBT_CAT_DOGALGAZ_AVANS
                    description = f"{period} doğalgaz avansı"
                else:
                    category = models.DEBT_CAT_DOGALGAZ
                    description = f"{period} doğalgaz faturası"
                add_debt(
                    apartment,
                    category,
                    description,
                    amount,
                    month_end(period),
                    parse_money(row[ode_idx]),
                )

        db.commit()
        print(
            f"İçe aktarma tamamlandı ({SITE_NAME}): "
            f"{stats['apartment']} daire, {stats['user']} kişi, "
            f"{stats['occupancy']} malik/kiracı ataması, {stats['dues']} aidat tanımı, "
            f"{stats['debt']} borç, {stats['payment']} ödeme oluşturuldu."
        )
    finally:
        db.close()


if __name__ == "__main__":
    main()
