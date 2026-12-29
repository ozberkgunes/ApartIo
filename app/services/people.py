"""Kişi kayıtları: telefon biçimi, isim karşılaştırma ve daire tablosundan hızlı sakin girişi."""

import re
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy.orm import Session

from .. import models, scoping

NAME_MAX_LENGTH = 120


def normalize_phone(raw: str | None) -> str | None:
    """'0532 123 45 67', '532 1234567', '+90532…' -> '05321234567'. Anlaşılmazsa None.

    Yurt dışı numaralar '+' ile yazılmışsa '+49…' biçiminde saklanır.
    """
    raw = (raw or "").strip()
    if not raw or re.search(r"[^\d\s()+.\-]", raw):
        return None
    digits = re.sub(r"\D", "", raw)
    if raw.startswith("+") or digits.startswith("00"):
        digits = digits.removeprefix("00")
        if not digits.startswith("90"):
            return f"+{digits}" if 8 <= len(digits) <= 15 else None
    if len(digits) == 12 and digits.startswith("90"):
        digits = digits[2:]
    digits = digits.removeprefix("0")
    return f"0{digits}" if len(digits) == 10 and digits[0] in "2345" else None


def whatsapp_number(phone: str | None) -> str | None:
    """Yalnız cep telefonları: '05321234567' -> '905321234567'."""
    if not phone:
        return None
    if phone.startswith("+"):
        return phone[1:]
    return f"90{phone[1:]}" if phone.startswith("05") else None


def fold_name(name: str) -> str:
    """Karşılaştırma için: büyük/küçük harf, I/İ ve boşluk farklarını yok sayar."""
    name = name.replace("İ", "i").replace("I", "i").lower().replace("ı", "i")
    return " ".join(name.split())


def natural_key(number: str) -> tuple:
    """Daire no sıralaması: 1, 2, 10, 10A."""
    return tuple((0, int(p), "") if p.isdigit() else (1, 0, p) for p in re.findall(r"\d+|\D+", number))


def can_edit_contact(manager: models.User, person: models.User) -> bool:
    """Telefon giriş kimliğidir: açılmış hesabınkini ve yöneticilerinkini yalnız site yöneticisi değiştirir."""
    if manager.role == models.ROLE_SITE_MANAGER:
        return can_manage_user(manager, person)
    return person.role == models.ROLE_RESIDENT and not person.password_hash


def site_ids_of(person: models.User) -> set[int]:
    """Kişinin bağlı olduğu siteler: oturduğu ve yönettiği yerler; hiçbiri yoksa kaydının açıldığı/son oturduğu."""
    sites = {o.apartment.block.site_id for o in person.occupancies if o.end_date is None}
    if person.block:
        sites.add(person.block.site_id)
    if sites:
        return sites
    past = {o.apartment.block.site_id for o in person.occupancies}
    return past | ({person.site_id} if person.site_id else set())


def can_manage_user(manager: models.User, person: models.User) -> bool:
    """Hesabı düzenleme, kapatma ve parola bağlantısı üretme yetkisi.

    Hesap başka bir sitenin verisini de açıyorsa (iki sitede dairesi olan kişi) onu yalnız her iki
    siteyi yöneten ya da süper yönetici yönetebilir.
    """
    if person.id == manager.id:
        return True
    if person.is_owner:
        return False
    if person.is_superadmin:
        return manager.is_owner
    if manager.is_superadmin:
        return True
    if person.role == models.ROLE_SITE_MANAGER:
        return False
    if manager.role == models.ROLE_SITE_MANAGER:
        allowed = {s.id for s in manager.managed_sites}
    else:
        allowed = {manager.block.site_id} if manager.block else set()
    sites = site_ids_of(person)
    return bool(sites) and sites <= allowed


@dataclass
class _Person:
    """Bu gönderimde açılacak (ya da mevcut kayda bağlanacak) kişi."""

    key: str
    name: str
    phone: str | None
    where: str
    user: models.User | None = None


@dataclass
class Cell:
    """Bir dairenin malik ya da kiracı kutusu."""

    apartment: models.Apartment
    occ_type: str
    occupant: models.User | None = None  # doluysa ad kilitli, yalnız telefon tamamlanabilir
    phone_editable: bool = True
    name: str = ""
    phone: str = ""
    choice: str = ""
    error: str | None = None
    options: list[tuple[str, str]] = field(default_factory=list)  # aynı isimli kişi sorusu

    @property
    def key(self) -> str:
        return f"{self.occ_type}-{self.apartment.id}"


def build_cells(apartments: list[models.Apartment], manager: models.User) -> list[tuple[Cell, Cell]]:
    rows = []
    for a in sorted(apartments, key=lambda a: natural_key(a.number)):
        pair = []
        for occ_type, occ in ((models.OCC_OWNER, a.owner), (models.OCC_TENANT, a.tenant)):
            cell = Cell(a, occ_type)
            if occ:
                cell.occupant = occ.user
                cell.name = occ.user.full_name
                cell.phone = occ.user.phone or ""
                cell.phone_editable = can_edit_contact(manager, occ.user)
            pair.append(cell)
        rows.append(tuple(pair))
    return rows


def _where(user: models.User) -> str:
    places = [f"{o.apartment.block.name} No {o.apartment.number}" for o in user.occupancies if o.end_date is None]
    return ", ".join(places) or user.role_label


def _resolve(cell: Cell, phone: str | None, by_name: dict, planned: list[_Person]) -> _Person | None:
    """Kutudaki kişiyi belirler; aynı isim belirsizlik yaratıyorsa soruyu hücreye yazıp None döner.

    İsim + telefon tutarsa aynı kişidir, iki farklı telefon farklı kişidir. Telefonlardan biri
    eksikse karar yöneticinindir: yanlış birleştirme kişiye başkasının borçlarını gösterir.
    """
    folded = fold_name(cell.name)
    label = f"{cell.apartment.block.name} No {cell.apartment.number}"
    new = _Person(cell.key, cell.name, phone, label)
    people = [p for p in planned if fold_name(p.name) == folded]
    linked = {p.user.id for p in people if p.user}
    people += [
        _Person(f"u{u.id}", u.full_name, u.phone, _where(u), u)
        for u in by_name.get(folded, []) if u.id not in linked
    ]
    if phone:
        for p in people:
            if p.phone == phone:
                return p
    unclear = [p for p in people if not (phone and p.phone)]
    if not unclear or cell.choice == "new":
        return new
    for p in unclear:
        if cell.choice == p.key:
            return p
    cell.options = [(p.key, f"Aynı kişi ({p.where})") for p in unclear] + [("new", "Farklı kişi")]
    return None


def save_cells(
    db: Session, manager: models.User, rows: list[tuple[Cell, Cell]], form, start_date: date
) -> dict | None:
    """Formu işler. Tek bir hata ya da cevapsız soru varsa hiçbir şey yazılmaz ve None döner."""
    by_name: dict[str, list[models.User]] = {}
    for u in scoping.assignable_users(db, manager):
        by_name.setdefault(fold_name(u.full_name), []).append(u)

    planned: list[_Person] = []
    placements: list[tuple[Cell, _Person]] = []
    phone_updates: dict[int, tuple[models.User, str]] = {}
    ok = True

    for cell in (c for pair in rows for c in pair):
        typed_name = " ".join(str(form.get(f"name-{cell.key}", "")).split())
        typed_phone = str(form.get(f"phone-{cell.key}", "")).strip()
        phone = normalize_phone(typed_phone)

        if cell.occupant:
            if typed_name:
                cell.error = "Bu sırada başka biri kaydedilmiş, sayfayı yenileyin"
            elif cell.phone_editable and typed_phone and typed_phone != cell.phone:
                cell.phone = typed_phone
                if phone is None:
                    cell.error = "Telefon anlaşılamadı"
                else:
                    earlier = phone_updates.get(cell.occupant.id)
                    if earlier and earlier[1] != phone:
                        cell.error = "Aynı kişi için iki farklı telefon yazılmış"
                    phone_updates[cell.occupant.id] = (cell.occupant, phone)
            ok = ok and not cell.error
            continue

        cell.name, cell.phone = typed_name, typed_phone
        cell.choice = str(form.get(f"choice-{cell.key}", ""))
        if not typed_name:
            if typed_phone:
                cell.error, ok = "Ad soyad eksik", False
            continue
        if len(typed_name) > NAME_MAX_LENGTH:
            cell.error = "Ad çok uzun"
        elif typed_phone and phone is None:
            cell.error = "Telefon anlaşılamadı"
        if cell.error:
            ok = False
            continue
        person = _resolve(cell, phone, by_name, planned)
        if person is None:
            ok = False
            # Sonraki satırlar bu kişiye de bakabilsin
            planned.append(_Person(cell.key, cell.name, phone, f"{cell.apartment.block.name} No {cell.apartment.number}"))
            continue
        if person not in planned:
            planned.append(person)
        if phone and not person.phone:
            person.phone = phone
        placements.append((cell, person))

    if not ok:
        return None

    created = 0
    for user, phone in phone_updates.values():
        user.phone = phone
    for person in planned:
        if person.user is None:
            person.user = models.User(
                full_name=person.name, phone=person.phone, role=models.ROLE_RESIDENT
            )
            db.add(person.user)
            created += 1
        elif person.phone and not person.user.phone and can_edit_contact(manager, person.user):
            person.user.phone = person.phone
    db.flush()
    for cell, person in placements:
        db.add(models.Occupancy(
            apartment_id=cell.apartment.id, user_id=person.user.id, type=cell.occ_type, start_date=start_date,
        ))
    db.commit()
    return {"created": created, "placed": len(placements), "phones": len(phone_updates)}
