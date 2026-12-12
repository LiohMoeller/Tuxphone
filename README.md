# Tuxphone

Ein mobiles Linux auf unveränderlicher Debian-Basis. Tuxphone kombiniert die [Geräteprofile von BengalOS](https://salsa.debian.org/BengalOS-team/bengalos-recipes/-/tree/98c9f9480a964c3e04e8d311a8a1222966c9ad61/docs/devices) mit TuxOS, der Oberfläche auf Basis von [VibeOS](https://github.com/pulpoff/vibeos).

> [!WARNING]
> **Noch nicht zum Flashen freigegeben.** Tuxphone wurde bisher auf keinem der aufgeführten Geräte getestet. Die Anleitung beschreibt den geplanten Ablauf für den ersten Test.

## Für welche Smartphones ist Tuxphone geplant?

| Gerät | Passendes Image | Stand |
| --- | --- | --- |
| OnePlus 6 (enchilada) | `sdm845` | Erstes Testgerät |
| Google Pixel 3 und SHIFT6mq | `sdm845` | Experimentell |
| Google Pixel 3a | `sdm670` | Test ausstehend |
| Fairphone 5 und SHIFTphone 8 | `sc7280` | In Entwicklung |

## Tuxphone auf dem OnePlus 6 installieren

> [!CAUTION]
> **Du flashst auf eigene Gefahr.** Dabei werden das bisherige System und alle Daten auf deinem Smartphone gelöscht. Sichere deine Daten vorher auf einem anderen Gerät. Ein falscher Bootloader oder ein abgebrochener Flash-Vorgang kann dazu führen, dass dein Telefon nicht mehr startet.

Diese Anleitung gilt ausschliesslich für das **OnePlus 6 (enchilada)**. Das OnePlus 6T braucht einen anderen Bootloader. Auch wenn mehrere Modelle dasselbe Systemimage nutzen, muss U-Boot genau zu deinem Gerät passen.

### 1. Computer vorbereiten

Du brauchst einen entsperrten Bootloader, ein geladenes Smartphone und ein zuverlässiges USB-Datenkabel. Auf einem Computer mit Debian oder Ubuntu öffnest du ein Terminal und führst diese Befehle aus.

```sh
sudo apt install fastboot unzip xz-utils
mkdir -p ~/Tuxphone
cd ~/Tuxphone
```

### 2. Dateien herunterladen und prüfen

Speichere beide ZIP-Dateien im leeren Ordner `~/Tuxphone`.

- **Systemimage** – Öffne nach der Freigabe den angegebenen Lauf in [GitHub Actions](https://github.com/LiohMoeller/Tuxphone/actions/workflows/preview.yml). Melde dich bei GitHub an und lade unter «Artifacts» die Datei `Tuxphone-sdm845-preview.zip` herunter. Ein grüner Haken allein ist keine Freigabe.
- **Bootloader** – Lade [U-Boot für das OnePlus 6](https://gitlab.nura.eco/tauchgang/u-boot/-/jobs/1616175/artifacts/download?file_type=archive) herunter und speichere das Archiv als `artifacts.zip`.

```sh
unzip Tuxphone-sdm845-preview.zip
unzip -j artifacts.zip binaries/u-boot-oneplus-enchilada.img
sha256sum -c SHA256SUMS
echo '9ecf774f90c98c607ebe60a5b128f06ad09a22eb736c7976f09cf4ac797b8ae3  u-boot-oneplus-enchilada.img' | sha256sum -c -
```

Fahre nur fort, wenn **alle Dateien mit `OK` bestätigt** wurden. Entpacke dann das Systemimage.

```sh
xz -dk Tuxphone_*.img.xz
```

### 3. Smartphone verbinden

Schalte das OnePlus 6 aus. Halte die Lauter-Taste und die Einschalttaste gleichzeitig gedrückt, bis der Fastboot-Modus erscheint. Verbinde das Telefon per USB mit dem Computer.

```sh
fastboot devices
fastboot getvar unlocked
fastboot getvar current-slot
```

Prüfe, dass genau ein Gerät angezeigt wird, der Bootloader entsperrt ist und als aktiver Slot `a` oder `b` erscheint. Bei unklarer Ausgabe bitte hier aufhören.

### 4. U-Boot und Tuxphone flashen

**Ab hier wird dein Smartphone überschrieben.** Führe nur den Befehl für deinen aktiven Slot aus. Warte nach jedem Schritt auf `OKAY`. Brich bei einem Fehler ab.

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
fastboot -S 100M flash userdata Tuxphone_*.img
fastboot reboot
```

## Apps installieren

Im **TuxOS Store** kannst du Apps auf Flathub suchen, installieren, aktualisieren und entfernen. Die Apps werden in deinem persönlichen Benutzerkonto installiert.

Für Android-Apps ist **Waydroid** vorinstalliert. Öffne Waydroid bei bestehender WLAN-Verbindung, um die benötigten Android-Dateien herunterzuladen. Die Einrichtung wurde auf den aufgeführten Geräten noch nicht getestet.

## Wie bekomme ich Updates?

Montags wird ein neues Vorschau-Image gebaut. Tuxphone kann Systemupdates derzeit noch nicht direkt auf dem Smartphone installieren. Über den TuxOS Store aktualisierst du deine Flatpak-Apps.

## Hilfe und Lizenzen

Bei Problemen kannst du [einen Fehler melden](https://github.com/LiohMoeller/Tuxphone/issues). Gib dein Modell, die Image-Version und die genaue Fehlermeldung an. Entferne vorher Seriennummern und persönliche Daten.

[VibeOS](https://vibeos.top) © 2026 pulpoff <pashkovsky@gmail.com>. Für die kommerzielle Nutzung gelten die [Lizenzbedingungen von VibeOS](https://github.com/pulpoff/vibeos/blob/main/LICENSE). Die [Lizenzhinweise zum TuxOS Store](store/LICENSE.upstream) findest du im Repository.
