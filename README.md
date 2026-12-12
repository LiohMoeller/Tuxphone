# Tuxphone

Ein mobiles Linux auf unveränderlicher Debian-Basis. Tuxphone kombiniert die [Geräteprofile von BengalOS](https://salsa.debian.org/BengalOS-team/bengalos-recipes/-/tree/98c9f9480a964c3e04e8d311a8a1222966c9ad61/docs/devices) mit TuxOS, der Oberfläche auf Basis der [VibeOS-Sitzung](https://github.com/pulpoff/vibeos). Eigenständiges Community-Projekt.

**Entwicklungsstand** · Build-Rezepte, keine Freigabe zum Flashen. Auf keinem Gerät getestet.

| Profil | Telefone | Stand bei Upstream |
| --- | --- | --- |
| sdm670 | Google Pixel 3a | reguläres Ziel |
| sdm845 | OnePlus 6, Google Pixel 3, SHIFT6mq | experimentell |
| sc7280 | Fairphone 5, SHIFTphone 8 | Entwicklungsziel |

Die Geräte einer Plattform teilen sich das Systemimage. Der Bootloader bleibt modellspezifisch. Erstes Testgerät ist das OnePlus 6 (enchilada).

## Oberfläche

Der frühe Bootsplash verwendet das [Debian Open Use Logo](https://www.debian.org/logos/). Plymouth verwendet spinner. Das Wallpaper kommt aus VibeOS. GDM soll die TuxOS-Sitzung starten. Ersteinrichtung, PIN, Telefonie und Suspend sind auf Hardware zu prüfen.

Waydroid wird als Systempaket installiert. Die App soll beim ersten Start die Einrichtung und den Download der passenden Android-System- und Vendor-Images anbieten. Android ist im Build nicht enthalten. Binder, Netzwerk, Grafik und der erste Download müssen pro Plattform getestet werden.

## Bauen

Auf einem isolierten ARM64-System mit Debian forky, mkosi v27.1 und den Abhängigkeiten aus dem Workflow im frischen Checkout als root etwa `./build.sh sdm845` ausführen. Für einen Test der Vorbereitung allein genügt `./prepare.sh`. Pro Lauf ein frisches Arbeitsverzeichnis verwenden. Die Rezepte sind fest versioniert, die Paketquellen bleiben aktuell.

Der wöchentliche Vorschau-Build erzeugt je Plattform ein komprimiertes Sparse-Image, die usr-Partition, Verity-Daten, Verity-Signatur, UKI und SHA256SUMS unter `out/<profil>/`. Keine privaten Schlüssel hochladen.

## Updates

Die Vorschau nutzt kurzlebige Schlüssel. Der fremde Update-Kanal ist entfernt. Prüfsummen allein authentifizieren keine Updates. Vor dem ersten OTA-Release brauchen wir dauerhafte Signaturschlüssel, signierte Prüfsummen, getrennte Feeds je Plattform, einen im System hinterlegten öffentlichen Schlüssel und einen erfolgreichen Test über zwei Versionen mit erhaltenen Nutzerdaten. Derzeit sind keine OTA-Updates aktiv.

## Herkunft

VibeOS © 2026 pulpoff <pashkovsky@gmail.com> (https://vibeos.top). Die [Lizenzbedingungen](https://github.com/pulpoff/vibeos/blob/main/LICENSE) der jeweiligen Paketversion beachten. Aktuelle VibeOS-Versionen haben Einschränkungen für kommerzielle Nutzung. Die Lizenzen der jeweiligen Upstream-Projekte gelten weiter.

### Privater Test eines signierten Kanals

Nur auf einem kontrollierten Build-Rechner mit getrennt verwahrten Testschlüsseln. TUXPHONE_RELEASE_KEYS bezeichnet ein Verzeichnis ausserhalb des Checkouts mit mkosi.key und mkosi.crt. TUXPHONE_KEYRING ist ein binärer Export des öffentlichen OpenPGP-Schlüssels, TUXPHONE_SIGNER der vollständige Fingerabdruck des zugehörigen Signaturschlüssels und TUXPHONE_FEED die HTTPS-Basisadresse ohne abschliessenden Schrägstrich. Der Standardworkflow setzt keine dieser Variablen.

Der Build übernimmt damit die vier systemd-sysupdate-Transfers und prüft die Signatur der Prüfsummen lokal. Für die Bereitstellung sind je Architektur und VARIANT_ID ein eigener Pfad sowie die vollständigen, zusammengehörigen Dateien erforderlich. Keine automatische Veröffentlichung. Vor der Freigabe Signaturfehler, abgebrochene Downloads und das Verhalten beim Wechsel der Systemversion testen.

## Software und Wochenrhythmus

Automatisch montags um 03:27 UTC. Manuelle Testläufe bleiben möglich. Jeder Lauf lädt die signierten Paketindizes direkt von [VibeOS](https://vibeos.top/apt/) und vergleicht sechs zentrale ARM64-Pakete einschliesslich Launcher mit den installierten Versionen. Bei Abweichungen stoppt der Build. Die Liste steht in upstream.txt. Ein neuer Git-Commit wird erst berücksichtigt, wenn Upstream passende Pakete veröffentlicht.

Der **TuxOS Store** unter store/ ist eine Abspaltung von [VibeOS Software](https://github.com/pulpoff/vibeos/tree/b72b5332444928fb0ff53f183a590ac514424a00/apps/software). Stylesheet, Symbol und angepasster Desktop-Eintrag stammen aus dem MIT-Stand vom 9. Dezember 2026. Die GTK4-App und ihr Flatpak-Backend sind neu. Sie verwenden nur Flathub im Benutzerkonto. Flathub wird beim ersten grafischen Login pro Benutzer eingerichtet. Der Store bietet Suche, Installation, Updates und Entfernen. Keine Verwaltung von Debian-Paketen oder Systemupdates. Der wöchentliche Store-Job meldet Änderungen am Upstream-Verzeichnis zur manuellen Prüfung. Es gibt keine automatischen Übernahmen.

Im Terminal des normalen Benutzerkontos prüfen und verwalten:

```sh
flatpak remotes --user
flatpak search Firefox
flatpak install --user flathub org.mozilla.firefox
flatpak update --user
```

Für einen lokalen Integritätstest des entpackten SDM845-Builds dient `tools/check-enchilada.sh VERZEICHNIS`. Das Skript führt keine Gerätezugriffe aus. Es prüft Prüfsummen und die ersten Image-Header. Es ersetzt weder eine Signaturprüfung noch einen Gerätetest.
