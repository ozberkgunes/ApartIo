// Tanıtım turu (_tanitim.html): menüdeki ilgili yeri aydınlatıp kısaca anlatır. Bitince ya da
// atlanınca sunucuya bildirilir, bir daha gösterilmez.
(function () {
  var tur = document.getElementById("tanitim");
  if (!tur || !tur.showModal) return;
  var adimlar = Array.from(tur.querySelector("template").content.children);
  var isik = tur.querySelector(".tanitim-isik"), kart = tur.querySelector(".tanitim-kart");
  var pencereler = tur.querySelector(".tanitim-pencereler");
  var dugme = function (ad) { return tur.querySelector('[data-tur="' + ad + '"]'); };
  var sira = 0;

  adimlar.forEach(function () { pencereler.appendChild(document.createElement("i")); });

  // Hedeflerin ortak çerçevesi. Telefonda menü kapalıdır: menü düğmesi (alt menüde "Diğer") aydınlatılır.
  function hedefKutusu(secici) {
    if (!secici) return null;
    var gorunen = Array.from(document.querySelectorAll(secici)).filter(function (e) { return e.offsetParent; });
    if (!gorunen.length) gorunen = Array.from(document.querySelectorAll(".alt-menu button, .navbar-toggler")).filter(function (e) { return e.getClientRects().length; }).slice(-1);
    var k = gorunen.map(function (e) { return e.getBoundingClientRect(); });
    var enAz = function (y) { return Math.min.apply(null, k.map(function (r) { return r[y]; })); };
    var enCok = function (y) { return Math.max.apply(null, k.map(function (r) { return r[y]; })); };
    return { sol: enAz("left") - 6, ust: enAz("top") - 4, sag: enCok("right") + 6, alt: enCok("bottom") + 4 };
  }

  function yerlestir() {
    var h = hedefKutusu(adimlar[sira].dataset.hedef);
    isik.hidden = !h;
    tur.classList.toggle("ortada", !h);
    if (!h) { kart.style.left = kart.style.top = ""; return; }
    isik.style.left = h.sol + "px";
    isik.style.top = h.ust + "px";
    isik.style.width = h.sag - h.sol + "px";
    isik.style.height = h.alt - h.ust + "px";
    var enSag = document.documentElement.clientWidth - kart.offsetWidth - 16;
    kart.style.left = Math.max(16, Math.min(h.sol, enSag)) + "px";
    var sigar = h.alt + 14 + kart.offsetHeight <= innerHeight; // alt menüde kart yukarıda durur
    kart.style.top = (sigar ? h.alt + 14 : Math.max(16, h.ust - 14 - kart.offsetHeight)) + "px";
  }

  function goster(n) {
    sira = n;
    var a = adimlar[n];
    tur.querySelector("h5").textContent = a.dataset.baslik;
    tur.querySelector("p").textContent = a.textContent;
    Array.from(pencereler.children).forEach(function (p, i) { p.classList.toggle("yanik", i <= n); });
    dugme("geri").hidden = n === 0;
    dugme("atla").hidden = n === adimlar.length - 1;
    dugme("ileri").textContent = a.dataset.ileri || (n === adimlar.length - 1 ? "Bitir" : "İleri");
    yerlestir();
    dugme("ileri").focus();
  }

  dugme("ileri").addEventListener("click", function () { if (sira < adimlar.length - 1) goster(sira + 1); else tur.close(); });
  dugme("geri").addEventListener("click", function () { goster(sira - 1); });
  dugme("atla").addEventListener("click", function () { tur.close(); });
  tur.addEventListener("close", function () { // Esc de atlama sayılır
    fetch("/tour/seen", { method: "POST", keepalive: true }).catch(function () {});
    tur.remove();
  });
  addEventListener("resize", function () { if (tur.open) yerlestir(); });

  scrollTo(0, 0); // menü sayfanın başında
  tur.showModal();
  goster(0);
})();
