"""Where uploaded files are kept. The database stores only a file's key, never its bytes.

A key is a path-like name such as "jobs/7/photos/3f2a.../original.heic". Every storage class
has the same three methods, so the rest of the app does not care which one it is given:

    LocalStorage    files in a folder on this computer
    MemoryStorage   a dict, for tests

Later, an R2Storage class (Cloudflare's S3-compatible storage) with the same three methods can
replace LocalStorage in app.py without changing any view or service.
"""
from pathlib import Path
from typing import Protocol


class Storage(Protocol):
    """A Protocol lists the methods a class must have. Nothing needs to inherit from it."""

    def save(self, key: str, data: bytes) -> None: ...

    def read(self, key: str) -> bytes:
        """Raises FileNotFoundError if there is no such key."""

    def delete(self, key: str) -> None:
        """Deleting a key that does not exist is fine, so a clean-up can safely run twice."""


class LocalStorage:
    def __init__(self, folder: str):
        self.folder = Path(folder).resolve()

    def _path(self, key: str) -> Path:
        path = (self.folder / key).resolve()
        # A key like "../../secrets" would climb out of the upload folder. Keys are made by our
        # own code, but refusing here means a bug elsewhere cannot expose other files.
        if not path.is_relative_to(self.folder):
            raise ValueError(f"Storage key is outside the upload folder: {key}")
        return path

    def save(self, key: str, data: bytes) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def read(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)


class MemoryStorage:
    def __init__(self):
        self.files: dict[str, bytes] = {}

    def save(self, key: str, data: bytes) -> None:
        self.files[key] = data

    def read(self, key: str) -> bytes:
        if key not in self.files:
            raise FileNotFoundError(key)
        return self.files[key]

    def delete(self, key: str) -> None:
        self.files.pop(key, None)
