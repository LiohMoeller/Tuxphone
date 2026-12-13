# Tuxphone

Deutsch · [English](README.en.md)

Tuxphone kombiniert **KDE Plasma Mobile** mit einem unveränderlichen Debian Sid und den [Geräteprofilen von BengalOS](https://salsa.debian.org/BengalOS-team/bengalos-recipes/-/tree/98c9f9480a964c3e04e8d311a8a1222966c9ad61/docs/devices). Die Telefon- und Systempakete aus dem BengalOS-Archiv ergänzen Debian. Tuxphone setzt auf die native Plasma-Mobile-Oberfläche mit Wayland, eine Bedienung per Touchscreen und Apps im Benutzerkonto.

> [!WARNING]
> **Experimenteller Zweig `plasma-mobile`.** Die Testimages sind vom bisherigen Updatekanal getrennt. Prüfe vor dem Flashen den konkreten Build und sichere deine Daten. Ein erfolgreicher Build allein sagt nichts über Telefonie oder den Start auf echter Hardware aus.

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

1. Melde dich bei GitHub an. Öffne den letzten erfolgreichen [QEMU-Lauf für Plasma Mobile](https://github.com/LiohMoeller/Tuxphone/actions/workflows/qemu.yml?query=branch%3Aplasma-mobile).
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

> [!IMPORTANT]
> **Frühere Builds bis einschliesslich `541bcb9` vom 13. Dezember 2026 können Fastboot auf dem OnePlus 6 durch zu lange GPT-Partitionsnamen blockieren. Verwende erst einen Build mit der Prüfung «GPT labels are shorter than 25 UTF-16 code units».**

Für einen Hardwaretest müssen der signierte OnePlus-6-Build und der QEMU-Test mit Anmeldung und Systemupdate im selben Workflow-Lauf erfolgreich sein. Mobilfunk, Kamera, Haptik und Touchscreen werden auf dem Telefon geprüft. Der erste Hardwaretest steht aus.

> [!CAUTION]
> **Du flashst auf eigene Gefahr.** Dabei werden das bisherige System und alle Daten auf deinem Smartphone gelöscht. Sichere deine Daten vorher auf einem anderen Gerät. Ein falscher Bootloader oder ein abgebrochener Flash-Vorgang kann dazu führen, dass dein Telefon nicht mehr startet.

Diese Anleitung gilt ausschliesslich für das **OnePlus 6 (enchilada)**. Das OnePlus 6T braucht einen anderen Bootloader. Auch wenn mehrere Modelle dasselbe Systemimage nutzen, muss U-Boot genau zu deinem Gerät passen.

### 1. Computer vorbereiten

Du brauchst einen entsperrten Bootloader, ein geladenes Smartphone und ein zuverlässiges USB-Datenkabel. Sichere deine persönlichen Dateien ausserhalb des Telefons und prüfe, ob du sie dort öffnen kannst. Halte vorab ein Wiederherstellungsimage samt Anleitung für dein OnePlus 6 bereit. Die Wiederherstellung von Android kann das Zurückspielen der ursprünglichen Boot- und DTBO-Images sowie das Formatieren von `userdata` erfordern. Der zweite Slot verwendet dieselbe Datenpartition. Ein Slotwechsel stellt die Daten daher nicht wieder her. Auf einem Computer mit Debian oder Ubuntu öffnest du ein Terminal und führst diese Befehle aus.

```sh
sudo apt install fastboot unzip xz-utils android-sdk-libsparse-utils gdisk
mkdir -p ~/Tuxphone
cd ~/Tuxphone
```

Unter RHEL 10 kannst du das `fastboot` aus den [Android SDK Platform-Tools für Linux](https://developer.android.com/tools/releases/platform-tools) verwenden.

### 2. Dateien herunterladen und prüfen

Speichere beide ZIP-Dateien im leeren Ordner `~/Tuxphone`. Halte die Commit-ID, den genauen Dateinamen und die SHA-256 des freigegebenen Systemimages bereit.

- **Systemimage** – Öffne nach der Freigabe den angegebenen [Lauf für signierte Plasma-Images](https://github.com/LiohMoeller/Tuxphone/actions/workflows/preview.yml). Melde dich bei GitHub an und lade unter «Artifacts» die Datei `Tuxphone-Plasma-sdm845-OTA-flash.zip` herunter.
- **Bootloader** – Lade [U-Boot für das OnePlus 6](https://gitlab.nura.eco/tauchgang/u-boot/-/jobs/1616175/artifacts/download?file_type=archive) herunter und speichere das Archiv als `artifacts.zip`. Der Tauchgang-Job `build-oneplus-enchilada` hat es aus Commit `d5ce38a0f2664630c36ff9714c36bc8676489b9c` gebaut.

```sh
unzip Tuxphone-Plasma-sdm845-OTA-flash.zip
unzip -j artifacts.zip binaries/u-boot-oneplus-enchilada.img
sha256sum -c SHA256SUMS
echo '9ecf774f90c98c607ebe60a5b128f06ad09a22eb736c7976f09cf4ac797b8ae3  u-boot-oneplus-enchilada.img' | sha256sum -c -
```

Fahre erst fort, wenn **alle Dateien mit `OK` bestätigt** wurden und die SHA-256 und der Dateiname des komprimierten Images mit dem freigegebenen Build übereinstimmen. Die GPT-Prüfung findest du im Buildprotokoll des Jobs «phone».

Prüfe das Android-Sparse-Format und die darin enthaltene GPT. Ersetze den Beispielnamen durch den exakten Namen aus dem Build. Für diese Prüfung brauchst du zusätzlich Platz für das expandierte Image.

```sh
image=Tuxphone_YYYYMMDDHHMMSS.img
xz -dk "$image.xz"
simg2img "$image" "$image.raw"
loop=$(sudo losetup --find --show --read-only --sector-size 4096 "$image.raw")
sudo sgdisk --verify "$loop"
sudo losetup --detach "$loop"
```

Fahre nur fort, wenn `sgdisk` «No problems found» meldet. Die Datei `"$image"` ist das Android-Sparse-Image für Fastboot. Die Datei `"$image.raw"` dient der GPT-Prüfung. Der Sparse-Header und die GPT-Sektorgrösse werden im Build geprüft.

### 3. Smartphone verbinden

Schalte das OnePlus 6 aus. Halte die Lauter-Taste und die Einschalttaste gleichzeitig gedrückt, bis der Fastboot-Modus erscheint. Verbinde das Telefon per USB mit dem Computer.

```sh
fastboot --version
fastboot devices
fastboot getvar product
fastboot getvar unlocked
fastboot getvar is-userspace
fastboot getvar current-slot
fastboot getvar has-slot:boot
fastboot getvar partition-size:userdata
fastboot getvar max-download-size
```

Prüfe am Gerät, dass genau ein OnePlus 6 (enchilada) verbunden ist. Der Bootloader muss entsperrt sein. Verwende den Fastboot-Modus des Bootloaders. Bei `is-userspace: yes` bist du in Fastbootd. Manche OnePlus-Bootloader liefern für `is-userspace` «Variable Not found». Entscheidend ist die Fastboot-Anzeige direkt am Telefon. Prüfe den aktiven Slot `a` oder `b`, die Grösse von `userdata` gegen die im Buildprotokoll angegebene expandierte Imagegrösse und das angegebene Downloadlimit gegen die Fastboot-Blockgrösse. Halte bei unklarer Ausgabe an.

### 4. U-Boot und Tuxphone flashen

**Ab hier wird dein Smartphone überschrieben.** Bestätige vorab ausdrücklich, dass du den geprüften Build auf diesem Gerät installieren und die Daten löschen möchtest. Führe nur den Befehl für deinen aktiven Slot aus. Warte nach jedem Schritt auf `OKAY`. Brich bei einem Fehler ab.

Für Slot **a** gilt

```sh
fastboot flash boot_a u-boot-oneplus-enchilada.img
```

Für Slot **b** gilt

```sh
fastboot flash boot_b u-boot-oneplus-enchilada.img
```

Anschliessend führst du für beide Varianten dieselben Schritte aus. Lass das Kabel während der Übertragung angeschlossen.

```sh
fastboot erase dtbo
fastboot -S 100M flash userdata "$image"
fastboot reboot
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
