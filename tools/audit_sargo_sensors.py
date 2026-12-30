"""Verify the immutable rotation integration in the actual signed /usr."""
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1] / "mobile/sargo-sensors/extra/usr"


def audit_sargo_sensors(usr, enabled):
    for source in sorted(SOURCE.rglob("*")):
        if not source.is_file():
            continue
        rel = source.relative_to(SOURCE)
        installed = usr / rel
        if enabled:
            if installed.is_symlink() or not installed.is_file() or installed.read_bytes() != source.read_bytes():
                raise ValueError(f"Missing or altered Sargo sensor configuration: {rel}")
        elif installed.exists() or installed.is_symlink():
            raise ValueError(f"Sargo sensor configuration on unrelated target: {rel}")
    print("Sargo sensor configuration verified:" if enabled else "Sargo sensor configuration absent:", usr)
