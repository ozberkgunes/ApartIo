from datetime import date

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, RedirectResponse
from sqlalchemy.orm import Session

from .. import config, models, scoping
from ..auth import get_current_user, require_role
from ..database import get_db
from ..models import ROLE_BUILDING_MANAGER, ROLE_SITE_MANAGER
from ..services import notify as notify_service
from ..services import photos as photo_service
from ..templating import templates, window_response

router = APIRouter()

managers_only = require_role(ROLE_SITE_MANAGER, ROLE_BUILDING_MANAGER)


@router.get("/tickets")
def list_tickets(
    request: Request,
    status: str = "",
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tickets = scoping.scoped_tickets(db, user)
    if status in models.TICKET_STATUS_LABELS:
        tickets = [t for t in tickets if t.status == status]
    return templates.TemplateResponse(
        request,
        "tickets/list.html",
        {
            "user": user,
            "tickets": tickets,
            "status_filter": status,
            "apartments": scoping.scoped_apartments(db, user),
        },
    )


@router.get("/tickets/new")
def new_ticket(user: models.User = Depends(get_current_user)):
    return RedirectResponse("/tickets#yeni", status_code=303)  # form, talepler sayfasındaki pencerede


@router.post("/tickets/new")
def create_ticket(
    apartment_id: int = Form(...),
    category: str = Form(...),
    priority: str = Form("normal"),
    title: str = Form(...),
    description: str = Form(...),
    photos: list[UploadFile] = File([]),
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    apartment = db.get(models.Apartment, apartment_id)
    if apartment is None:
        raise HTTPException(404, "Daire bulunamadı")
    if not scoping.can_access_apartment(db, user, apartment):
        raise HTTPException(403, "Bu daire için talep oluşturamazsınız.")
    if category not in models.TICKET_CATEGORY_LABELS or priority not in models.TICKET_PRIORITY_LABELS:
        raise HTTPException(400, "Geçersiz kategori veya öncelik")
    photos = [p for p in photos if p.filename]  # dosya seçilmezse tarayıcı boş bir alan gönderir
    if len(photos) > photo_service.MAX_PHOTOS:
        return RedirectResponse(f"/tickets?err=En çok {photo_service.MAX_PHOTOS} fotoğraf eklenebilir", status_code=303)
    try:
        images = [photo_service.compress(p.file.read(config.MAX_UPLOAD_SIZE + 1)) for p in photos]
    except photo_service.PhotoError as exc:
        return RedirectResponse(f"/tickets?err={exc}", status_code=303)
    ticket = models.Ticket(
        apartment_id=apartment_id,
        created_by=user.id,
        category=category,
        priority=priority,
        title=title.strip(),
        description=description.strip(),
    )
    ticket.photos = [models.TicketPhoto(stored_name=photo_service.store(data), size=len(data)) for data in images]
    db.add(ticket)
    db.commit()
    notify_service.notify(
        db,
        notify_service.managers_for_apartment(db, apartment),
        f"Yeni talep: {ticket.title}",
        f"{apartment.label} — {ticket.category_label}",
        link=f"/tickets/{ticket.id}",
        exclude_user_id=user.id,
    )
    return RedirectResponse(f"/tickets/{ticket.id}?msg=Talep oluşturuldu", status_code=303)


@router.get("/ticket-photos/{photo_id}")
def ticket_photo(
    photo_id: int,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    photo = db.get(models.TicketPhoto, photo_id)
    if photo is None:
        raise HTTPException(404, "Fotoğraf bulunamadı")
    if not scoping.can_access_ticket(db, user, photo.ticket):
        raise HTTPException(403, "Bu fotoğrafa erişim yetkiniz yok.")
    path = config.UPLOAD_DIR / photo.stored_name
    if not path.exists():
        raise HTTPException(404, "Dosya sunucuda bulunamadı")
    return FileResponse(path, media_type="image/webp", headers={
        "Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff"})


@router.get("/tickets/{ticket_id}")
def ticket_detail(
    ticket_id: int,
    request: Request,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ticket = db.get(models.Ticket, ticket_id)
    if ticket is None:
        raise HTTPException(404, "Talep bulunamadı")
    if not scoping.can_access_ticket(db, user, ticket):
        raise HTTPException(403, "Bu talebe erişim yetkiniz yok.")
    block = ticket.apartment.block
    can_manage = scoping.manages_block(db, user, block)
    staff_list = [s for s in scoping.scoped_staff(db, user) if s.site_id == block.site_id] if can_manage else []
    context = {"user": user, "ticket": ticket, "staff_list": staff_list, "can_manage": can_manage}
    return window_response(request, "tickets/_detay.html", context, "/tickets", f"talep-{ticket.id}")


@router.post("/tickets/{ticket_id}/status")
def update_ticket_status(
    ticket_id: int,
    status: str = Form(...),
    user: models.User = Depends(managers_only),
    db: Session = Depends(get_db),
):
    ticket = db.get(models.Ticket, ticket_id)
    if ticket is None:
        raise HTTPException(404, "Talep bulunamadı")
    scoping.check_manages(db, user, ticket.apartment)
    if status not in models.TICKET_STATUS_LABELS:
        raise HTTPException(400, "Geçersiz durum")
    ticket.status = status
    db.commit()
    notify_service.notify(
        db,
        [ticket.created_by],
        f"Talebiniz güncellendi: {ticket.title}",
        f"Yeni durum: {ticket.status_label}",
        link=f"/tickets/{ticket.id}",
        exclude_user_id=user.id,
    )
    return RedirectResponse(f"/tickets/{ticket_id}?msg=Durum güncellendi", status_code=303)


@router.post("/tickets/{ticket_id}/comment")
def add_ticket_comment(
    ticket_id: int,
    body: str = Form(...),
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ticket = db.get(models.Ticket, ticket_id)
    if ticket is None:
        raise HTTPException(404, "Talep bulunamadı")
    if not scoping.can_access_ticket(db, user, ticket):
        raise HTTPException(403, "Bu talebe erişim yetkiniz yok.")
    db.add(models.TicketComment(ticket_id=ticket_id, user_id=user.id, body=body.strip()))
    db.commit()
    targets = notify_service.managers_for_apartment(db, ticket.apartment) | {ticket.created_by}
    notify_service.notify(
        db,
        targets,
        f"Talebe yorum eklendi: {ticket.title}",
        body.strip()[:200],
        link=f"/tickets/{ticket.id}",
        exclude_user_id=user.id,
    )
    return RedirectResponse(f"/tickets/{ticket_id}?msg=Yorum eklendi", status_code=303)


@router.post("/tickets/{ticket_id}/workorder")
def create_work_order_from_ticket(
    ticket_id: int,
    staff_id: str = Form(""),
    due_date: str = Form(""),
    user: models.User = Depends(managers_only),
    db: Session = Depends(get_db),
):
    ticket = db.get(models.Ticket, ticket_id)
    if ticket is None:
        raise HTTPException(404, "Talep bulunamadı")
    scoping.check_manages(db, user, ticket.apartment)
    block = ticket.apartment.block
    db.add(
        models.WorkOrder(
            site_id=block.site_id,
            block_id=block.id,
            ticket_id=ticket.id,
            staff_id=scoping.check_staff(db, staff_id, block.site_id),
            title=ticket.title,
            description=f"{ticket.apartment.label} — {ticket.description}",
            due_date=date.fromisoformat(due_date) if due_date else None,
            created_by=user.id,
        )
    )
    if ticket.status == "open":
        ticket.status = "in_progress"
    db.commit()
    return RedirectResponse(f"/tickets/{ticket_id}?msg=İş emri oluşturuldu", status_code=303)
