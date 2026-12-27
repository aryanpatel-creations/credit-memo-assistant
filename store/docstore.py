"""
docstore.py - documents are stored ENCRYPTED at rest.

Each received file is encrypted with Fernet (AES-128 in CBC mode with an HMAC
check, from the open-source 'cryptography' library) and saved under
var/docs/<APP-ID>/. Agents never read these files directly: materialize()
decrypts them into a temporary folder for one processing run and deletes it after.

Key: environment variable CM_DATA_KEY, or var/secret.key created on first use.
A bank would keep the key in a hardware security module or a key vault, never
next to the data. The file-based key is for the pilot only.
"""
import os
import shutil
import tempfile
from contextlib import contextmanager
from pathlib import Path

from cryptography.fernet import Fernet


def _key(root):
    env = os.environ.get("CM_DATA_KEY")
    if env:
        return env.encode()
    p = Path(root) / "var" / "secret.key"
    p.parent.mkdir(parents=True, exist_ok=True)
    if not p.exists():
        p.write_bytes(Fernet.generate_key())
        try:
            os.chmod(p, 0o600)
        except OSError:
            pass
    return p.read_bytes()


def folder(root, app_id):
    return Path(root) / "var" / "docs" / app_id


def put_folder(root, app_id, src_folder):
    """Encrypt every file of src_folder into the store. Returns the list of names."""
    f = Fernet(_key(root))
    dest = folder(root, app_id)
    dest.mkdir(parents=True, exist_ok=True)
    names = []
    for p in sorted(Path(src_folder).iterdir()):
        if p.is_file():
            (dest / (p.name + ".enc")).write_bytes(f.encrypt(p.read_bytes()))
            names.append(p.name)
    return names


def exists(root, app_id):
    return folder(root, app_id).exists()


def names(root, app_id):
    d = folder(root, app_id)
    return sorted(p.name[:-4] for p in d.glob("*.enc")) if d.exists() else []


@contextmanager
def materialize(root, app_id):
    """Decrypt into a private temporary folder; always deleted afterwards."""
    f = Fernet(_key(root))
    tmp = Path(tempfile.mkdtemp(prefix=f"cm_{app_id}_"))
    work = tmp / app_id
    work.mkdir()
    try:
        for p in folder(root, app_id).glob("*.enc"):
            (work / p.name[:-4]).write_bytes(f.decrypt(p.read_bytes()))
        yield work
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def read(root, app_id, name):
    return Fernet(_key(root)).decrypt((folder(root, app_id) / (name + ".enc")).read_bytes())


def purge(root, app_id):
    shutil.rmtree(folder(root, app_id), ignore_errors=True)
