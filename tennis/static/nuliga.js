(() => {
    // nuLiga nicht mit vielen Anfragen auf einmal belasten.
    const PAUSE = 3000;
    const alle = document.getElementById('alle-nachschlagen');
    const stand = document.getElementById('alle-stand');

    async function sende(form) {
        const ergebnis = form.closest('[data-spieler]').querySelector('[data-ergebnis]');
        const knopf = form.querySelector('button');
        knopf.disabled = true;
        let ok = false;
        try {
            const antwort = await fetch(form.action, { method: 'POST', body: new FormData(form), redirect: 'error' });
            const text = await antwort.text();
            ok = antwort.ok;
            if (ok) ergebnis.innerHTML = text;
            else ergebnis.textContent = antwort.status === 502 ? text : 'Das hat nicht geklappt. Bitte die Seite neu laden.';
        } catch {
            ergebnis.textContent = 'Das hat nicht geklappt. Bitte die Seite neu laden.';
        }
        knopf.disabled = false;
        return ok;
    }

    document.addEventListener('submit', async (e) => {
        const form = e.target;
        if (!form.matches('[data-suche], [data-uebernehmen]')) return;
        e.preventDefault();
        const karte = form.closest('[data-spieler]');
        if (await sende(form) && form.matches('[data-uebernehmen]')) karte.dataset.fertig = '1';
    });

    alle?.addEventListener('click', async () => {
        alle.disabled = true;
        const karten = [...document.querySelectorAll('#ungeprueft [data-spieler]')]
            .filter(k => !k.dataset.fertig && !k.dataset.gesucht);
        for (const [nr, karte] of karten.entries()) {
            if (nr) await new Promise(weiter => setTimeout(weiter, PAUSE));
            stand.textContent = `${nr + 1} von ${karten.length} …`;
            if (!await sende(karte.querySelector('[data-suche]'))) {
                stand.textContent = `Abgebrochen bei ${nr + 1} von ${karten.length}. Noch einmal drücken macht dort weiter.`;
                alle.disabled = false;
                return;
            }
            karte.dataset.gesucht = '1';
        }
        stand.textContent = 'Fertig. Bitte die Treffer durchsehen und übernehmen.';
    });
})();
