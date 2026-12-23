# Tuxphone

[Deutsch](README.md) · [English](README.en.md) · [Français](README.fr.md) · [Italiano](README.it.md) · Español · [Nederlands](README.nl.md) · [Português](README.pt.md) · [日本語](README.ja.md)

Tuxphone combina KDE Plasma Mobile y Wayland con Debian Sid inmutable. Usa perfiles de BengalOS y cifra tu carpeta personal con LUKS2.

> [!WARNING]
> Versión alfa para OnePlus 6 y Pixel 3a (se excluyen 6T y XL). Haz una copia externa de tus datos y prepara una imagen de recuperación. **Se borrarán todos los datos del teléfono. Comprueba el modelo y el menú Fastboot.** El desbloqueo también borra todos los datos. ¡Haz una copia antes! Un fallo puede impedir el arranque. Si tienes dudas, detente.

## Modelos de dispositivo

| Modelos | Android | SoC | Installer |
| --- | --- | --- | --- |
| OnePlus 6 | enchilada | sdm845 | Alpha |
| Google Pixel 3a | sargo | sdm670 | Alpha |
| Fairphone 5 | fp5 | sc7280 | Previsto |
| SHIFTphone 8 | otter | sc7280 | Previsto |

Los modelos previstos aún no tienen un paquete de instalación aprobado.

## [Descarga y sumas de verificación](https://github.com/LiohMoeller/Tuxphone-Installer/releases/latest)

[Linux AppImage](https://github.com/LiohMoeller/Tuxphone-Installer/releases/latest/download/TuxPhone-Installer-x86_64.AppImage) · [Debian / Ubuntu DEB](https://github.com/LiohMoeller/Tuxphone-Installer/releases/latest/download/tuxphone-installer_amd64.deb) · [Windows EXE](https://github.com/LiohMoeller/Tuxphone-Installer/releases/latest/download/TuxPhone-Installer-Windows-x64.exe) · [macOS Intel ZIP](https://github.com/LiohMoeller/Tuxphone-Installer/releases/latest/download/TuxPhone-Installer-macOS-x64.zip)

Asegúrate de tener al menos **7 GB de espacio libre** en tu ordenador. El instalador ya incluye ADB y Fastboot. Antes de abrirlo, compara la suma de comprobación del archivo descargado con la indicada arriba.

- **Linux** (Intel o AMD de 64 bits): concede permisos de ejecución al AppImage y ábrelo. En Debian o Ubuntu también puedes instalar el paquete DEB; esto puede requerir permisos de administrador. Después, abre el instalador como usuario normal, sin `sudo`.
- **Windows** (Intel o AMD de 64 bits): abre el archivo EXE descargado. Windows SmartScreen puede mostrar una advertencia al iniciarlo por primera vez.
- **macOS** (Mac Intel): descomprime el ZIP y abre la aplicación. macOS puede avisar de que no puede verificar al desarrollador.

Las versiones para Windows y macOS aún no están firmadas digitalmente. Verifica con especial cuidado la suma de comprobación antes de abrirlas.

*Las capturas usan datos simulados de dispositivo, versión y progreso.*

### 1. Conecta el teléfono

Conecta un solo teléfono por USB. Activa la depuración USB en Android y permite el acceso en el teléfono. **Detectar dispositivo** → **Reiniciar en Fastboot** → **Detectar dispositivo**. En Fastboot se comprueba el identificador del producto.

![Conecta el teléfono](docs/installer/es/1.png)

### 2. Elegir modelo

Fastboot · SDM845 · Comprueba el modelo en el teléfono. Un fallo puede impedir el arranque. Si tienes dudas, detente.

![Elegir modelo](docs/installer/es/2.png)

### 3. Instalar U-Boot (primera instalación)

Escribe «OnePlus 6». El modelo OnePlus 6T no es compatible. Desmarca solo si ya tienes la misma versión de U-Boot. La preparación no escribe en el teléfono.

![Instalar U-Boot (primera instalación)](docs/installer/es/3.png)

### 4. Elegir versión

**Actualizar** · Al actualizar la lista se selecciona la versión compatible más reciente. Revisa la fecha y las novedades.

![Elegir versión](docs/installer/es/4.png)

### 5. Descargando el sistema

Haz clic en **Siguiente**. El instalador descarga el sistema en tu ordenador, comprueba la suma de verificación y extrae la imagen. Mantén conectado el cable USB. La descarga puede tardar unos minutos, según tu conexión. En este paso todavía no se escribe nada en el teléfono.

En Linux, los archivos se guardan temporalmente en `~/.cache/tuxphone-installer` (o en `$XDG_CACHE_HOME/tuxphone-installer`, si está configurado). Si no hay suficiente espacio o no se puede usar esa carpeta, el instalador utiliza el directorio temporal del sistema, normalmente `/tmp`. Al cerrar el instalador normalmente, se eliminan los archivos descargados y extraídos.

![Descargando el sistema](docs/installer/es/5.png)

### 6. Gestor de arranque bloqueado

El desbloqueo también borra todos los datos. ¡Haz una copia antes! Activa el desbloqueo OEM en las opciones de desarrollador de Android. Escribe UNLOCK y confirma en el teléfono. Sigue las instrucciones del teléfono, vuelve a Fastboot y comprueba el bloqueo de nuevo.

### 7. Confirmar instalación

Se borrarán todos los datos del teléfono. Comprueba el modelo y el menú Fastboot. Comprueba la versión y la ranura de destino. Acepta la última solicitud solo si ves el menú completo de Fastboot. Mantén el cable conectado hasta el reinicio.

**Copia realizada y teléfono verificado** → **Escribe FLASH** → **Revisar instalación**

### USB · ADB · Fastboot

Comprueba los permisos USB en Linux o el controlador en Windows. Si hay cortes, revisa el ahorro de energía.

Debian / Ubuntu · `android-sdk-platform-tools-common` · [TLP USB](https://linrunner.de/tlp/settings/usb.html#usb-denylist)

## Primer inicio

Espera al asistente aunque el teléfono se reinicie. Introduce tu nombre. Introduce dos veces un PIN de 4 a 16 dígitos, preferiblemente ocho o más al azar. Protege tu carpeta cifrada. Si lo pierdes, puedes perder tus datos.

Puedes cambiar el nombre, la imagen y el PIN en los ajustes móviles, en Perfil de usuario. Las instalaciones nuevas usan internamente el nombre Unix `user`; las cuentas existentes conservan su identificador.

## QEMU · ARM64 · 4 GiB RAM · 40 GiB QCOW2

Instala los paquetes correspondientes y ejecuta el bloque de Bash para descargar, verificar e iniciar la imagen ARM64. Usa un PIN de prueba. Al cerrar se pierden los cambios. Nunca instales el archivo QCOW2 en el teléfono.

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

## Aplicaciones y actualizaciones

Discover instala y actualiza aplicaciones Flatpak de Flathub. Si la lista está vacía, conéctate a la red wifi y vuelve a abrir Discover. Waydroid descarga Android por wifi y aún no se ha probado. Usa estos comandos para buscar e instalar actualizaciones del sistema.

```sh
updatectl check
updatectl update
```

## SSH

Tras iniciar sesión, copia solo la clave pública en ~/client.pub y compara su huella con la original antes de añadirla. Inicia SSH con tu PIN. En una red de confianza, comprueba la huella ED25519 antes de aceptar la conexión. Detén el servidor al terminar.

**Teléfono**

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

**Ordenador**

`ssh username@phone-ip`

**Teléfono**

```sh
sudo systemctl stop ssh.service
```

## Ayuda y créditos

[GitHub Issues](https://github.com/LiohMoeller/Tuxphone/issues) · [VibeOS](mobile/CREDITS)
