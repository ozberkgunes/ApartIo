// Hızlı sakin girişi: Excel'den blok yapıştırma, Enter ile alt satıra geçme, kaydedilmemiş veri uyarısı.
(function () {
  var form = document.getElementById("hizli");
  if (!form) return;
  var satirlar = Array.from(form.querySelectorAll("tbody tr")).map(function (tr) {
    return Array.from(tr.querySelectorAll("td > input:not([type=hidden])")); // malik, tel, kiracı, tel
  });
  var sayac = document.getElementById("sayac"), degisti = false;

  function yeri(kutu) {
    for (var s = 0; s < satirlar.length; s++) {
      var k = satirlar[s].indexOf(kutu);
      if (k > -1) return [s, k];
    }
    return null;
  }

  // Excel panosu: sütunlar sekme, satırlar satır sonu; içinde satır sonu olan hücre tırnaklıdır.
  function coz(metin) {
    var sonuc = [[""]], tirnak = false;
    metin = metin.replace(/\r\n?/g, "\n").replace(/\n$/, "");
    for (var i = 0; i < metin.length; i++) {
      var c = metin[i], satir = sonuc[sonuc.length - 1], son = satir.length - 1;
      if (c === '"' && (tirnak || satir[son] === "")) {
        if (tirnak && metin[i + 1] === '"') { satir[son] += '"'; i++; } else tirnak = !tirnak;
      } else if (!tirnak && c === "\t") satir.push("");
      else if (!tirnak && c === "\n") sonuc.push([""]);
      else satir[son] += c === "\n" ? " " : c;
    }
    return sonuc;
  }

  function say() {
    var n = form.querySelectorAll('input[name^="name-"]');
    n = Array.from(n).filter(function (k) { return k.value.trim(); }).length;
    sayac.textContent = n ? n + " yeni kayıt" : "";
  }

  form.addEventListener("paste", function (e) {
    var bas = yeri(e.target), metin = e.clipboardData.getData("text/plain");
    if (!bas || !/[\t\n]/.test(metin.replace(/\r?\n$/, ""))) return; // tek hücre: normal yapıştırma
    e.preventDefault();
    var atlanan = 0;
    coz(metin).forEach(function (hucreler, s) {
      hucreler.forEach(function (deger, k) {
        deger = deger.trim();
        var kutu = (satirlar[bas[0] + s] || [])[bas[1] + k];
        if (kutu && !kutu.readOnly) kutu.value = deger;
        else if (deger && !(kutu && kutu.value === deger)) atlanan++;
      });
    });
    degisti = true;
    say();
    if (atlanan) sayac.textContent += (sayac.textContent ? " · " : "") + atlanan + " hücre kilitli ya da tablo dışında, atlandı";
  });

  form.addEventListener("keydown", function (e) {
    if (e.key !== "Enter" || e.isComposing) return;
    var y = yeri(e.target);
    if (!y) return;
    e.preventDefault(); // yanlışlıkla göndermesin
    for (var s = y[0] + 1; s < satirlar.length; s++) {
      if (!satirlar[s][y[1]].readOnly) { satirlar[s][y[1]].focus(); return; }
    }
  });

  form.addEventListener("input", function (e) {
    degisti = true;
    // Ad değiştiyse önceki "aynı kişi mi" cevabı artık geçerli değil
    var cevap = /^name-/.test(e.target.name) && form.elements[e.target.name.replace("name-", "choice-")];
    if (cevap) cevap.value = "";
    say();
  });
  form.addEventListener("submit", function () { degisti = false; });
  addEventListener("beforeunload", function (e) { if (degisti) e.preventDefault(); });
  say();
  if (form.querySelector(".kutu-hata")) { degisti = true; form.querySelector(".kutu-hata select, .kutu-hata input").focus(); }
})();
