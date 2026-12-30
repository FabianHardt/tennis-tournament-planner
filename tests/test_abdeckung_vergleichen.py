import json

import pytest

from scripts import abdeckung_vergleichen


def _bericht(gesamt, **dateien):
    return {
        "totals": {"percent_covered": gesamt},
        "files": {f"tennis/{n}.py": {"summary": {"percent_covered": w}} for n, w in dateien.items()},
    }


@pytest.mark.parametrize("neu, bestanden", [(91.0, True), (90.0, True), (89.96, True), (89.9, False)])
def test_nur_eine_schlechtere_abdeckung_faellt_durch(neu, bestanden):
    assert abdeckung_vergleichen.vergleiche(_bericht(90.0), _bericht(neu))[0] is bestanden


def test_bericht_nennt_schlechtere_und_schwach_getestete_neue_dateien():
    basis = _bericht(90.0, gleich=80.0, schlechter=90.0)
    neu = _bericht(88.5, gleich=80.0, schlechter=85.0, neu_schwach=10.0, neu_gut=100.0)
    bericht = abdeckung_vergleichen.vergleiche(basis, neu)[1]
    assert "88,50 %" in bericht and "(-1,50 Punkte)" in bericht
    assert "| `tennis/schlechter.py` | 90,00 % | 85,00 % |" in bericht
    assert "| `tennis/neu_schwach.py` | neu | 10,00 % |" in bericht
    assert "gleich.py" not in bericht and "neu_gut.py" not in bericht


@pytest.mark.parametrize("neu, code", [(90.0, 0), (80.0, 1)])
def test_exit_code_und_zusammenfassung(tmp_path, monkeypatch, neu, code):
    pfade = []
    for name, wert in (("basis", 90.0), ("neu", neu)):
        pfad = tmp_path / f"{name}.json"
        pfad.write_text(json.dumps(_bericht(wert)), encoding="utf-8")
        pfade.append(str(pfad))
    zusammenfassung = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(zusammenfassung))
    assert abdeckung_vergleichen.main(pfade) == code
    assert "Testabdeckung" in zusammenfassung.read_text(encoding="utf-8")
