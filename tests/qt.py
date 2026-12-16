"""Run both the setup and returning-user scenarios on an installed image."""
from pathlib import Path
import runpy

if __name__ == '__main__':
    runpy.run_path(str(Path(__file__).with_name('greeter.py')), run_name='__main__')
