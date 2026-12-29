"""Kurulum sihirbazı: site, bloklar, daireler, tipler ve ilk aidat tek işlemde kaydedilir (hepsi ya da hiçbiri)."""

import re
from dataclasses import dataclass
from datetime import date

from sqlalchemy.orm import Session

from ..models import Apartment, Block, Site, UnitType, User
from .. import scoping
from . import finance, unit_types

MAX_BLOCKS, MAX_FLATS_PER_BLOCK, MAX_FLATS = 50, 500, 3000


class SetupError(ValueError):
    """step: hatanın düzeltileceği adım (0 site, 1 bloklar, 2 daireler, 3 aidat)."""

    def __init__(self, step: int, message: str):
        super().__init__(message)
        self.step = step


@dataclass
class SetupResult:
    site: Site
    first_block: Block
    flat_count: int
    debt_count: int


def _text(value, limit: int) -> str:
    return " ".join(value.split())[: limit + 1] if isinstance(value, str) else ""


def _items(value) -> list[dict]:
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def _required(value, limit: int, step: int, label: str) -> str:
    text = _text(value, limit)
    if not text:
        raise SetupError(step, f"{label} boş olamaz.")
    if len(text) > limit:
        raise SetupError(step, f"{label} en çok {limit} karakter olabilir.")
    return text


def _read_types(data: dict) -> dict:
    amounts = {}
    for item in _items(data.get("types")):
        name = _required(item.get("name"), unit_types.NAME_MAX, 2, "Daire tipi")
        if name in amounts:
            raise SetupError(2, f"{name} tipi iki kez eklenmiş.")
        try:
            amounts[name] = unit_types.parse_dues(item.get("amount"))
        except ValueError as exc:
            raise SetupError(3, f"{name}: {exc}.") from exc
    return amounts


def _read_blocks(data: dict, type_names) -> list[tuple[str, list[tuple[int, str, str]]]]:
    blocks, seen = [], set()
    for item in _items(data.get("blocks")):
        name = _required(item.get("name"), 120, 1, "Blok adı")
        if name.casefold() in seen:
            raise SetupError(1, f"{name} adı iki blokta kullanılmış.")
        seen.add(name.casefold())
        flats, numbers = [], set()
        for flat in _items(item.get("flats")):
            number = _required(str(flat.get("number") or ""), 16, 2, "Daire numarası")
            floor, unit_type = flat.get("floor"), flat.get("type")
            if type(floor) is not int or not -10 <= floor <= 200:
                raise SetupError(2, f"{name}: kat bilgisi geçersiz.")
            if number in numbers:
                raise SetupError(2, f"{name}: {number} numarası iki kez var.")
            if unit_type not in type_names:
                raise SetupError(2, f"{name} No {number}: daire tipi seçilmemiş.")
            numbers.add(number)
            flats.append((floor, number, unit_type))
        if not flats:
            raise SetupError(2, f"{name}: en az bir daire olmalı.")
        if len(flats) > MAX_FLATS_PER_BLOCK:
            raise SetupError(2, f"{name}: bir blokta en çok {MAX_FLATS_PER_BLOCK} daire olabilir.")
        blocks.append((name, flats))
    if not blocks:
        raise SetupError(1, "En az bir blok ekleyin.")
    if len(blocks) > MAX_BLOCKS:
        raise SetupError(1, f"En çok {MAX_BLOCKS} blok eklenebilir.")
    if sum(len(f) for _, f in blocks) > MAX_FLATS:
        raise SetupError(2, f"Toplam en çok {MAX_FLATS} daire olabilir.")
    return blocks


def _read_dues(data: dict, amounts: dict, blocks) -> tuple[str, date, bool] | None:
    dues = data.get("dues")
    if not isinstance(dues, dict):
        return None
    period = str(dues.get("period") or "")
    if not re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", period):
        raise SetupError(3, "Aidat dönemini seçin.")
    try:
        due_date = date.fromisoformat(str(dues.get("due_date") or ""))
    except ValueError as exc:
        raise SetupError(3, "Son ödeme tarihini seçin.") from exc
    for name in sorted({t for _, flats in blocks for _, _, t in flats}):
        if amounts[name] is None:
            raise SetupError(3, f"{name} için aidat tutarı yazın. Aidat ödemiyorsa 0 yazın.")
    return period, due_date, dues.get("generate") is True


def create_site(db: Session, data: dict, user: User) -> SetupResult:
    site_data = data.get("site") if isinstance(data.get("site"), dict) else {}
    site_name = _required(site_data.get("name"), 120, 0, "Site adı")
    address = _text(site_data.get("address"), 255)
    if len(address) > 255:
        raise SetupError(0, "Adres en çok 255 karakter olabilir.")
    amounts = _read_types(data)
    blocks = _read_blocks(data, amounts)
    dues = _read_dues(data, amounts, blocks)
    # Çift gönderime karşı da korur
    if any(s.name.lower() == site_name.lower() for s in scoping.scoped_sites(db, user)):
        raise SetupError(0, f"{site_name} adında bir site zaten var.")

    try:
        site = Site(name=site_name, address=address or None, managers=[user])
        db.add(site)
        db.flush()
        db.add_all(UnitType(site_id=site.id, name=n, dues_amount=a) for n, a in amounts.items())
        saved = []
        for name, flats in blocks:
            block = Block(site_id=site.id, name=name)
            db.add(block)
            db.flush()
            saved.append(block)
            db.add_all(Apartment(block_id=block.id, floor_no=f, number=n, unit_type=t) for f, n, t in flats)
        db.flush()
        debt_count = 0
        if dues:
            period, due_date, generate = dues
            definitions, _, _ = unit_types.dues_by_type(db, site.id, None, period, due_date, None)
            if generate:
                debt_count = sum(len(finance.generate_debts_for_dues(db, d, commit=False)) for d in definitions)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return SetupResult(site, saved[0], sum(len(f) for _, f in blocks), debt_count)
