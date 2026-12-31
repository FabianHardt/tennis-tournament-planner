"""Das Vereinslogo für die Urkunden, als PNG in den Einstellungen abgelegt."""
import base64
from io import BytesIO

from PIL import Image, ImageOps

from tennis.einstellungen import einstellung, setze_einstellung

SCHLUESSEL = "vereinslogo"
MAX_BYTES = 5 * 1024 * 1024
MAX_PIXEL = 40_000_000
KANTE = 600


def speichere_logo(datei):
    """Nimmt ein hochgeladenes PNG oder JPG; ValueError mit Meldung, wenn es nicht geht."""
    inhalt = datei.read(MAX_BYTES + 1)
    if len(inhalt) > MAX_BYTES:
        raise ValueError("Das Logo ist zu groß. Erlaubt sind höchstens 5 MB.")
    try:
        bild = Image.open(BytesIO(inhalt), formats=("PNG", "JPEG"))
        # Vor dem Entpacken prüfen: Eine kleine Datei kann ein riesiges Bild enthalten.
        if bild.width * bild.height > MAX_PIXEL:
            raise ValueError("Das Logo hat zu viele Bildpunkte. Bitte ein kleineres Bild wählen.")
        bild = ImageOps.exif_transpose(bild).convert("RGBA")
    except (OSError, SyntaxError, Image.DecompressionBombError):
        raise ValueError("Das Logo lässt sich nicht lesen. Bitte eine PNG- oder JPG-Datei wählen.") from None
    bild.thumbnail((KANTE, KANTE))
    ziel = BytesIO()
    # Neu aus den Bildpunkten, damit Angaben wie Ort oder Kamera nicht mitkommen.
    Image.frombytes("RGBA", bild.size, bild.tobytes()).save(ziel, "PNG", optimize=True)
    setze_einstellung(SCHLUESSEL, base64.b64encode(ziel.getvalue()).decode())


def entferne_logo():
    setze_einstellung(SCHLUESSEL, "")


def logo_base64():
    return einstellung(SCHLUESSEL)


def logo_png():
    """Die Bilddaten oder None, wenn keins hinterlegt ist."""
    return base64.b64decode(logo_base64()) or None
