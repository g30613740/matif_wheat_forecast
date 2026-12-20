"""Download public source files into the local raw-data cache."""

from pathlib import Path
from tempfile import NamedTemporaryFile
from time import sleep

import requests


def download(url: str, path: Path, *, refresh: bool = False) -> Path:
    """Reuse a saved response unless refresh was requested."""
    if path.is_file() and not refresh:
        return path

    for attempt in range(3):
        try:
            with requests.get(url, timeout=(10, 45)) as response:
                response.raise_for_status()
                content = response.content
            break
        except requests.RequestException:
            if attempt == 2:
                raise
            sleep(1 + attempt)

    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as output:
        temporary = Path(output.name)
        try:
            output.write(content)
            output.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
    return path
