"""Local Reader edits: one unique, literal HTML text node at a verified revision."""
import base64
import hashlib
import re
from html.parser import HTMLParser
import os
import secrets
import stat
import threading

from conversation_preview import MAX_HTML, PreviewUnavailable, open_directory, open_file


_lock = threading.Lock()


def image(store, path, name):
    """Only named raster descendants of this document. open_file rejects links."""
    if isinstance(name,str):
        name=name.partition('?')[0]
    if (not isinstance(name,str) or len(name)>400 or
            not re.fullmatch(r'(?:[\w-][\w. -]*/){0,6}[\w-][\w. -]*\.(?:png|jpg|jpeg|webp|gif)',name,re.I)):
        raise PreviewUnavailable('preview_path_denied')
    source=store.read_file(path,html=True)['text']
    folder,_,file=name.rpartition('/')
    stem,ext=file.rsplit('.',1)
    # A slide may store the folder, basename and suffix separately.
    if ((folder and not re.search(r'(?<![\w./-])(?:\./)?'+re.escape(folder+'/'),source))
            or not re.search(r'(?<![\w.-])'+re.escape(stem)+r'(?![\w-])',source)
            or not re.search(r'\.'+ext+r'\b',source,re.I)):
        raise PreviewUnavailable('preview_path_denied')
    target = path.parent / name
    with open_file(target) as (fd,info):
        if info.st_size>8*1024*1024:
            raise PreviewUnavailable('preview_too_large')
        raw=os.read(fd,info.st_size)
        if len(raw)!=info.st_size:raise PreviewUnavailable('preview_changed')
    if target.suffix.lower()=='.gif':
        from conversation_preview import gif_frame_count
        if raw[:6] not in (b'GIF87a',b'GIF89a') or not gif_frame_count(raw,store.max_pixels):
            raise PreviewUnavailable('preview_type_denied')
        return base64.b64encode(raw).decode('ascii')
    return store.raster(raw,mobile=True)['data']


class TextRuns(HTMLParser):
    excluded = {'script','noscript','style','title','textarea','template','xmp','iframe','noembed','noframes','plaintext'}

    def __init__(self, source):
        super().__init__()
        self.source = source
        self.lines = [0]+[i+1 for i,c in enumerate(source) if c=='\n']
        self.hidden = []
        self.runs = {}
        self.feed(source)
        self.close()

    def handle_starttag(self, tag, attrs):
        if tag in self.excluded:self.hidden.append(tag)

    def handle_endtag(self, tag):
        if self.hidden and self.hidden[-1]==tag:self.hidden.pop()

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag,attrs)  # HTML ignores the slash on non-void elements.

    def handle_data(self, text):
        if self.hidden or not text.strip():return
        line,col = self.getpos()
        at = self.lines[line-1]+col
        end = at+len(text)
        if self.source[at:end]!=text:self.runs[text.strip()]=None;return
        if at and self.source[at-1]!='>' or end<len(self.source) and self.source[end]!='<':return
        value = (text.removeprefix('\ufeff') if not at else text).strip()
        if not value or len(value)>8192 or re.search(r'[<>&\x00-\x1f\u2028\u2029\ufeff]',value):return
        self.runs[value] = at+text.index(value) if value not in self.runs else None


def describe(text):
    try:
        runs = TextRuns(text).runs
    except (ValueError, AssertionError):
        runs = {}
    return dict(version=hashlib.sha256(text.encode()).hexdigest(),
                editable=[s for s,p in runs.items() if p is not None])


def replace(text, edit):
    if (not isinstance(edit,dict) or set(edit) not in ({'version','old','new'},{'version','old','new','run'})
            or not all(isinstance(v,str) for v in edit.values())):
        raise PreviewUnavailable('invalid_query')
    old,new = edit['old'],edit['new']
    run = edit.get('run',old)
    data = describe(text)
    if edit['version']!=data['version']:raise PreviewUnavailable('preview_changed')
    if (run not in data['editable'] or text.find(run)!=text.rfind(run)
            or any(not v or v!=v.strip() or len(v)>512 for v in (old,new))
            or run.find(old)<0 or run.find(old)!=run.rfind(old)):
        raise PreviewUnavailable('preview_type_denied')
    changed = run.replace(old,new,1)
    result = text.replace(run,changed,1)
    if (len(result.encode())>MAX_HTML or changed.find(new)!=changed.rfind(new)
            or result.find(changed)!=result.rfind(changed) or changed not in describe(result)['editable']):
        raise PreviewUnavailable('preview_type_denied')
    return result


def save(path, edit):
    with _lock, open_directory(path.parent) as folder, open_file(path) as (current,info):
        if (path.suffix.lower()!='.html' or info.st_uid!=os.getuid()
                or not info.st_mode & stat.S_IWUSR or info.st_size>MAX_HTML):
            raise PreviewUnavailable('preview_type_denied')
        original = os.read(current,MAX_HTML+1)
        if len(original)!=info.st_size:
            raise PreviewUnavailable('preview_changed')
        updated = replace(original.decode(), edit).encode()
        temp = '.reader-'+secrets.token_hex(16)
        dirs = dict(src_dir_fd=folder,dst_dir_fd=folder)
        fd = os.open(temp,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600,dir_fd=folder)
        try:
            with os.fdopen(fd,'wb') as out:
                out.write(updated)
                out.flush()
                os.fchmod(out.fileno(),info.st_mode & 0o777)
                os.fsync(out.fileno())
            moved = os.stat(path.name,dir_fd=folder,follow_symlinks=False)
            if (not os.path.samestat(info,moved) or moved.st_nlink!=1
                    or os.pread(current,MAX_HTML+1,0)!=original):
                raise PreviewUnavailable('preview_changed')
            os.replace(temp,path.name,**dirs)
            return updated.decode()
        finally:
            try:
                os.unlink(temp,dir_fd=folder)
            except FileNotFoundError:
                pass
