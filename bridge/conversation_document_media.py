"""Filesystem resolution for attachments in an open Markdown document."""
import os
import re
import unicodedata
from pathlib import Path
from urllib.parse import unquote

from conversation_markdown_images import IMAGE_EXT

MARKDOWN_EXT = {'.md', '.markdown'}
MEDIA_MIME = {'.mp4': 'video/mp4', '.mov': 'video/quicktime',
              '.webm': 'video/webm', '.pdf': 'application/pdf'}
MEDIA_EXT = IMAGE_EXT | MEDIA_MIME.keys()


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


def vault_for(path, roots):
    for parent in path.parents:
        if any(parent.is_relative_to(root) for root in roots) and (parent / '.obsidian').is_dir():
            return parent
    return None


def nfc_path(directory, parts):
    """Use the physical spelling of each component on normalization-sensitive filesystems."""
    for part in parts:
        child = directory / part
        if not child.exists() and not child.is_symlink():
            names = sorted(directory.iterdir(), key=lambda entry: entry.name)
            child = next((entry for entry in names if normalized_name(entry.name) == normalized_name(part)), child)
        directory = child
    return directory


def wiki_candidates(target, document, vault):
    if target.is_absolute():
        yield target
        return
    for directory in dict.fromkeys((document.parent, vault)):
        if directory is None:
            continue
        try:
            yield nfc_path(directory, target.parts)
        except OSError:
            continue
    if vault is None or len(target.parts) != 1:
        return
    wanted = normalized_name(target.name)
    for base, dirs, names in os.walk(vault):
        dirs[:] = sorted(name for name in dirs if not name.startswith('.'))
        for name in sorted(names):
            if normalized_name(name) == wanted:
                yield Path(base) / name


def media_header_matches(suffix, header):
    if suffix == '.pdf':
        return header.startswith(b'%PDF-')
    if suffix == '.webm':
        return header.startswith(b'\x1a\x45\xdf\xa3') and b'\x42\x82\x84webm' in header
    return header[4:8] == b'ftyp' or suffix == '.mov' and header[4:8] in {b'moov', b'mdat', b'wide'}
