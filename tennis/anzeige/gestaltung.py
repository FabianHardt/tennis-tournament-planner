"""QR-Code."""


def qr_svg(text, groesse=160, rand=2):
    """Ein QR-Code als eingebettetes SVG.

    Erzeugt mit ReportLab, das ohnehin für die PDF-Exporte dabei ist – ein
    zusätzliches QR-Paket wäre dafür nicht nötig. SVG statt PNG, weil der Code auf
    einem Beamer beliebig groß skaliert werden muss, ohne zu verpixeln, und weil er
    so ohne zusätzlichen Seitenaufruf direkt im HTML steht.

    `rand` ist die Ruhezone in Modulen: ohne sie finden viele Scanner den Code nicht.
    Vier Module schreibt die Norm vor, zwei genügen in der Praxis auf hellem Grund
    und lassen den Code größer wirken.
    """
    from reportlab.graphics.barcode import qr

    code = qr.QrCodeWidget(text).qr
    code.make()
    n = code.getModuleCount()
    gesamt = n + 2 * rand

    # Ein Pfad statt tausend Rechtecke: bei 29x29 Modulen sind das sonst über 400
    # Elemente, die der Browser einzeln zeichnet.
    teile = []
    for y in range(n):
        for x in range(n):
            if code.isDark(y, x):
                teile.append(f"M{x + rand} {y + rand}h1v1h-1z")

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {gesamt} {gesamt}" '
        f'width="{groesse}" height="{groesse}" role="img" '
        f'aria-label="QR-Code zu {text}" shape-rendering="crispEdges">'
        f'<rect width="{gesamt}" height="{gesamt}" fill="#fff"/>'
        f'<path d="{"".join(teile)}" fill="#000"/></svg>'
    )
