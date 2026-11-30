"""The documents folder (data/pdfs and data/notes): listing, adding uploaded files, removing files."""
import glob
import os
import re
import shutil
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from ingestion import run_ingestion

# Where an uploaded file goes. PDFs and slides are "pdf" sources; Word files and notes are "note" sources.
FOLDER_FOR = {".pdf": "pdfs", ".pptx": "pdfs", ".docx": "notes", ".txt": "notes", ".md": "notes"}
MAX_UPLOAD_BYTES = 50 * 1024 * 1024

_UNSAFE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_WINDOWS_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


class UploadTooLarge(Exception):
    pass


def data_dir() -> Path:
    return run_ingestion.get_project_root() / "data"


def list_files() -> List[Dict[str, Any]]:
    """Every supported file in the library: {"path" (relative to data/), "type" (extension), "size"}."""
    root = data_dir()
    return [
        {"path": path.relative_to(root).as_posix(), "type": path.suffix.lower().lstrip("."), "size": path.stat().st_size}
        for path in run_ingestion.collect_source_files(root)
    ]


def safe_filename(name: str) -> str:
    """A name that is safe to save under data/ (no folders, no reserved characters). ValueError if unsupported."""
    base = re.split(r"[\\/]", name.strip())[-1]
    base = _UNSAFE.sub("_", base).strip(" .")
    stem, ext = os.path.splitext(base)
    ext = ext.lower()
    if ext not in FOLDER_FOR:
        raise ValueError(
            f"Can't add '{base or name}': only PDF, PowerPoint (.pptx), Word (.docx), .txt and .md files are supported."
        )
    stem = stem.strip(" .")
    if not stem:
        raise ValueError("The file needs a name.")
    if stem.upper() in _WINDOWS_RESERVED:
        stem += "_"
    return f"{stem[:120]}{ext}"


def _unused(path: Path) -> Path:
    """`path`, or "name (2).ext", "name (3).ext", ... if it is taken."""
    candidate, n = path, 2
    while candidate.exists():
        candidate = path.with_name(f"{path.stem} ({n}){path.suffix}")
        n += 1
    return candidate


def find_copy(filename: str, data: bytes) -> Optional[str]:
    """The library's copy of exactly this file, if it was added before as `filename` (or "name (2)" ...)."""
    filename = safe_filename(filename)
    folder = data_dir() / FOLDER_FOR[Path(filename).suffix.lower()]
    path = folder / filename
    for candidate in [path, *folder.glob(f"{glob.escape(path.stem)} (*){path.suffix}")]:
        try:
            if candidate.is_file() and candidate.stat().st_size == len(data) and candidate.read_bytes() == data:
                return candidate.relative_to(data_dir()).as_posix()
        except OSError:
            continue
    return None


def save(filename: str, data: bytes) -> str:
    """Write an uploaded file into the right folder (never overwriting); returns its path relative to data/."""
    if len(data) > MAX_UPLOAD_BYTES:
        raise UploadTooLarge(filename)
    filename = safe_filename(filename)
    folder = data_dir() / FOLDER_FOR[Path(filename).suffix.lower()]
    folder.mkdir(parents=True, exist_ok=True)
    temp = folder / f".upload-{uuid.uuid4().hex}.part"  # skipped by the indexer until it is complete
    temp.write_bytes(data)
    target = _unused(folder / filename)
    os.replace(temp, target)
    return target.relative_to(data_dir()).as_posix()


def remove(relative_path: str) -> str:
    """Take a file out of the library by moving it to data/removed/ (not indexed, but not lost)."""
    root = data_dir().resolve()
    path = (root / relative_path).resolve()
    inside = any(path.is_relative_to(root / folder) for folder in ("pdfs", "notes"))
    if not inside or not path.is_file():
        raise FileNotFoundError(relative_path)
    removed = root / "removed"
    removed.mkdir(exist_ok=True)
    shutil.move(str(path), str(_unused(removed / path.name)))
    return path.relative_to(root).as_posix()
