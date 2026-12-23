# Tuxphone

[Deutsch](README.md) · [English](README.en.md) · [Français](README.fr.md) · [Italiano](README.it.md) · [Español](README.es.md) · [Nederlands](README.nl.md) · Português · [日本語](README.ja.md)

O Tuxphone combina KDE Plasma Mobile e Wayland com o Debian Sid imutável. Usa perfis do BengalOS e protege sua pasta pessoal com criptografia LUKS2.

> [!WARNING]
> Versão alfa para OnePlus 6 e Pixel 3a (exceto 6T e XL). Faça um backup externo e prepare uma imagem de recuperação. **Todos os dados do celular serão apagados. Confira o modelo e o menu Fastboot.** O desbloqueio também apaga todos os dados. Faça um backup antes! Uma falha pode impedir a inicialização. Em caso de dúvida, pare.

## Modelos de dispositivo

| Modelos | Android | SoC | Installer |
| --- | --- | --- | --- |
| OnePlus 6 | enchilada | sdm845 | Alpha |
| Google Pixel 3a | sargo | sdm670 | Alpha |
| Fairphone 5 | fp5 | sc7280 | Previsto |
| SHIFTphone 8 | otter | sc7280 | Previsto |

Os modelos previstos ainda não têm pacote de instalação aprovado.

## [Download e somas de verificação](https://github.com/LiohMoeller/Tuxphone-Installer/releases/latest)

[Linux AppImage](https://github.com/LiohMoeller/Tuxphone-Installer/releases/latest/download/TuxPhone-Installer-x86_64.AppImage) · [Debian / Ubuntu DEB](https://github.com/LiohMoeller/Tuxphone-Installer/releases/latest/download/tuxphone-installer_amd64.deb) · [Windows EXE](https://github.com/LiohMoeller/Tuxphone-Installer/releases/latest/download/TuxPhone-Installer-Windows-x64.exe) · [macOS Intel ZIP](https://github.com/LiohMoeller/Tuxphone-Installer/releases/latest/download/TuxPhone-Installer-macOS-x64.zip)

Reserve pelo menos **7 GB de espaço livre** no seu computador. O instalador já inclui ADB e Fastboot. Antes de abri-lo, compare a soma de verificação do arquivo baixado com a indicada acima.

- **Linux** (Intel ou AMD de 64 bits): torne o AppImage executável e abra-o. No Debian ou Ubuntu, você também pode instalar o pacote DEB, o que pode exigir permissões de administrador. Depois, abra o instalador como usuário normal, sem `sudo`.
- **Windows** (Intel ou AMD de 64 bits): abra o arquivo EXE baixado. O Windows SmartScreen pode exibir um aviso na primeira execução.
- **macOS** (Mac Intel): extraia o arquivo ZIP e abra o aplicativo. O macOS pode avisar que não consegue verificar o desenvolvedor.

As versões para Windows e macOS ainda não têm assinatura digital. Por isso, verifique com atenção a soma de verificação antes de abri-las.

*As capturas usam dados simulados de dispositivo, versão e progresso.*

### 1. Conecte o celular

Conecte apenas um celular por USB. Ative a depuração USB no Android e permita o acesso no celular. **Detectar dispositivo** → **Reiniciar no Fastboot** → **Detectar dispositivo**. No Fastboot, o instalador verifica o identificador do produto.

![Conecte o celular](docs/installer/pt/1.png)

### 2. Escolher modelo

Fastboot · SDM845 · Confira o modelo no celular. Uma falha pode impedir a inicialização. Em caso de dúvida, pare.

![Escolher modelo](docs/installer/pt/2.png)

### 3. Instalar U-Boot (primeira instalação)

Digite “OnePlus 6”. O modelo OnePlus 6T não é compatível. Desmarque apenas se a mesma versão do U-Boot já estiver instalada. A preparação não grava nada no celular.

![Instalar U-Boot (primeira instalação)](docs/installer/pt/3.png)

### 4. Escolher versão

**Atualizar** · Atualizar a lista seleciona a versão compatível mais recente. Confira a data e as novidades.

![Escolher versão](docs/installer/pt/4.png)

### 5. Baixando o sistema

Clique em **Avançar**. O instalador baixa o sistema no seu computador, verifica a soma de verificação e extrai a imagem. Mantenha o cabo USB conectado. Dependendo da conexão, o download pode levar alguns minutos. Nesta etapa, nada é gravado no celular.

No Linux, os arquivos são armazenados temporariamente em `~/.cache/tuxphone-installer` (ou `$XDG_CACHE_HOME/tuxphone-installer`, se configurado). Se não houver espaço suficiente ou a pasta não puder ser usada, o instalador usa a pasta temporária do sistema, geralmente `/tmp`. Ao fechar o instalador normalmente, os arquivos baixados e extraídos são excluídos.

![Baixando o sistema](docs/installer/pt/5.png)

### 6. Bootloader bloqueado

O desbloqueio também apaga todos os dados. Faça um backup antes! Ative o desbloqueio de OEM nas opções do desenvolvedor do Android. Digite UNLOCK e confirme no celular. Siga as instruções no celular, volte ao Fastboot e verifique o bloqueio novamente.

### 7. Confirmar instalação

Todos os dados do celular serão apagados. Confira o modelo e o menu Fastboot. Confira a versão e o slot de destino. Aceite a última solicitação somente com o menu completo do Fastboot visível. Mantenha o cabo conectado até o aparelho reiniciar.

**Backup feito e celular verificado** → **Digite FLASH** → **Revisar instalação**

### USB · ADB · Fastboot

Confira as permissões USB no Linux ou o driver no Windows. Se a conexão travar, verifique a economia de energia.

Debian / Ubuntu · `android-sdk-platform-tools-common` · [TLP USB](https://linrunner.de/tlp/settings/usb.html#usb-denylist)

## Primeira inicialização

Aguarde o assistente mesmo que o aparelho reinicie. Digite seu nome. Digite duas vezes um PIN de 4 a 16 dígitos, de preferência oito ou mais dígitos aleatórios. Sem essa senha, você pode perder o acesso aos dados criptografados.

Você pode mudar seu nome, sua foto e seu PIN nas configurações móveis, em Perfil de usuário. As novas instalações usam internamente o nome Unix `user`; as contas existentes mantêm seu nome de usuário.

## QEMU · ARM64 · 4 GiB RAM · 40 GiB QCOW2

Instale os pacotes adequados e execute o bloco Bash para baixar, verificar e iniciar a imagem ARM64. Use um PIN de teste. Ao fechar, você perde as alterações. Nunca grave o arquivo QCOW2 no celular.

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

## Aplicativos e atualizações

O Discover instala e atualiza aplicativos Flatpak do Flathub. Se a lista estiver vazia, conecte-se ao Wi-Fi e reabra o Discover. O Waydroid baixa o Android por Wi-Fi e ainda precisa ser testado. Use estes comandos para procurar e instalar atualizações do sistema.

```sh
updatectl check
updatectl update
```

## SSH

Após entrar, copie apenas a chave pública para ~/client.pub e compare a impressão digital com a original antes de adicionar a chave. Inicie o SSH com seu PIN. Use uma rede confiável e confira a impressão digital ED25519 antes de aceitar a conexão. Pare o servidor ao terminar.

**Celular**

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

**Computador**

`ssh username@phone-ip`

**Celular**

```sh
sudo systemctl stop ssh.service
```

## Ajuda e créditos

[GitHub Issues](https://github.com/LiohMoeller/Tuxphone/issues) · [VibeOS](mobile/CREDITS)
