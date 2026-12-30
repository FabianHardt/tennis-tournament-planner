document.querySelectorAll('.passwort-zeile').forEach(zeile => {
  const feld = zeile.querySelector('input');
  const knopf = zeile.querySelector('button');
  const zeige = sichtbar => {
    feld.type = sichtbar ? 'text' : 'password';
    knopf.textContent = sichtbar ? 'Verbergen' : 'Anzeigen';
    knopf.setAttribute('aria-label', sichtbar ? 'Passwort verbergen' : 'Passwort anzeigen');
  };
  knopf.hidden = false;
  knopf.addEventListener('click', () => zeige(feld.type === 'password'));
  // Sichtbare Felder merkt sich der Browser sonst als Eingabevorschlag.
  feld.form.addEventListener('submit', () => zeige(false));
});
