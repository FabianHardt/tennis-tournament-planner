// Vollbild für Tafel und Auslosung: Knopf, Taste F, und Bedienung nur bei Mausbewegung.
(function () {
  'use strict';
  const wrap = document.getElementById('anzeigetafel-wrap');
  const knopf = document.getElementById('atz-fullscreen');
  let ruhe = null;

  function wechsle() {
    if (!document.fullscreenElement) {
      wrap.requestFullscreen().catch(function () {});
      document.body.classList.add('atz-fullscreen');
    } else {
      document.exitFullscreen().catch(function () {});
      document.body.classList.remove('atz-fullscreen');
    }
  }

  knopf.addEventListener('click', wechsle);
  document.addEventListener('keydown', function (e) {
    if (e.key === 'f' || e.key === 'F') wechsle();
  });
  document.addEventListener('fullscreenchange', function () {
    if (!document.fullscreenElement) document.body.classList.remove('atz-fullscreen');
    knopf.textContent = document.fullscreenElement ? 'Beenden' : 'Vollbild';
  });
  wrap.addEventListener('mousemove', function () {
    wrap.classList.add('atz-bedienen');
    clearTimeout(ruhe);
    ruhe = setTimeout(function () { wrap.classList.remove('atz-bedienen'); }, 3000);
  });
})();
