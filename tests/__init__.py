"""Tests run on the demo games (couchpick/demo.py) in a throwaway sandbox, offscreen:
make test"""

import os
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["COUCHPICK_DEMO_DIR"] = tempfile.mkdtemp(prefix="couchpick-tests-")

from couchpick import demo  # noqa: E402

demo.sandbox(sound=False)  # before anything imports couchpick.config
