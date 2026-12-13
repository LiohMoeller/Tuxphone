# Tuxphone

Deutsch · [English](README.en.md)

Tuxphone kombiniert **KDE Plasma Mobile** mit einem unveränderlichen Debian Sid und den [Geräteprofilen von BengalOS](https://salsa.debian.org/BengalOS-team/bengalos-recipes/-/tree/98c9f9480a964c3e04e8d311a8a1222966c9ad61/docs/devices). Die Telefon- und Systempakete aus dem BengalOS-Archiv ergänzen Debian. Die native Plasma-Mobile-Oberfläche läuft unter Wayland und ist für Touchscreens ausgelegt. Zusätzliche Apps installierst du über Discover als Flatpaks in deinem Benutzerkonto. Dein persönliches Verzeichnis ist mit LUKS2 verschlüsselt.

> [!WARNING]
> **Plasma Mobile im Test.** Das erste Zielgerät ist das OnePlus 6 (enchilada). Prüfe vor dem Flashen den freigegebenen Build und sichere deine Daten. Telefonie, Kamera und der Start auf dem Gerät werden im Hardwaretest geprüft.

## Erster Start

Gib deinen Benutzernamen ein. Er muss mit einem Kleinbuchstaben beginnen und darf 2 bis 24 Kleinbuchstaben und Ziffern enthalten. Wähle anschliessend eine PIN mit 4 bis 16 Ziffern und bestätige sie. Wir empfehlen mindestens acht zufällige Ziffern. Die PIN ist zugleich dein Kontopasswort und schützt dein verschlüsseltes persönliches Verzeichnis. Bewahre sie sicher auf. Ohne sie kannst du den Zugriff auf deine Daten verlieren.

Nach der Anmeldung startet Plasma Mobile. Der mobile Assistent führt dich durch die weiteren Einstellungen. Zum Testen der Tastatur tippst du zum Beispiel in die Suche in Discover.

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

Du brauchst Bash, `qemu-system-aarch64` mit TCG, GTK und VirtIO-Grafik, ARM64-UEFI-Firmware, `unzip` und `sha256sum`. Die VM nutzt 4 GiB Arbeitsspeicher. Die virtuelle Festplatte hat 40 GiB Kapazität und belegt anfangs nur einen Teil davon.

Wähle bei Bedarf die passende Installationshilfe für deinen Computer.

| System | Pakete |
| --- | --- |
| Debian / Ubuntu | `sudo apt install qemu-system-arm qemu-system-gui qemu-efi-aarch64 unzip` |
| Arch Linux | `sudo pacman -Syu qemu-full edk2-aarch64 unzip` |
| Fedora | `sudo dnf install qemu-system-aarch64 qemu-ui-gtk edk2-aarch64 unzip` |
| RHEL | Prüfe mit `dnf provides '*/qemu-system-aarch64'`, ob deine Paketquellen den ARM64-Emulator anbieten. Falls die Pakete verfügbar sind, gilt der Fedora-Befehl. Auf x86-64 reicht `qemu-kvm` allein für diesen ARM64-Gast nicht aus. |

Falls deine Distribution keinen ARM64-Emulator anbietet, kannst du mit [Toolbx](https://containertoolbx.org/distros/) eine Fedora-Umgebung verwenden. Das ist zum Beispiel unter RHEL auf Intel- und AMD-Rechnern hilfreich. Führe nach dem Wechsel in die Umgebung den Fedora-Befehl aus der Tabelle aus und starte die VM dort.

```sh
toolbox create --container tuxphone-qemu --distro fedora --release 44
toolbox enter tuxphone-qemu
```

### Image laden und starten

1. Melde dich bei GitHub an. Öffne einen erfolgreichen [QEMU-Lauf für Plasma Mobile](https://github.com/LiohMoeller/Tuxphone/actions/workflows/qemu.yml) für den gewünschten Teststand.
2. Lade unter «Artifacts» das Archiv **Tuxphone-qemu-arm64.zip** herunter. Öffne im Downloadordner ein Terminal.
3. Entpacke das Archiv in einen neuen Ordner und prüfe die Dateien.

```sh
unzip Tuxphone-qemu-arm64.zip -d Tuxphone-QEMU
cd Tuxphone-QEMU
sha256sum -c SHA256SUMS
```

Wenn alle Dateien mit `OK` bestätigt wurden, starte die VM als normaler Benutzer.

```sh
bash start.sh
```

Falls QEMU die Firmware nicht findet, gib den Pfad zu deiner ARM64-Firmware selbst an.

```sh
QEMU_EFI=/pfad/zu/QEMU_EFI.fd bash start.sh
```

Lass im Bootmenü «Tuxphone Preview» starten. Du kannst die eingeblendeten Tasten mit der Maus anklicken oder deine Tastatur benutzen. Verwende für die VM eine eigene Test-PIN.

**Beim Schliessen gehen alle Änderungen in der VM verloren.** Das Startskript arbeitet mit einer temporären Kopie. Für einen frischen Test genügt ein erneutes `bash start.sh`.

Die VM kann den Start und die Anmeldung testen. Mobilfunk, Kamera, Sensoren und das Verhalten des Touchscreens musst du auf echter Hardware prüfen. Die QCOW2-Datei ist nur für QEMU gedacht und darf nicht auf ein Telefon geflasht werden.

## Tuxphone auf dem OnePlus 6 installieren

Diese Anleitung gilt für das **OnePlus 6 (enchilada)**. Beim Flashen werden das bisherige System und alle Daten gelöscht. Sichere deine Daten ausserhalb des Telefons und halte ein Wiederherstellungsimage bereit.

### 1. Fastboot vorbereiten

Auf Debian oder Ubuntu installierst du die Werkzeuge mit `sudo apt install fastboot curl xz-utils unzip`. Unter RHEL 10 installierst du `curl`, `xz` und `unzip` mit `dnf`. Entpacke die [Android SDK Platform-Tools für Linux](https://developer.android.com/tools/releases/platform-tools) in deinen Home-Ordner und führe `export PATH="$HOME/platform-tools:$PATH"` aus. Die Platform-Tools kannst du auch auf anderen Linux-Distributionen verwenden.

Schalte das Telefon aus, halte **Lauter + Ein/Aus** gedrückt und verbinde es im Fastboot-Modus per USB.

```sh
sudo "$(command -v fastboot)" getvar unlocked
```

Bei `unlocked: yes` kannst du fortfahren. Falls der Bootloader gesperrt ist, aktiviere in Android unter **Entwickleroptionen → OEM-Entsperrung** die Entsperrung. Starte erneut in Fastboot, führe `sudo "$(command -v fastboot)" oem unlock` aus und bestätige am Telefon. **Das Entsperren löscht alle Daten.** Kehre danach in Fastboot zurück.

### 2. Aktuellen Build flashen

Der Block lädt den [aktuellen OnePlus-6-Testbuild](https://github.com/LiohMoeller/Tuxphone/releases/latest) herunter, setzt die Image-Teile zusammen und prüft die SHA-256. Wähle bei der U-Boot-Frage `y`, wenn du U-Boot neu flashen musst oder dir nicht sicher bist. Das Skript schreibt U-Boot nur in den aktiven Slot. Wenn dort bereits derselbe U-Boot liegt, reicht Enter. Lass das USB-Kabel bis zum Neustart angeschlossen.

```bash
(
  set -euo pipefail
  repo=LiohMoeller/Tuxphone
  tag=$(curl -fsSL "https://api.github.com/repos/$repo/releases/latest" |
    sed -nE 's/^[[:space:]]*"tag_name":[[:space:]]*"(oneplus6-test-[0-9]+-[0-9]+)".*/\1/p')
  [[ -n "$tag" ]] || { echo 'No OnePlus 6 release found.' >&2; exit 1; }
  installer=$(mktemp)
  trap 'rm -f -- "$installer"' EXIT
  curl -fsSL "https://github.com/$repo/releases/download/$tag/flash-oneplus6.sh" -o "$installer"
  bash "$installer" "$tag"
)
```

## Apps installieren

Das Telefonprofil enthält Plasma Dialer, Kontakte, Spacebar für SMS und MMS, Angelfish, die Kamera und den Kalender. Dazu kommen die Apps aus dem vollständigen Plasma-Mobile-Profil, darunter Dolphin, Koko, Kasts, KWeather, KRecorder, Marknote und Okular Mobile. Auch die von Debian empfohlene Spielesammlung ist vorinstalliert.

In **Discover** kannst du Flatpak-Apps von Flathub installieren und aktualisieren. Flathub wird beim ersten grafischen Login für dein Benutzerkonto eingerichtet. Wenn die Liste leer ist, verbinde dich mit dem WLAN und öffne Discover erneut. Im Terminal zeigt `flatpak remotes --user` deine persönlichen Quellen an.

Für Android-Apps ist **Waydroid** vorinstalliert. Öffne Waydroid bei bestehender WLAN-Verbindung, um die benötigten Android-Dateien herunterzuladen. Die Einrichtung wurde auf den aufgeführten Geräten noch nicht getestet.

## Wie bekomme ich Updates?

Für das OnePlus 6 baut der [Workflow für signierte Plasma-Images](https://github.com/LiohMoeller/Tuxphone/actions/workflows/preview.yml) bei Entwicklungsänderungen, bei manuellem Start und montags auf dem Standardbranch. Der Plasma-Testkanal verwendet einen eigenen Signaturschlüssel. Erst nach erfolgreichem QEMU-Update-Test kann ein manuell freigegebener Build im neuen GitHub-Release-Kanal erscheinen. Das erste dafür signierte Telefonimage enthält den Kanal bereits. Das Systemupdate wird auf dem Telefon über `updatectl` getestet. Discover aktualisiert Flatpaks. Die grafische Anbindung für Systemupdates ist noch in Arbeit.

## Hilfe und Lizenzen

Bei Problemen kannst du [einen Fehler melden](https://github.com/LiohMoeller/Tuxphone/issues). Gib dein Modell, die Image-Version und die genaue Fehlermeldung an. Entferne vorher Seriennummern und persönliche Daten.

Das Weltraumbild stammt aus [VibeOS](https://github.com/pulpoff/vibeos/tree/139584dd7b3d419205fc740a26451b8d6788d8ea/vibeos-launcher/parallax/solar-system). [Bildnachweise und Lizenz](mobile/CREDITS).
