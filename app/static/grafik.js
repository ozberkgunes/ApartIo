// Chart.js'in ortak ayarları ve renkleri (Chart.js'ten sonra, grafiklerden önce yüklenir).
// Renkler iki temanın kart zemininde (#1b2b46, #ffffff) renk körlüğü ve kontrast için denetlendi; sıraları değiştirilmemeli.
var RENK = {
  gelir: "#199e70", gider: "#d95926",
  bekliyor: "#d95926", kismi: "#3987e5", odendi: "#199e70",
  kategori: ["#3987e5", "#d95926", "#199e70", "#c98500", "#d55181", "#008300", "#9085e9", "#e66767"]
};
(function () {
  function tema(yazi, izgara, kart) {
    Chart.defaults.color = yazi;
    Chart.defaults.borderColor = izgara;
    Chart.defaults.elements.arc.borderColor = kart;
  }
  function ayarla() {
    if (document.documentElement.dataset.bsTheme === "dark") tema("#b9c5d9", "#31435f", "#1b2b46");
    else tema("#4c5c75", "#dbe3ed", "#ffffff");
  }
  ayarla();
  addEventListener("temadegisti", function () { // tema.js; yazdırırken de tetiklenir
    ayarla();
    Object.values(Chart.instances).forEach(function (g) { g.update("none"); });
  });
  Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
  Chart.defaults.elements.bar.borderRadius = 4;
  Chart.defaults.elements.arc.borderWidth = 2;
  Chart.overrides.doughnut.aspectRatio = 1.35; // yanındaki sütun grafikle aynı boyda
  Chart.defaults.datasets.bar.maxBarThickness = 28;
})();
