# Kurzfassung eines Grype-Berichts (JSON) als Markdown.
def rang: {"Critical":0,"High":1,"Medium":2,"Low":3,"Negligible":4,"Unknown":5}[.] // 5;
def deutsch: {"Critical":"Kritisch","High":"Hoch","Medium":"Mittel","Low":"Niedrig","Negligible":"Unerheblich"}[.] // "Unbekannt";

[.matches[] | {
  id: .vulnerability.id, stufe: .vulnerability.severity, paket: .artifact.name, version: .artifact.version,
  behoben: (if .vulnerability.fix.state == "fixed" then .vulnerability.fix.versions | join(", ") else null end)
}] | unique as $funde
| ($funde | map(select(.behoben)) | sort_by([(.stufe | rang), .paket, .id])) as $behebbar
| "### Bekannte Sicherheitslücken\n",
  (if $funde == [] then "Keine gefunden."
   else
     "| Stufe | Gefunden | Davon mit Update |\n|---|---|---|",
     ($funde | group_by(.stufe | rang)[]
       | "| \(.[0].stufe | deutsch) | \(length) | \(map(select(.behoben)) | length) |"),
     (if $behebbar == [] then "\nFür keine davon gibt es ein Update."
      else
        "\n<details><summary>Mit verfügbarem Update</summary>\n",
        "| Stufe | Paket | Installiert | Behoben in | Lücke |\n|---|---|---|---|---|",
        ($behebbar[] | "| \(.stufe | deutsch) | \(.paket) | \(.version) | \(.behoben) | \(.id) |"),
        "\n</details>"
      end)
   end)
