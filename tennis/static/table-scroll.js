// Aufbereitung der Tabellen für schmale Bildschirme.
//
// Drei Dinge passieren hier:
//  1. Jede <table> bekommt einen scrollbaren Wrapper, damit breite Tabellen
//     horizontal scrollbar sind statt abgeschnitten zu werden. thead und tbody
//     bleiben dabei eine einzige Tabelle, die Spaltenbreiten zwischen Kopf und
//     Körper also synchron — nur der Wrapper scrollt.
//  2. Tabellen mit `class="karten-tabelle"` bekommen aus ihrem <thead> je Zelle ein
//     `data-label`, aus dem das CSS am Handy die Beschriftung der Kartenzeile baut.
//     Automatisch statt von Hand, damit auch nur bedingt gerenderte Spalten
//     ({% if zeige_plaetze %} und dergleichen) die richtige Beschriftung tragen.
//  3. Zellen, die nur aus Zahlen, Datum oder Uhrzeit bestehen, bekommen `.nowrap`.
//     Seit Umbruch der Normalfall ist, liefe "14.08. 19:00" sonst über zwei Zeilen.
//     Das ist bewusst eine Heuristik: fällt JS aus, brechen Zahlen um — unschön,
//     aber nichts läuft über.

// Reine Zahlen-, Datums-, Uhrzeit- und Satzergebnistexte ("6:4 / 7:5", "14.08. 19:00").
var NUR_ZAHLEN = /^[\s\d.:,\/–—-]+$/;

function beschriftungenSetzen(tabelle) {
    var kopfzeilen = tabelle.querySelectorAll('thead tr');
    if (!kopfzeilen.length) return;
    var kopf = kopfzeilen[kopfzeilen.length - 1].querySelectorAll('th, td');
    if (!kopf.length) return;
    var titel = Array.prototype.map.call(kopf, function (th) {
        return th.textContent.trim();
    });
    tabelle.querySelectorAll('tbody tr').forEach(function (zeile) {
        Array.prototype.forEach.call(zeile.children, function (zelle, i) {
            // Handgesetztes data-label hat Vorrang.
            if (!zelle.hasAttribute('data-label') && i < titel.length) {
                zelle.setAttribute('data-label', titel[i]);
            }
        });
    });
}

function zahlenzellenSchuetzen(tabelle) {
    tabelle.querySelectorAll('td, th').forEach(function (zelle) {
        if (zelle.className) return;                 // hat schon eine Absicht
        if (zelle.children.length) return;           // enthält Markup, kein reiner Wert
        var text = zelle.textContent.trim();
        if (text && text.length < 24 && NUR_ZAHLEN.test(text)) {
            zelle.classList.add('nowrap');
        }
    });
}

document.addEventListener('DOMContentLoaded', function () {
    document.querySelectorAll('table').forEach(function (table) {
        if (table.classList.contains('karten-tabelle')) {
            beschriftungenSetzen(table);
        }
        zahlenzellenSchuetzen(table);

        if (table.parentElement && table.parentElement.classList.contains('table-scroll-wrapper')) {
            return;
        }
        var wrapper = document.createElement('div');
        wrapper.className = 'table-scroll-wrapper';
        table.parentNode.insertBefore(wrapper, table);
        wrapper.appendChild(table);
    });
});

// Planungskästen stehen über den Spielen; am Handy müsste man sonst jedes Mal daran vorbei.
document.addEventListener('DOMContentLoaded', function () {
    if (!window.matchMedia('(max-width: 768px)').matches) return;
    document.querySelectorAll('details[data-handy-zu]').forEach(function (d) { d.open = false; });
});

// Ein Sprungziel in einem zugeklappten Kasten wäre sonst nicht zu sehen.
document.addEventListener('DOMContentLoaded', function () {
    var ziel = location.hash && document.getElementById(location.hash.slice(1));
    var kasten = ziel && ziel.closest('details:not([open])');
    if (!kasten) return;
    kasten.open = true;
    ziel.scrollIntoView();
});
