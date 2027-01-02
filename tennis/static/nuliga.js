(() => {
    // nuLiga nicht mit vielen Anfragen auf einmal belasten.
    const PAUSE = 3000;
    const FEHLER = 'Das hat nicht geklappt. Bitte die Seite neu laden.';
    const dialog = document.getElementById('editPlayerDialog');
    const formular = document.getElementById('editPlayerForm');
    const feld = document.getElementById('nuligaErgebnis');
    const suchen = document.getElementById('nuligaSuchen');
    const alle = document.getElementById('nuligaAlle');
    const stand = document.getElementById('nuligaStand');
    const gefunden = new Map();
    let laeuft = false;
    let uebernommen = 0;

    const zeilen = pid => [...document.querySelectorAll(`tr[data-player-id="${pid}"]`)];
    const offene = () => [...new Set([...document.querySelectorAll('[data-ungeprueft]')]
        .map(zelle => zelle.closest('tr').dataset.playerId))];

    function zaehle() {
        const anzahl = offene().length;
        document.getElementById('nuligaOffen').textContent = anzahl === 0 ? 'Alle Spieler sind geprüft.'
            : anzahl === 1 ? '1 Spieler ist noch nicht geprüft.' : `${anzahl} Spieler sind noch nicht geprüft.`;
        alle.hidden = anzahl === 0;
    }

    /** Fehlertext, sonst null. Passt alles, ist der Treffer gespeichert, sonst steht er in der Liste und in `gefunden`. */
    async function schlageNach(pid) {
        try {
            const antwort = await fetch(`/nuliga/${pid}`, {
                method: 'POST', body: new URLSearchParams({ csrf_token: formular.elements.csrf_token.value }), redirect: 'error' });
            if (antwort.status === 502) return await antwort.text();
            if (!antwort.ok) return FEHLER;
            const ergebnis = await antwort.json();
            gefunden.set(pid, ergebnis.treffer);
            for (const zeile of zeilen(pid)) {
                zeile.querySelector('[data-lk-zelle]').classList.remove('nur-desktop');
                zeile.querySelector('[data-nuliga-zeile]').innerHTML = ergebnis.zeile;
            }
            const sofort = zeilen(pid)[0]?.querySelector('[data-nuliga-sofort]');
            return sofort ? await uebernimm(sofort, pid) : null;
        } catch {
            return FEHLER;
        }
    }

    async function uebernimm(form, pid) {
        const meldung = form.dataset.nuligaSofort;
        const { lk, nuliga_id: nummer } = Object.fromEntries(new FormData(form));
        const fehler = await speichere(form, pid);
        if (fehler) {
            gefunden.delete(pid);
            return fehler;
        }
        uebernommen++;
        for (const zeile of zeilen(pid)) zeile.querySelector('[data-nuliga-zeile]').textContent = meldung;
        // Ein offener Dialog würde sonst beim Speichern die alte LK zurückschreiben.
        if (dialog.open && dialog.dataset.pid === pid) {
            formular.elements.lk.value = lk;
            if (nummer) formular.elements.nuliga_id.value = nummer;
            document.getElementById('editPlayerLkStand').textContent = 'Heute geprüft';
            feld.textContent = `${meldung}. Das ist schon gespeichert.`;
        }
        return null;
    }

    /** Speichert und tauscht nur die Zeilen des Spielers aus, damit die übrigen Treffer stehen bleiben. */
    async function speichere(form, pid) {
        let seite;
        try {
            const antwort = await fetch(form.action, { method: 'POST', body: new FormData(form) });
            if (!antwort.ok) return FEHLER;
            seite = new DOMParser().parseFromString(await antwort.text(), 'text/html');
        } catch {
            return FEHLER;
        }
        const fehler = seite.querySelector('.alert-error');
        if (fehler) return fehler.textContent.trim();
        const neu = seite.querySelectorAll(`tr[data-player-id="${pid}"]`);
        const alt = zeilen(pid);
        if (!neu.length || neu.length !== alt.length) return FEHLER;
        gefunden.delete(pid);
        alt.forEach((zeile, nr) => {
            const tabelle = zeile.closest('table');
            zeile.replaceWith(document.adoptNode(neu[nr]));
            beschriftungenSetzen(tabelle);
        });
        const teams = seite.querySelectorAll('.team-zeile td');
        document.querySelectorAll('.team-zeile td').forEach((td, nr) => { if (teams[nr]) td.textContent = teams[nr].textContent; });
        zaehle();
        if (!laeuft) stand.textContent = seite.querySelector('.alert-success')?.textContent.trim() || 'Gespeichert.';
        return null;
    }

    dialog.addEventListener('spieler', () => { feld.innerHTML = gefunden.get(dialog.dataset.pid) || ''; });

    suchen.addEventListener('click', async () => {
        const pid = dialog.dataset.pid;
        suchen.disabled = true;
        feld.textContent = 'Wird gesucht …';
        const fehler = await schlageNach(pid);
        suchen.disabled = false;
        if (dialog.dataset.pid !== pid) return;
        if (fehler) feld.textContent = fehler;
        else if (gefunden.has(pid)) feld.innerHTML = gefunden.get(pid);
    });

    feld.addEventListener('click', (e) => {
        const knopf = e.target.closest('[data-nuliga-eintragen]');
        if (!knopf) return;
        const treffer = knopf.closest('.nuliga-treffer');
        const verein = treffer.querySelector('[data-nuliga-verein]:checked');
        const name = treffer.querySelector('[data-nuliga-name]:checked');
        if (name) {
            formular.elements.first_name.value = name.dataset.vorname;
            formular.elements.last_name.value = name.dataset.nachname;
        }
        formular.elements.lk.value = knopf.dataset.lk;
        if (knopf.dataset.nummer) formular.elements.nuliga_id.value = knopf.dataset.nummer;
        if (verein) formular.elements.club_name.value = verein.dataset.nuligaVerein;
        formular.elements.lk_geprueft.checked = true;
        feld.textContent = 'Eingetragen. Bitte noch speichern.';
        formular.elements.lk.focus();
    });

    formular.addEventListener('submit', async (e) => {
        if (!gefunden.size && !laeuft) return;
        e.preventDefault();
        const knopf = formular.querySelector('[type=submit]');
        knopf.disabled = true;
        const fehler = await speichere(formular, dialog.dataset.pid);
        knopf.disabled = false;
        if (!fehler) return dialog.close();
        feld.textContent = fehler;
        feld.scrollIntoView({ block: 'center' });
    });

    document.addEventListener('submit', async (e) => {
        if (!e.target.matches('[data-nuliga-uebernehmen]')) return;
        e.preventDefault();
        const knopf = e.target.querySelector('button');
        const platz = e.target.closest('[data-nuliga-zeile]');
        knopf.disabled = true;
        const fehler = await speichere(e.target, e.target.closest('tr').dataset.playerId);
        if (fehler) platz.textContent = fehler;
    });

    document.addEventListener('click', (e) => {
        const knopf = e.target.closest('[data-nuliga-ansehen]');
        if (!knopf) return;
        knopf.closest('tr').querySelector('[data-aendern]').click();
        feld.scrollIntoView({ block: 'center' });
    });

    alle.addEventListener('click', async () => {
        const liste = offene().filter(pid => !gefunden.has(pid));
        alle.disabled = laeuft = true;
        uebernommen = 0;
        let fehler = null;
        for (const [nr, pid] of liste.entries()) {
            if (nr) await new Promise(weiter => setTimeout(weiter, PAUSE));
            stand.textContent = `${nr + 1} von ${liste.length} …`;
            if (gefunden.has(pid) || !offene().includes(pid)) continue;
            fehler = await schlageNach(pid);
            if (fehler) {
                stand.textContent = `Abgebrochen bei ${nr + 1} von ${liste.length}. ${fehler}`;
                break;
            }
        }
        if (!fehler) stand.textContent = `Fertig. Übernommen: ${uebernommen}. Was du noch prüfen musst, steht in der Spalte LK.`;
        alle.disabled = laeuft = false;
    });

    zaehle();
})();
