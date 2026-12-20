# Signierte Plasma-Mobile-Images und OTA-Updates

Führe einmalig auf deinem Linux-Rechner im Checkout `bash ota/setup-plasma.sh` aus. Du brauchst GitHub CLI, GnuPG, OpenSSL und ein beschreibbares `/dev/shm`. Für GitHub genügt ein Fine-grained-Token für `LiohMoeller/Tuxphone` mit Lese- und Schreibzugriff auf «Secrets». Das Skript prüft die verschlüsselte Sicherung und lädt das Schlüsselbündel als `TUXPHONE_PLASMA_OTA_SIGNING_V1` hoch. Wenn das Secret bereits vorhanden ist, beendet es sich.

Die verschlüsselte Sicherung liegt unter `~/.config/tuxphone/plasma-sdm845-signing.tar.gpg` oder unter `$XDG_CONFIG_HOME/tuxphone/plasma-sdm845-signing.tar.gpg`. Sichere diese Datei offline und verwahre das Passwort getrennt. Workflow-Schreibrechte erlauben den Zugriff auf das Secret über einen Workflow. Prüfe Änderungen an Build- und Workflow-Dateien vor der Freigabe.

Der Workflow `preview.yml` erstellt für SDM845 ein Flash-Artefakt und separate OTA-Dateien. Vergleiche für die OTA-Dateien den Fingerabdruck von `public.gpg` mit dem bei der Schlüsselerstellung angezeigten Fingerabdruck. Prüfe anschliessend die Signatur von `SHA256SUMS` mit `gpgv --keyring "$PWD/public.gpg" SHA256SUMS.gpg SHA256SUMS` und dann die Dateien mit `sha256sum -c SHA256SUMS`. Die Flash-Anleitung steht in der [README](../README.md).

Der Release-Tag für reguläre OTA-Dateien lautet `ota-plasma-sdm845`. Montags baut der Workflow die Images, veröffentlicht jedoch kein OTA automatisch. Gib die ID eines erfolgreichen vollständigen main-Builds erst nach der Hardwareprüfung beim manuellen Workflow-Start als `run_id` an. Dazu müssen Vorabtests, QEMU-Preview, QEMU-OTA, alle drei Geräte-Builds und der Release erfolgreich sein. Eine bestehende OTA-Quarantäne bleibt verbindlich.

Der OTA-Hardwaretest steht aus. Für den ersten Test brauchst du ein signiertes Flash-Image und ein neueres Release im selben Kanal. Öffne auf dem Telefon als angemeldeter Benutzer ein Terminal und prüfe mit `updatectl check`, ob das Update angeboten wird. Installiere das angebotene Systemupdate mit `updatectl update` und starte danach manuell neu. Prüfe die neue Version sowie Anmeldung, Apps und persönliche Daten.

## Offen

- Systemupdates in Discover integrieren, sobald der OTA-Ablauf mit `updatectl` auf dem OnePlus 6 bestätigt ist.

## Gemeinsamer Plasma-Build

Der Job phone baut SDM845, SDM670 und SC7280 als Matrix. SDM845 verwendet das bestehende Plasma-Schlüsselbündel, SDM670 und SC7280 verwenden ihre jeweiligen Plattformschlüssel aus TUXPHONE_SIGNING_V1. Die Hashes der öffentlichen Schlüssel in verify-platform.sh verhindern eine Verwechslung. Fehlende Schlüssel führen zum Abbruch.

Der gemeinsame Preview-Release enthält die getrennten Flash-Dateien für OnePlus 6 und Pixel 3a (sargo) sowie QEMU. Der historische Tag-Präfix oneplus6-preview bleibt für ältere Clients erhalten. Die Flash-Dateien für SC7280 sind ebenfalls im Preview-Release enthalten. Die OTA-Freigabe bleibt an den QEMU-OTA-Test und die bestehende Veröffentlichungseinstellung gebunden. Zielkanäle sind ota-plasma-sdm845, ota-plasma-sdm670 und ota-plasma-sc7280. Die alten ota-sdm* und ota-sc* werden nicht überschrieben.

## Emergency quarantine — SDM845 (2026-12-15)

**STOP: OnePlus 6 OTA is not safe to deploy.** The hardware installation of `20261215123516` reached `Done` but rebooted into Qualcomm CrashDump Mode. The concrete cause and integrity of the two installed versions are not yet established. The OTA feed currently lacks `SHA256SUMS` (removed as a temporary emergency brake), while the previously uploaded images and signatures remain available for forensics. Do not regenerate or upload that manifest. `ota/publish-plasma.sh` now rejects SDM845 before modifying any release, including scheduled and manually requested publication. Do not remove that quarantine until a verified end-to-end update and reboot on a physical OnePlus 6 have been explicitly approved by the owner.

Do **not** run the normal installer or `fastboot flash userdata`, `fastboot erase dtbo`, `fastboot set_active`, or repartition the phone as a recovery shortcut: the existing `Tuxphone-home` contains persistent LUKS2 user data. The observed GPT has `Tuxphone-root`, `esp` and separate `tp-20261214190123{,-v,-vs}` and `tp-20261215123516{,-v,-vs}` sets. Their presence alone does not prove any set bootable. The device has subsequently booted into Plasma after a full power-off; keep it running and collect only read-only data until the boot chain, EFI entry selection, partition identities, verity signatures and the working-version kernel/DTB have been checked against their authenticated build artifacts. In particular, the standard OnePlus 6 flash script **erases userdata and is not a recovery tool**.

The software QEMU OTA test is not a hardware boot qualification; its successful result cannot approve an SDM845 release. Recovery and any boot/EFI writes require the owner's explicit approval and a validated rollback plan. Other SOC OTA feeds are outside this quarantine.

### Hardware follow-up — 2026-12-15

After a complete power-off and power-on, the phone booted into Plasma. `/usr/lib/os-release` reports both VERSION_ID and IMAGE_VERSION as `20261215123516`, variant `sdm845`. `bootctl status` identifies the same UKI under `/EFI/Linux/Tuxphone_20261215123516_arm64.efi`, with ESP at `/boot`, systemd-boot 262.2 and U-Boot UEFI 2.110. The default entry reports kernel `7.2.0-next-20260820-sdm845+`. Thus this successful boot is not a rollback. The initial unprivileged ESP access errors were permission errors, not evidence of filesystem corruption. Boot counting is supported; the successful entry has no remaining-tries suffix, which alone does not establish what happened on the failed boot.

The distinction between warm reboot and cold power-on is now a leading hypothesis, not a proven cause. The default entry also displays duplicate `usrhash=` and `systemd.image_policy=` parameters; the pinned upstream immutable profile intentionally clears usrhash for partition-label dissection, so do not remove that override blindly. Inspect the effective policy and actual UKI sections before changing it. Previous boot journal, pstore and current command line have already been requested from the owner; do not repeat the request without new evidence. No device writes or public SDM845 OTA publication are authorised.
