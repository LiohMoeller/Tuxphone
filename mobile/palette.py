"""Mirror one preference for the pre-login session, as the logged-in owner."""
from pathlib import Path
import subprocess

state = Path('/var/lib/tuxphone')
if (state / 'owner').read_text().strip() == Path.home().name:
    scheme = subprocess.check_output(
        ['kreadconfig6', '--file', 'kdeglobals', '--group', 'General', '--key', 'ColorScheme'],
        text=True).strip()
    if scheme in ('BreezeLight', 'BreezeDark'):
        (state / 'palette').write_text(scheme + '\n')
