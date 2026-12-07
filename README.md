# AP2 FISI Lernzettel

Passwortgeschützte Webseite mit dem Lernzettel für die Abschlussprüfung Teil 2 (Fachinformatiker Systemintegration).

**Seite:** https://dan593926-eng.github.io/ap2-lernzettel/

Der Inhalt ist mit [StatiCrypt](https://github.com/robinmoisson/staticrypt) (AES-256) verschlüsselt. Ohne Passwort ist nur die Passwortabfrage sichtbar; die unverschlüsselte Fassung liegt nicht im Repository.

## Aufbau

| Datei | Zweck |
| --- | --- |
| `index.html` | die verschlüsselte Seite (wird von GitHub Pages ausgeliefert) |
| `scripts/build.py` | baut aus dem HTML- und DOCX-Export des Lernzettels eine einzelne HTML-Seite (Bilder eingebettet, Inhaltsverzeichnis, Suche) |
| `scripts/encrypt.sh` | verschlüsselt die Seite mit dem Passwort |
| `.staticrypt.json` | Salt (öffentlich unbedenklich; bleibt gleich, damit „Angemeldet bleiben“ nach Updates funktioniert) |
| `.last-rev` | Revision des Lernzettels, die zuletzt veröffentlicht wurde |
| `SYNC.md` | Ablauf der Synchronisation |
