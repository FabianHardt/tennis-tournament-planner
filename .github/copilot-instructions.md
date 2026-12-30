# Projektrichtlinien
- Python-Code muss IMMER in der definierten venv ausgeführt werden.
- Nutzen Sie den Interpreter unter `./venv/bin/python` (Linux/macOS)
- Installieren Sie Pakete mit `pip` innerhalb der venv, nicht global.
- Importieren Sie niemals Bibliotheken, die nicht in `requirements.txt` stehen.
- Neue Features sollen immer in Form von Python Blueprints implementiert werden, damit die Codebasis modular und wartbar bleibt.
- Alle Änderungen müssen mit Tests abgedeckt werden, um die Stabilität der Anwendung zu gewährleisten.
- Verwenden Sie die `@app.route` Dekoratoren, um Routen zu definieren, und halten Sie sich an RESTful Prinzipien, wo es sinnvoll ist.
