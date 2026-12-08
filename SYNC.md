# Synchronisation Lernzettel → Webseite

Quelle: Claude Doc „AP2 FISI Lernzettel“ (https://claude.ai/artifact/McPFk9hF6RzB3GMrNd3HJ1,
doc id `a6e78511-1154-4308-9854-00a32abcfe0a`, Tab `6a780ab0-3833`).
Die Seite ist eine vollständige Kopie: neue Abschnitte kommen dazu, gelöschte verschwinden.

## Ablauf (Claude-Sitzung mit Docs-Connector)

1. `Claude_Docs.export` des Tabs zweimal:
   - `format: "html"` → Text und Struktur (`lz.html`)
   - `format: "docx", pictures: "fit"` → gerenderte Diagramme und Bilder in Dokumentreihenfolge (`lz.docx`)
   Beide kommen als JSON mit `data.bytes_b64`. Dekodieren (gibt `rev` aus):
   `python3 -I scripts/decode_export.py RESULT.json /tmp/lz.html` (bzw. `/tmp/lz.docx`)
2. Ist `rev` gleich `.last-rev` → nichts zu tun.
3. Kurz: `scripts/sync.sh HTML_RESULT.json DOCX_RESULT.json` erledigt 2–5 in einem Schritt.
   Einzeln: Bauen und verschlüsseln:
   ```bash
   python3 -I scripts/build.py /tmp/lz.html /tmp/lz.docx /tmp/plain.html
   scripts/encrypt.sh /tmp/plain.html /mnt/project-files/github-site/.site-password
   echo <rev> > .last-rev
   ```
   `build.py` bricht ab, wenn die Zahl der Bilder in HTML und DOCX nicht passt (dann nichts veröffentlichen).
4. Kontrolle: in `index.html` darf kein Klartext stehen (`grep -c "Lernzettel</h1>" index.html` → 0).
5. Commit `Sync Lernzettel rev <rev>` und Push auf `main`. GitHub Pages veröffentlicht automatisch.

Das Passwort liegt nur im privaten Projektordner (`/mnt/project-files/github-site/.site-password`), nie im Repository.

## Kategorien

Die Themen werden auf der Seite nach `scripts/categories.json` gruppiert (Kategorie → Unterthemen, nummeriert 1.1, 1.2 …).
Ein neues Thema landet automatisch in der ersten passenden Kategorie (Muster im Titel). Passt keine, erscheint es unter „Weitere Themen“: dann ein Muster in `categories.json` ergänzen.

## Bilder-Cache (blobcache)

Der DOCX-Export hat eine Größengrenze und lässt Bilder darüber weg. Deshalb:

- `scripts/cache_blobs.py` speichert jedes Bild aus dem DOCX unter seiner Blob-ID in
  `/mnt/project-files/github-site/blobcache/` (läuft in `sync.sh` automatisch).
- Eigene Folien: nach dem Upload die PNGs als `<blob-id>.png` in den Cache kopieren.
- `build.py` nimmt ein Bild zuerst aus dem Cache, sonst aus dem DOCX (Zuordnung über Alt-Text/Bildunterschrift).
- Der Cache liegt nie im Repo (die Bilder sind nur verschlüsselt im index.html).
