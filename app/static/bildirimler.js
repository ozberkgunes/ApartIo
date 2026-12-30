// Zil: okunmamış sayısı ve sayfadan ayrılmadan açılan bildirim penceresi.
(function () {
  var zil = document.getElementById("zil"), rozet = document.getElementById("notifBadge");
  var pencere = document.getElementById("bildirimler"), liste = pencere.querySelector(".bildirim-liste");
  var tumu = pencere.querySelector("[data-tumu]");

  function rozetYaz(n) {
    [rozet, document.querySelector("[data-rozet]")].forEach(function (r) { // zil ve telefondaki "Diğer"
      r.textContent = n > 99 ? "99+" : n;
      r.classList.toggle("d-none", !n);
    });
  }
  function durum(yazi) {
    liste.innerHTML = '<p class="text-muted text-center m-0 p-4" role="status"></p>';
    liste.firstChild.textContent = yazi;
  }
  function yukle(adres, secenek) {
    tumu.disabled = true;
    return fetch(adres, secenek).then(function (r) {
      if (r.redirected) { location.reload(); return; } // oturum bitmiş: giriş sayfasına düşer
      if (!r.ok) throw new Error(r.status);
      return r.text().then(function (html) {
        liste.innerHTML = html;
        tumu.disabled = liste.firstElementChild.dataset.okunmamis === "0";
      });
    });
  }

  zil.addEventListener("click", function () {
    var sag = document.documentElement.clientWidth - zil.getBoundingClientRect().right;
    pencere.style.setProperty("--sag", Math.max(12, sag) + "px");
    durum("Yükleniyor…");
    pencere.showModal();
    yukle("/notifications").catch(function () { durum("Bildirimler yüklenemedi. Kapatıp tekrar açın."); });
  });
  tumu.addEventListener("click", function () {
    yukle("/notifications/read-all", { method: "POST" }).then(function () { rozetYaz(0); })
      .catch(function () { tumu.disabled = false; });
  });
  pencere.addEventListener("click", function (e) { // dışına ya da kapat düğmesine tıklama
    if (e.target === pencere || e.target.closest("[data-kapat]")) pencere.close();
  });
  addEventListener("pageshow", function (e) { if (e.persisted) pencere.close(); });

  fetch("/notifications/unread-count")
    .then(function (r) { return r.json(); })
    .then(function (d) { rozetYaz(d.count); })
    .catch(function () {});
})();
