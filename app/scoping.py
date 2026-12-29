"""Rol bazlı veri kapsamı: her sorgu kullanıcının görebileceği kayıtlarla sınırlanır.

- süper yönetici (site_manager + is_superadmin): bütün siteler
- site_manager: atandığı siteler (user.managed_sites)
- building_manager: sadece atandığı blok (user.block_id)
- resident: sadece aktif Occupancy kaydı olduğu daireler

Görmek ile yönetmek ayrıdır: yönetici, yönetmediği bir yerde oturuyorsa o daireyi yalnız sakin
gibi görür. Değişiklik yapan her işlem check_site / check_manages ile denetlenir.
"""

from fastapi import HTTPException
from sqlalchemy import and_, desc, or_, select
from sqlalchemy.orm import Session, selectinload

from . import models
from .models import (
    Announcement,
    Apartment,
    Block,
    Debt,
    Document,
    DuesDefinition,
    Expense,
    MessageThread,
    Occupancy,
    Payment,
    Site,
    Staff,
    Ticket,
    User,
    WorkOrder,
    ROLE_BUILDING_MANAGER,
    ROLE_RESIDENT,
    ROLE_SITE_MANAGER,
    site_managers,
)


# Listelerde ilişkiler toplu yüklenir; yoksa her satır için ayrı sorgu atılır
_APARTMENT_LOADS = (
    selectinload(Apartment.block).selectinload(Block.site),
    selectinload(Apartment.occupancies).selectinload(Occupancy.user),
)


def _own_occupancy_apartment_ids(user: User):
    """Kullanıcının (rolü ne olursa olsun) aktif malik/kiracı olduğu daireler."""
    return select(Occupancy.apartment_id).where(
        Occupancy.user_id == user.id, Occupancy.end_date.is_(None)
    )


def _managed_site_ids(user: User):
    """Site yöneticisinin siteleri (alt sorgu); süper yönetici için hepsi."""
    if user.is_superadmin:
        return select(Site.id)
    return select(site_managers.c.site_id).where(site_managers.c.user_id == user.id)


def scoped_sites(db: Session, user: User) -> list[Site]:
    """Yöneticinin siteleri. Apartman yöneticisi için bloğunun bağlı olduğu site."""
    if user.role == ROLE_SITE_MANAGER:
        q = select(Site).where(Site.id.in_(_managed_site_ids(user))).order_by(Site.name)
        return list(db.scalars(q))
    return [user.block.site] if user.role == ROLE_BUILDING_MANAGER and user.block else []


def manages_site(db: Session, user: User, site_id: int) -> bool:
    """Bütün siteyi yönetme yetkisi (apartman yöneticisinde yoktur)."""
    if user.role != ROLE_SITE_MANAGER:
        return False
    return db.scalar(select(Site.id).where(Site.id == site_id, Site.id.in_(_managed_site_ids(user)))) is not None


def manages_block(db: Session, user: User, block: Block) -> bool:
    if user.role == ROLE_BUILDING_MANAGER:
        return block.id == user.block_id
    return manages_site(db, user, block.site_id)


def check_site(db: Session, user: User, site_id: int) -> None:
    if not manages_site(db, user, site_id):
        raise HTTPException(403, "Bu siteye erişim yetkiniz yok.")


def check_manages(db: Session, user: User, apartment: Apartment) -> None:
    if not manages_block(db, user, apartment.block):
        raise HTTPException(403, "Bu daire için yetkiniz yok.")


def _apartment_filter(q, user: User):
    if user.is_superadmin:
        return q
    # Yöneticiler aynı zamanda sakin olabilir: yönettiklerine ek olarak oturduğu/sahibi olduğu daireleri görür
    visible = Apartment.id.in_(_own_occupancy_apartment_ids(user))
    if user.role == ROLE_SITE_MANAGER:
        managed_blocks = select(Block.id).where(Block.site_id.in_(_managed_site_ids(user)))
        visible = or_(Apartment.block_id.in_(managed_blocks), visible)
    elif user.role == ROLE_BUILDING_MANAGER:
        visible = or_(Apartment.block_id == user.block_id, visible)
    return q.where(visible)


def _shared_filter(db: Session, q, user: User, model):
    """Siteye ya da tek bloğa ait kayıtlar (aidat, gider, duyuru, belge, iş emri): block_id boşsa tüm site."""
    if user.role == ROLE_SITE_MANAGER:
        return q.where(model.site_id.in_(_managed_site_ids(user)))
    if user.role == ROLE_BUILDING_MANAGER:
        block_ids, site_ids = [user.block_id], [user.block.site_id if user.block else -1]
    else:
        block_ids, site_ids = _resident_scope_ids(db, user)
    return q.where(or_(model.block_id.in_(block_ids), and_(model.block_id.is_(None), model.site_id.in_(site_ids))))


def scoped_apartments(db: Session, user: User, with_debts: bool = False) -> list[Apartment]:
    """with_debts: daire başına borç toplamı (open_debt_total) gösterilecekse borçlar da toplu yüklenir."""
    q = select(Apartment).join(Block, Apartment.block_id == Block.id).options(*_APARTMENT_LOADS)
    if with_debts:
        q = q.options(selectinload(Apartment.debts).selectinload(Debt.payments))
    q = _apartment_filter(q, user)
    q = q.order_by(Block.site_id, Block.name, Apartment.floor_no, Apartment.number)
    return list(db.scalars(q).unique())


def can_access_apartment(db: Session, user: User, apartment: Apartment) -> bool:
    if manages_block(db, user, apartment.block):
        return True
    # Rolden bağımsız: kişi dairede aktif malik/kiracıysa erişebilir
    return any(o.user_id == user.id for o in apartment.active_occupancies)


def scoped_blocks(db: Session, user: User) -> list[Block]:
    if user.role == ROLE_SITE_MANAGER:
        q = select(Block).where(Block.site_id.in_(_managed_site_ids(user))).order_by(Block.site_id, Block.name)
        return list(db.scalars(q))
    if user.role == ROLE_BUILDING_MANAGER:
        return [user.block] if user.block else []
    return sorted({a.block for a in scoped_apartments(db, user)}, key=lambda b: b.id)


_USER_LOADS = (
    selectinload(User.occupancies).selectinload(Occupancy.apartment).selectinload(Apartment.block).selectinload(Block.site),
    selectinload(User.block).selectinload(Block.site),
)


def _placed_user_ids(condition, active_only: bool = True):
    q = (
        select(Occupancy.user_id)
        .join(Apartment, Occupancy.apartment_id == Apartment.id)
        .join(Block, Apartment.block_id == Block.id)
        .where(condition)
    )
    return q.where(Occupancy.end_date.is_(None)) if active_only else q


def _unplaced():
    """Şu an hiçbir dairede oturmayan ve blok yönetmeyen kişi."""
    return and_(
        User.block_id.is_(None), User.id.not_in(select(Occupancy.user_id).where(Occupancy.end_date.is_(None)))
    )


def scoped_users(db: Session, user: User) -> list[User]:
    q = select(User).options(*_USER_LOADS).order_by(User.full_name)
    if user.is_superadmin:
        return list(db.scalars(q))
    if user.role == ROLE_SITE_MANAGER:
        in_sites = Block.site_id.in_(_managed_site_ids(user))
        q = q.where(or_(
            User.id == user.id,
            User.id.in_(_placed_user_ids(in_sites)),
            User.block_id.in_(select(Block.id).where(in_sites)),
            # Dairesi olmayan kişi: kaydı bu sitede açılmış ya da en son burada oturmuş
            and_(_unplaced(), or_(
                User.site_id.in_(_managed_site_ids(user)),
                User.id.in_(_placed_user_ids(in_sites, active_only=False)),
            )),
        ))
        return list(db.scalars(q))
    if user.role == ROLE_BUILDING_MANAGER:
        return list(db.scalars(q.where(User.id.in_(_placed_user_ids(Block.id == user.block_id)))))
    return [user]


def assignable_users(db: Session, user: User) -> list[User]:
    """Yöneticinin bir daireye malik/kiracı olarak yazabileceği kişiler."""
    if user.role == ROLE_BUILDING_MANAGER:
        site_id = user.block.site_id if user.block else -1
        q = select(User).options(*_USER_LOADS).order_by(User.full_name).where(
            User.is_active.is_(True),
            or_(
                User.id == user.id,
                User.id.in_(_placed_user_ids(Block.id == user.block_id)),
                and_(_unplaced(), or_(
                    User.site_id == site_id,
                    User.id.in_(_placed_user_ids(Block.id == user.block_id, active_only=False)),
                )),
            ),
        )
        return list(db.scalars(q))
    return [u for u in scoped_users(db, user) if u.is_active]


def scoped_debts(db: Session, user: User) -> list[Debt]:
    q = (
        select(Debt)
        .join(Apartment, Debt.apartment_id == Apartment.id)
        .options(
            selectinload(Debt.apartment).options(*_APARTMENT_LOADS),
            selectinload(Debt.payments),
            selectinload(Debt.late_fee_debts),
        )
    )
    q = _apartment_filter(q, user)
    q = q.order_by(desc(Debt.due_date), desc(Debt.id))
    return list(db.scalars(q).unique())


def scoped_payments(db: Session, user: User) -> list[Payment]:
    q = (
        select(Payment)
        .join(Debt, Payment.debt_id == Debt.id)
        .join(Apartment, Debt.apartment_id == Apartment.id)
        .options(
            selectinload(Payment.debt).selectinload(Debt.apartment).options(*_APARTMENT_LOADS),
            selectinload(Payment.receiver),
        )
    )
    q = _apartment_filter(q, user)
    q = q.order_by(desc(Payment.paid_at), desc(Payment.id))
    return list(db.scalars(q).unique())


def scoped_occupancies(db: Session, user: User, active_only: bool = True) -> list[Occupancy]:
    q = select(Occupancy).join(Apartment, Occupancy.apartment_id == Apartment.id)
    q = _apartment_filter(q, user) if user.role != ROLE_RESIDENT else q.where(Occupancy.user_id == user.id)
    if active_only:
        q = q.where(Occupancy.end_date.is_(None))
    q = q.order_by(Apartment.block_id, Apartment.floor_no, Apartment.number)
    return list(db.scalars(q).unique())


def _resident_scope_ids(db: Session, user: User) -> tuple[list[int], list[int]]:
    apartments = scoped_apartments(db, user)
    block_ids = list({a.block_id for a in apartments})
    site_ids = list({a.block.site_id for a in apartments})
    return block_ids, site_ids


def scoped_dues(db: Session, user: User) -> list[DuesDefinition]:
    q = _shared_filter(db, select(DuesDefinition), user, DuesDefinition).order_by(desc(DuesDefinition.period), desc(DuesDefinition.id))
    return list(db.scalars(q))


def scoped_expenses(db: Session, user: User) -> list[Expense]:
    q = _shared_filter(db, select(Expense), user, Expense).order_by(desc(Expense.expense_date), desc(Expense.id))
    return list(db.scalars(q))


def scoped_tickets(db: Session, user: User) -> list[Ticket]:
    q = select(Ticket).join(Apartment, Ticket.apartment_id == Apartment.id)
    if user.role == ROLE_BUILDING_MANAGER:
        q = q.where(Apartment.block_id == user.block_id)
    elif not user.is_superadmin:
        visible = _apartment_filter(select(Apartment.id), user)
        q = q.where(or_(Ticket.created_by == user.id, Ticket.apartment_id.in_(visible)))
    return list(db.scalars(q.order_by(desc(Ticket.created_at))))


def can_access_ticket(db: Session, user: User, ticket: Ticket) -> bool:
    if ticket.created_by == user.id:
        return True
    return can_access_apartment(db, user, ticket.apartment)


def scoped_staff(db: Session, user: User) -> list[Staff]:
    if user.role == ROLE_RESIDENT:
        return []
    site_ids = [s.id for s in scoped_sites(db, user)]
    return list(db.scalars(select(Staff).where(Staff.site_id.in_(site_ids)).order_by(Staff.full_name)))


def check_staff(db: Session, staff_id: str, site_id: int) -> int | None:
    """İş emrine yazılacak personel: boş olabilir, doluysa o sitenin personeli olmalı."""
    if not staff_id:
        return None
    staff = db.get(Staff, int(staff_id)) if staff_id.isdigit() else None
    if staff is None or staff.site_id != site_id:
        raise HTTPException(403, "Bu personel bu sitede çalışmıyor.")
    return staff.id


def scoped_work_orders(db: Session, user: User) -> list[WorkOrder]:
    if user.role == ROLE_RESIDENT:
        return []
    q = _shared_filter(db, select(WorkOrder), user, WorkOrder).order_by(desc(WorkOrder.created_at))
    return list(db.scalars(q))


def scoped_documents(db: Session, user: User) -> list[Document]:
    q = _shared_filter(db, select(Document), user, Document).order_by(desc(Document.created_at))
    if user.role == ROLE_RESIDENT:
        q = q.where(Document.is_public.is_(True))
    return list(db.scalars(q))


def can_access_document(db: Session, user: User, document: Document) -> bool:
    if user.role == ROLE_SITE_MANAGER:
        return manages_site(db, user, document.site_id)
    if user.role == ROLE_BUILDING_MANAGER:
        site_id = user.block.site_id if user.block else -1
        return document.block_id == user.block_id or (
            document.block_id is None and document.site_id == site_id
        )
    if not document.is_public:
        return False
    block_ids, site_ids = _resident_scope_ids(db, user)
    return document.block_id in block_ids or (
        document.block_id is None and document.site_id in site_ids
    )


def scoped_threads(db: Session, user: User) -> list[MessageThread]:
    q = (
        select(MessageThread)
        .where(
            or_(MessageThread.created_by == user.id, MessageThread.recipient_id == user.id)
        )
        .order_by(desc(MessageThread.id))
    )
    return list(db.scalars(q))


def site_manager_users(db: Session, site_ids) -> list[User]:
    """Sitelere atanmış etkin yöneticiler. Yöneticisi olmayan site süper yöneticiye düşer."""
    active = select(User).where(User.role == ROLE_SITE_MANAGER, User.is_active.is_(True))
    people: dict[int, User] = {}
    for site_id in set(site_ids):
        assigned = list(db.scalars(
            active.where(User.id.in_(select(site_managers.c.user_id).where(site_managers.c.site_id == site_id)))
        ))
        for person in assigned or db.scalars(active.where(User.is_superadmin.is_(True))):
            people[person.id] = person
    return list(people.values())


def message_recipients(db: Session, user: User) -> list[User]:
    """Kullanıcının yeni mesaj başlatabileceği kişiler."""
    if user.role == ROLE_RESIDENT:
        block_ids, site_ids = _resident_scope_ids(db, user)
        people = list(db.scalars(select(User).where(
            User.is_active.is_(True), User.role == ROLE_BUILDING_MANAGER, User.block_id.in_(block_ids)
        )))
    else:
        people = [u for u in scoped_users(db, user) if u.is_active]
        site_ids = [s.id for s in scoped_sites(db, user)]
    recipients = {u.id: u for u in people + site_manager_users(db, site_ids)}
    recipients.pop(user.id, None)
    return sorted(recipients.values(), key=lambda u: u.full_name)


def scoped_announcements(db: Session, user: User) -> list[Announcement]:
    q = _shared_filter(db, select(Announcement), user, Announcement).order_by(desc(Announcement.created_at))
    return list(db.scalars(q))
