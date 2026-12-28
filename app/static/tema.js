// Gece / gündüz modu. <head> içinde, stillerden önce yüklenir ki sayfa yanlış temayla açılıp göz kırpmasın.
// Seçim bu tarayıcıda saklanır; hiç seçilmediyse cihazın ayarı izlenir. Kâğıda hep açık tema basılır.
(function () {
  var kok = document.documentElement, ANAHTAR = "apartio-tema";
  var cihaz = matchMedia("(prefers-color-scheme: dark)");
  function kayitli() { try { return localStorage.getItem(ANAHTAR); } catch (e) { return null; } }
  function secili() { return kayitli() || (cihaz.matches ? "dark" : "light"); }
  function uygula(tema) {
    kok.dataset.bsTheme = tema;
    document.querySelectorAll("[data-tema-dugmesi]").forEach(function (d) {
      d.title = tema === "dark" ? "Gündüz moduna geç" : "Gece moduna geç";
      d.setAttribute("aria-label", d.title);
    });
    dispatchEvent(new Event("temadegisti"));
  }
  uygula(secili());
  document.addEventListener("DOMContentLoaded", function () { uygula(secili()); });
  document.addEventListener("click", function (e) {
    if (!e.target.closest("[data-tema-dugmesi]")) return;
    var yeni = kok.dataset.bsTheme === "dark" ? "light" : "dark";
    try { localStorage.setItem(ANAHTAR, yeni); } catch (hata) { /* saklanamazsa yalnız bu sayfada geçerli */ }
    uygula(yeni);
  });
  cihaz.addEventListener("change", function () { uygula(secili()); });
  addEventListener("storage", function (e) { if (e.key === ANAHTAR) uygula(secili()); }); // diğer sekmeler
  addEventListener("beforeprint", function () { uygula("light"); });
  addEventListener("afterprint", function () { uygula(secili()); });
})();
