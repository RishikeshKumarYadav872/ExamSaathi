"""Where our two local models are, and how to load them safely."""

import threading
from pathlib import Path

from app.core.config import get_settings

# Without it, several first requests at the same moment would each load their own copy.
load_lock = threading.Lock()


def get_folder(name: str) -> Path:
    from transformers.utils import logging  # Takes seconds, and most of the app needs no model.

    # It would end up between our JSON log lines.
    logging.disable_progress_bar()  # type: ignore[no-untyped-call]
    folder = get_settings().models_dir / name
    if not (folder / "model.safetensors").is_file():
        raise RuntimeError(f"No model in {folder}. Run: python scripts/download_model.py")
    return folder
