// Schlägt beim Tippen bekannte Vereine vor. Andere Namen bleiben erlaubt.
(function () {
    const HOECHSTENS = 5;

    const woerter = (text) => text.toLowerCase().normalize('NFC')
        .replace(/ß/g, 'ss').replace(/ä/g, 'ae').replace(/ö/g, 'oe').replace(/ü/g, 'ue')
        .normalize('NFD').replace(/[\u0300-\u036f]/g, '')
        .split(/[^a-z0-9]+/).filter(Boolean);

    const vereine = JSON.parse(document.getElementById('vereine').textContent)
        .map((v) => ({ ...v, woerter: woerter(v.name + ' ' + v.ort) }));

    const passende = (text) => {
        const gesucht = woerter(text);
        if (gesucht.join('').length < 2 || vereine.some((v) => v.name === text.trim())) return [];
        return vereine
            .map((v) => {
                const treffer = gesucht.filter((g) => v.woerter.some((w) => w.startsWith(g)));
                // „TC 77 Musterdorf“ soll „TC Musterdorf“ finden, „TC“ allein reicht dafür nicht.
                const passt = treffer.length === gesucht.length || treffer.some((g) => g.length >= 4);
                return { v, anzahl: passt ? treffer.length : 0 };
            })
            .filter((t) => t.anzahl)
            .sort((a, b) => b.anzahl - a.anzahl)
            .slice(0, HOECHSTENS)
            .map((t) => t.v);
    };

    document.querySelectorAll('input[data-verein]').forEach((feld) => {
        const liste = document.createElement('div');
        liste.className = 'verein-treffer';
        liste.setAttribute('aria-live', 'polite');
        feld.after(liste);

        const zeigen = () => liste.replaceChildren(...passende(feld.value).map((v) => {
            const knopf = document.createElement('button');
            knopf.type = 'button';
            knopf.className = 'secondary';
            knopf.textContent = v.ort && !v.name.includes(v.ort) ? `${v.name} (${v.ort})` : v.name;
            // Sonst verliert das Feld den Fokus, und die Liste ist vor dem Antippen weg.
            knopf.addEventListener('pointerdown', (e) => e.preventDefault());
            knopf.addEventListener('mousedown', (e) => e.preventDefault());
            knopf.addEventListener('click', () => {
                feld.value = v.name;
                feld.dispatchEvent(new Event('input', { bubbles: true }));
                feld.focus();
            });
            return knopf;
        }));

        feld.addEventListener('input', zeigen);
        feld.addEventListener('focusout', (e) => { if (!liste.contains(e.relatedTarget)) liste.replaceChildren(); });
        liste.addEventListener('focusout', (e) => {
            if (e.relatedTarget && e.relatedTarget !== feld && !liste.contains(e.relatedTarget)) liste.replaceChildren();
        });
    });
})();
