# evidence_store.py
"""
Where evidence files attached to a Condition of Satisfaction are kept.

Files go to a folder on local disk (instance/evidence by default, or
SSPEC_EVIDENCE_DIR). Everything that touches the disk is in this module, so
moving to object storage later (for example Cloudflare R2) means replacing
these four functions and nothing else.
"""
import os
import uuid

from flask import current_app
from werkzeug.utils import secure_filename

# Documents, spreadsheets, images and plain data. Nothing a browser would run.
ALLOWED_EXTENSIONS = {
    'pdf', 'doc', 'docx', 'odt', 'rtf', 'txt', 'md',
    'xls', 'xlsx', 'ods', 'csv', 'tsv', 'json',
    'ppt', 'pptx', 'odp',
    'png', 'jpg', 'jpeg', 'gif', 'webp',
    'mp3', 'm4a', 'wav', 'mp4', 'mov',
    'zip',
}
MAX_FILES_PER_UPLOAD = 10


class EvidenceError(ValueError):
    """The upload was refused; the message is safe to show to the user."""


def _root() -> str:
    root = os.environ.get('SSPEC_EVIDENCE_DIR') or os.path.join(current_app.instance_path, 'evidence')
    os.makedirs(root, exist_ok=True)
    return root


def _path(stored_name: str) -> str:
    # stored names are generated here (uuid + extension); refuse anything else
    if not stored_name or stored_name != os.path.basename(stored_name) or stored_name.startswith('.'):
        raise EvidenceError("Unknown file.")
    return os.path.join(_root(), stored_name)


def save_file(file_storage) -> dict:
    """Stores an uploaded file. Returns {'name', 'stored_name', 'size'}."""
    original = (file_storage.filename or '').strip()
    display_name = secure_filename(original)
    if not display_name or '.' not in display_name:
        raise EvidenceError(f"'{original or 'file'}' has no file extension, so its type can't be checked.")
    extension = display_name.rsplit('.', 1)[1].lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise EvidenceError(f"'{display_name}' is a .{extension} file, which isn't accepted as evidence.")

    stored_name = f"{uuid.uuid4().hex}.{extension}"
    path = _path(stored_name)
    file_storage.save(path)
    size = os.path.getsize(path)
    if size == 0:
        os.remove(path)
        raise EvidenceError(f"'{display_name}' is empty.")
    return {'name': display_name, 'stored_name': stored_name, 'size': size}


def file_path(stored_name: str) -> str:
    """Absolute path of a stored file (raises EvidenceError if it is gone)."""
    path = _path(stored_name)
    if not os.path.isfile(path):
        raise EvidenceError("That file is no longer in storage.")
    return path


def delete_file(stored_name: str) -> None:
    try:
        os.remove(_path(stored_name))
    except (FileNotFoundError, EvidenceError):
        pass
