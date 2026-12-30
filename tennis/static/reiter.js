document.querySelectorAll('[role="tablist"]').forEach(function (liste) {
    var reiter = Array.from(liste.querySelectorAll('[role="tab"]'));
    function waehle(gewaehlt) {
        reiter.forEach(function (r) {
            var an = r === gewaehlt;
            r.setAttribute('aria-selected', an);
            r.tabIndex = an ? 0 : -1;
            document.getElementById(r.getAttribute('aria-controls')).classList.toggle('active', an);
        });
    }
    reiter.forEach(function (r, i) {
        r.addEventListener('click', function () { waehle(r); });
        r.addEventListener('keydown', function (e) {
            var schritt = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
            if (!schritt) return;
            var ziel = reiter[(i + schritt + reiter.length) % reiter.length];
            waehle(ziel);
            ziel.focus();
        });
    });
    // Nach dem Speichern führt #spiel-… zu einem Spiel, das in einem anderen Reiter liegen kann.
    var ziel = location.hash && document.getElementById(location.hash.slice(1));
    var feld = ziel && ziel.closest('.reiter-feld');
    var passend = feld && reiter.find(function (r) { return r.getAttribute('aria-controls') === feld.id; });
    if (passend) { waehle(passend); ziel.scrollIntoView(); }
});
