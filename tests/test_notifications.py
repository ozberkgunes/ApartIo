"""Zil penceresi: içerik parça olarak gelir, sayfa olarak değil."""
from app import models


def test_notification_window(client, db_session, seed_data):
    db_session.add_all([
        models.Notification(user_id=seed_data["resident"].id, title="Yeni <b>borç</b>", link="/debts"),
        models.Notification(user_id=seed_data["resident"].id, title="Bağlantısız"),
        models.Notification(user_id=seed_data["other"].id, title="Başkasının"),
    ])
    db_session.commit()
    assert client.get("/notifications", follow_redirects=False).status_code == 303
    client.post("/login", data={"email": "resident@test", "password": "test1234"})
    assert 'id="bildirimler"' in client.get("/").text

    part = client.get("/notifications").text
    assert "<html" not in part and 'data-okunmamis="2"' in part
    assert "&lt;b&gt;" in part and "Başkasının" not in part

    ids = {n.title: n.id for n in db_session.query(models.Notification)}
    go = client.get(f"/notifications/{ids['Bağlantısız']}/go", follow_redirects=False)
    assert go.headers["location"] == "/"
    assert client.get(f"/notifications/{ids['Başkasının']}/go").status_code == 404

    after = client.post("/notifications/read-all").text
    assert "<html" not in after and 'data-okunmamis="0"' in after
    assert client.get("/notifications/unread-count").json() == {"count": 0}
    db_session.expire_all()
    assert not db_session.get(models.Notification, ids["Başkasının"]).is_read
