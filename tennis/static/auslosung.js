// Zeigt eine gespeicherte Auslosung Team für Team. Der Stand steht in der Adresse und übersteht das Neuladen.
(function () {
  'use strict';
  const buehne = document.getElementById('los-buehne');
  const team = document.getElementById('los-team');
  const gruppe = document.getElementById('los-gruppe');
  const zaehler = document.getElementById('atz-counter');
  const weiter = document.getElementById('los-weiter');
  const zurueck = document.getElementById('los-zurueck');
  const vonVorn = document.getElementById('los-von-vorn');
  const automatik = document.getElementById('los-automatik');
  const tempo = document.getElementById('los-tempo');
  const raster = document.getElementById('los-gruppen');
  const lose = Array.from(document.querySelectorAll('.los-team'))
    .sort(function (a, b) { return a.dataset.nr - b.dataset.nr; });
  const ruhig = matchMedia('(prefers-reduced-motion: reduce)').matches;
  let gezogen = Math.min(Math.max(parseInt(location.hash.slice(1), 10) || 0, 0), lose.length);
  let aufdecken = null;
  let takt = null;

  function passeEin() {
    let groesse = 1;
    raster.style.removeProperty('--passend');
    while (groesse > 0.35 && (raster.scrollHeight > raster.clientHeight || raster.scrollWidth > raster.clientWidth)) {
      groesse -= 0.05;
      raster.style.setProperty('--passend', groesse.toFixed(2));
    }
  }

  function zeige(mitSpannung) {
    clearTimeout(aufdecken);
    aufdecken = null;
    const aktuell = lose[gezogen - 1];
    lose.forEach(function (los, i) {
      los.classList.toggle('gezogen', i < gezogen);
      los.classList.toggle('neu', los === aktuell);
    });
    if (!aktuell) {
      team.textContent = 'Gleich geht es los';
      gruppe.textContent = lose.length + ' Teams, ' + raster.children.length + ' Gruppen';
    } else {
      team.textContent = aktuell.dataset.name;
      gruppe.textContent = aktuell.dataset.gruppe;
    }
    buehne.classList.toggle('verdeckt', Boolean(mitSpannung && aktuell));
    if (mitSpannung && aktuell) {
      aktuell.classList.remove('gezogen', 'neu');
      gruppe.textContent = 'kommt in …';
      aufdecken = setTimeout(function () { zeige(false); }, 1200);
    }
    zaehler.textContent = gezogen + ' von ' + lose.length + ' gezogen';
    weiter.disabled = gezogen === lose.length;
    zurueck.disabled = vonVorn.disabled = gezogen === 0;
    history.replaceState(null, '', gezogen ? '#' + gezogen : location.pathname);
  }

  function ziehe() {
    if (aufdecken) { zeige(false); return; }
    if (gezogen === lose.length) return;
    gezogen += 1;
    zeige(!ruhig);
    if (gezogen === lose.length) halteAn();
  }

  function geheZu(nr) {
    halteAn();
    gezogen = Math.max(nr, 0);
    zeige(false);
  }

  function halteAn() {
    clearInterval(takt);
    takt = null;
    automatik.textContent = 'Von selbst ziehen';
  }

  function starte() {
    clearInterval(takt);
    takt = setInterval(ziehe, parseInt(tempo.value, 10));
    automatik.textContent = 'Anhalten';
  }

  function schalteAutomatik() {
    if (takt) { halteAn(); return; }
    if (gezogen === lose.length) return;
    starte();
    ziehe();
  }

  weiter.addEventListener('click', ziehe);
  zurueck.addEventListener('click', function () { geheZu(gezogen - 1); });
  vonVorn.addEventListener('click', function () { geheZu(0); });
  automatik.addEventListener('click', schalteAutomatik);
  tempo.addEventListener('change', function () { if (takt) starte(); });
  document.addEventListener('keydown', function (e) {
    if (e.target.closest('button, a, select')) {
      // Leertaste und Pfeile gehören dort dem Bedienelement.
      if (e.key === ' ' || e.target.tagName === 'SELECT') return;
    }
    if (e.key === 'ArrowRight') ziehe();
    if (e.key === 'ArrowLeft') geheZu(gezogen - 1);
    if (e.key === ' ') { e.preventDefault(); ziehe(); }
  });

  new ResizeObserver(passeEin).observe(raster);
  document.fonts.ready.then(passeEin);
  zeige(false);
})();
