"""Finans sayfalarındaki site / blok süzgeci (?site_id=…&block_id=…). Yalnız site yöneticisine açıktır."""

from dataclasses import dataclass, field

from fastapi import Depends, Form, HTTPException
from sqlalchemy.orm import Session

from . import models, scoping
from .auth import get_current_user
from .database import get_db


@dataclass
class PlaceFilter:
    sites: list[models.Site] = field(default_factory=list)
    blocks: list[models.Block] = field(default_factory=list)
    site: models.Site | None = None
    block: models.Block | None = None

    @property
    def params(self) -> dict:
        """Sayfadaki bağlantılara eklenecek adres parametreleri."""
        return {"site_id": self.site.id if self.site else "", "block_id": self.block.id if self.block else ""}

    @property
    def label(self) -> str:
        if self.block:
            return self.block.full_name
        return self.site.name if self.site else ""

    def has_flat(self, apartment: models.Apartment) -> bool:
        if self.block:
            return apartment.block_id == self.block.id
        return self.site is None or apartment.block.site_id == self.site.id

    def has_record(self, record, include_site_wide: bool = False) -> bool:
        """Aidat tanımı ve gider: block_id boşsa kayıt bütün siteyi ilgilendirir."""
        if self.site and record.site_id != self.site.id:
            return False
        if self.block is None or record.block_id == self.block.id:
            return True
        return include_site_wide and record.block_id is None


def _build(db: Session, user: models.User, site_id: str, block_id: str) -> PlaceFilter:
    if user.role != models.ROLE_SITE_MANAGER:
        return PlaceFilter()
    place = PlaceFilter(scoping.scoped_sites(db, user), scoping.scoped_blocks(db, user))
    if site_id:
        place.site = next((s for s in place.sites if str(s.id) == site_id), None)
        if place.site is None:
            raise HTTPException(403, "Bu siteye erişim yetkiniz yok.")
    if block_id:
        block = next((b for b in place.blocks if str(b.id) == block_id), None)
        if block is None:
            raise HTTPException(403, "Bu bloğa erişim yetkiniz yok.")
        if place.site is None or block.site_id == place.site.id:  # site değiştiyse eski blok düşer
            place.block, place.site = block, block.site
    return place


def place_from_query(
    site_id: str = "", block_id: str = "",
    user: models.User = Depends(get_current_user), db: Session = Depends(get_db),
) -> PlaceFilter:
    return _build(db, user, site_id, block_id)


def place_from_form(
    site_id: str = Form(""), block_id: str = Form(""),
    user: models.User = Depends(get_current_user), db: Session = Depends(get_db),
) -> PlaceFilter:
    return _build(db, user, site_id, block_id)
