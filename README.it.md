# Tuxphone

[Deutsch](README.md) · [English](README.en.md) · [Français](README.fr.md) · Italiano · [Español](README.es.md) · [Nederlands](README.nl.md) · [Português](README.pt.md) · [日本語](README.ja.md)

Tuxphone unisce KDE Plasma Mobile e Wayland a Debian Sid immutabile. Usa i profili BengalOS e protegge la cartella personale con LUKS2.

> [!WARNING]
> Versione alfa per OnePlus 6 e Pixel 3a (esclusi 6T e XL). Salva i dati su un supporto esterno e prepara un’immagine di ripristino. **Tutti i dati del telefono saranno cancellati. Controlla il modello e il menu Fastboot.** Anche lo sblocco cancella tutti i dati. Prima esegui un backup! Un errore può impedire l’avvio. In caso di dubbi fermati.

## Modelli di dispositivo

| Modelli | Android | SoC | Installer |
| --- | --- | --- | --- |
| OnePlus 6 | enchilada | sdm845 | Alpha |
| Google Pixel 3a | sargo | sdm670 | Alpha |
| Fairphone 5 | fp5 | sc7280 | Previsto |
| SHIFTphone 8 | otter | sc7280 | Previsto |

Per i modelli previsti non è ancora disponibile un pacchetto approvato.

## [Download e somme di controllo](https://github.com/LiohMoeller/Tuxphone-Installer/releases/latest)

[Linux AppImage](https://github.com/LiohMoeller/Tuxphone-Installer/releases/latest/download/TuxPhone-Installer-x86_64.AppImage) · [Debian / Ubuntu DEB](https://github.com/LiohMoeller/Tuxphone-Installer/releases/latest/download/tuxphone-installer_amd64.deb) · [Windows EXE](https://github.com/LiohMoeller/Tuxphone-Installer/releases/latest/download/TuxPhone-Installer-Windows-x64.exe) · [macOS Intel ZIP](https://github.com/LiohMoeller/Tuxphone-Installer/releases/latest/download/TuxPhone-Installer-macOS-x64.zip)

Assicurati di avere almeno **7 GB di spazio libero** sul computer. ADB e Fastboot sono già inclusi nel programma di installazione. Prima di avviarlo, confronta il checksum del file scaricato con quello indicato sopra.

- **Linux** (Intel o AMD a 64 bit): rendi eseguibile l’AppImage e aprila. Su Debian o Ubuntu puoi invece installare il pacchetto DEB, eventualmente con i privilegi di amministratore. Avvia poi il programma come utente normale, senza `sudo`.
- **Windows** (Intel o AMD a 64 bit): apri il file EXE scaricato. Windows SmartScreen potrebbe mostrare un avviso al primo avvio.
- **macOS** (Mac Intel): estrai il file ZIP e apri l’app. macOS potrebbe segnalare che non è possibile verificare lo sviluppatore.

Le versioni per Windows e macOS non sono ancora firmate digitalmente. Verifica quindi con particolare attenzione il checksum prima di avviarle.

*Le schermate mostrano dati simulati per dispositivo, versione e avanzamento.*

### 1. Collega il telefono

Collega un solo telefono tramite USB. Attiva il debug USB in Android e autorizza l’accesso sul telefono. **Rileva dispositivo** → **Riavvia in Fastboot** → **Rileva dispositivo**. In modalità Fastboot viene verificato l’ID del prodotto.

![Collega il telefono](docs/installer/it/1.png)

### 2. Scegli modello

Fastboot · SDM845 · Verifica il modello sul telefono. Un errore può impedire l’avvio. In caso di dubbi fermati.

![Scegli modello](docs/installer/it/2.png)

### 3. Installa U-Boot (prima installazione)

Digita «OnePlus 6». Il modello OnePlus 6T non è supportato. Deseleziona solo se è già installata la stessa versione di U-Boot. La preparazione non scrive sul telefono.

![Installa U-Boot (prima installazione)](docs/installer/it/3.png)

### 4. Scegli versione

**Aggiorna** · Aggiornando l’elenco selezioni l’ultima versione compatibile. Controlla la data e le novità.

![Scegli versione](docs/installer/it/4.png)

### 5. Download del sistema

Fai clic su **Avanti**. Il programma scarica il sistema sul computer, verifica il checksum ed estrae l’immagine. Lascia collegato il cavo USB. Il download può richiedere alcuni minuti, a seconda della connessione. In questa fase non viene scritto nulla sul telefono.

Su Linux, i file vengono salvati temporaneamente in `~/.cache/tuxphone-installer` (oppure in `$XDG_CACHE_HOME/tuxphone-installer`, se configurato). Se lo spazio è insufficiente o la cartella non è utilizzabile, il programma usa la cartella temporanea del sistema, di solito `/tmp`. I file scaricati ed estratti vengono eliminati alla normale chiusura del programma.

![Download del sistema](docs/installer/it/5.png)

### 6. Bootloader bloccato

Anche lo sblocco cancella tutti i dati. Prima esegui un backup! Attiva lo sblocco OEM nelle opzioni sviluppatore di Android. Digita UNLOCK e conferma sul telefono. Segui le istruzioni sul telefono, torna in Fastboot e verifica di nuovo lo stato di blocco.

### 7. Conferma installazione

Tutti i dati del telefono saranno cancellati. Controlla il modello e il menu Fastboot. Verifica versione e slot di destinazione. Accetta la richiesta finale solo con il menu Fastboot completo. Lascia collegato il cavo fino al riavvio.

**Dati salvati e telefono verificato** → **Digita FLASH** → **Verifica installazione**

### USB · ADB · Fastboot

Verifica i permessi USB su Linux o il driver su Windows. In caso di interruzioni controlla il risparmio energetico.

Debian / Ubuntu · `android-sdk-platform-tools-common` · [TLP USB](https://linrunner.de/tlp/settings/usb.html#usb-denylist)

## Primo avvio

Attendi la procedura guidata anche se il telefono si riavvia. Inserisci il tuo nome. Inserisci due volte un PIN di 4–16 cifre, preferibilmente almeno otto casuali. Protegge la cartella cifrata. Se lo perdi rischi di perdere i dati.

Puoi modificare nome, immagine e PIN nelle impostazioni mobili, nella sezione Profilo utente. Le nuove installazioni usano internamente il nome Unix `user`; gli account esistenti mantengono il nome utente.

## QEMU · ARM64 · 4 GiB RAM · 40 GiB QCOW2

Installa i pacchetti adatti ed esegui il blocco Bash per scaricare, verificare e avviare l’immagine ARM64. Usa un PIN di prova. Alla chiusura perdi le modifiche. Non installare mai il file QCOW2 sul telefono.

| OS | QEMU |
| --- | --- |
| Debian / Ubuntu | `sudo apt install qemu-system-arm qemu-system-gui qemu-efi-aarch64 curl` |
| Arch Linux | `sudo pacman -Syu qemu-full edk2-aarch64 curl` |
| Fedora | `sudo dnf install qemu-system-aarch64 qemu-ui-gtk edk2-aarch64 curl` |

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

## App e aggiornamenti

Discover installa e aggiorna i Flatpak da Flathub. Se l’elenco è vuoto, connettiti al Wi-Fi e riapri Discover. Waydroid scarica Android tramite Wi-Fi ed è ancora da testare. Usa questi comandi per cercare e installare gli aggiornamenti di sistema.

```sh
updatectl check
updatectl update
```

## SSH

Dopo l’accesso copia solo la chiave pubblica in ~/client.pub e confrontane l’impronta con l’originale prima di aggiungerla. Avvia SSH con il PIN. Su una rete fidata verifica l’impronta ED25519 prima di accettare la connessione. Arresta il server dopo la prova.

**Telefono**

`ssh-keygen -lf ~/client.pub`

```sh
install -d -m 700 ~/.ssh
touch ~/.ssh/authorized_keys
chmod 600 ~/.ssh/authorized_keys
cat ~/client.pub >> ~/.ssh/authorized_keys
```

```sh
sudo systemctl start ssh.service
```

```sh
ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub
```

**Computer**

`ssh username@phone-ip`

**Telefono**

```sh
sudo systemctl stop ssh.service
```

## Assistenza e crediti

[GitHub Issues](https://github.com/LiohMoeller/Tuxphone/issues) · [VibeOS](mobile/CREDITS)
