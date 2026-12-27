# Desktop System Settings on Plasma Mobile

The image build sets Hidden=true in the exact canonical desktop System Settings
desktop entries under /usr/share/applications, preserving upstream translations,
actions and metadata. The mobile settings launcher and KCMs are not modified.
The previous higher-priority XDG tombstone could be discarded by KService;
modifying the canonical immutable entry avoids that fallback.

The runtime helper no longer scans or rewrites personal application entries.
A deliberately visible personal XDG desktop file takes precedence over the
system entry; we respect that user choice rather than mutate or replace it.
Previously hidden personal files stay byte-identical across relogin and signed
OTA. The system leaves ordinary KDE cache handling to upstream on login.

The donation reminder no longer imports annual dates from previous draft or
KDE state. Current first-seen, last-shown and opt-out values remain valid, a
new state has the ordinary grace period, and current duplicate/policy guards
remain in place. Other old configuration and persistent markers are not removed.
