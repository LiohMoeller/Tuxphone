# Tuxphone

Deutsch · [English](README.en.md)

Tuxphone kombiniert **KDE Plasma Mobile** mit einem unveränderlichen Debian Sid und den [Geräteprofilen von BengalOS](https://salsa.debian.org/BengalOS-team/bengalos-recipes/-/tree/98c9f9480a964c3e04e8d311a8a1222966c9ad61/docs/devices). Die Telefon- und Systempakete aus dem BengalOS-Archiv ergänzen Debian. Die native Plasma-Mobile-Oberfläche läuft unter Wayland und ist für Touchscreens ausgelegt. Zusätzliche Apps installierst du über Discover als Flatpaks in deinem Benutzerkonto. Dein persönliches Verzeichnis ist mit LUKS2 verschlüsselt.

> [!WARNING]
> Das erste Zielgerät ist das OnePlus 6 (enchilada). Prüfe vor dem Flashen den freigegebenen Build und sichere deine Daten. Telefonie, Kamera und der Start auf dem Gerät werden im Hardwaretest geprüft.

## Erster Start

Nach dem Flashen startet das OnePlus 6 automatisch. Beim ersten Start kann es noch einmal von selbst neu starten. Lass das Telefon eingeschaltet und warte, bis der Einrichtungsassistent erscheint. Nach der Einrichtung öffnet sich Plasma Mobile.

1. Gib deinen vollständigen Namen ein.
2. Der Assistent schlägt dir aus deinem vollständigen Namen einen Benutzernamen vor. Du kannst den Vorschlag übernehmen oder ändern. Der Benutzername muss 2 bis 24 Zeichen lang sein. Das erste Zeichen muss ein Kleinbuchstabe von `a` bis `z` sein. Danach sind nur weitere Kleinbuchstaben (`a`–`z`) und Ziffern (`0`–`9`) erlaubt.
3. Lege eine PIN mit 4 bis 16 Ziffern fest. Wir empfehlen mindestens acht zufällige Ziffern.
4. Gib dieselbe PIN noch einmal zur Bestätigung ein.

Die PIN ist zugleich dein Kontopasswort und schützt dein verschlüsseltes persönliches Verzeichnis. Bewahre sie sicher auf. Ohne sie kannst du den Zugriff auf deine Daten verlieren.

Nach der Anmeldung startet Plasma Mobile. Der mobile Assistent führt dich durch die weiteren Einstellungen.

## Für welche Smartphones ist Tuxphone geplant?

| Gerät | Passendes Image | Stand |
| --- | --- | --- |
| OnePlus 6 (enchilada) | `sdm845` | Erstes Testgerät |
| Google Pixel 3 und SHIFT6mq | `sdm845` | Experimentell |
| Google Pixel 3a | `sdm670` | Test ausstehend |
| Fairphone 5 und SHIFTphone 8 | `sc7280` | In Entwicklung |

## Tuxphone in QEMU ausprobieren

Du kannst Plasma Mobile am Computer ausprobieren. Dafür brauchst du kein Smartphone. Die VM läuft auf einer virtuellen ARM64-Maschine mit UEFI und VirtIO. Auf Intel- und AMD-Rechnern emuliert QEMU den Prozessor. Der erste Start kann mehrere Minuten dauern.

### QEMU vorbereiten

Du brauchst Bash, `qemu-system-aarch64` mit TCG, GTK und VirtIO-Grafik, ARM64-UEFI-Firmware, `curl`, `tar` und `sha256sum`. Die VM nutzt 4 GiB Arbeitsspeicher. Die virtuelle Festplatte hat 40 GiB Kapazität und belegt anfangs nur einen Teil davon.

Wähle bei Bedarf die passende Installationshilfe für deinen Computer.

| System | Pakete |
| --- | --- |
| Debian / Ubuntu | `sudo apt install qemu-system-arm qemu-system-gui qemu-efi-aarch64 curl` |
| Arch Linux | `sudo pacman -Syu qemu-full edk2-aarch64 curl` |
| Fedora | `sudo dnf install qemu-system-aarch64 qemu-ui-gtk edk2-aarch64 curl` |

### Image laden und starten

Kopiere diesen Block ins Terminal. Er lädt das QEMU-Image aus dem [aktuellen Release](https://github.com/LiohMoeller/Tuxphone/releases/latest), prüft die SHA-256-Prüfsummen und startet die VM. Bei einem erneuten Start verwendet er das bereits geladene Image derselben Version.

```bash
(
  set -euo pipefail
  repo=LiohMoeller/Tuxphone
  tag=$(curl -fsSL "https://api.github.com/repos/$repo/releases/latest" |
    sed -nE 's/^[[:space:]]*"tag_name":[[:space:]]*"(oneplus6-test-[0-9]+-[0-9]+)".*/\1/p')
  [[ -n "$tag" ]] || { echo 'No Tuxphone release found.' >&2; exit 1; }
  launcher=$(mktemp)
  trap 'rm -f -- "$launcher"' EXIT
  curl -fsSL "https://github.com/$repo/releases/download/$tag/start-qemu.sh" -o "$launcher"
  bash "$launcher" "$tag"
)
```

Falls QEMU die Firmware nicht findet, gib den Pfad zu deiner ARM64-Firmware selbst an.

Setze dazu vor dem Startblock `export QEMU_EFI=/pfad/zu/QEMU_EFI.fd`.

Lass im Bootmenü «Tuxphone Preview» starten. Du kannst die eingeblendeten Tasten mit der Maus anklicken oder deine Tastatur benutzen. Verwende für die VM eine eigene Test-PIN.

**Beim Schliessen gehen alle Änderungen in der VM verloren.** Das Startskript arbeitet mit einer temporären Kopie. Für einen frischen Test führst du den Startblock erneut aus.

Die VM kann den Start und die Anmeldung testen. Mobilfunk, Kamera, Sensoren und das Verhalten des Touchscreens musst du auf echter Hardware prüfen. Die QCOW2-Datei ist nur für QEMU gedacht und darf nicht auf ein Telefon geflasht werden.

## Tuxphone auf dem OnePlus 6 installieren

Diese Anleitung gilt für das **OnePlus 6 (enchilada)**. Beim Flashen werden das bisherige System und alle Daten gelöscht. Sichere deine Daten ausserhalb des Telefons und halte ein Wiederherstellungsimage bereit.

### 1. Fastboot vorbereiten

Auf Debian oder Ubuntu installierst du die Werkzeuge mit `sudo apt install fastboot curl xz-utils unzip`. Unter RHEL 10 installierst du `curl`, `xz` und `unzip` mit `dnf`. Entpacke die [Android SDK Platform-Tools für Linux](https://developer.android.com/tools/releases/platform-tools) in deinen Home-Ordner und führe `export PATH="$HOME/platform-tools:$PATH"` aus. Die Platform-Tools kannst du auch auf anderen Linux-Distributionen verwenden.

Schalte das Telefon aus, halte **Lauter + Ein/Aus** gedrückt und verbinde es im Fastboot-Modus per USB.

Installiere zusätzlich `python3` für die GPT-Prüfung. Schliesse nur das OnePlus 6 an. Kontrolliere die angezeigte Seriennummer und bestätige das Modell durch Eingabe von `OnePlus 6`. Das Skript erkennt das Modell nicht automatisch. Das OnePlus 6T wird nicht unterstützt. Das Skript prüft den Entsperrstatus. Nur bei einer U-Boot-Installation gibst du den angezeigten Slot `a` oder `b` einmal vor dem Download ein. Danach prüft das Skript den Slot automatisch und bricht bei einer Abweichung ab. Für eine reine Diagnose ersetze im folgenden Block `bash "$installer" "$tag"` durch `bash "$installer" --check`. Brich bei Fastboot-Fehlern ab. Prüfe Modell und Seriennummer vor `FLASH`. Auch ohne U-Boot löscht das Skript nach `FLASH` die Partition `dtbo` und überschreibt `userdata`. Alle Nutzerdaten gehen verloren.

Falls der Bootloader gesperrt ist, aktiviere in Android unter **Entwickleroptionen → OEM-Entsperrung** die Entsperrung. Starte erneut in Fastboot, führe `sudo "$(command -v fastboot)" oem unlock` aus und bestätige am Telefon. **Das Entsperren löscht alle Daten.** Kehre danach in Fastboot zurück.

**Wenn Fastboot unter Linux mit TLP nach einer Pause hängt**, prüfe mit `sudo tlp-stat -u` den Eintrag des Telefons im Fastboot-Modus. Bei `control = auto` kannst du die USB-ID vom [USB-Autosuspend in TLP](https://linrunner.de/tlp/settings/usb.html#usb-denylist) ausnehmen. Lautet die ID `18d1:d00d` und gibt es noch keine Liste, trage `USB_DENYLIST="18d1:d00d"` in `/etc/tlp.d/99-fastboot.conf` ein. Eine bestehende Liste ergänzt du um die ID. Führe `sudo tlp start` aus, verbinde das Telefon erneut und prüfe, ob `control = on` erscheint. Wiederhole `--check` nach einigen Sekunden. Brich bei weiteren Verbindungsproblemen ab.

### 2. Aktuellen Build flashen

Der Block lädt die [aktuelle OnePlus-6-Preview](https://github.com/LiohMoeller/Tuxphone/releases/latest) herunter, setzt die Image-Teile zusammen und prüft die SHA-256. Tuxphone braucht U-Boot zum Starten. Drücke bei der Erstinstallation bei `Install U-Boot? [Y/n]` die Eingabetaste oder gib `y` ein. Damit ersetzt du das Boot-Image im aktiven Slot. Wähle `n` nur, wenn dort bereits ein kompatibles U-Boot installiert ist. Lass das USB-Kabel bis zum Neustart angeschlossen.

```bash
(
  set -euo pipefail
  repo=LiohMoeller/Tuxphone
  tag=$(curl -fsSL "https://api.github.com/repos/$repo/releases/latest" |
    sed -nE 's/^[[:space:]]*"tag_name":[[:space:]]*"(oneplus6-(preview|test)-[0-9]+-[0-9]+)".*/\1/p')
  [[ -n "$tag" ]] || { echo 'No OnePlus 6 release found.' >&2; exit 1; }
  installer=$(mktemp)
  trap 'rm -f -- "$installer"' EXIT
  curl -fsSL "https://raw.githubusercontent.com/$repo/main/tools/flash-oneplus6.sh" -o "$installer"
  printf '%s  %s\n' eb5fbd335a8c6442bf18dc3541f42249d45e9c5828322e7287727b6acb8d4925 "$installer" | sha256sum -c -
  bash -n "$installer"
  bash "$installer" "$tag"
)
```

## Apps installieren

Das Telefonprofil enthält Plasma Dialer, Kontakte, Spacebar für SMS und MMS, Angelfish, die Kamera und den Kalender. Dazu kommen die Apps aus dem vollständigen Plasma-Mobile-Profil, darunter Dolphin, Koko, Kasts, KWeather, KRecorder, Marknote und Okular Mobile. Auch die von Debian empfohlene Spielesammlung ist vorinstalliert.

In **Discover** kannst du Flatpak-Apps von Flathub installieren und aktualisieren. Flathub wird beim ersten grafischen Login für dein Benutzerkonto eingerichtet. Wenn die Liste leer ist, verbinde dich mit dem WLAN und öffne Discover erneut. Im Terminal zeigt `flatpak remotes --user` deine persönlichen Quellen an.

Für Android-Apps ist **Waydroid** vorinstalliert. Öffne Waydroid bei bestehender WLAN-Verbindung, um die benötigten Android-Dateien herunterzuladen. Die Einrichtung wurde auf den aufgeführten Geräten noch nicht getestet.

## Wie bekomme ich Updates?

Für das OnePlus 6 baut der [Workflow für signierte Plasma-Images](https://github.com/LiohMoeller/Tuxphone/actions/workflows/preview.yml) neue Images bei Entwicklungsänderungen, bei manuellem Start und jeden Montag auf dem Standardbranch. Systemupdates erscheinen im Preview-Kanal, sobald sie geprüft und freigegeben sind.

Im Terminal prüfst du mit `updatectl check`, ob ein Systemupdate verfügbar ist, und installierst es mit `updatectl update`. Flatpak-Apps aktualisierst du in Discover.

## Hilfe und Lizenzen

Bei Problemen kannst du [einen Fehler melden](https://github.com/LiohMoeller/Tuxphone/issues). Gib dein Modell, die Image-Version und die genaue Fehlermeldung an. Entferne vorher Seriennummern und persönliche Daten.

Das Weltraumbild stammt aus [VibeOS](https://github.com/pulpoff/vibeos/tree/139584dd7b3d419205fc740a26451b8d6788d8ea/vibeos-launcher/parallax/solar-system). [Bildnachweise und Lizenz](mobile/CREDITS).
