# Tuxphone

Deutsch · [English](README.en.md) · [Français](README.fr.md) · [Italiano](README.it.md) · [Español](README.es.md) · [Nederlands](README.nl.md) · [Português](README.pt.md) · [日本語](README.ja.md)

Tuxphone kombiniert **KDE Plasma Mobile** mit einem unveränderlichen Debian Sid und den [Geräteprofilen von BengalOS](https://salsa.debian.org/BengalOS-team/bengalos-recipes/-/tree/98c9f9480a964c3e04e8d311a8a1222966c9ad61/docs/devices). Die Telefon- und Systempakete aus dem BengalOS-Archiv ergänzen Debian. Die native Plasma-Mobile-Oberfläche läuft unter Wayland und ist für Touchscreens ausgelegt. Zusätzliche Apps installierst du über Discover als Flatpaks in deinem Benutzerkonto. Dein persönliches Verzeichnis ist mit LUKS2 verschlüsselt.

## Geräte und Images

Folgende Geräte werden aktuell unterstützt oder befinden sich in Entwicklung.

| Gerät | Passendes Image | Stand |
| --- | --- | --- |
| OnePlus 6 (enchilada) | `sdm845` | Preview |
| Google Pixel 3a (sargo) | `sdm670` | Preview |
| Fairphone 5 (fp5) | `sc7280` | In Entwicklung |
| SHIFTphone 8 (otter) | `sc7280` | In Entwicklung |

## Tuxphone mit dem grafischen Installer installieren

Verwende den grafischen [TuxPhone Installer](https://github.com/LiohMoeller/Tuxphone-Installer/releases/latest). Er lädt die gewählte Tuxphone-Version von GitHub, prüft das Image und führt dich durch die Installation. Du musst das Image weder selbst herunterladen noch entpacken.

> [!WARNING]
> Der Installer ist eine experimentelle Alpha-Version. Wenn er dein Gerät nur erkennt oder keine passende Preview anbietet, brich die Installation ab. **Die Installation von Tuxphone löscht alle Nutzerdaten auf dem Telefon.** Sichere deine Daten extern und halte ein Wiederherstellungsimage bereit.

### Installer herunterladen

[Aktueller Installer und Prüfsummen](https://github.com/LiohMoeller/Tuxphone-Installer/releases/latest)

[Linux AppImage](https://github.com/LiohMoeller/Tuxphone-Installer/releases/latest/download/TuxPhone-Installer-x86_64.AppImage) · [Debian / Ubuntu DEB](https://github.com/LiohMoeller/Tuxphone-Installer/releases/latest/download/tuxphone-installer_amd64.deb) · [Windows EXE](https://github.com/LiohMoeller/Tuxphone-Installer/releases/latest/download/TuxPhone-Installer-Windows-x64.exe) · [macOS Intel ZIP](https://github.com/LiohMoeller/Tuxphone-Installer/releases/latest/download/TuxPhone-Installer-macOS-x64.zip)

Plane auf deinem Computer mindestens **7 GB freien Speicherplatz** ein. ADB und Fastboot sind bereits im Installer enthalten. Vergleiche vor dem Start die Prüfsumme der heruntergeladenen Datei mit der oben verlinkten Prüfsumme.

- **Linux** (64-Bit, Intel oder AMD): Mache das AppImage ausführbar und öffne es direkt. Unter Debian oder Ubuntu kannst du alternativ das DEB-Paket installieren. Dafür sind gegebenenfalls Administratorrechte nötig. Starte den TuxPhone Installer anschliessend als normaler Benutzer, nicht mit `sudo`.
- **Windows** (64-Bit, Intel oder AMD): Öffne die heruntergeladene EXE-Datei. Windows SmartScreen kann beim ersten Start eine Warnung anzeigen.
- **macOS** (Intel-Mac): Entpacke die ZIP-Datei und öffne die App. macOS kann darauf hinweisen, dass der Entwickler nicht überprüft werden kann.

Die Versionen für Windows und macOS sind noch nicht digital signiert. Prüfe deshalb besonders sorgfältig die Prüfsumme, bevor du den Installer öffnest.

### 1. Telefon verbinden

Öffne den Installer, wähle **Deutsch** und schliesse nur ein Telefon mit einem USB-Datenkabel an.

- **Android läuft noch** – Aktiviere in den Entwickleroptionen **USB-Debugging** und erlaube dem Computer den Zugriff auf dem Telefon. Klicke auf **Gerät erkennen** und dann auf **In Fastboot starten**.
- **Das Fastboot-Menü ist sichtbar** – Klicke auf **Gerät erkennen**, auch wenn du das bereits unter Android gemacht hast.

*Beispiel mit simulierten Geräte-, Versions- und Fortschrittsdaten.*

![Startbildschirm mit der Schaltfläche «Gerät erkennen»](docs/installer/de/1.png)

<details>
<summary>Der Installer erkennt mein Telefon nicht</summary>

Prüfe zuerst, ob dein USB-Kabel Daten übertragen kann. Falls Android läuft, bestätige die Anfrage zum USB-Debugging auf dem Telefon.

- **Debian und Ubuntu** – Fehlen deinem Benutzer die USB-Zugriffsrechte, kann das Paket `android-sdk-platform-tools-common` helfen. Es stellt USB-Regeln für Android-Geräte bereit.
- **Windows** – Prüfe im Geräte-Manager, ob für dein Telefon ein USB-Treiber fehlt. Verwende bei Bedarf den passenden Treiber des Geräteherstellers.

</details>

### 2. Modell wählen

Die Bilder zeigen die Installation auf einem OnePlus 6. Meldet Fastboot nur den Chipsatz, etwa `SDM845`, prüfe die genaue Modellbezeichnung am Telefon. Klicke auf den passenden Eintrag. **Das OnePlus 6T und das Pixel 3a XL werden nicht unterstützt.** Fehlt dein Modell, brich hier ab.

![Modellauswahl für den Chipsatz SDM845 mit dem Eintrag OnePlus 6](docs/installer/de/2.png)

### 3. Modell bestätigen und U-Boot vorbereiten

Gib den Modellnamen genau wie angezeigt ein, im Beispiel `OnePlus 6`. Tuxphone braucht U-Boot zum Starten. Lass **U-Boot installieren (Erstinstallation)** aktiviert. Entferne den Haken nur, wenn dieselbe U-Boot-Version bereits im aktiven Boot-Slot installiert ist. Klicke auf **Version wählen**.

![Bestätigung mit eingegebenem Modellnamen und aktivierter U-Boot-Installation](docs/installer/de/3.png)

### 4. Version wählen

Der Installer wählt die neueste passende Preview aus. Die Versionsnummer kann vom Bild abweichen. Unter **Neu in dieser Version** findest du die Änderungen auf Englisch. Mit **Aktualisieren** lädst du die Liste neu. Über das Auswahlfeld kannst du auch eine ältere Preview wählen.

![Versionsauswahl mit empfohlener Preview und den zugehörigen Änderungen](docs/installer/de/4.png)

### 5. System herunterladen und prüfen

Klicke auf **Weiter**. Der Installer lädt das System auf deinen Computer herunter, prüft die Prüfsumme und entpackt das Image. Lass bitte das USB-Kabel angeschlossen. Der Download kann je nach Internetverbindung mehrere Minuten dauern. In diesem Schritt wird noch nichts auf dein Telefon geschrieben.

Unter Linux speichert der Installer die Dateien vorübergehend in `~/.cache/tuxphone-installer` (oder unter `$XDG_CACHE_HOME/tuxphone-installer`, falls dieses Verzeichnis konfiguriert ist). Wenn dort nicht genügend Platz ist oder der Ordner nicht genutzt werden kann, verwendet er das temporäre Verzeichnis des Systems, meist `/tmp`. Beim normalen Beenden des Installers werden die heruntergeladenen und entpackten Dateien wieder gelöscht.

![Fortschrittsbalken beim Herunterladen des Systems](docs/installer/de/5.png)

### 6. Bootloader bei Bedarf entsperren

Falls der Bootloader gesperrt ist, aktiviere zuerst die OEM-Entsperrung in den Android-Entwickleroptionen. Diese Einstellung allein löscht keine Daten. **Wenn du das Entsperren des Bootloaders am Telefon bestätigst, kann das Gerät auf die Werkseinstellungen zurückgesetzt werden.** Gib im Installer `UNLOCK` ein, klicke auf **Entsperrung prüfen**, folge den Hinweisen am Telefon und lass das Gerät danach in Fastboot erneut erkennen.

### 7. Installation bestätigen

Prüfe in der Zusammenfassung die Version, das Modell und bei einer U-Boot-Installation den Zielslot. Bei unklaren Angaben oder Fastboot-Fehlern brich ab. Bis hierhin kannst du bei bereits entsperrtem Bootloader alles prüfen, ohne auf das Telefon zu schreiben.

Bestätige «Daten gesichert und Gerät geprüft», gib `FLASH` ein und klicke auf «Installation starten». Erst mit der letzten Bestätigung startet die Installation. Lass das USB-Kabel bis zum Neustart angeschlossen.

<details>
<summary>Fastboot hängt unter Linux mit TLP</summary>

**Wenn Fastboot unter Linux mit TLP nach einer Pause hängt**, prüfe mit `sudo tlp-stat -u` den Eintrag des Telefons im Fastboot-Modus. Bei `control = auto` kannst du die USB-ID vom [USB-Autosuspend in TLP](https://linrunner.de/tlp/settings/usb.html#usb-denylist) ausnehmen. Lautet die ID `18d1:d00d` und gibt es noch keine Liste, trage `USB_DENYLIST="18d1:d00d"` in `/etc/tlp.d/99-fastboot.conf` ein. Eine bestehende Liste ergänzt du um die ID. Führe `sudo tlp start` aus, verbinde das Telefon erneut und prüfe, ob `control = on` erscheint. Klicke nach einigen Sekunden erneut auf «Gerät erkennen». Brich bei weiteren Verbindungsproblemen ab.

</details>

## Erster Start

Nach dem Flashen startet das Telefon automatisch. Beim ersten Start kann es noch einmal von selbst neu starten. Lass das Telefon eingeschaltet und warte, bis der Einrichtungsassistent erscheint. Nach der Einrichtung öffnet sich Plasma Mobile.

1. Gib deinen vollständigen Namen ein.
2. Der Assistent schlägt dir aus deinem vollständigen Namen einen Benutzernamen vor. Du kannst den Vorschlag übernehmen oder ändern. Der Benutzername muss 2 bis 24 Zeichen lang sein. Das erste Zeichen muss ein Kleinbuchstabe von `a` bis `z` sein. Danach sind nur weitere Kleinbuchstaben (`a`–`z`) und Ziffern (`0`–`9`) erlaubt.
3. Lege eine PIN mit 4 bis 16 Ziffern fest. Wir empfehlen mindestens acht zufällige Ziffern.
4. Gib dieselbe PIN noch einmal zur Bestätigung ein.

Die PIN ist zugleich dein Kontopasswort und schützt dein verschlüsseltes persönliches Verzeichnis. Bewahre sie sicher auf. Ohne sie kannst du den Zugriff auf deine Daten verlieren.

Nach der Anmeldung startet Plasma Mobile. Der mobile Assistent führt dich durch die weiteren Einstellungen.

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

## Apps installieren

Das Telefonprofil enthält Plasma Dialer, Kontakte, Spacebar für SMS und MMS, Angelfish, die Kamera und den Kalender. Dazu kommen die Apps aus dem vollständigen Plasma-Mobile-Profil, darunter Dolphin, Koko, Kasts, KWeather, KRecorder, Marknote und Okular Mobile.

In **Discover** kannst du Flatpak-Apps von Flathub installieren und aktualisieren. Flathub wird beim ersten grafischen Login für dein Benutzerkonto eingerichtet. Wenn die Liste leer ist, verbinde dich mit dem WLAN und öffne Discover erneut. Im Terminal zeigt `flatpak remotes --user` deine persönlichen Quellen an.

Für Android-Apps ist **Waydroid** vorinstalliert. Öffne Waydroid bei bestehender WLAN-Verbindung, um die benötigten Android-Dateien herunterzuladen. Die Einrichtung wurde auf den aufgeführten Geräten noch nicht getestet.

## Wie bekomme ich Updates?

Der [Workflow für signierte Plasma-Images](https://github.com/LiohMoeller/Tuxphone/actions/workflows/preview.yml) erstellt Images für alle drei Plattformen bei relevanten Änderungen, bei manuellem Start und jeden Montag. Systemupdates erscheinen im Preview-Kanal, sobald sie geprüft und freigegeben sind.

Im Terminal prüfst du mit `updatectl check`, ob ein Systemupdate verfügbar ist, und installierst es mit `updatectl update`. Flatpak-Apps aktualisierst du in Discover.

## Hilfe und Lizenzen

Bei Problemen kannst du [einen Fehler melden](https://github.com/LiohMoeller/Tuxphone/issues). Gib dein Modell, die Image-Version und die genaue Fehlermeldung an. Entferne vorher Seriennummern und persönliche Daten.

Das Weltraumbild stammt aus [VibeOS](https://github.com/pulpoff/vibeos/tree/139584dd7b3d419205fc740a26451b8d6788d8ea/vibeos-launcher/parallax/solar-system). [Bildnachweise und Lizenz](mobile/CREDITS).

### SSH für die Fehlersuche

Der SSH-Server ist standardmässig ausgeschaltet. Du startest ihn bei Bedarf selbst im Terminal auf dem Telefon. Er läuft dann, bis du ihn stoppst oder das Telefon neu startest.

**1. Einmalig den Schlüssel hinterlegen**

Melde dich am Telefon an, damit dein verschlüsseltes Home-Verzeichnis geöffnet ist. Kopiere nur den öffentlichen SSH-Schlüssel deines Rechners als `~/client.pub` auf das Telefon. Prüfe dort mit `ssh-keygen -lf ~/client.pub`, ob der Fingerabdruck mit dem Original auf dem Rechner übereinstimmt. Wenn er übereinstimmt, führe auf dem Telefon diese Befehle aus.

```sh
install -d -m 700 ~/.ssh
touch ~/.ssh/authorized_keys
chmod 600 ~/.ssh/authorized_keys
cat ~/client.pub >> ~/.ssh/authorized_keys
```

Der Schlüssel bleibt gespeichert. Der SSH-Server ist weiterhin ausgeschaltet.

**2. SSH auf dem Telefon starten**

```sh
sudo systemctl start ssh.service
```

Gib bei der sudo-Abfrage deine persönliche PIN ein. Jetzt läuft der SSH-Server. Der Befehl `start` richtet keinen automatischen Start ein.

**3. Vom Rechner aus verbinden**

Lass dir auf dem Telefon den Fingerabdruck des SSH-Servers anzeigen.

```sh
ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub
```

Verbinde dich im vertrauenswürdigen lokalen Netz vom Rechner aus mit `ssh benutzername@telefon-ip`. Ersetze die Platzhalter durch deinen Benutzernamen und die IP-Adresse des Telefons. Bestätige beim ersten Verbinden den angezeigten ED25519-Fingerabdruck nur, wenn er mit dem auf dem Telefon übereinstimmt.

**4. SSH auf dem Telefon stoppen**

```sh
sudo systemctl stop ssh.service
```

Auch wenn du diesen Schritt auslässt, ist der SSH-Server nach einem Neustart wieder ausgeschaltet. Für den nächsten Zugriff mit demselben Schlüssel beginnst du nach der Anmeldung bei Schritt 2.
