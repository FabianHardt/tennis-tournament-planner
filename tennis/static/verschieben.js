(() => {
  const formular = document.querySelector('.vs-formular');
  if (!formular) return;
  const tag = document.getElementById('vs-tag');
  tag.addEventListener('change', () => {
    document.getElementById('vs-ab').value = tag.selectedOptions[0].dataset.erster;
  });
  document.getElementById('vs-frei').addEventListener('input', () => {
    formular.querySelector('[name="minuten"][value="frei"]').checked = true;
  });
  const zeige = () => formular.querySelectorAll('.vs-angabe').forEach(angabe => {
    angabe.hidden = angabe.dataset.art !== formular.elements.art.value;
  });
  formular.querySelectorAll('[name="art"]').forEach(wahl => wahl.addEventListener('change', zeige));
  zeige();
})();
