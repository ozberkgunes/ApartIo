"""Liste sayfalarında sorgu sayısı kayıt sayısıyla büyümemeli; dosyalar sıkıştırılmalı ve saklanmalı."""
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import event

from app import models


def count_queries(client, db_session, path):
    engine, seen = db_session.get_bind(), []
    listener = lambda *args: seen.append(1)  # noqa: E731
    event.listen(engine, "before_cursor_execute", listener)
    try:
        db_session.expire_all()
        assert client.get(path).status_code == 200
    finally:
        event.remove(engine, "before_cursor_execute", listener)
    return len(seen)


def add_records(db, block, count, prefix):
    for i in range(count):
        user = models.User(email=f"{prefix}{i}@example.com", full_name=f"Demo {prefix}{i}", role="resident")
        flat = models.Apartment(block_id=block.id, floor_no=1, number=f"{prefix}{i}")
        db.add_all([user, flat])
        db.flush()
        debt = models.Debt(apartment_id=flat.id, description="x", amount=Decimal("100"), due_date=date.today())
        db.add_all([debt, models.Occupancy(apartment_id=flat.id, user_id=user.id, type="owner", start_date=date.today())])
        db.flush()
        db.add(models.Payment(debt_id=debt.id, amount=Decimal("10"), paid_at=date.today(), method="cash"))
    db.commit()


@pytest.mark.parametrize("path", ["/", "/debts", "/payments", "/apartments", "/reports", "/gas-subscriptions"])
def test_query_count_does_not_grow_with_records(client, db_session, seed_data, path):
    client.post("/login", data={"email": "admin@test", "password": "test1234"})
    block = seed_data["apartments"][0].block
    add_records(db_session, block, 3, "a")
    before = count_queries(client, db_session, path)
    add_records(db_session, block, 20, "b")
    assert count_queries(client, db_session, path) <= before + 2


def test_static_cache_and_compression(client):
    vendor = client.get("/static/vendor/bootstrap-5.3.3.min.css", headers={"Accept-Encoding": "gzip"})
    assert "immutable" in vendor.headers["cache-control"]
    assert vendor.headers["content-encoding"] == "gzip"
    own = client.get("/static/custom.css")
    assert own.headers["cache-control"] == "no-cache"
    again = client.get("/static/custom.css", headers={"If-None-Match": own.headers["etag"]})
    assert again.status_code == 304
