// Hesabım sayfasındaki "Telefonunuzda" kutusu: uygulamayı kurma ve anlık bildirim ayarları.
(function () {
  var kutu = document.getElementById("telefon"), form = kutu.querySelector("form");
  var kurulum = kutu.querySelector("[data-kurulum]"), kur = kutu.querySelector("[data-kur]"), durum = kutu.querySelector("[data-durum]");
  var iphone = /iPhone|iPad|iPod/.test(navigator.userAgent);
  var kurulu = matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;

  if (!kurulu) {
    kurulum.hidden = false;
    kurulum.querySelector(iphone ? "[data-iphone]" : "[data-diger]").hidden = false;
  }
  addEventListener("beforeinstallprompt", function (e) { // Android: tarayıcı kurmaya hazır
    e.preventDefault();
    kurulum.querySelector("[data-diger]").hidden = true;
    kur.hidden = false;
    kur.onclick = function () { e.prompt(); kur.hidden = true; };
  });
  addEventListener("appinstalled", function () { kurulum.hidden = true; });

  if (!form) return; // sunucuda bildirim anahtarı yok
  if (!("serviceWorker" in navigator && "PushManager" in window && "Notification" in window)) {
    durum.textContent = iphone && !kurulu ? "Bildirimleri açmak için önce uygulamayı ana ekrana ekleyin." : "Bu tarayıcı anlık bildirimi desteklemiyor.";
    return;
  }
  var secimler = Array.from(form.querySelectorAll("input"));
  form.hidden = false;

  function gonder(adres, veri) {
    return fetch(adres, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(veri) })
      .then(function (r) { if (!r.ok || r.redirected) throw new Error(r.status); });
  }
  function abonelik() { return navigator.serviceWorker.ready.then(function (k) { return k.pushManager.getSubscription(); }); }
  function kaydet() {
    var turler = secimler.filter(function (s) { return s.checked; }).map(function (s) { return s.value; });
    if (!turler.length) {
      return gonder("/push/off", {}).then(abonelik).then(function (a) { if (a) return a.unsubscribe(); })
        .then(function () { return "Bildirimler bu telefonda kapalı."; });
    }
    return Notification.requestPermission().then(function (izin) {
      if (izin !== "granted") {
        secimler.forEach(function (s) { s.checked = false; });
        return "Telefonunuz bildirime izin vermiyor. Telefonun ayarlarından Apartio için bildirimleri açın.";
      }
      return navigator.serviceWorker.ready.then(function (k) {
        return k.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: form.dataset.anahtar });
      }).then(function (a) {
        var j = a.toJSON();
        return gonder("/push", { endpoint: j.endpoint, p256dh: j.keys.p256dh, auth: j.keys.auth, kinds: turler });
      }).then(function () { return "Kaydedildi."; });
    });
  }

  abonelik().then(function (a) { // izin telefondan geri alınmışsa açık görünmesin
    if (!a) secimler.forEach(function (s) { s.checked = false; });
  });
  form.addEventListener("change", function () {
    var onceki = secimler.map(function (s) { return s.defaultChecked; });
    form.inert = true;
    kaydet().then(function (yazi) {
      durum.textContent = yazi;
      secimler.forEach(function (s) { s.defaultChecked = s.checked; });
    }).catch(function () {
      durum.textContent = "Kaydedilemedi, biraz sonra yeniden deneyin.";
      secimler.forEach(function (s, i) { s.checked = onceki[i]; });
    }).then(function () { form.inert = false; });
  });
})();
