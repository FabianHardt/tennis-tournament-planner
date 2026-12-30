// Ergebniseingabe in Listen: Endrunde, Schweizer System, Freizeit.

document.addEventListener('change', function (e) {
    if (!e.target.matches('.ergebnis-tabelle select[name^="result_type_"]')) return;
    var zeile = e.target.closest('tr');
    var kampflos = e.target.value !== 'normal';
    zeile.classList.toggle('kampflos', kampflos);
    if (kampflos) {
        zeile.querySelectorAll('.satz-eingabe').forEach(function (feld) { feld.value = ''; });
    }
});

// Antippen markiert den alten Wert, damit eine Korrektur ihn ersetzt statt anzuhängen.
document.addEventListener('focusin', function (e) {
    if (e.target.matches('.satz-eingabe')) e.target.select();
});

document.addEventListener('DOMContentLoaded', function () {
    document.querySelectorAll('.ergebnis-tabelle').forEach(function (tabelle) {
        var gespielt = tabelle.querySelectorAll('tr.gespielt').length;
        if (!gespielt || gespielt === tabelle.querySelectorAll('tbody tr').length) return;
        var knopf = document.createElement('button');
        knopf.type = 'button';
        knopf.className = 'gespielte-zeigen';
        function setzen(nurOffene) {
            tabelle.classList.toggle('nur-offene', nurOffene);
            knopf.setAttribute('aria-expanded', String(!nurOffene));
            knopf.textContent = 'Gespielte Spiele ' + (nurOffene ? 'anzeigen' : 'ausblenden')
                + ' (' + gespielt + ')';
        }
        knopf.addEventListener('click', function () {
            setzen(!tabelle.classList.contains('nur-offene'));
        });
        setzen(true);
        var rahmen = tabelle.closest('.table-scroll-wrapper') || tabelle;
        rahmen.parentNode.insertBefore(knopf, rahmen);
    });
});

// Enter löst sonst den ersten Knopf im Formular aus, im Schweizer System "Zeitplan setzen".
document.addEventListener('keydown', function (e) {
    if (e.key !== 'Enter' || !e.target.matches('.satz-eingabe') || !e.target.form) return;
    var speichern = e.target.form.querySelector('.speicherleiste button[type="submit"]');
    if (!speichern) return;
    e.preventDefault();
    speichern.click();
});

// Unvollständige Ergebnisse gar nicht erst abschicken – nach dem Absenden wären die
// getippten Zahlen weg. Dieselbe Regel prüft der Server (wertung/ergebnisse.py).
function fehlendesFeld(bereich) {
    var typ = bereich.querySelector('select[name^="result_type"]');
    if (typ && typ.value !== 'normal') return null;
    var felder = Array.prototype.slice.call(bereich.querySelectorAll('.satz-eingabe'));
    if (felder.every(function (f) { return f.value === f.defaultValue; })) return null;
    var letztes = -1;
    felder.forEach(function (f, i) { if (f.value !== '') letztes = i; });
    // Bis zum Ende des letzten begonnenen Satzes muss jedes Feld gefüllt sein.
    return felder.slice(0, letztes < 0 ? 0 : letztes - letztes % 2 + 2)
        .find(function (f) { return f.value === ''; }) || null;
}

// Nur wenn in der Konfiguration kein Unentschieden erlaubt ist.
function gleichstand(bereich) {
    if (!document.body.hasAttribute('data-ohne-unentschieden')) return null;
    var typ = bereich.querySelector('select[name^="result_type"]');
    if (typ && typ.value !== 'normal') return null;
    var felder = Array.prototype.slice.call(bereich.querySelectorAll('.satz-eingabe'));
    if (felder.every(function (f) { return f.value === f.defaultValue; })) return null;
    var links = 0, rechts = 0, letztes = null;
    for (var i = 0; i + 1 < felder.length; i += 2) {
        if (felder[i].value === '' || felder[i + 1].value === '') continue;
        var a = Number(felder[i].value), b = Number(felder[i + 1].value);
        letztes = felder[i + 1];
        if (a === b) {
            return { feld: letztes, text: 'Unentschieden ist nicht erlaubt: Satz ' + (i / 2 + 1)
                + ' steht ' + a + ':' + b + '. Bei einem Abbruch bitte „Aufgabe“ wählen.' };
        }
        if (a > b) links++; else rechts++;
    }
    if (!letztes || links !== rechts) return null;
    return { feld: letztes, text: 'Unentschieden ist nicht erlaubt: Nach Sätzen steht es '
        + links + ':' + rechts + '. Bitte auch den entscheidenden Satz eintragen.' };
}

function meldungenLoeschen(formular) {
    formular.querySelectorAll('.satz-eingabe').forEach(function (f) { f.setCustomValidity(''); });
}

document.addEventListener('input', function (e) {
    if (e.target.matches('.satz-eingabe') && e.target.form) meldungenLoeschen(e.target.form);
});

// Vor dem Klick: eine stehen gebliebene Meldung würde auch "Ergebnis entfernen" sperren.
document.addEventListener('click', function (e) {
    var knopf = e.target.closest('button[type="submit"]');
    if (knopf && knopf.form) meldungenLoeschen(knopf.form);
}, true);

document.addEventListener('submit', function (e) {
    var zeilen = e.target.querySelectorAll('.ergebnis-tabelle tbody tr');
    var bereiche = zeilen.length ? Array.prototype.slice.call(zeilen)
        : e.target.matches('.spiel-formular') ? [e.target] : [];
    for (var i = 0; i < bereiche.length; i++) {
        var feld = fehlendesFeld(bereiche[i]);
        var fehler = feld ? { feld: feld, text: 'Ergebnis unvollständig: Bitte beide Zahlen eintragen.' }
            : gleichstand(bereiche[i]);
        if (!fehler) continue;
        feld = fehler.feld;
        e.preventDefault();
        var tabelle = feld.closest('.ergebnis-tabelle');
        if (!feld.offsetParent && tabelle) tabelle.classList.remove('nur-offene');
        feld.setCustomValidity(fehler.text);
        feld.reportValidity();
        return;
    }
});

// Safari am iPhone: Nach dem Schließen der Tastatur ist die haftende Speicherleiste zu
// sehen, reagiert aber mitunter erst nach dem nächsten Scrollen auf den Finger.
document.addEventListener('focusout', function (e) {
    if (!e.target.matches('.satz-eingabe')) return;
    setTimeout(function () {
        if (document.activeElement && document.activeElement.matches('.satz-eingabe')) return;
        window.scrollBy(0, 1);
        window.scrollBy(0, -1);
    }, 400);
});
