# Signierte Testimages

Einmalig auf einem vertrauenswürdigen Linux-Rechner als Projektinhaber im Checkout mit `bash ota/setup.sh` einrichten. Voraussetzungen sind GitHub CLI mit Adminzugriff auf das Repo, GnuPG, OpenSSL und ein beschreibbares /dev/shm. Das Skript erzeugt einen mkosi-Schlüssel und je Plattform einen OpenPGP-Schlüssel. Es prüft die verschlüsselte Sicherung, lädt das Bündel als GitHub Actions Secret TUXPHONE_SIGNING_V1 hoch und startet einen Build. Bestehende Secrets werden nicht überschrieben.

Die Sicherung liegt unter ~/.config/tuxphone/signing.tar.gpg oder entsprechend unter XDG_CONFIG_HOME. Offline sichern und das Passwort getrennt verwahren. Personen, die Workflows ändern und ausführen können, könnten das Secret auslesen. Schreibrechte begrenzen und Workflow-Änderungen prüfen.

Nur signierte Builds erhalten den plattformspezifischen Update-Kanal. Vor dem Flash-Test den Fingerabdruck von public.gpg mit dem bei der Einrichtung angezeigten Wert vergleichen, dann die Signatur von SHA256SUMS und die Prüfsummen überprüfen. Nur die dort aufgeführten Versionen verwenden.

Auf dem Gerät mit einem signierten Testimage zuerst `/usr/lib/systemd/systemd-sysupdate list` prüfen. Erst bei einem zweiten signierten Release derselben Plattform mit gesicherten Daten und Stromversorgung per `sudo /usr/lib/systemd/systemd-sysupdate update` testen. Nach erfolgreicher Installation manuell neu starten und Version, Apps und persönliche Daten kontrollieren. Noch kein bestätigter Hardwaretest. Keine automatische Installation.
