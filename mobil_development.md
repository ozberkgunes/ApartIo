# ApartIo Mobil Planı

Durum: **Aşama 1 yazıldı, gerçek telefonda denenmedi.** İşler bittikçe kutular işaretlenir.

## Önerilen yol

Önce mevcut site telefona "uygulama gibi" kurulabilir hale gelir (PWA), sonra sakinler için mağaza uygulaması yazılır.

| Yol | Artısı | Eksisi | Karar |
|---|---|---|---|
| **PWA** (site ana ekrana eklenir) | Tek kod, mağaza onayı ve ücreti yok | iPhone'da kullanıcı elle ekler, bildirim ancak ekledikten sonra gelir | **1. adım** |
| Siteyi uygulama içine sarmak (Capacitor) | Hızlı, mağazada görünür | Apple "yalnızca web sitesi" diye reddedebilir | Önerilmiyor |
| **Mağaza uygulaması** (Flutter ya da React Native) | En iyi deneyim, güvenilir bildirim | İkinci bir kod, ayrıca API gerekir | **2. adım**, tek kodla iOS + Android |

Mağaza uygulaması önce **sakinler** içindir: ekranları az, kullanıcısı çoktur. Yönetici telefonda en sık yaptığı
işleri yapar; kurulum sihirbazı, toplu borçlandırma, Hızlı Giriş ve raporlar web'de kalır.

## Bugünkü durum

**İşimize yarayanlar**
- Kimin neyi görebileceği tek yerde: `app/scoping.py`. API aynı kuralları kullanır, yeniden yazılmaz.
- Bütün bildirimler `app/services/notify.py` içindeki `notify()` fonksiyonundan geçer; anlık bildirim buraya bağlanır.
- Bildirimlerin `link` alanı var (`/debts/12`, `/tickets/5`): dokununca doğru ekran açılabilir.
- E-posta ya da telefonla giriş ve davet bağlantısı hazır.

**Eksikler**
- API yok. Sayfalar HTML döner, formlar yönlendirme yapar, hatalar HTML sayfası olarak gelir.
- Oturum yalnız çerezle çalışır, 7 günde biter. Parola değişince hepsi birden düşer, tek bir cihaz seçilip kapatılamaz.
- Listeler sayfalanmıyor, bütün kayıtlar birden gelir.
- İş kurallarının bir kısmı (tahsilat, borç, talep, mesaj) `app/routers/` içinde, formlarla iç içe.

## Aşama 0: Ön koşullar

Mağaza uygulamasından önce bitmeli. PWA görünümü (Aşama 1'in ilk kısmı) bunları beklemez.

- [ ] Kendi sunucumuz, kalıcı alan adı ve HTTPS. Render demosu uygun değil: yeniden başlayınca veriler sıfırlanır,
      kayıtlı cihazlar da silinir.
- [x] Oturum çerezine `Secure` işareti
- [x] Giriş denemesi sınırı
- [x] Parola değişince ve hesap kapanınca bütün oturumların düşmesi
- [x] Kullanıcının kendi parolasını değiştirmesi, "parolamı unuttum" akışı
- [x] Yönetici hesabının gizliliği
- [x] Yönetici–site ataması: site yöneticisi yalnız atandığı siteleri görür
- [x] KVKK aydınlatma metni (`/kvkk`) ve gizlilik politikası (`/gizlilik`) sayfaları
- [ ] Bu sayfalar için `.env` içindeki `APARTIO_KVKK_...` bilgilerini doldurmak ve metni bir hukukçuya okutmak

## Aşama 1: PWA

**Görünüm ve kurulum**
- [x] `static/manifest.json`: ad, renkler, tam ekran açılış
- [x] Uygulama ikonları (192 ve 512; Apple, maskelenebilir ve sekme simgesi de bunları kullanır)
- [x] Telefonda alt menü. Sakin: Ana Sayfa, Borçlarım, Taleplerim, Mesajlar, Diğer
- [x] Geniş tabloların telefonda kart görünümü: bütün listeler (`base.html` içindeki kısa betik + `custom.css`)
- [x] Çentikli ekran boşlukları, tutar kutularında sayı klavyesi, alt menüde geniş dokunma alanı
- [ ] Kart düğmeleri (yaklaşık 40 px) ve süzgeç düğmeleri (yaklaşık 31 px) 44 px altında; telefonda denenince bakılacak
- [x] Android'de "Uygulamayı kur" düğmesi, iPhone'da kısa "Ana Ekrana Ekle" anlatımı

**Çevrimdışı**
- [x] Service worker (`static/sw.js`) hiçbir şey saklamaz; CSS, JS ve ikonları tarayıcının kendi önbelleği tutar
- [x] "İnternet yok" sayfası
- [x] Borç ve kişi bilgisi içeren sayfalar cihazda **saklanmaz** (ortak telefon, KVKK)

**Anlık bildirim** (`services/push.py`; `APARTIO_PUSH_KEY` ve HTTPS gerekir)
- [x] `push_devices` tablosu: kullanıcı, adres, şifreleme anahtarları, seçilen konular. Mağaza uygulaması olursa tür eklenir
- [x] `notify()` kayıttan sonra cihazlara da gönderir. Gönderim arka planda yapılır, hata işlemi bozmaz
- [x] Geçersiz cihazlar silinir, çıkışta cihaz kaydı kaldırılır
- [x] Bildirim ayarları: borç, talep, mesaj, duyuru ayrı ayrı açılıp kapanır
- [x] Kilit ekranında tutar ve kişi adı yazmaz: "Borçlarınızla ilgili yeni bildiriminiz var"

- [ ] Gerçek iPhone ve Android'de deneme (kendi sunucu ve HTTPS kurulunca)

**Bitti sayılır:** iPhone ve Android'de ana ekrandan açılıyor, bildirim geliyor ve doğru sayfayı açıyor.

> Burada durup kullanıma bakılır. PWA yetiyorsa Aşama 2–4'e gerek kalmayabilir.

## Aşama 2: API (`/api/v1`)

**Temel**
- [ ] `app/api/` klasörü; mevcut sayfalar olduğu gibi çalışmaya devam eder
- [ ] İş kurallarını `app/services/` altına taşımak: web ve API aynı fonksiyonu çağırır, tutar kontrolü de ortak olur
- [ ] Tek tip hata: `{"code": "...", "message": "..."}`. `/api` altında HTML hata sayfası ve `/login` yönlendirmesi olmaz
- [ ] Tutarlar metin olarak gönderilir (`"1500.50"`), tarihler ISO biçiminde; kuruş kaybı olmaz
- [ ] Listelerde sayfalama
- [ ] En düşük uygulama sürümü bilgisi: eski sürüme "güncelleyin" denebilsin

**Oturum**
- [ ] Kısa ömürlü erişim anahtarı + yenileme anahtarı; yenileme anahtarı veritabanında yalnız özet (hash) olarak durur
- [ ] Cihaz listesi ve "bu cihazdan çıkış"

**Uçlar**

| Konu | Uçlar | Kim |
|---|---|---|
| Oturum | `POST /auth/login`, `/auth/refresh`, `/auth/logout`, `/auth/password` | herkes |
| Davet | `GET` ve `POST /invites/{token}` | davetli |
| Profil | `GET /me`, `GET` ve `PATCH /me/notification-settings` | herkes |
| Ana sayfa | `GET /home` (tek istekte özet) | herkes |
| Daire | `GET /apartments`, `/apartments/{id}`, `/apartments/{id}/statement` | herkes |
| Borç | `GET /debts`, `/debts/{id}` | herkes |
| Talep | `GET` ve `POST /tickets`, `GET /tickets/{id}`, `POST /tickets/{id}/comments` | herkes |
| Mesaj | `GET` ve `POST /threads`, `GET /threads/{id}`, `POST /threads/{id}/messages`, `GET /recipients` | herkes |
| Duyuru, belge | `GET /announcements`, `/documents`, `/documents/{id}/file` | herkes |
| Bildirim | `GET /notifications`, `POST /notifications/read-all`, `POST` ve `DELETE /devices` | herkes |
| Yönetici | `POST /debts/{id}/payments`, `POST /tickets/{id}/status`, `POST /announcements`, `GET` ve `POST /tasks` | yönetici |

- [ ] Tahsilat ve talep gönderiminde tekrar koruması: bağlantı kopup istek yinelenirse iki kayıt oluşmaz
- [ ] Talebe fotoğraf: web'deki `services/photos.py` kullanılır
- [ ] Her uç için yetki testi: başka dairenin borcu, talebi, belgesi açılamaz

**Bitti sayılır:** sakin ekranlarının tamamı API ile beslenebiliyor, yetki testleri ve mevcut testler geçiyor.

## Aşama 3: Mağaza uygulaması

**Hazırlık**
- [ ] Flutter mı React Native mi (aşağıdaki kararlar)
- [ ] Ayrı depo, uygulama kimliği (ör. `com.apartio.app`), test ve canlı ortam ayrımı
- [ ] ApartIo tasarım dili: gece/gündüz teması, pencere ışıkları, girişte bina sahnesi

**Sakin ekranları**
- [ ] Giriş ve davet bağlantısının uygulamada açılması (Universal Links / App Links)
- [ ] Ana sayfa: açık borç, son duyuru, açık talepler
- [ ] Borçlarım, borç ayrıntısı, hesap ekstresi
- [ ] Taleplerim: yeni talep, fotoğraf, yorum
- [ ] Mesajlar, duyurular, belgeler, bildirimler
- [ ] Profil: parola, bildirim ayarları, cihazlar, hesap silme talebi

**Yönetici ekranları** (sakin sürümünden sonra)
- [ ] Tahsilat girme, talep durumunu değiştirme, iş emri, duyuru yayınlama, daire ve sakin arama

**Güvenlik ve dayanıklılık**
- [ ] Oturum anahtarı Keychain / Keystore'da, isteğe bağlı Face ID / parmak izi
- [ ] Bağlantı yokken anlaşılır uyarı ve yeniden deneme
- [ ] Çökme raporlarında kişisel veri bulunmaz

**Bitti sayılır:** bir sakin davet bağlantısından başlayıp borcunu görüyor, fotoğraflı talep açıyor ve yanıtın bildirimini alıyor.

## Aşama 4: Test ve yayın

- [ ] Apple Developer (yıllık ücretli) ve Google Play (tek seferlik ücretli) hesapları. Şirket hesabı için D-U-N-S numarası gerekir
- [ ] iOS bildirimleri için APNs anahtarı, Android için Firebase projesi
- [ ] iOS derlemesi için Mac ve Xcode ya da bulut derleme
- [ ] TestFlight ve Google Play kapalı testi. Yeni bireysel Google hesaplarında yayından önce belirli sayıda kişiyle test şartı var
- [ ] Mağaza metni, ekran görüntüleri (yalnız Demo1, Demo2 verisiyle), gizlilik formları
- [ ] Mağaza incelemecisi için demo hesap
- [ ] Bir blokla deneme kullanımı, sonra bütün site
- [ ] Yayın öncesi mağaza kurallarını ve ücretleri yeniden kontrol etmek; sık değişiyor

## Kapsam dışı

- **Online ödeme:** ayrı proje (ödeme kuruluşu, sözleşme, iade, mutabakat). API buna yer bırakır, ilk sürümde yoktur.
- Çevrimdışı kayıt girme, tablet için özel tasarım, çoklu dil.

## Verilecek kararlar

| Karar | Öneri | Ne zaman |
|---|---|---|
| PWA ile başlamak | Evet | Şimdi |
| İlk mağaza sürümü kime | Sakinlere | Aşama 2'den önce |
| Flutter / React Native | Flutter: iki platformda aynı görünüm, bina sahnesi için uygun. Ekip JavaScript biliyorsa React Native | Aşama 3'ten önce |
| Mağaza hesabı bireysel mi, şirket mi | Şirket varsa şirket | Aşama 4'ten çok önce, onay zaman alır |

## Sıra

1. Aşama 1'in görünüm ve çevrimdışı kısmı (sunucu beklemez, demoda da gösterilebilir)
2. Kendi sunucuya geçiş ve Aşama 0
3. Anlık bildirim, ardından gerçek kullanım
4. Değerlendirme: mağaza uygulaması gerekli mi
5. Gerekliyse Aşama 2 → 3 → 4
