"""Keep the known Tuxphone spinner while retaining all other upstream settings."""
from pathlib import Path
import configparser
import re
import sys


def normalize(path):
    original = path.read_text()
    parsed = configparser.ConfigParser(interpolation=None)
    parsed.read_string(original)
    settings = re.findall(r"(?mi)^[ \t]*theme[ \t]*=[^\r\n]*", original)
    if (settings not in (["Theme=phosh"], ["Theme=bengalos"], ["Theme=spinner"])
            or parsed.get("Daemon", "Theme", fallback="") != settings[0].split("=", 1)[1]):
        raise ValueError(f"Unexpected Plymouth theme declaration in {path}: {settings!r}")
    path.write_text(re.sub(r"(?m)^Theme=(phosh|bengalos|spinner)$", "Theme=spinner", original))


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("Specify root defaults and initrd configuration")
    for filename in sys.argv[1:]:
        normalize(Path(filename))
