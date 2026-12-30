// Ortak pencere: <a data-pencere href="…"> bağlantısının içeriğini sayfadan ayrılmadan açar.
// Penceredeki formlar da burada gönderilir. Sunucu pencere içeriğini X-Pencere başlığıyla işaretler (templating.py).
(() => {
  const kabuk = document.getElementById('pencere');
  if (!kabuk) return;
  const kutu = kabuk.querySelector('.modal-dialog');
  const icerik = kabuk.querySelector('.modal-content');
  const bekleme = icerik.innerHTML;
  const modal = bootstrap.Modal.getOrCreateInstance(kabuk);
  let sira = 0, degisti = false;

  const uyar = (yazi) => {
    const govde = icerik.querySelector('.modal-body');
    govde.querySelector('.pencere-uyari')?.remove();
    const kutucuk = document.createElement('div');
    kutucuk.className = 'alert alert-danger pencere-uyari';
    kutucuk.setAttribute('role', 'alert');
    kutucuk.textContent = yazi;
    govde.prepend(kutucuk);
    govde.scrollTop = 0;
  };

  const sonaKaydir = () => { // yazışma en yeni mesajdan açılır
    const son = icerik.querySelector('[data-sona]');
    if (son) son.scrollTop = son.scrollHeight;
  };
  kabuk.addEventListener('shown.bs.modal', sonaKaydir); // içerik, pencere görünmeden gelmiş olabilir

  const getir = async (adres, secenek = {}) => {
    const benim = ++sira;
    const yanit = await fetch(adres, { cache: 'no-store', ...secenek, headers: { 'X-Pencere': '1' } });
    const metin = await yanit.text();
    if (benim !== sira) return; // bu arada kapatılmış ya da başkası açılmış
    if (!yanit.ok) throw new Error(yanit.status);
    const hata = new URL(yanit.url).searchParams.get('err');
    if (hata) { uyar(hata); return false; } // form olduğu gibi kalır
    if (!yanit.headers.has('X-Pencere')) return location.assign(yanit.url); // liste ya da giriş sayfası
    icerik.innerHTML = metin;
    kutu.classList.toggle('modal-xl', !!icerik.querySelector('[data-genis]'));
    if (icerik.querySelector('[data-yenile]')) degisti = true;
    sonaKaydir();
    document.dispatchEvent(new Event('pencere:doldu'));
  };

  const ac = (adres) => {
    icerik.innerHTML = bekleme;
    modal.show();
    getir(adres).catch(() => uyar('Açılamadı. Pencereyi kapatıp yeniden deneyin.'));
  };

  document.addEventListener('click', (e) => {
    const bag = e.target.closest('a[data-pencere]');
    if (!bag || e.ctrlKey || e.metaKey || e.shiftKey) return;
    e.preventDefault();
    ac(bag.href);
  });

  kabuk.addEventListener('submit', async (e) => {
    e.preventDefault();
    const form = e.target;
    const dugme = form.querySelector('[type=submit]');
    const veri = new FormData(form);
    dugme.disabled = true;
    try {
      if (await getir(form.action, { method: 'POST', body: veri }) !== false) degisti = true;
    } catch {
      uyar('İşlem yapılamadı. Yeniden deneyin.');
    }
    dugme.disabled = false;
  });

  kabuk.addEventListener('hidden.bs.modal', () => {
    sira++;
    if (!degisti) return;
    const adres = new URL(location.href); // arkadaki liste yenilensin, eski mesaj tekrar çıkmasın
    ['msg', 'err'].forEach((ad) => adres.searchParams.delete(ad));
    location.replace(adres);
  });

  const adrestenAc = () => {
    const [, tur, no] = location.hash.match(/^#(talep|kullanici|mesaj)-(\d+)$/) || [];
    const adres = tur ? { talep: `/tickets/${no}`, kullanici: `/users/${no}/edit`, mesaj: `/messages/${no}` }[tur]
      : location.hash === '#yeni' && document.querySelector('a[data-pencere=yeni]')?.href;
    if (!adres) return;
    history.replaceState(null, '', location.pathname + location.search);
    ac(adres);
  };
  addEventListener('hashchange', adrestenAc);
  adrestenAc();
})();
