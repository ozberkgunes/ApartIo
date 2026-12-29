// Kullanıcı formu: yalnız seçili role ait alanlar görünür ve gönderilir (kullanıcı ekleme ve düzenleme penceresi).
(() => {
  const goster = () => {
    const rol = document.getElementById('roleSelect');
    if (!rol) return;
    rol.form.querySelectorAll('[data-rol]').forEach((k) => {
      const acik = k.dataset.rol === rol.value;
      k.hidden = !acik;
      k.querySelectorAll('input, select').forEach((g) => { g.disabled = !acik; });
    });
  };
  document.addEventListener('change', (e) => { if (e.target.id === 'roleSelect') goster(); });
  document.addEventListener('pencere:doldu', goster);
})();
