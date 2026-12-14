# Signierte Plasma-Mobile-Testimages

Führe einmalig auf deinem Linux-Rechner im Checkout `bash ota/setup-plasma.sh` aus. Du brauchst GitHub CLI, GnuPG, OpenSSL und ein beschreibbares `/dev/shm`. Für GitHub genügt ein Fine-grained-Token für `LiohMoeller/Tuxphone` mit Lese- und Schreibzugriff auf «Secrets». Das Skript prüft die verschlüsselte Sicherung und lädt das Schlüsselbündel als `TUXPHONE_PLASMA_OTA_SIGNING_V1` hoch. Wenn das Secret bereits vorhanden ist, beendet es sich.

Die verschlüsselte Sicherung liegt unter `~/.config/tuxphone/plasma-sdm845-signing.tar.gpg` oder unter `$XDG_CONFIG_HOME/tuxphone/plasma-sdm845-signing.tar.gpg`. Sichere diese Datei offline und verwahre das Passwort getrennt. Workflow-Schreibrechte erlauben den Zugriff auf das Secret über einen Workflow. Prüfe Änderungen an Build- und Workflow-Dateien vor der Freigabe.

Der Workflow `preview.yml` erstellt für SDM845 ein Flash-Artefakt und separate OTA-Dateien. Vergleiche für die OTA-Dateien den Fingerabdruck von `public.gpg` mit dem bei der Schlüsselerstellung angezeigten Fingerabdruck. Prüfe anschliessend die Signatur von `SHA256SUMS` mit `gpgv --keyring "$PWD/public.gpg" SHA256SUMS.gpg SHA256SUMS` und dann die Dateien mit `sha256sum -c SHA256SUMS`. Die Flash-Anleitung steht in der [README](../README.md).

Der Release-Tag für OTA-Testdateien lautet `ota-plasma-sdm845`. Im Workflow kannst du die Veröffentlichung beim manuellen Start auswählen. Montags veröffentlicht der Workflow automatisch für alle drei Plattformen. Bei einem Push auf main ist dafür die Markierung `[ota-preview]` in der letzten Commit-Nachricht erforderlich. Die OTA-Veröffentlichung setzt erfolgreiche Telefon-Builds und den erfolgreichen QEMU-OTA-Test voraus.

Der OTA-Hardwaretest steht aus. Für den ersten Test brauchst du ein signiertes Flash-Image und ein neueres Release im selben Kanal. Öffne auf dem Telefon als angemeldeter Benutzer ein Terminal und prüfe mit `updatectl check`, ob das Update angeboten wird. Installiere das angebotene Systemupdate mit `updatectl update` und starte danach manuell neu. Prüfe die neue Version sowie Anmeldung, Apps und persönliche Daten.

## Offen

- Systemupdates in Discover integrieren, sobald der OTA-Ablauf mit `updatectl` auf dem OnePlus 6 bestätigt ist.

## Gemeinsamer Plasma-Build

Der Job phone baut SDM845, SDM670 und SC7280 als Matrix. SDM845 verwendet das bestehende Plasma-Schlüsselbündel, SDM670 und SC7280 verwenden ihre jeweiligen Plattformschlüssel aus TUXPHONE_SIGNING_V1. Die Hashes der öffentlichen Schlüssel in verify-platform.sh verhindern eine Verwechslung. Fehlende Schlüssel führen zum Abbruch.

Der gemeinsame Preview-Release enthält die getrennten Flash-Dateien für OnePlus 6 und Pixel 3a (sargo) sowie QEMU. Der historische Tag-Präfix oneplus6-preview bleibt für ältere Clients erhalten. Die Flash-Dateien für SC7280 sind ebenfalls im Preview-Release enthalten. Die OTA-Freigabe bleibt an den QEMU-OTA-Test und die bestehende Veröffentlichungseinstellung gebunden. Zielkanäle sind ota-plasma-sdm845, ota-plasma-sdm670 und ota-plasma-sc7280. Die alten ota-sdm* und ota-sc* werden nicht überschrieben.
