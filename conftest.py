"""
conftest.py
-----------
pytest configuration and shared fixtures.
"""

import sys
from pathlib import Path

# Ensure project root is on sys.path so 'src' imports work
sys.path.insert(0, str(Path(__file__).parent))
