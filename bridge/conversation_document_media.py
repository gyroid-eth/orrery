"""Filesystem resolution for local links and attachments in Markdown documents."""
import os
import re
import stat
import threading
import unicodedata
from collections import defaultdict
from contextlib import contextmanager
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


# The same two spellings the page turns into links: [[target#part|label]] and ](target "title").
_WIKI_TARGET = re.compile(r'(?=\[\[([^\]\n]{1,2000})\]\])')
_LINK_CHAR = r'(?:[^()\\\s]|\\[()\\]|\\(?![()\\]))'
_LINK_TARGET = re.compile(r'\]\((?:<([^<>\r\n]{0,2000})>|((?:' + _LINK_CHAR + r'|\((?:' + _LINK_CHAR
                          + r')*\))*))(?:[ \t]+"[^"\n]{0,500}")?\)')


def note_links_to(text, target, *, wiki):
    """Whether the note itself names this target. A link in a code sample counts too."""
    if wiki:
        # A table cell writes the bar before a label as \|.
        return any(found[1].split('|', 1)[0].split('#', 1)[0].strip() == target
                   for found in _WIKI_TARGET.finditer(text.replace('\\|', '|')))
    return any((found[1] if found[1] is not None else re.sub(r'\\([()\\])', r'\1', found[2])).split('#', 1)[0] == target
               for found in _LINK_TARGET.finditer(text))


@contextmanager
def open_directory(path):
    """Anchor lookups at a directory reached without following symlinks."""
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open('/', flags)
    try:
        for part in path.parts[1:]:
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def read_git_metadata(directory, name):
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size > 4096:
            return b''
        data = os.read(fd, 4097)
        return data if len(data) <= 4096 else b''
    finally:
        os.close(fd)


def git_marker_valid(parent):
    """Return None for an absent marker and False for a broken one."""
    marker = parent / '.git'
    try:
        info = marker.lstat()
    except FileNotFoundError:
        return None
    except OSError:
        return False
    try:
        if stat.S_ISDIR(info.st_mode):
            gitdir = marker
        elif stat.S_ISREG(info.st_mode) and info.st_size <= 4096:
            with open_directory(parent) as directory:
                raw = read_git_metadata(directory, '.git')
            prefix = b'gitdir: '
            if not raw.startswith(prefix):
                return False
            value = raw[len(prefix):].rstrip(b'\r\n')
            if not value or b'\n' in value or b'\r' in value:
                return False
            gitdir = (parent / os.fsdecode(value)).resolve(strict=True)
        else:
            return False
        with open_directory(gitdir) as directory:
            head = read_git_metadata(directory, 'HEAD').rstrip(b'\r\n')
        return re.fullmatch(rb'(?:ref: [^\x00-\x20\x7f]+|[0-9a-fA-F]{40}|[0-9a-fA-F]{64})', head) is not None
    except (OSError, ValueError, RuntimeError):
        return False


def document_scope(path, *, boundary=None):
    """Prefer the closest vault, then the closest repository, then the note folder."""
    repository = None
    git_marker = None
    for parent in path.parents:
        if boundary is not None and not parent.is_relative_to(boundary):
            break
        try:
            if stat.S_ISDIR((parent / '.obsidian').lstat().st_mode):
                return parent, parent
        except OSError:
            pass
        if git_marker is None:
            git_marker = git_marker_valid(parent)
            if git_marker:
                repository = parent
    return repository or path.parent, None


def nfc_path(directory, parts):
    """Match each component by NFC without listing through a symlink."""
    with open_directory(directory) as root:
        fd = os.dup(root)
        try:
            for index, part in enumerate(parts):
                try:
                    info = os.stat(part, dir_fd=fd, follow_symlinks=False)
                except FileNotFoundError:
                    name = normalized_name(part)
                    match = next((item for item in sorted(os.listdir(fd)) if normalized_name(item) == name), None)
                    if match is None:
                        return directory.joinpath(*parts[index:])
                    part = match
                    info = os.stat(part, dir_fd=fd, follow_symlinks=False)
                if stat.S_ISLNK(info.st_mode):
                    raise OSError('symlink in document path')
                directory /= part
                if index + 1 < len(parts):
                    child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
                    os.close(fd)
                    fd = child
            return directory
        finally:
            os.close(fd)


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
                with open_directory(self.vault) as root:
                    for base, dirs, filenames, _ in os.fwalk('.', dir_fd=root, follow_symlinks=False):
                        dirs[:] = sorted(name for name in dirs if not name.startswith('.'))
                        for filename in sorted(filenames):
                            if os.path.splitext(filename)[1].lower() in self.extensions:
                                paths[normalized_name(filename)].append(self.vault / base / filename)
                self.paths = paths
                self.indexed_at = self.clock()
            return tuple(path for name in names for path in self.paths.get(normalized_name(name), ()))


def media_header_matches(suffix, header):
    if suffix == '.pdf':
        return header.startswith(b'%PDF-')
    if suffix == '.webm':
        return header.startswith(b'\x1a\x45\xdf\xa3') and b'\x42\x82\x84webm' in header
    return header[4:8] == b'ftyp' or suffix == '.mov' and header[4:8] in {b'moov', b'mdat', b'wide'}
