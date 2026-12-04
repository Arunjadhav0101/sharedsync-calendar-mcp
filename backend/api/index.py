import sys
from pathlib import Path

# Ensure backend/ is on sys.path when invoked from Vercel Python Serverless
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.main import app  # noqa: E402, F401
