// Namen eintippen statt durch die Auswahlliste scrollen. Ohne JavaScript bleibt die
// Liste stehen, wie sie ist.
(function () {
    const HOECHSTENS = 8;

    const formen = (text) => {
        const klein = text.toLowerCase().replace(/ß/g, 'ss');
        const ohne = klein.normalize('NFD').replace(/[\u0300-\u036f]/g, '');
        const aus = klein.normalize('NFC').replace(/ä/g, 'ae').replace(/ö/g, 'oe').replace(/ü/g, 'ue');
        return [ohne, aus.normalize('NFD').replace(/[\u0300-\u036f]/g, '')];
    };

    document.querySelectorAll('form.namenssuche').forEach((form) => {
        const feld = form.querySelector('.namen-feld');
        const treffer = form.querySelector('.namen-treffer');
        const hinweis = form.querySelector('.namen-hinweis');
        const liste = form.querySelector('.namen-liste');
        const personen = Array.from(form.querySelectorAll('select option'))
            .filter((o) => o.value)
            .map((o) => ({ id: o.value, name: o.textContent.trim(), formen: formen(o.textContent) }));

        form.querySelector('.namen-eingabe').hidden = false;
        liste.open = false;
        liste.querySelector('summary').hidden = false;

        const passende = () => {
            const woerter = feld.value.trim().split(/\s+/).filter(Boolean).map(formen);
            if (!woerter.length) return [];
            return personen.filter((p) => woerter.every(
                (w) => w.some((f) => p.formen.some((n) => n.includes(f)))));
        };

        const zeigen = () => {
            const gefunden = passende();
            treffer.replaceChildren(...gefunden.slice(0, HOECHSTENS).map((p) => {
                const link = document.createElement('a');
                link.href = form.action.split('?')[0] + '?player_id=' + encodeURIComponent(p.id);
                link.textContent = p.name;
                const punkt = document.createElement('li');
                punkt.append(link);
                return punkt;
            }));
            if (!feld.value.trim()) hinweis.textContent = '';
            else if (!gefunden.length) hinweis.textContent = 'Keinen Namen gefunden. Vielleicht anders geschrieben?';
            else if (gefunden.length > HOECHSTENS) hinweis.textContent = 'Noch mehr Treffer – bitte weitertippen.';
            else hinweis.textContent = 'Bitte den eigenen Namen antippen.';
        };

        feld.addEventListener('input', zeigen);
        feld.addEventListener('keydown', (e) => {
            if (e.key !== 'Enter') return;
            e.preventDefault();
            const gefunden = passende();
            if (gefunden.length === 1) treffer.querySelector('a').click();
        });
        zeigen();
    });
})();
