"""Find a note in the Obsidian vaults this computer has open, and its link.

Obsidian's own vault list decides what can be opened: without Obsidian there is
no list, and a vault it has never opened is not offered. A note written on
another computer has another absolute path there, so it is looked up here by the
vault's folder name.
"""
from __future__ import annotations

import json
import os
from pathlib import Path, PurePosixPath
import re
import unicodedata
from urllib.parse import quote

MAX_REGISTRY = 1 << 20
WINDOWS_USERS = Path('/mnt/c/Users')


def registries(kind, home=None):
    home = home or Path.home()
    if kind == 'mac':
        return [home / 'Library/Application Support/obsidian/obsidian.json']
    if kind == 'wsl':  # Obsidian runs on the Windows side.
        # Not a glob: over /mnt/c that took about 0.2 s, this takes about 10 ms.
        try:
            return [user / 'AppData/Roaming/obsidian/obsidian.json' for user in sorted(WINDOWS_USERS.iterdir())]
        except OSError:
            return []
    return [Path(os.environ.get('XDG_CONFIG_HOME') or home / '.config') / 'obsidian/obsidian.json']


def local_root(registered, kind):
    """The folder as this process sees it, or None when it cannot."""
    if kind != 'wsl':
        return Path(registered) if registered.startswith('/') else None
    path = registered.replace('\\', '/')
    if drive := re.match(r'([A-Za-z]):/', path):
        return Path('/mnt') / drive[1].lower() / path[3:]
    share = re.match(r'//wsl(?:\.localhost|\$)/([^/]+)(/.*)', path, re.I)
    if share and share[1].lower() == os.environ.get('WSL_DISTRO_NAME', '').lower():
        return Path(share[2])
    return None


def vaults(kind, files=None):
    """(folder, the path Obsidian itself uses) for each vault it knows."""
    found = []
    for file in registries(kind) if files is None else files:
        try:
            if file.stat().st_size > MAX_REGISTRY:
                continue
            listed = json.loads(file.read_text('utf-8'))['vaults'].values()
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
        for item in listed:
            registered = item.get('path') if isinstance(item, dict) else None
            root = local_root(registered, kind) if isinstance(registered, str) else None
            if root is not None:
                found.append((root, registered))
    return found


def _in_vault(parts, known):
    """The note at these parts, the first of which names the vault."""
    same = [vault for vault in known if vault[0].name == parts[0]]
    if len(same) != 1:
        return None
    inside = '/'.join(parts[1:])
    for form in dict.fromkeys((inside, unicodedata.normalize('NFC', inside), unicodedata.normalize('NFD', inside))):
        if (same[0][0] / form).is_file():
            return (*same[0], PurePosixPath(form))
    return None


def find_named(name, known):
    """This computer's path of a note that another computer names `Vault/inside.md`.

    Unlike a whole path, the name says which folder is the vault: no other is tried.
    """
    if (not isinstance(name, str) or len(name) > 4096 or re.search(r'[\x00-\x1f\x7f]', name)
            or name.startswith(('/', '~')) or not name.lower().endswith('.md')):
        return None
    parts = PurePosixPath(name).parts
    try:
        found = _in_vault(parts, known) if len(parts) > 1 and '..' not in parts else None
    except (OSError, ValueError):
        return None
    return str(found[0] / found[2]) if found else None


def find_note(path, known):
    """The vault folder, Obsidian's path for it, and the note inside it."""
    if (not isinstance(path, str) or len(path) > 4096 or re.search(r'[\x00-\x1f\x7f]', path)
            or not path.startswith(('/', '~/')) or not path.lower().endswith('.md')):
        return None
    try:
        note = Path(path).expanduser()
        if '..' in note.parts:
            return None
        for root, registered in known:
            if note.is_relative_to(root):
                return (root, registered, note.relative_to(root)) if note.is_file() else None
        if note.exists():
            return None  # A file of this computer outside every vault.
        hits = [hit for index in range(len(note.parts) - 1) if (hit := _in_vault(note.parts[index:], known))]
        return hits[0] if len(hits) == 1 else None
    except (OSError, ValueError, RuntimeError):
        return None


def note_in_text(text, known):
    """The longest start of the text that names a note held here."""
    ends = [match.end() for match in re.finditer(r'\.md(?![A-Za-z0-9_])', text, re.I)]
    return next((text[:end] for end in reversed(ends[-8:]) if find_note(text[:end], known)), None)


def note_url(found):
    _, registered, inside = found
    slash = '\\' if '\\' in registered else '/'
    target = registered.rstrip('/\\') + slash + str(inside).replace('/', slash)
    # A new tab: the note the person is reading stays open.
    return 'obsidian://open?path=' + quote(target, safe='') + '&paneType=tab'
