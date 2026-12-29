// Yeni talep penceresi. En çok 2 fotoğraf. Seçilen fotoğraf gönderilmeden önce tarayıcıda küçültülür (kesin sıkıştırma sunucuda).
(() => {
  const alan = document.getElementById('fotoAlani');
  if (!alan) return;
  const pencere = document.getElementById('yeniTalep');
  const ac = () => {
    if (location.hash !== '#yeni') return;
    history.replaceState(null, '', location.pathname + location.search); // yenileyince tekrar açılmasın
    bootstrap.Modal.getOrCreateInstance(pencere).show();
  };
  addEventListener('hashchange', ac);
  ac();

  const EN_COK = 2, KENAR = 1280;
  const gonderilen = alan.querySelector('[name=photos]');
  const kamera = document.getElementById('fotoKamera');
  const liste = document.getElementById('fotoListe');
  const uyari = document.getElementById('fotoUyari');
  const dugmeler = alan.querySelectorAll('[data-ac]');
  const gonder = alan.closest('form').querySelector('[type=submit]');
  let secilen = [];

  const kucult = async (dosya) => {
    const url = URL.createObjectURL(dosya);
    try {
      const resim = new Image();
      resim.src = url;
      await resim.decode();
      const oran = Math.min(1, KENAR / Math.max(resim.naturalWidth, resim.naturalHeight));
      const tuval = document.createElement('canvas');
      tuval.width = Math.max(1, Math.round(resim.naturalWidth * oran));
      tuval.height = Math.max(1, Math.round(resim.naturalHeight * oran));
      const cizim = tuval.getContext('2d');
      cizim.fillStyle = '#fff';
      cizim.fillRect(0, 0, tuval.width, tuval.height);
      cizim.imageSmoothingQuality = 'high';
      cizim.drawImage(resim, 0, 0, tuval.width, tuval.height);
      const veri = await new Promise((tamam) => tuval.toBlob(tamam, 'image/jpeg', 0.88));
      if (!veri) throw new Error('bos');
      return new File([veri], 'foto.jpg', { type: 'image/jpeg' });
    } finally {
      URL.revokeObjectURL(url);
    }
  };

  const goster = () => {
    const paket = new DataTransfer();
    secilen.forEach((f) => paket.items.add(f.dosya));
    gonderilen.files = paket.files;
    liste.replaceChildren(...secilen.map((f, i) => {
      const kutu = document.createElement('div');
      kutu.className = 'foto-kutu';
      const resim = document.createElement('img');
      resim.src = f.url;
      resim.alt = `Eklenen fotoğraf ${i + 1}`;
      const sil = document.createElement('button');
      sil.type = 'button';
      sil.className = 'btn btn-sm btn-outline-danger';
      sil.textContent = 'Kaldır';
      sil.setAttribute('aria-label', `${i + 1}. fotoğrafı kaldır`);
      sil.onclick = () => {
        URL.revokeObjectURL(f.url);
        secilen = secilen.filter((x) => x !== f);
        uyari.textContent = '';
        goster();
      };
      kutu.append(resim, sil);
      return kutu;
    }));
    dugmeler.forEach((d) => { d.disabled = secilen.length >= EN_COK; });
  };

  const ekle = async (dosyalar) => {
    if (!dosyalar.length) return goster();
    uyari.textContent = 'Fotoğraf hazırlanıyor…';
    gonder.disabled = true;
    dugmeler.forEach((d) => { d.disabled = true; });
    const yer = EN_COK - secilen.length;
    let mesaj = dosyalar.length > yer ? `En çok ${EN_COK} fotoğraf eklenebilir.` : '';
    for (const dosya of dosyalar.slice(0, yer)) {
      try {
        const kucuk = await kucult(dosya);
        secilen.push({ dosya: kucuk, url: URL.createObjectURL(kucuk) });
      } catch {
        mesaj = 'Bu fotoğraf açılamadı. Başka bir fotoğraf deneyin.';
      }
    }
    gonder.disabled = false;
    uyari.textContent = mesaj;
    goster();
  };

  gonderilen.addEventListener('change', () => ekle([...gonderilen.files]));
  kamera.addEventListener('change', () => {
    const dosyalar = [...kamera.files];
    kamera.value = ''; // art arda iki çekimde de değişiklik algılansın
    ekle(dosyalar);
  });
  dugmeler.forEach((d) => d.addEventListener('click', () => document.getElementById(d.dataset.ac).click()));
})();
