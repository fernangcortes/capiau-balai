# -*- coding: utf-8 -*-
"""Entrada do executável (PyInstaller) e do modo dev."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.main import main

if __name__ == "__main__":
    main()
