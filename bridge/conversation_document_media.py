"""Filesystem resolution for local links and attachments in Markdown documents."""
import os
import re
import stat
import threading
import unicodedata
from collections import defaultdict
from pathlib import Path
from urllib.parse import unquote

from conversation_markdown_images import IMAGE_EXT

MARKDOWN_EXT = {'.md', '.markdown'}
MEDIA_MIME = {'.mp4': 'video/mp4', '.mov': 'video/quicktime',
              '.webm': 'video/webm', '.pdf': 'application/pdf'}
MEDIA_EXT = IMAGE_EXT | MEDIA_MIME.keys()
INDEX_REFRESH_SECONDS = 60


def normalized_name(name):
    return unicodedata.normalize('NFC', name)


def target_path(target, *, wiki):
    if not isinstance(target, str) or len(target) > 2000:
        return None
    if not wiki:
        target = unquote(target, errors='strict')
    if (not target or re.search(r'[\x00-\x1f\x7f\\]|^[a-z][\w+.-]*:', target, re.I)
            or target.startswith('//') or '://' in target):
        return None
    return Path(target).expanduser() if target.startswith('~/') else Path(target)


def document_scope(path):
    """Prefer the closest vault, then the closest repository, then the note folder."""
    repository = None
    for parent in path.parents:
        try:
            if stat.S_ISDIR((parent / '.obsidian').lstat().st_mode):
                return parent, parent
        except OSError:
            pass
        if repository is None:
            try:
                marker = (parent / '.git').lstat().st_mode
                if stat.S_ISDIR(marker) or stat.S_ISREG(marker):
                    repository = parent
            except OSError:
                pass
    return repository or path.parent, None


def nfc_path(directory, parts):
    """Use the physical spelling of each component on normalization-sensitive filesystems."""
    for part in parts:
        child = directory / part
        if not child.exists() and not child.is_symlink():
            names = sorted(directory.iterdir(), key=lambda entry: entry.name)
            child = next((entry for entry in names if normalized_name(entry.name) == normalized_name(part)), child)
        directory = child
    return directory


def attachment_directory(vault, document, setting):
    if not isinstance(setting, str) or '\x00' in setting:
        return None
    if setting in {'', '/'}:
        return vault
    base, name = (document.parent, setting[2:]) if setting.startswith('./') else (vault, setting)
    path = Path(name)
    if path.is_absolute() or '..' in path.parts:
        return None
    try:
        return nfc_path(base, path.parts)
    except OSError:
        return None


def wiki_candidates(targets, document, root, attachment_dirs=()):
    if targets[0].is_absolute():
        yield from targets
        return
    directories = [document.parent, root]
    if len(targets[0].parts) == 1:
        directories.extend(attachment_dirs)
    for directory in dict.fromkeys(directories):
        if directory is None:
            continue
        for target in targets:
            candidate = Path(os.path.normpath(directory / target))
            if not candidate.is_relative_to(root):
                continue
            try:
                yield nfc_path(root, candidate.relative_to(root).parts)
            except OSError:
                continue


class VaultFileIndex:
    """Share one deterministic basename index across previews in a vault."""
    def __init__(self, vault, clock, extensions):
        self.vault, self.clock, self.extensions = vault, clock, extensions
        self.lock = threading.Lock()
        self.indexed_at = None
        self.paths = {}

    def lookup(self, names, *, refresh=False):
        with self.lock:
            if self.indexed_at is None or (refresh and self.clock()-self.indexed_at >= INDEX_REFRESH_SECONDS):
                paths = defaultdict(list)
                for base, dirs, filenames in os.walk(self.vault):
                    dirs[:] = sorted(name for name in dirs if not name.startswith('.'))
                    for filename in sorted(filenames):
                        if os.path.splitext(filename)[1].lower() in self.extensions:
                            paths[normalized_name(filename)].append(Path(base) / filename)
                self.paths = paths
                self.indexed_at = self.clock()
            return tuple(path for name in names for path in self.paths.get(normalized_name(name), ()))


def media_header_matches(suffix, header):
    if suffix == '.pdf':
        return header.startswith(b'%PDF-')
    if suffix == '.webm':
        return header.startswith(b'\x1a\x45\xdf\xa3') and b'\x42\x82\x84webm' in header
    return header[4:8] == b'ftyp' or suffix == '.mov' and header[4:8] in {b'moov', b'mdat', b'wide'}
