"""Daire tipleri (2+1, 3+1, Dükkan…) ve tipe göre aidat. Tipler siteye aittir; daire tipini adıyla taşır."""

import re
from decimal import Decimal

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ..models import Apartment, Block, DuesDefinition, UnitType

COMMON_TYPES = ["1+0", "1+1", "2+1", "3+1", "4+1", "5+1", "Dükkan", "Kapıcı Dairesi"]
NAME_MAX = 24
AMOUNT_MAX = Decimal("10000000")


def parse_dues(raw, limit: Decimal = AMOUNT_MAX) -> Decimal | None:
    """'1500', '1.500', '1.500,50', '1500,5' → tutar; boş → None (henüz belirlenmedi); 0 → aidat ödemez."""
    text = re.sub(r"[\s₺]", "", str(raw if raw is not None else ""))
    if not text:
        return None
    if re.fullmatch(r"[1-9]\d{0,2}(\.\d{3})+(,\d{1,2})?", text):
        text = text.replace(".", "")
    elif not re.fullmatch(r"\d+([.,]\d{1,2})?", text):
        raise ValueError("Tutar anlaşılamadı")
    amount = Decimal(text.replace(",", "."))
    if amount > limit:
        raise ValueError("Tutar çok büyük")
    return amount


def site_types(db: Session, site_id: int) -> list[UnitType]:
    return list(db.scalars(select(UnitType).where(UnitType.site_id == site_id).order_by(UnitType.name)))


def type_names(db: Session, site_ids) -> list[str]:
    q = select(UnitType.name).where(UnitType.site_id.in_(set(site_ids))).distinct().order_by(UnitType.name)
    return list(db.scalars(q))


def ensure_type(db: Session, site_id: int, name: str) -> str | None:
    """Daireye yazılan tip sitenin tip listesinde yoksa (tutarsız olarak) ekler."""
    name = name.strip()[:NAME_MAX]
    if not name:
        return None
    if db.scalar(select(UnitType.id).where(UnitType.site_id == site_id, UnitType.name == name)) is None:
        db.add(UnitType(site_id=site_id, name=name))
        db.flush()
    return name


def flat_counts(db: Session, site_id: int, block_id: int | None = None) -> dict[str | None, int]:
    """Kapsamdaki daire sayısı, tipe göre; tipi seçilmemiş daireler None anahtarında."""
    q = select(Apartment.unit_type, func.count()).join(Block).where(Block.site_id == site_id)
    if block_id:
        q = q.where(Block.id == block_id)
    counts: dict[str | None, int] = {}
    for name, count in db.execute(q.group_by(Apartment.unit_type)):
        counts[name or None] = counts.get(name or None, 0) + count
    return counts


def rename_type(db: Session, unit_type: UnitType, name: str) -> None:
    blocks = select(Block.id).where(Block.site_id == unit_type.site_id)
    old = unit_type.name
    db.execute(
        update(Apartment).where(Apartment.block_id.in_(blocks), Apartment.unit_type == old).values(unit_type=name)
    )
    db.execute(
        update(DuesDefinition)
        .where(DuesDefinition.site_id == unit_type.site_id, DuesDefinition.unit_type == old)
        .values(unit_type=name)
    )
    unit_type.name = name


def dues_by_type(
    db: Session, site_id: int, block_id: int | None, period: str, due_date, description: str | None
) -> tuple[list[DuesDefinition], int, int]:
    """Tutarı olan her tip için aidat tanımı açar. Döner: (yeni tanımlar, zaten tanımlı tip, tutarsız daire).

    Tutarı 0 olan tip aidat ödemez. Aynı dönem ve kapsamda tanımı bulunan tip atlanır.
    """
    counts = flat_counts(db, site_id, block_id)
    amounts = {t.name: t.dues_amount for t in site_types(db, site_id)}
    unpriced = sum(n for name, n in counts.items() if amounts.get(name) is None)
    same_block = DuesDefinition.block_id == block_id if block_id else DuesDefinition.block_id.is_(None)
    existing = set(
        db.scalars(
            select(DuesDefinition.unit_type).where(
                DuesDefinition.site_id == site_id,
                same_block,
                DuesDefinition.period == period,
                DuesDefinition.unit_type.is_not(None),
            )
        )
    )
    created, already = [], 0
    for name, amount in amounts.items():
        if not amount or not counts.get(name):
            continue
        if name in existing:
            already += 1
            continue
        created.append(
            DuesDefinition(
                site_id=site_id, block_id=block_id, unit_type=name, period=period,
                amount=amount, due_date=due_date, description=description,
            )
        )
    db.add_all(created)
    db.flush()
    return created, already, unpriced
