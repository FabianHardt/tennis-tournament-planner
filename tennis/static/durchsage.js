setInterval(() => {
  if (document.visibilityState !== 'visible') return;
  const kasten = document.getElementById('durchsage');
  fetch(kasten.dataset.quelle, { cache: 'no-store' })
    .then(antwort => antwort.ok && !antwort.redirected ? antwort.text() : null)
    .then(html => {
      if (html === null) return;
      const neu = new DOMParser().parseFromString(html, 'text/html').body;
      // Unverändertes bleibt stehen, sonst liest der Screenreader es jede Minute vor.
      if (neu.textContent.trim() !== kasten.textContent.trim()) kasten.replaceChildren(...neu.childNodes);
    })
    .catch(() => { /* Netz weg: der alte Stand bleibt stehen */ });
}, 60000);
