# Tuxphone

[Deutsch](README.md) · [English](README.en.md) · [Français](README.fr.md) · [Italiano](README.it.md) · [Español](README.es.md) · [Nederlands](README.nl.md) · [Português](README.pt.md) · 日本語

Tuxphone は、読み取り専用の Debian Sid をベースに、Wayland 上で KDE Plasma Mobile を動かす OS です。BengalOS の端末プロファイルを利用し、ホームディレクトリを LUKS2 で暗号化します。

> [!WARNING]
> OnePlus 6とPixel 3a向けのアルファ版です（6TとXLは対象外）。外部にデータをバックアップし、復旧用イメージを用意してください。 **端末の全データが消去されます。機種とFastbootメニューを確認してください。** ロック解除でも全データが消去されます。事前にバックアップしてください。 失敗すると起動できなくなるおそれがあります。不明な点があれば中止してください。

## 端末の機種

| 機種一覧 | Android | SoC | Installer |
| --- | --- | --- | --- |
| OnePlus 6 | enchilada | sdm845 | Alpha |
| Google Pixel 3a | sargo | sdm670 | Alpha |
| Fairphone 5 | fp5 | sc7280 | 対応予定 |
| SHIFTphone 8 | otter | sc7280 | 対応予定 |

対応予定の機種には、承認済みのインストールパッケージがまだありません。

## [ダウンロードとチェックサム](https://github.com/LiohMoeller/Tuxphone-Installer/releases/latest)

[Linux AppImage](https://github.com/LiohMoeller/Tuxphone-Installer/releases/latest/download/TuxPhone-Installer-x86_64.AppImage) · [Debian / Ubuntu DEB](https://github.com/LiohMoeller/Tuxphone-Installer/releases/latest/download/tuxphone-installer_amd64.deb) · [Windows EXE](https://github.com/LiohMoeller/Tuxphone-Installer/releases/latest/download/TuxPhone-Installer-Windows-x64.exe) · [macOS Intel ZIP](https://github.com/LiohMoeller/Tuxphone-Installer/releases/latest/download/TuxPhone-Installer-macOS-x64.zip)

コンピューターに **7 GB 以上の空き容量**を確保してください。ADB と Fastboot はインストーラーに含まれています。起動する前に、ダウンロードしたファイルのチェックサムを上記のチェックサムと照合してください。

- **Linux**（64 ビットの Intel または AMD）：AppImage に実行権限を付けて開きます。Debian や Ubuntu では、代わりに DEB パッケージをインストールできます。このとき管理者権限が必要な場合があります。その後、インストーラーは `sudo` を使わず、通常のユーザーとして起動してください。
- **Windows**（64 ビットの Intel または AMD）：ダウンロードした EXE ファイルを開きます。初回起動時に Windows SmartScreen の警告が表示される場合があります。
- **macOS**（Intel Mac）：ZIP ファイルを展開し、アプリを開きます。開発元を確認できないという警告が表示される場合があります。

Windows 版と macOS 版はまだデジタル署名されていません。起動前にチェックサムを念入りに確認してください。

*画面例の端末情報、バージョン、進捗状況は説明用のサンプルです。*

### 1. 端末を接続してください

USBで端末を1台だけ接続し、AndroidのUSBデバッグを有効にして端末でアクセスを許可してください。 **端末を検出** → **Fastbootで再起動** → **端末を検出**. Fastbootで製品IDを確認します。

![端末を接続してください](docs/installer/ja/1.png)

### 2. 機種を選択

Fastboot · SDM845 · 端末で機種を確認してください。 失敗すると起動できなくなるおそれがあります。不明な点があれば中止してください。

![機種を選択](docs/installer/ja/2.png)

### 3. U-Bootをインストール（初回）

「OnePlus 6」と入力してください。OnePlus 6Tには対応していません。 同じバージョンのU-Bootがインストール済みの場合のみチェックを外してください。準備中は端末に書き込みません。

![U-Bootをインストール（初回）](docs/installer/ja/3.png)

### 4. バージョンを選択

**更新** · 一覧を更新すると最新の対応版が選ばれます。公開日と変更点を確認します。

![バージョンを選択](docs/installer/ja/4.png)

### 5. システムをダウンロード中

**次へ** をクリックします。インストーラーはコンピューターにシステムをダウンロードし、チェックサムを検証してイメージを展開します。USB ケーブルは接続したままにしてください。インターネット接続によっては、ダウンロードに数分かかります。この段階では端末への書き込みは行われません。

Linux では `~/.cache/tuxphone-installer`（設定されている場合は `$XDG_CACHE_HOME/tuxphone-installer`）にファイルを一時保存します。空き容量が不足している場合や、そのフォルダーを使えない場合は、システムの一時フォルダー（通常は `/tmp`）が使われます。インストーラーを通常どおり終了すると、ダウンロードしたファイルや展開したファイルが削除されます。

![システムをダウンロード中](docs/installer/ja/5.png)

### 6. ブートローダーはロックされています

ロック解除でも全データが消去されます。事前にバックアップしてください。 Androidの開発者向けオプションでOEMロック解除を有効にし、UNLOCKと入力して端末で確認してください。 端末の指示に従い、Fastbootに戻ってロック状態を再確認してください。

### 7. インストールの確認

端末の全データが消去されます。機種とFastbootメニューを確認してください。 バージョンと書き込み先スロットを確認します。Fastboot メニューがすべて表示されている場合のみ最終確認を承認し、再起動までケーブルを抜かないでください。

**バックアップと端末の確認が完了しました** → **FLASHと入力** → **インストール内容を確認**

### USB · ADB · Fastboot

Linux では USB アクセス権を、Windows ではドライバーを確認します。接続が途切れる場合は省電力設定も確認してください。

Debian / Ubuntu · `android-sdk-platform-tools-common` · [TLP USB](https://linrunner.de/tlp/settings/usb.html#usb-denylist)

## 初回起動

再起動しても設定画面が開くまで待ちます。名前を入力します。4～16 桁の PIN を 2 回入力します。ランダムな数字 8 桁以上を推奨します。忘れると暗号化されたデータにアクセスできなくなるおそれがあります。

モバイル設定のユーザープロフィールで、名前、画像、PIN を変更できます。新規インストールでは内部の Unix アカウント名は `user` です。既存のアカウント名は変更されません。

## QEMU · ARM64 · 4 GiB RAM · 40 GiB QCOW2

必要なパッケージをインストールし、次の Bash コマンドで ARM64 イメージをダウンロード、検証、起動します。テスト用の PIN を使います。終了すると変更は失われます。QCOW2 ファイルを実機に書き込まないでください。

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

## アプリと更新

Discover で Flathub の Flatpak アプリをインストール、更新できます。一覧が空なら Wi-Fi に接続して Discover を開き直します。Waydroid は Wi-Fi 経由で Android を取得しますが、実機では未検証です。次のコマンドでシステムの更新を確認し、適用します。

```sh
updatectl check
updatectl update
```

## SSH

ログイン後、公開鍵だけを ~/client.pub にコピーし、登録前に元の鍵と指紋を照合します。PIN で SSH を起動します。信頼できるネットワークで ED25519 指紋が一致した場合のみ接続を許可します。作業後はサーバーを停止します。

**端末側**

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

**パソコン側**

`ssh username@phone-ip`

**端末側**

```sh
sudo systemctl stop ssh.service
```

## サポートと画像の出典

[GitHub Issues](https://github.com/LiohMoeller/Tuxphone/issues) · [VibeOS](mobile/CREDITS)
