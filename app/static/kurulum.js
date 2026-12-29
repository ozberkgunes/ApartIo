// Kurulum sihirbazı: bilgiler tarayıcıda toplanır, "Siteyi kur" ile tek seferde gönderilir.
(function () {
  var $ = function (id) { return document.getElementById(id); };
  var HAZIR = JSON.parse($("hazirTipler").textContent), TASLAK = "apartio-kurulum", SON = 4;
  var bugun = new Date(), iki = function (n) { return String(n).padStart(2, "0"); };
  var ay = bugun.getFullYear() + "-" + iki(bugun.getMonth() + 1);
  var aySonu = function (d) { var p = d.split("-"); return d + "-" + iki(new Date(+p[0], +p[1], 0).getDate()); };
  var yeniBlok = function (i) {
    return { name: (i < 26 ? String.fromCharCode(65 + i) : i + 1) + " Blok", floors: 5, per: 4, first: 1, start: 1, type: null, special: {} };
  };
  var d = { step: 0, max: 0, name: "", address: "", blocks: [yeniBlok(0)], types: ["2+1", "3+1"], amounts: {}, dues: false, period: ay, due: aySonu(ay), generate: false };
  var blok = 0, firca = null, gonderiliyor = false;
  try { var t = JSON.parse(sessionStorage.getItem(TASLAK)); if (t && t.blocks && t.blocks.length) d = t; } catch (e) { /* bozuk taslak */ }

  function el(ad, ozellik, cocuklar) {
    var e = document.createElement(ad);
    Object.keys(ozellik || {}).forEach(function (k) {
      if (k in e) e[k] = ozellik[k]; else e.setAttribute(k, ozellik[k]);
    });
    [].concat(cocuklar || []).forEach(function (c) { e.append(c); });
    return e;
  }
  function sakla() { try { sessionStorage.setItem(TASLAK, JSON.stringify(d)); } catch (e) { /* gizli pencere */ } }
  function tipi(b) { return d.types.indexOf(b.type) >= 0 ? b.type : d.types[0]; }

  // Bloğun daireleri, alttan üste. type null: o yerde daire yok; numara sayılmaz.
  function daireler(b) {
    var liste = [], no = b.first;
    for (var k = 0; k < b.floors; k++) for (var i = 0; i < b.per; i++) {
      var yer = k + "-" + i, tip = yer in b.special ? b.special[yer] : tipi(b);
      if (tip !== null && d.types.indexOf(tip) < 0) tip = tipi(b);
      liste.push({ yer: yer, kat: k, floor: b.start + k, type: tip, number: tip === null ? "" : String(no++) });
    }
    return liste;
  }
  function dolu(b) { return daireler(b).filter(function (x) { return x.type !== null; }); }
  function sayim() {
    var s = {};
    d.blocks.forEach(function (b) { dolu(b).forEach(function (x) { s[x.type] = (s[x.type] || 0) + 1; }); });
    return s;
  }
  function toplam() { return d.blocks.reduce(function (n, b) { return n + dolu(b).length; }, 0); }
  function tutar(yazi) { // sunucudaki parse_dues ile aynı kural
    var s = String(yazi || "").replace(/[\s₺]/g, "");
    if (!s) return null;
    if (/^[1-9]\d{0,2}(\.\d{3})+(,\d{1,2})?$/.test(s)) s = s.replace(/\./g, "");
    else if (!/^\d+([.,]\d{1,2})?$/.test(s)) return NaN;
    return parseFloat(s.replace(",", "."));
  }
  var tl = function (n) { return n.toLocaleString("tr-TR", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + " ₺"; };

  // ---- Çizim ----
  function bina(b, buyuk) {
    var kutu = el("div", { className: "bina" + (buyuk ? " buyuk" : "") });
    var govde = el("div", { className: "bina-govde" });
    var hepsi = daireler(b);
    for (var k = b.floors - 1; k >= 0; k--) {
      var kat = el("div", { className: "bina-kat" });
      if (buyuk) kat.append(el("span", { className: "bina-katno", textContent: b.start + k === 0 ? "Z" : b.start + k, title: "Kat " + (b.start + k) }));
      hepsi.filter(function (x) { return x.kat === k; }).forEach(function (x) {
        if (!buyuk) { kat.append(el("i", { className: x.type === null ? "yok" : "" })); return; }
        var renk = x.type === null ? "yok" : "t" + (d.types.indexOf(x.type) % 6);
        kat.append(el("button", { type: "button", className: "pencere " + renk, "data-yer": x.yer,
          "aria-label": x.type === null ? "Daire yok, kat " + x.floor : "No " + x.number + ", kat " + x.floor + ", " + x.type },
          x.type === null ? [] : [el("b", { textContent: x.number }), el("small", { textContent: x.type })]));
      });
      govde.append(kat);
    }
    kutu.append(govde, el("div", { className: "bina-kapi" }), el("div", { className: "bina-ad", textContent: b.name || "—" }));
    return kutu;
  }
  function sahne() {
    var odak = document.activeElement && document.activeElement.dataset.yer;
    var secim = d.step === 2, alan = $("binalar"), kay = alan.scrollLeft;
    $("fircalar").hidden = !secim;
    alan.classList.toggle("tek", secim);
    alan.replaceChildren.apply(alan, secim ? [bina(d.blocks[blok], true)] : d.blocks.map(function (b) { return bina(b, false); }));
    alan.scrollLeft = kay;
    if (odak && secim) { var p = alan.querySelector('[data-yer="' + odak + '"]'); if (p) p.focus(); }
    $("toplam").textContent = d.step < 2 && d.max < 2 ? "" : d.blocks.length + " blok, " + toplam() + " daire";
  }

  // ---- Bölümler ----
  function bloklariCiz() {
    $("blokSayisi").value = d.blocks.length;
    $("blokAdlari").replaceChildren.apply($("blokAdlari"), d.blocks.map(function (b, i) {
      return el("label", { className: "form-label" }, [(i + 1) + ". blok", el("input", { className: "form-control", value: b.name, maxLength: 120, autocomplete: "off",
        oninput: function () { b.name = this.value; sakla(); sahne(); } })]);
    }));
  }
  function tipleriCiz() {
    var hepsi = HAZIR.concat(d.types.filter(function (t) { return HAZIR.indexOf(t) < 0; }));
    $("tipSecim").replaceChildren.apply($("tipSecim"), hepsi.map(function (t) {
      return el("label", { className: "tip" }, [el("input", { type: "checkbox", checked: d.types.indexOf(t) >= 0, onchange: function () {
        if (this.checked) d.types.push(t);
        else if (d.types.length > 1) d.types.splice(d.types.indexOf(t), 1);
        else { this.checked = true; hata("En az bir daire tipi seçili olmalı."); return; }
        hata(""); daireleriCiz(false);
      } }), el("span", { textContent: t })]);
    }));
  }
  function daireleriCiz(tipler) {
    if (tipler !== false) tipleriCiz();
    blok = Math.min(blok, d.blocks.length - 1);
    var b = d.blocks[blok];
    $("blokSekmeleri").hidden = $("hepsineUygula").hidden = d.blocks.length < 2;
    $("blokSekmeleri").replaceChildren.apply($("blokSekmeleri"), d.blocks.map(function (x, i) {
      return el("button", { type: "button", className: "btn btn-sm " + (i === blok ? "btn-secondary" : "btn-outline-secondary"), textContent: x.name || i + 1, "aria-pressed": String(i === blok),
        onclick: function () { blok = i; daireleriCiz(false); $("blokSekmeleri").children[i].focus(); } });
    }));
    document.querySelectorAll("[data-olcu]").forEach(function (g) { g.value = b[g.dataset.olcu]; });
    $("blokTipi").replaceChildren.apply($("blokTipi"), d.types.map(function (t) { return el("option", { value: t, textContent: t, selected: t === tipi(b) }); }));
    if (firca !== "" && d.types.indexOf(firca) < 0) firca = d.types[1] || d.types[0];
    $("fircaSecim").replaceChildren.apply($("fircaSecim"), d.types.concat("").map(function (t, i) {
      return el("label", { className: "tip " + (t ? "t" + (i % 6) : "yok") }, [el("input", { type: "radio", name: "firca", checked: t === firca, onchange: function () { firca = t; } }), el("span", { textContent: t || "Daire yok" })]);
    }));
    sakla(); sahne();
  }
  function aidatCiz() {
    var s = sayim();
    $("tipAidatlari").replaceChildren.apply($("tipAidatlari"), d.types.filter(function (t) { return s[t]; }).map(function (t) {
      return el("label", { className: "aidat-satir" }, [el("span", {}, [el("b", { textContent: t }), " " + s[t] + " daire"]),
        el("span", { className: "input-group" }, [el("input", { className: "form-control text-end", inputMode: "decimal", value: d.amounts[t] || "", placeholder: "1.500", autocomplete: "off", "aria-label": t + " aidatı",
          oninput: function () { d.amounts[t] = this.value; sakla(); } }), el("span", { className: "input-group-text", textContent: "₺" })])]);
    }));
    $("aidatTanimla").checked = d.dues; $("aidatDonemi").hidden = !d.dues; $("donem").value = d.period; $("sonOdeme").value = d.due;
  }
  function ozetCiz() {
    var s = sayim(), satirlar = [["Site", d.name.trim() + (d.address.trim() ? ", " + d.address.trim() : "")]], aylik = 0, borclu = 0;
    d.blocks.forEach(function (b) { satirlar.push([b.name.trim(), b.floors + " kat, " + dolu(b).length + " daire"]); });
    d.types.filter(function (t) { return s[t]; }).forEach(function (t) {
      var n = tutar(d.amounts[t]);
      if (n) { aylik += n * s[t]; borclu += s[t]; }
      satirlar.push([t, s[t] + " daire, " + (n === null ? "aidat belirlenmedi" : n === 0 ? "aidat ödemez" : "ayda " + tl(n))]);
    });
    if (aylik) satirlar.push(["Aylık toplam", tl(aylik)]);
    satirlar.push(["İlk aidat", d.dues ? d.period + ", son ödeme " + d.due.split("-").reverse().join(".") : "Tanımlanmayacak"]);
    $("ozet").replaceChildren.apply($("ozet"), satirlar.map(function (x) { return el("div", {}, [el("dt", { textContent: x[0] }), el("dd", { textContent: x[1] })]); }));
    $("borcSecimi").hidden = !d.dues || !borclu;
    if (!borclu) d.generate = false;
    $("borcYazi").textContent = borclu + " daireye " + d.period + " borcunu şimdi yaz (toplam " + tl(aylik) + ")";
    $("borcOlustur").checked = d.generate;
  }

  // ---- Denetim ve adımlar ----
  function hata(mesaj) {
    $("kurulumHata").textContent = mesaj; $("kurulumHata").hidden = !mesaj;
    if (mesaj) $("kurulumHata").focus();
  }
  function denetle(adim) {
    if (adim === 0 && !d.name.trim()) return "Site adını yazın.";
    if (adim === 1) {
      var adlar = d.blocks.map(function (b) { return b.name.trim().toLocaleLowerCase("tr"); });
      if (adlar.some(function (a) { return !a; })) return "Her bloğa bir ad verin.";
      if (new Set(adlar).size < adlar.length) return "İki bloğun adı aynı olamaz.";
    }
    if (adim === 2) {
      var bos = d.blocks.find(function (b) { return !dolu(b).length; });
      if (bos) return bos.name + ": en az bir daire olmalı.";
      if (toplam() > 3000) return "Toplam en çok 3000 daire olabilir.";
      var cok = d.blocks.find(function (b) { return dolu(b).length > 500; });
      if (cok) return cok.name + ": bir blokta en çok 500 daire olabilir.";
    }
    if (adim === 3) {
      var s = sayim(), kotu = d.types.find(function (t) { return s[t] && isNaN(tutar(d.amounts[t]) === null ? 0 : tutar(d.amounts[t])); });
      if (kotu) return kotu + ": tutar anlaşılamadı. Örnek: 1.500 ya da 1500,50";
      var eksik = d.dues && d.types.find(function (t) { return s[t] && tutar(d.amounts[t]) === null; });
      if (eksik) return eksik + " için aidat tutarı yazın. Aidat ödemiyorsa 0 yazın.";
      if (d.dues && (!d.period || !d.due)) return "Dönemi ve son ödeme tarihini seçin.";
    }
    return "";
  }
  function goster(adim, mesaj, odaklan) {
    d.step = adim; d.max = Math.max(d.max, adim); sakla();
    document.querySelectorAll("[data-bolum]").forEach(function (b) { b.hidden = +b.dataset.bolum !== adim; });
    document.querySelectorAll("[data-adim]").forEach(function (b) {
      var n = +b.dataset.adim; b.disabled = n > d.max; b.classList.toggle("yanik", n <= adim);
      if (n === adim) b.setAttribute("aria-current", "step"); else b.removeAttribute("aria-current");
    });
    $("geri").hidden = adim === 0; $("ileri").textContent = adim === SON ? "Siteyi kur" : "İleri";
    [function () { $("siteAdi").value = d.name; $("siteAdres").value = d.address; }, bloklariCiz, daireleriCiz, aidatCiz, ozetCiz][adim]();
    sahne(); hata(mesaj || "");
    if (!mesaj && odaklan) { var ilk = document.querySelector('[data-bolum="' + adim + '"] :is(input, select)'); if (ilk && adim < 2) ilk.focus(); scrollTo(0, 0); }
  }
  function git(hedef) { // ileri giderken aradaki her adım denetlenir
    for (var i = d.step; i < hedef; i++) { var m = denetle(i); if (m) { goster(i, m); return; } }
    goster(hedef, "", true);
  }

  $("siteAdi").oninput = function () { d.name = this.value; sakla(); };
  $("siteAdres").oninput = function () { d.address = this.value; sakla(); };
  $("blokSayisi").onchange = function () {
    var n = Math.max(1, Math.min(50, parseInt(this.value, 10) || 1));
    while (d.blocks.length < n) d.blocks.push(yeniBlok(d.blocks.length));
    d.blocks.length = n; bloklariCiz(); sakla(); sahne();
  };
  document.querySelectorAll("[data-olcu]").forEach(function (g) {
    g.oninput = function () {
      var n = parseInt(g.value, 10); if (isNaN(n) || n < +g.min || n > +g.max) return;
      d.blocks[blok][g.dataset.olcu] = n; sakla(); sahne();
    };
    g.onchange = function () { g.value = d.blocks[blok][g.dataset.olcu]; }; // sınır dışı yazılan geri alınır
  });
  $("blokTipi").onchange = function () { d.blocks[blok].type = this.value; sakla(); sahne(); };
  $("binalar").onclick = function (e) {
    var p = e.target.closest("[data-yer]"); if (!p) return;
    var b = d.blocks[blok], yer = p.dataset.yer, yeni = firca === "" ? null : firca;
    if (yer in b.special && b.special[yer] === yeni) delete b.special[yer]; // ikinci tıklama geri alır
    else b.special[yer] = yeni;
    p.focus(); sakla(); sahne();
  };
  $("hepsineUygula").onclick = function () {
    var k = d.blocks[blok];
    d.blocks = d.blocks.map(function (b) { return Object.assign(JSON.parse(JSON.stringify(k)), { name: b.name, type: tipi(k) }); });
    sakla(); $("toplam").textContent = "Bütün bloklara uygulandı: " + toplam() + " daire";
  };
  function ozelTip() {
    var t = $("ozelTip").value.trim().replace(/\s+/g, " "); if (!t) return;
    if (d.types.indexOf(t) < 0) d.types.push(t);
    $("ozelTip").value = ""; daireleriCiz(); $("ozelTip").focus();
  }
  $("ozelTipEkle").onclick = ozelTip;
  $("ozelTip").onkeydown = function (e) { if (e.key === "Enter") { e.preventDefault(); e.stopPropagation(); ozelTip(); } };
  $("aidatTanimla").onchange = function () { d.dues = this.checked; $("aidatDonemi").hidden = !d.dues; sakla(); };
  $("donem").onchange = function () { d.period = this.value; if (d.period) { d.due = aySonu(d.period); $("sonOdeme").value = d.due; } sakla(); };
  $("sonOdeme").onchange = function () { d.due = this.value; sakla(); };
  $("borcOlustur").onchange = function () { d.generate = this.checked; sakla(); };
  $("geri").onclick = function () { goster(d.step - 1, "", true); };
  $("ileri").onclick = function () { if (d.step < SON) git(d.step + 1); else kur(); };
  $("adimlar").onclick = function (e) { var b = e.target.closest("[data-adim]"); if (b) git(+b.dataset.adim); };
  $("kurulum").onkeydown = function (e) {
    if (e.key === "Enter" && e.target.matches('input:not([type="checkbox"], [type="radio"])')) { e.preventDefault(); e.target.dispatchEvent(new Event("change")); $("ileri").click(); }
  };

  function kur() {
    for (var i = 0; i < SON; i++) { var m = denetle(i); if (m) { goster(i, m); return; } }
    if (gonderiliyor) return;
    gonderiliyor = true; $("ileri").disabled = true; hata("");
    var s = sayim();
    var veri = {
      site: { name: d.name, address: d.address },
      types: d.types.map(function (t) { return { name: t, amount: s[t] ? d.amounts[t] || "" : "" }; }),
      blocks: d.blocks.map(function (b) { return { name: b.name, flats: dolu(b).map(function (x) { return { floor: x.floor, number: x.number, type: x.type }; }) }; }),
      dues: d.dues ? { period: d.period, due_date: d.due, generate: d.generate } : null
    };
    fetch("/setup", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(veri) })
      .then(function (r) {
        if (r.redirected) throw new Error("Oturumunuz kapanmış. Yeni sekmede giriş yapıp tekrar deneyin; girdikleriniz duruyor.");
        return r.json().catch(function () { throw new Error("Kaydedilemedi. Birazdan tekrar deneyin."); });
      })
      .then(function (y) {
        if (!y.redirect) { bitti(); goster(y.step === undefined ? SON : y.step, y.error || "Kaydedilemedi."); return; }
        sessionStorage.removeItem(TASLAK);
        document.querySelector(".kurulum").classList.add("kuruldu"); // bütün ışıklar yanar
        setTimeout(function () { location.href = y.redirect; }, matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 1100);
      })
      .catch(function (e) { bitti(); hata(e instanceof TypeError ? "Sunucuya ulaşılamadı. Bağlantınızı kontrol edip tekrar deneyin." : e.message); });
  }
  function bitti() { gonderiliyor = false; $("ileri").disabled = false; }

  goster(Math.min(d.step, SON));
})();
