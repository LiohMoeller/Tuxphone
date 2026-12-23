# Tuxphone mobile Backup KCM

The backend (mobile/backupctl.py) is vendored without changes from
TuxOS commit 50ea7d65c0b28c7b86739d3c6f21feb8c2296eee,
backup-kcm/backupctl.py. It selects the mobile product by installed path
(/usr/lib/tuxphone), rejects local repositories, and uses its own unit names,
tag, configuration and Tuxphone-Recovered destination. The app manifest format,
retention and network policies are shared with TuxOS. Keep the common backend
in sync with the upstream project; the Kirigami UI is independently adapted to
a narrow touch screen. Backup capability is optional and off until configured.
