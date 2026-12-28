"""Downloads the embedding model: python scripts/download_model.py [folder]

Always the same version, and every file must match its known fingerprint (SHA-256). So nobody
can swap the model without us noticing, and search results stay the same on every computer.

Model: https://huggingface.co/BAAI/bge-small-en-v1.5 (MIT licence). Uses only the Python
standard library, so Docker can run it before our dependencies are installed.
"""

import hashlib
import sys
import time
import urllib.request
from pathlib import Path

REVISION = "5c38ec7c405ec4b44b94cc5a9bb96e735b38267a"
BASE_URL = f"https://huggingface.co/BAAI/bge-small-en-v1.5/resolve/{REVISION}"
DEFAULT_FOLDER = Path(__file__).parents[2] / "models" / "bge-small-en-v1.5"
ATTEMPTS = 4

FILES = {
    "1_Pooling/config.json": "d1caf60c96f5fba2157c0c26b76d80818fad6cf0b8eb5e73ec372ff9818eba5c",
    "config.json": "094f8e891b932f2000c92cfc663bac4c62069f5d8af5b5278c4306aef3084750",
    "config_sentence_transformers.json": (
        "940d5f50db195fa6e5e6a4f122c095f77880de259d74b14a65779ed48bdd7c56"
    ),
    "model.safetensors": "3c9f31665447c8911517620762200d2245a2518d6e7208acc78cd9db317e21ad",
    "modules.json": "84e40c8e006c9b1d6c122e02cba9b02458120b5fb0c87b746c41e0207cf642cf",
    "sentence_bert_config.json": "84e39fda68ccbff05bfa723ae9c0e70e23e2ec373b76e0f8c6e71af72a693cbf",
    "special_tokens_map.json": "b6d346be366a7d1d48332dbc9fdf3bf8960b5d879522b7799ddba59e76237ee3",
    "tokenizer.json": "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",
    "tokenizer_config.json": "9261e7d79b44c8195c1cada2b453e55b00aeb81e907a6664974b4d7776172ab3",
    "vocab.txt": "07eced375cec144d27c900241f3e339478dec958f92fddbc551f295c992038a3",
}


def main(folder: Path) -> None:
    for name, expected in FILES.items():
        target = folder / name
        if target.exists() and _fingerprint(target) == expected:
            continue
        print(f"downloading {name}", flush=True)
        target.parent.mkdir(parents=True, exist_ok=True)
        # Under another name first, so a stopped download never looks like a finished file.
        partial = target.with_name(target.name + ".part")
        _download(f"{BASE_URL}/{name}", partial)
        if _fingerprint(partial) != expected:
            partial.unlink()
            sys.exit(f"{name} is not the file we expect. Nothing was installed.")
        partial.replace(target)
    print(f"model is ready in {folder}")


def _download(url: str, target: Path) -> None:
    for attempt in range(1, ATTEMPTS + 1):
        try:
            with urllib.request.urlopen(url, timeout=30) as response, target.open("wb") as file:  # noqa: S310 (fixed https address)
                while block := response.read(1024 * 1024):
                    file.write(block)
            return
        except OSError as exc:  # Includes network errors and timeouts.
            if attempt == ATTEMPTS:
                sys.exit(f"Download failed: {exc}")
            time.sleep(2**attempt)


def _fingerprint(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_FOLDER)
