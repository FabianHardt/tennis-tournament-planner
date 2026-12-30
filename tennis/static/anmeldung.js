// Die Anmeldung Schritt für Schritt. Ohne JavaScript steht alles auf einer Seite.
(function () {
    const form = document.getElementById('anmeldung');
    const schritte = [...form.querySelectorAll('.an-schritt')];
    const LETZTER = schritte.length, PARTNER = 3;
    const schluessel = 'anmeldung-' + form.dataset.entwurf;
    const HALTBAR = 14 * 24 * 3600 * 1000;
    let aktuell = 1, partner = [];

    const feld = (nr, name) => form.elements[`p${nr}_${name}`];
    const text = (nr, name) => feld(nr, name).value.trim();
    const name = nr => `${text(nr, 'vorname')} ${text(nr, 'nachname')}`.trim();
    const konkurrenz = () => form.querySelector('[name=konkurrenz]:checked');
    const einzel = () => !!konkurrenz() && 'einzel' in konkurrenz().dataset;
    const personen = () => (einzel() ? [1] : [1, 2, 3]).filter(nr => nr === 1 || name(nr));

    // --- Entwurf: nichts geht verloren, wenn die Seite zwischendurch zugeht ---
    const werte = () => [...new FormData(form)].filter(([k]) => k !== 'csrf_token' && k !== 'trotzdem');
    const basis = JSON.stringify(werte());

    function merken() {
        const jetzt = werte();
        try {
            if (JSON.stringify(jetzt) === basis) localStorage.removeItem(schluessel);
            else localStorage.setItem(schluessel, JSON.stringify({ basis, werte: jetzt, schritt: aktuell, zeit: Date.now() }));
        } catch (e) { /* Speicher gesperrt */ }
    }

    function einsetzen(eintraege) {
        for (const el of form.elements) {
            if (!el.name || el.name === 'csrf_token' || el.name === 'trotzdem') continue;
            const passend = eintraege.filter(([k]) => k === el.name).map(([, w]) => w);
            if (el.type === 'radio' || el.type === 'checkbox') el.checked = passend.includes(el.value) && !el.disabled;
            else el.value = passend[0] || '';
        }
        if (name(3)) form.querySelector('.an-dritter').open = true;
    }

    function entwurf() {
        try {
            const e = JSON.parse(localStorage.getItem(schluessel));
            // Wurde die Anmeldung inzwischen woanders geändert, gilt der neue Stand.
            if (e && e.basis === basis && Date.now() - e.zeit < HALTBAR) return e;
            localStorage.removeItem(schluessel);
        } catch (e) { /* Speicher gesperrt oder unlesbar */ }
        return null;
    }

    // --- Schritte ---
    const nachbar = (von, richtung) => {
        const ziel = von + richtung;
        return ziel === PARTNER && einzel() ? ziel + richtung : ziel;
    };

    function anpassen() {
        document.getElementById('wieder-mit').hidden = !!name(2);
        form.classList.toggle('mixed', !!konkurrenz() && 'mixed' in konkurrenz().dataset);
        for (const nr of [1, 2, 3]) {
            form.querySelector(`[data-person="${nr}"] .an-leeren`).hidden = !name(nr);
            const tage = form.querySelector(`[data-tage="${nr}"]`);
            if (tage) {
                tage.hidden = !personen().includes(nr);
                tage.querySelector('legend').textContent = name(nr);
            }
        }
    }

    function zeigen(nr) {
        aktuell = nr;
        anpassen();
        schritte.forEach((s, i) => { s.hidden = i + 1 !== nr; });
        document.getElementById('zurueck').hidden = nr === 1;
        document.getElementById('weiter').hidden = nr === LETZTER;
        if (nr === LETZTER) zusammenfassen();
        merken();
        const s = schritte[nr - 1];
        const erstes = matchMedia('(pointer: fine)').matches && s.querySelector('input[type=text]');
        (erstes || s.querySelector('h2')).focus({ preventScroll: true });
        window.scrollTo(0, 0);
    }

    const gehe = nr => { if (location.hash !== '#' + nr) location.hash = nr; else zeigen(nr); };

    function vollstaendig(nr) {
        const namen = p => !!text(p, 'vorname') && !!text(p, 'nachname');
        const drei = !!text(3, 'vorname') || !!text(3, 'nachname');
        const ok = nr === 1 ? !!konkurrenz()
            : nr === 2 ? namen(1)
            : nr === PARTNER ? einzel() || (namen(2) && (!drei || namen(3)))
            : nr === LETZTER ? !form.elements.trotzdem || form.elements.trotzdem.checked : true;
        const hinweis = schritte[nr - 1].querySelector('.an-fehlt');
        if (hinweis) {
            hinweis.hidden = ok;
            if (!ok) hinweis.scrollIntoView({ block: 'center' });
        }
        return ok;
    }

    const weiter = () => { if (vollstaendig(aktuell)) gehe(nachbar(aktuell, 1)); };

    // --- Zusammenfassung zum Vorlesen ---
    function zusammenfassen() {
        const ziel = document.getElementById('zusammenfassung');
        ziel.textContent = '';
        const zeile = (inhalt, klasse) => {
            const p = document.createElement('p');
            p.textContent = inhalt;
            if (klasse) p.className = klasse;
            ziel.append(p);
        };
        zeile(konkurrenz() ? konkurrenz().dataset.name : 'Konkurrenz fehlt noch', 'an-titel');
        for (const nr of personen()) {
            zeile(name(nr), 'an-namen');
            zeile([text(nr, 'geburtsjahr') ? 'Jahrgang ' + text(nr, 'geburtsjahr') : 'Geburtsjahr fehlt noch',
                   text(nr, 'verein') || 'Verein fehlt noch',
                   text(nr, 'handy') || 'keine Handynummer'].join(', '));
            const tage = [...form.querySelectorAll(`[name=p${nr}_tage]:checked`)].map(t => t.dataset.name);
            if (feld(nr, 'loeschen').checked) zeile('Daten werden nach dem Turnier gelöscht');
            if (tage.length) zeile('Kann nicht am ' + tage.join(', '));
        }
        if (!einzel() && personen().length < 2) zeile('Sucht noch einen Partner', 'an-namen');
        if (form.elements.bemerkung.value.trim()) zeile('Bemerkung: ' + form.elements.bemerkung.value.trim());
    }

    // --- Bekannte Spieler ---
    function fuellen(nr, person) {
        for (const f of ['id', 'vorname', 'nachname', 'geburtsjahr', 'verein', 'handy']) feld(nr, f).value = person[f] || '';
        form.querySelectorAll(`[name=p${nr}_geschlecht]`).forEach(r => { r.checked = r.value === person.geschlecht; });
        form.querySelectorAll(`[name=p${nr}_tage]`).forEach(t => { t.checked = (person.tage || []).includes(t.value); });
        form.querySelectorAll(`[name=p${nr}_wahl]`).forEach(r => { r.closest('.hinweis').remove(); });
        form.querySelector(`[data-person="${nr}"] .an-vorschlaege`).textContent = '';
        feld(nr, 'loeschen').checked = !!person.loeschen;
        const frage = form.querySelector(`[data-person="${nr}"] .an-handy-frage`);
        frage.hidden = !person.id;
        frage.textContent = person.handy ? 'Stimmt die Handynummer noch?' : 'Es ist keine Handynummer gespeichert. Bitte nachfragen.';
        if (nr === 1) { partner = person.partner || []; wiederMit(); }
        anpassen();
        merken();
    }

    function wiederMit() {
        const liste = document.getElementById('wieder-mit');
        liste.textContent = '';
        for (const p of partner) {
            const knopf = document.createElement('button');
            knopf.type = 'button';
            knopf.textContent = `Wieder mit ${p.vorname} ${p.nachname}? (${p.kategorie})`;
            knopf.addEventListener('click', () => fuellen(2, p));
            liste.append(knopf);
        }
    }

    form.querySelectorAll('.an-person').forEach(kasten => {
        const nr = Number(kasten.dataset.person), liste = kasten.querySelector('.an-vorschlaege');
        let uhr, lauf = 0;
        const suchen = async () => {
            const dieser = ++lauf;
            let treffer = [];
            if (name(nr).length >= 2) {
                try {
                    const antwort = await fetch(form.dataset.suche + '?q=' + encodeURIComponent(name(nr)));
                    if (antwort.ok) treffer = await antwort.json();
                } catch (e) { /* ohne Netz eben ohne Vorschläge */ }
            }
            if (dieser !== lauf) return;
            const vergeben = [1, 2, 3].map(n => feld(n, 'id').value).filter(Boolean);
            liste.textContent = '';
            treffer.filter(p => !vergeben.includes(p.id)).forEach((p, i) => {
                if (!i) {
                    const titel = document.createElement('p');
                    titel.textContent = 'Schon bekannt? Dann antippen:';
                    liste.append(titel);
                }
                const knopf = document.createElement('button');
                knopf.type = 'button';
                knopf.className = 'secondary';
                knopf.textContent = [`${p.vorname} ${p.nachname}`, p.verein, p.geburtsjahr && 'Jahrgang ' + p.geburtsjahr,
                                     p.zuletzt && `zuletzt ${p.zuletzt} dabei`]
                    .filter(Boolean).join(', ');
                knopf.addEventListener('click', () => { lauf++; fuellen(nr, p); });
                liste.append(knopf);
            });
        };
        for (const f of ['vorname', 'nachname']) {
            feld(nr, f).addEventListener('input', () => { clearTimeout(uhr); uhr = setTimeout(suchen, 250); });
        }
        kasten.querySelector('.an-leeren').addEventListener('click', () => {
            lauf++;
            clearTimeout(uhr);
            fuellen(nr, {});
            feld(nr, 'vorname').focus();
        });
    });

    // --- Bedienung ---
    document.getElementById('weiter').addEventListener('click', weiter);
    document.getElementById('zurueck').addEventListener('click', () => gehe(nachbar(aktuell, -1)));
    const sucht = document.getElementById('sucht-partner');
    sucht.hidden = false;
    sucht.addEventListener('click', () => { fuellen(2, {}); fuellen(3, {}); gehe(PARTNER + 1); });
    form.addEventListener('input', () => { anpassen(); merken(); });
    form.addEventListener('submit', e => {
        if (aktuell !== LETZTER) { e.preventDefault(); weiter(); return; }
        const luecke = [1, 2, LETZTER].find(nr => !vollstaendig(nr));
        if (luecke) { e.preventDefault(); if (luecke !== aktuell) gehe(luecke); return; }
        merken();
        setTimeout(() => { form.querySelector('[type=submit]').disabled = true; });
    });
    window.addEventListener('pageshow', () => { form.querySelector('[type=submit]').disabled = false; });
    window.addEventListener('hashchange', () => {
        const nr = Number(location.hash.slice(1)) || 1;
        zeigen(Math.min(Math.max(nr, 1), LETZTER));
    });

    form.noValidate = true;
    form.classList.add('schrittweise');
    form.querySelector('.an-knoepfe').hidden = false;
    let start = Number(form.dataset.fehler) || 1;
    const alt = form.dataset.fehler ? null : entwurf();
    if (alt) {
        einsetzen(alt.werte);
        start = alt.schritt;
        const hinweis = document.getElementById('entwurf-hinweis');
        hinweis.hidden = false;
        document.getElementById('entwurf-weg').addEventListener('click', () => {
            einsetzen(JSON.parse(basis));
            hinweis.hidden = true;
            gehe(1);
        });
    }
    history.replaceState(null, '', '#' + start);
    zeigen(start);
})();
