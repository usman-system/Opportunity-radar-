import os
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

os.environ.setdefault(
    "SECRET_KEY", "test-only-secret-key-9x8v7b6n5m4k3j2h1g0f-valid-entropy"
)
