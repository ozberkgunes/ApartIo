// Form arka planda gönderilir: giriş onaylanırsa apartmanın katları yanar, sonra panele geçilir;
// reddedilirse sunucunun mesajı formda gösterilir. JS yoksa form normal gönderilir.
(function () {
  var YANMA_SURESI = 1500; // son kat ~1,1 sn'de yanar (login.css), kalanı görülsün diye
  var sahne = document.querySelector(".sahne");
  var form = sahne.querySelector("form:not([data-duz])");
  if (!form) return; // süresi dolmuş davet ya da giriş yapmayan form
  var dugme = form.querySelector("button");
  var uyari = form.querySelector(".uyari");
  var dugmeYazisi = dugme.textContent;
  var sakin = matchMedia("(prefers-reduced-motion: reduce)").matches;

  function hataGoster(mesaj) {
    uyari.textContent = mesaj;
    uyari.hidden = false;
    dugme.disabled = false;
    (form.elements.password || dugme).focus();
  }

  form.addEventListener("submit", function (e) {
    e.preventDefault();
    dugme.disabled = true;
    uyari.hidden = true;
    fetch(form.action, { method: "POST", body: new FormData(form), credentials: "same-origin" })
      .then(function (r) {
        if (r.redirected) {
          dugme.textContent = "Giriş onaylandı";
          sahne.classList.add("yandi");
          scrollTo({ top: 0, behavior: sakin ? "auto" : "smooth" }); // telefonda bina görünsün
          setTimeout(function () { location.assign(r.url); }, sakin ? 500 : YANMA_SURESI);
          return;
        }
        return r.text().then(function (html) {
          var gelen = new DOMParser().parseFromString(html, "text/html").querySelector(".uyari");
          hataGoster((gelen && gelen.textContent) || "Giriş yapılamadı (HTTP " + r.status + "). Tekrar deneyin.");
        });
      })
      .catch(function () { hataGoster("Sunucuya ulaşılamadı. Uygulamanın çalıştığını kontrol edip tekrar deneyin."); });
  });

  // Tarayıcının geri tuşuyla dönülürse sahne başa alınır.
  addEventListener("pageshow", function (e) {
    if (!e.persisted) return;
    sahne.classList.remove("yandi");
    dugme.disabled = false;
    dugme.textContent = dugmeYazisi;
  });
})();
