"""Run the repository PAU test suite against this study's rebuilt binaries."""
from pathlib import Path
import sys

OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(OUT / "build"))

import verify_topk_au_exhaustive as original_suite

original_suite.ROOT = OUT
original_suite.SOURCE = OUT / "build" / "HANP-Miner-TopK-AU.cpp"
original_suite.BIN_AU = OUT / "build" / "hanp-topk.exe"
original_suite.BIN_TNOSP = OUT / "build" / "tnosp-lowram.exe"
(OUT / "scratch").mkdir(exist_ok=True)
if __name__ == "__main__":
    sys.exit(original_suite.main())

