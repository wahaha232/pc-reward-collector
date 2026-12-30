"""PC-side reward collector driven by ADB and Windows OCR."""

import os

__version__ = "0.5.5"

# numpy's OpenBLAS reserves ~30 MB per CPU thread at import; no matrix maths here.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
