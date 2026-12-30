# ApartIo

Apartman/site yönetimi: FastAPI + Jinja + SQLAlchemy, arayüz Bootstrap 5. Kullanıcıyla Türkçe ve kısa konuşulur.
Ayrıntılı eski notlar `apartio.md` içindedir; çelişki olursa bu dosya geçerlidir.

## Kurallar
- Commit ve push'u yalnız kullanıcı yapar.
- Kullanıcı "PostgreSQL'e geç" diyene kadar o konu açılmaz, önerilmez. Şimdilik `apartio.db` (SQLite) kullanılır.
- Kullanıcının istemediği özellik eklenmez; ek fikir varsa önce sorulur.
- Depoya gerçek kişi adı, telefon, e-posta girmez (KVKK). Örneklerde Demo1, `demo1@example.com` gibi uydurma değerler kullanılır.
- `.env` git'e girmez. Yeni ayar eklenirse `.env.example` da güncellenir.
- CSS/JS kütüphaneleri CDN'den değil `app/static/vendor/` klasöründen okunur.
- `vendor/` dosyaları tarayıcıda kalıcı saklanır: içeriği değişecekse dosya adındaki sürüm de değişmelidir.
- Her yeni sayfa gece ve gündüz temasında, telefonda da düzgün görünmelidir.

## Çalıştırma
- Yerel: `.venv/bin/python run.py` → http://127.0.0.1:8010 (ayarlar `.env`'den; 8000 portu başka projenin)
- Veritabanı değişikliği: `migrations/versions/` altına yeni sürüm, sonra `.venv/bin/alembic upgrade head`
- Test: `.venv/bin/python -m pytest`. `APARTIO_TEST_DATABASE_URL` zorunludur, testler her seferinde o veritabanının tablolarını siler.

## Demo (Render, ücretsiz plan)
- Yalnız sayfaları göstermek için. Ayarlar Render'da Secret Files altındaki `.env`'dedir.
- Servis yeniden başlayınca veriler depodaki `apartio.db` haline döner.
- Süper yönetici ve hesap sahibi (kullanıcının kendisi): `yonetici@apartio.com` / `demo123`. Sakinler: `demo1@example.com` … `demo36@example.com` / `demo1234`.
- Tanıtım turunu yeniden göstermek için: Manual Deploy → Restart service, sonra giriş. Turun görüldüğü bilgisi hesapta
  (`users.tour_seen_at`) tutulur, çerez silmek işe yaramaz. Turu yerelde kapatılmış `apartio.db` push'lanmamalıdır.

## Yapılanlar (Aralık 2026)
- [x] Etkileşimli giriş ekranı: 5 katlı apartman, girişte bütün katların ışığı yanar
- [x] Aynı tasarım dili bütün sayfalarda, gece/gündüz teması, kütüphaneler yerel klasörde
- [x] Hızlı Giriş (`/residents/quick`): bloğun sakinleri tek tabloda, Excel'den yapıştırma, e-posta zorunlu değil
- [x] Davet bağlantısı (`/invites`, `/davet/...`): sakin parolasını kendisi belirler, tek kullanımlık, 7 gün geçerli
- [x] E-posta ya da telefonla giriş
- [x] Tanıtım turu: role göre, kişi başına bir kez, atlanabilir (metinler `app/templates/_tanitim.html`)
- [x] Demo verideki isim ve e-postalar anonimleştirildi; Excel dosyaları ve içe aktarma script'leri kaldırıldı
- [x] Bütün ayarlar tek `.env` dosyasında, Render demosu için hazır
- [x] Kurulum sihirbazı (`/setup`): site → bloklar → daireler → aidat → özet; onaylanana kadar hiçbir şey kaydedilmez
- [x] Daire tipleri ve aidatları ayar sayfası (`/unit-types`), aidat tipe göre ya da herkese aynı tanımlanır.
      Tip daireye adıyla yazılır (`Apartment.unit_type`); tutar değişince yazılmış borçlar değişmez, 0 = aidat ödemez
- [x] Hız: listelerde toplu sorgu (`app/scoping.py`), sıkıştırma, kütüphaneler için kalıcı önbellek
- [x] Hesap güvenliği: 5 hatalı denemede 15 dk bekleme (`app/services/login_guard.py`), https'te `Secure` çerez, parola değişince ya da
      hesap kapanınca bütün oturumlar düşer (`users.session_version`). Parola her yerde `auth.set_password` ile yazılır
- [x] Hesabım (`/hesabim`) ve Parolamı unuttum: site yöneticisine bildirim gider, yenileme bağlantısını o gönderir (e-posta gönderimi yok).
      Tek site yöneticisi parolasını unutursa: `.venv/bin/python create_admin.py`
- [x] KVKK (`/kvkk`) ve gizlilik (`/gizlilik`) sayfaları. Yeni bir kişisel veri tutulmaya başlanırsa bu metinler de güncellenir
- [x] Bildirimler sayfa değil, zilin altında açılan pencere (`app/static/bildirimler.js`)
- [x] Yetki ayrımı (`app/scoping.py`, `services/people.can_manage_user`):
      - Hesap sahibi (`is_owner`): süper yetkiyi yalnız o verir ve geri alır; hesabını başkası görüp değiştiremez
      - Süper yönetici (`is_superadmin`): bütün siteler, site yöneticisi atama, kullanıcı parolası belirleme
      - Site yöneticisi: yalnız atandığı siteler (`site_managers`); parola yazamaz, bağlantı gönderir
      - Apartman yöneticisi: yalnız bloğu
      Kayıt değiştiren her yeni adres `scoping.check_site` / `check_manages` ile denetlenir ve `tests/test_site_isolation.py`
      listesine eklenir (unutulursa test hata verir)
- [x] Finans sayfalarında ve raporlarda site / blok süzgeci (`app/place_filter.py`, `_yer_secimi.html`); yalnız site yöneticisine görünür
- [x] Talebe en çok 2 fotoğraf (`services/photos.py`, `static/talep-foto.js`): tarayıcıda ve sunucuda küçültülür, WebP olarak `uploads/` içinde durur, konum bilgisi silinir
- [x] Pencereler (`_pencere.html`, `static/pencere.js`, `templating.window_response`): talep detayı, kullanıcı ekleme ve düzenleme, yeni mesaj ve mesajlaşma sayfa değil pencere.
      Adres doğrudan açılırsa (bildirim gibi) liste sayfası gelir, pencere orada açılır
- [x] Telefon görünümü (768 px altı, masaüstü değişmez): alt menü ve kart görünümlü tablolar. Tablo şablonuna ek iş gerekmez,
      sütun adları `<thead>`'den okunur (`base.html`, `custom.css` sonu)
- [x] Telefona kurma: `static/manifest.json`, `static/sw.js` ("İnternet yok" sayfası içinde). Sayfalar cihazda saklanmaz
- [x] Anlık bildirim (`services/push.py`, `/hesabim` "Telefonunuzda" kutusu yalnız telefonda görünür): `notify()` çağıran her yer
      kendiliğinden gönderir. `APARTIO_PUSH_KEY` boşsa kapalı. Kilit ekranına tutar, ad, başlık yazılmaz
- [x] Tekrar eden parçalar tek yerde: `_kapsam.html`, `_borc_durumu.html`, `open_totals`

## Yapılacaklar
### Gerçek kullanıma geçmeden önce
- [ ] Git geçmişindeki eski `apartio.db`, Excel ve içe aktarma dosyalarında kalan gerçek isimlerin temizlenmesi.
      Kullanıcı kendisi yapacak, aklında; her seferinde hatırlatma.
- [ ] KVKK bilgilerini `.env`'e yazmak (`APARTIO_KVKK_...`) ve metinleri hukukçuya okutmak
- [ ] Kendi sunucuya geçiş (`deploy/DEPLOY.md`): alan adı, HTTPS, yeni `APARTIO_PUSH_KEY`, yeni `.env`, yeni `APARTIO_SECRET_KEY`, demo hesaplar ve demo veriler taşınmaz.
- [ ] Gerçek verileri yöneticilerin sıfırdan girmesi

### Sonrası
- [ ] Mobil sürüm: adımlar ve verilecek kararlar `mobil_development.md` içinde (PWA yazıldı; gerçek telefonda denenecek, sonra mağaza uygulaması gerekli mi bakılacak)
