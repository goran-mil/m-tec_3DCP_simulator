"""Entry point for the packaged executable (built with deploy/build_exe.py).

Same as `python -m simulator`; PyInstaller needs a plain script, not a package.
"""

import multiprocessing

from simulator.__main__ import main

if __name__ == "__main__":
    multiprocessing.freeze_support()  # required by PyInstaller on Windows
    main()
