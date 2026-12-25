"""Recorded references and bounded previews, plus explicit local file clicks.

No path registration API. An ID is useful only with the same authoritative
agent binding, pinned transcript inode and unchanged originating record.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import re
import secrets
import shlex
import stat
import struct
import threading
import time
import warnings
from collections import OrderedDict
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from PIL import Image
from conversation_artifacts import SHOW_FILES, extract_artifacts
from conversation_document_media import (
    MARKDOWN_EXT, MEDIA_EXT, MEDIA_MIME, VaultFileIndex, attachment_directory, document_scope, media_header_matches, open_directory, target_path, wiki_candidates,
)
from conversation_history import codex_event, codex_user_content, open_bound_transcript, assert_transcript_identity, HistoryUnavailable, open_reader
from conversation_history import conversation_binding as binding
from conversation_images import input_images, saved_path, dsh_image_path
from conversation_markdown_images import IMAGE_EXT, local_image_target, markdown_image_targets
from conversation_steps import IMAGE_ACTIONS, step_image_path
import conversation_step_detail as step_detail
from terminal_display import terminal_display
from mobile_attachment_store import ATTACHMENT_NAME, DIRECTORIES, FILE_SUFFIX, attachment_label, valid_extension

MAX_RECORD=1024*1024
MAX_TEXT=128*1024
MAX_HTML=8*1024*1024
MAX_IMAGE_INPUT=32*1024*1024
MAX_INPUT_PIXELS=64_000_000
MAX_INPUT_SIDE=16384
# All stores share one decode/encode slot, including thumbnails and GIFs.
_RASTER_SLOT=threading.BoundedSemaphore(1)
MAX_IMAGE_PIXELS=16_000_000
MAX_IMAGE=8*1024*1024
MAX_GIF_FRAMES=300
MAX_GIF_PIXELS=64_000_000
# Decoding costs far less than scaling and encoding. Longer GIFs skip frames.
MAX_GIF_DECODE_PIXELS=256_000_000
VIDEO_EXT={ext for ext,mime in MEDIA_MIME.items() if mime.startswith('video/')}
READER_MEDIA=IMAGE_EXT | VIDEO_EXT
MAX_VIDEO=512*1024*1024
# Matches the 16 MiB peer-relay response limit and bounds phone memory/data.
MAX_PDF=16*1024*1024
# The phone relay independently checks these bounds on the PNG it publishes.
MOBILE_IMAGE_BYTES=4*1024*1024
MOBILE_IMAGE_PIXELS=8_000_000
TEXT_EXT=MARKDOWN_EXT | {'.txt','.py','.js','.mjs','.cjs','.ts','.tsx','.jsx','.css','.scss','.json','.jsonl',
          '.yaml','.yml','.toml','.ini','.cfg','.csv','.tsv','.xml','.html','.svg','.sh','.bash','.zsh',
          '.rs','.go','.c','.h','.cpp','.hpp','.java','.kt','.sql','.diff','.patch','.log','.rst'}
RASTER_FORMATS=('PNG','JPEG','GIF','WEBP')
COMPOSER_ATTACHMENT=re.compile(rf'@?(\./\.orrery-input-(?:images|files)/[a-f0-9]{{32}}(?:\.{FILE_SUFFIX})?)\Z')
PHONE_ATTACHMENT=re.compile(r"(?:\A| )\[(image|file): ('(?:[^']|'\\'')*')\]\Z")


def resolve_clicked_path(value):
    if (not isinstance(value,str) or len(value)>2000
            or not value.startswith(('/', '~/')) or re.search(r'[\x00-\x1f\x7f]',value)):
        raise PreviewUnavailable('preview_path_denied')
    try:
        original=Path(value).expanduser()
        path=original.resolve(strict=True)
        if (original.suffix.lower() in IMAGE_EXT)!=(path.suffix.lower() in IMAGE_EXT):
            raise PreviewUnavailable('preview_type_denied')
        return original,path
    except (OSError,ValueError,RuntimeError) as exc:
        if isinstance(exc,PreviewUnavailable):raise
        raise PreviewUnavailable('preview_unavailable') from None


def clicked_path(value, store=None, *, row=None, mobile=False):
    """Explicit local path click, independent of record grants."""
    original,path=resolve_clicked_path(value)
    try:
        if mobile and store is not None and path.suffix.lower() in MEDIA_MIME:
            if original.suffix.lower()!=path.suffix.lower() and original.suffix.lower() not in MEDIA_MIME:
                raise PreviewUnavailable('preview_type_denied')
            origin=PhonePathOrigin(binding(row),path,None) if row is not None else None
            result=store.grant_media(path,origin=origin,mobile=True)
            if original.resolve(strict=True)!=path:raise PreviewUnavailable('preview_changed')
            return result
        result=(store or ReferenceStore()).read_file(path,mobile=mobile)
        if original.resolve(strict=True)!=path:raise PreviewUnavailable('preview_changed')
        result.pop('notice',None)
        if store and path.suffix.lower() in MARKDOWN_EXT:
            try:
                # An explicit file preview may follow a symlink. Derive a
                # document scope only from the file itself, never its alias.
                if store.policy(str(original),None,show_files=True)==path:
                    if row is not None:
                        _,vault=document_scope(path)
                        if vault is None:return result
                        origin=PhonePathOrigin(binding(row),path,vault)
                        return store.document_preview(path,result,origin=origin,boundary=vault)
                    return store.document_preview(path,result)
            except PreviewUnavailable:
                pass
        return result
    except (OSError,ValueError,RuntimeError) as exc:
        if isinstance(exc,PreviewUnavailable):raise
        raise PreviewUnavailable('preview_unavailable') from None


class PreviewUnavailable(ValueError): pass


def reader_targets(event):
    # Keep the existing image budget independent of the video chip budget.
    return markdown_image_targets(event)+markdown_image_targets(event,extensions=VIDEO_EXT)


def gif_frame_count(data,max_pixels):
    """Scan descriptors and skip compressed sub-blocks before Pillow decodes.

    Even a one-pixel delta costs a full composited canvas in the PNG encoder.
    """
    invalid='preview_type_denied'
    if len(data)<13:raise PreviewUnavailable(invalid)
    width,height,flags=struct.unpack_from('<HHB',data,6)
    if not width or not height:raise PreviewUnavailable(invalid)
    area=width*height
    if max(width,height)>MAX_INPUT_SIDE or area>max_pixels:
        raise PreviewUnavailable('preview_too_large')
    def palette_size(packed):
        return (6 << (packed & 7)) if packed & 128 else 0
    pos=13+palette_size(flags)
    count=0
    forever=has_delay=False
    delay=0
    while pos<len(data):
        marker=data[pos]
        pos+=1
        if marker==0x3b and count:
            if count>1 and forever and not has_delay:raise PreviewUnavailable(invalid)
            return count
        if marker==0x21 and pos<len(data):
            if data[pos]==0xf9:
                if pos+7>len(data) or data[pos+1]!=4:raise PreviewUnavailable(invalid)
                delay=struct.unpack_from('<H',data,pos+3)[0]
            elif data.startswith(b'\xff\x0bNETSCAPE2.0\x03\x01\0\0',pos):
                forever=True
            pos+=1  # extension label
        elif marker==0x2c and pos+9<=len(data):
            x,y,w,h,packed=struct.unpack_from('<HHHHB',data,pos)
            if not w or not h or x+w>width or y+h>height:raise PreviewUnavailable(invalid)
            count+=1
            has_delay=has_delay or delay>0
            delay=0
            if count>MAX_GIF_FRAMES or (count>1 and (area>MAX_GIF_PIXELS//2 or count*area>MAX_GIF_DECODE_PIXELS)):
                raise PreviewUnavailable('preview_too_large')
            pos+=9+palette_size(packed)
            if pos>=len(data) or not 2<=data[pos]<=8:raise PreviewUnavailable(invalid)
            pos+=1  # LZW minimum code size
        else:raise PreviewUnavailable(invalid)
        while pos<len(data) and data[pos]:
            pos+=1+data[pos]
        pos+=1
    raise PreviewUnavailable(invalid)


def identity(stream):
    info=os.fstat(stream.fileno());return info.st_dev,info.st_ino


def record_at(stream,offset,cache=None,*,normalized=False):
    if hasattr(stream,'provider'):
        if stream.provider!='codex':return stream.record_at(str(offset),cache,normalized=normalized)
        stream=stream.stream
    if cache is not None and not normalized and offset in cache:return cache[offset]
    if offset<0:raise PreviewUnavailable('reference_expired')
    if offset and os.pread(stream.fileno(),1,offset-1)!=b'\n':raise PreviewUnavailable('reference_expired')
    data=os.pread(stream.fileno(),MAX_RECORD+1,offset)
    raw=data.split(b'\n',1)[0]
    if b'\n' not in data or len(raw)>MAX_RECORD:raise PreviewUnavailable('record_too_large')
    try:
        projection=codex_event(raw,offset) if normalized else json.loads(raw)
        payload=projection.get('payload') if isinstance(projection,dict) else None
        if isinstance(payload,dict) and payload.get('type')=='message' and payload.get('role')=='user':
            payload['content'],_=codex_user_content(payload.get('content'),payload)
        result=projection,hashlib.sha256(raw).digest()
        if cache is not None and not normalized:cache[offset]=result
        return result
    except (ValueError,UnicodeError,RecursionError):raise PreviewUnavailable('reference_expired') from None


def workspace(stream, *, allow_home=False):
    if hasattr(stream,'provider'):
        if stream.provider!='codex':return root_path(stream.cwd,allow_home=allow_home) if isinstance(stream.cwd,str) else None
        stream=stream.stream
    try:
        first=json.loads(os.pread(stream.fileno(),65536,0).split(b'\n',1)[0])
        cwd=first['payload']['cwd'] if first.get('type')=='session_meta' else None
        return root_path(cwd,allow_home=allow_home) if isinstance(cwd,str) else None
    except (ValueError,KeyError,TypeError):return None


def _step_inputs(stream, event_id, call_id, records=None):
    if stream.provider=='codex' and call_id is None:
        item,digest=record_at(stream,int(event_id),records)
        return (item,), (digest,)
    if call_id is not None and tuple(map(int,call_id.split(':')))>=tuple(map(int,event_id.split(':'))):
        raise PreviewUnavailable('reference_expired')
    if stream.provider=='claude' and call_id is not None:
        call,_,call_digest=stream.claude_step_at(call_id,records)
        result,metadata,digest=stream.claude_step_at(event_id,records)
        return (call,result,metadata), (digest,call_digest)
    if stream.provider in {'dsh','antigravity'} and call_id is None:
        call,index,digest=stream.native_step_at(event_id,records)
        step=step_detail.native_step(stream.provider,call,index,None)
        if step is not None:return (step,), (digest,)
    if stream.provider in {'dsh','hermes'} and call_id is not None:
        call,index,call_digest=stream.native_step_at(call_id,records)
        result,_,digest=stream.native_step_at(event_id,records)
        step=step_detail.native_step(stream.provider,call,index,result)
        if step is not None:return (step,), (digest,call_digest)
    raise PreviewUnavailable('reference_expired')


BROAD_ROOTS=tuple(map(Path,(
    '/', '/Users', '/Users/Shared', '/home', '/Volumes', '/mnt', '/media', '/private',
    '/tmp', '/var/tmp', '/var/folders', '/System', '/System/Volumes/Data', '/Library', '/Applications', '/Network',
    '/usr', '/usr/local', '/etc', '/var', '/var/log', '/var/lib', '/dev', '/proc', '/sys',
)))


def root_path(value, *, allow_home=False):
    """A bounded workspace root; ``Path.home()`` is denied unless asked for.

    General Reader previews (files, markdown, wikilinks, documents) must never
    treat the whole home directory as a browseable workspace, so they keep the
    default. Only dedicated attachment staging uses ``allow_home=True``.
    """
    if not value or not os.path.isabs(value):return None
    try:
        root=Path(value).resolve(strict=True)
        info=root.stat()
        if len(root.parts)<3 or not stat.S_ISDIR(info.st_mode):return None
        # Aliases and case variants can name the same protected directory.
        deny=BROAD_ROOTS if allow_home else (Path.home(),*BROAD_ROOTS)
        for denied in deny:
            try:
                if os.path.samestat(info,denied.stat()):return None
            except OSError:
                continue
        return root
    except (OSError,ValueError,RuntimeError):
        return None


def attachment_root_path(value):
    """Staging root for composer/phone attachments, which may be ``$HOME``.

    Uploads only ever land in the private ``.orrery-input-images/`` or
    ``.orrery-input-files/`` folders, and Reader only reopens files that still
    match that exact layout, so admitting home here does not widen previews.
    """
    return root_path(value, allow_home=True)


@contextmanager
def open_file(path):
    """No-follow descriptor walk, including parent directories and the final file."""
    fd=None
    try:
        with open_directory(path.parent) as parent:
            fd=os.open(path.name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=parent)
        info=os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink!=1:raise PreviewUnavailable('preview_type_denied')
        yield fd,info
    except PermissionError:raise PreviewUnavailable('preview_permission_denied') from None
    except OSError:raise PreviewUnavailable('preview_unavailable') from None
    finally:
        if fd is not None:os.close(fd)


def private_attachment(info):
    return info.st_uid==os.getuid() and (stat.S_IMODE(info.st_mode)&0o077)==0


def stored_attachment(path, cwd):
    """Only the attachment store layout under the recording's workspace."""
    if cwd is None or path.parent.parent!=cwd:
        return None
    kind=next((kind for kind,folder in DIRECTORIES.items() if path.parent.name==folder),None)
    name=ATTACHMENT_NAME.fullmatch(path.name)
    if not kind or not name or not valid_extension(kind, name[1] or ''):
        return None
    try:
        folder=path.parent.lstat()
        if not stat.S_ISDIR(folder.st_mode) or not private_attachment(folder):
            return None
        # This marker is written by the upload route, including in old stores.
        with open_file(path.parent/'.gitignore') as (fd,marker):
            if not private_attachment(marker) or os.read(fd,3)!=b'*\n':return None
        with open_file(path) as (_,info):
            if not private_attachment(info) or info.st_size==0:
                return None
            signature=(info.st_dev,info.st_ino,info.st_size,info.st_mtime_ns,info.st_ctime_ns)
        label=''
        try:
            with open_file(path.with_name(path.name+'.label')) as (fd,meta):
                if private_attachment(meta) and meta.st_size<=640:
                    label=attachment_label(os.read(fd,641).decode('utf-8'))
        except (PreviewUnavailable,UnicodeError):
            pass  # Older uploads have no original filename.
        return dict(path=str(path),kind=kind,signature=signature,label=label,extension=name[1] or '')
    except (OSError,PreviewUnavailable):
        return None


def attachment_trailer(text,cwd,uploads=None):
    """Validate only the suffix emitted by the desktop or phone composer."""
    if cwd is None and not uploads:return text,[]
    parts=text.rstrip().rsplit('\n\n',1)
    lines=parts[-1].splitlines()
    if 0<len(lines)<=8 and all(COMPOSER_ATTACHMENT.fullmatch(line) for line in lines):
        displayed=[];attachments=[]
        for line in lines:
            value=COMPOSER_ATTACHMENT.fullmatch(line)[1].removeprefix('./')
            uploaded=(uploads or {}).get(value)
            if uploaded is not None:
                attachment=stored_attachment(uploaded,uploaded.parent.parent)
            else:
                attachment=stored_attachment(cwd/value,cwd) if cwd is not None else None
            if attachment:attachments.append(attachment)
            else:displayed.append(line)
        caption='\n\n'.join([*parts[:-1],*(['\n'.join(displayed)] if displayed else [])]) if attachments else text
        return caption,attachments
    remaining=text.rstrip();attachments=[]
    for _ in range(8):
        marker=PHONE_ATTACHMENT.search(remaining)
        if not marker:break
        try:paths=shlex.split(marker[2])
        except ValueError:break
        if len(paths)!=1:break
        attachment=stored_attachment(Path(paths[0]),cwd)
        if not attachment or attachment['kind']!=marker[1]:break
        attachments.append(attachment);remaining=remaining[:marker.start()]
    return (remaining,attachments[::-1]) if attachments else (text,[])


def halve_frames(frames, durations):
    """Drop every other frame and keep the length of the animation."""
    return frames[::2],[min(65535,sum(durations[at:at+2])) for at in range(0,len(durations),2)]


def shared_palette(frames):
    """One palette for the whole animation: a quarter of the RGBA bytes."""
    sheet=Image.new('RGB',(160,100*len(frames)))
    for at,frame in enumerate(frames):sheet.paste(frame.resize((160,100),Image.Resampling.NEAREST),(0,100*at))
    palette=sheet.quantize(256)
    return [frame.convert('RGB').quantize(palette=palette,dither=Image.Dither.NONE) for frame in frames]


def resize_to_pixels(image, limit):
    width,height=image.size
    scale=min(1,8192/max(width,height),(limit/(width*height))**0.5)
    if scale==1:return image
    # A one-pixel short side cannot shrink any further.
    size=tuple(min(limit,max(1,int(side*scale))) for side in image.size)
    return image.resize(size,Image.Resampling.LANCZOS)


@dataclass(frozen=True)
class PhonePathOrigin:
    """An explicit click has no transcript record. Recheck its binding and optional vault."""
    owner: tuple
    path: Path
    vault: Path | None = None

    def verify(self,row):
        if row is None or binding(row)!=self.owner:
            raise PreviewUnavailable('reference_expired')
        with open_file(self.path):
            if self.vault is not None and document_scope(self.path)[1]!=self.vault:
                raise PreviewUnavailable('reference_expired')


@dataclass(frozen=True)
class PhoneDocumentOrigin:
    owner: tuple
    inode: tuple
    offset: int | str
    digest: bytes

    def verify(self,row):
        if row is None or binding(row)!=self.owner:
            raise PreviewUnavailable('reference_expired')
        try:
            with open_reader(row,expect_inode=self.inode) as stream:
                if record_at(stream,self.offset)[1]!=self.digest:
                    raise PreviewUnavailable('reference_expired')
                stream.assert_identity()
        except (OSError,ValueError):
            raise PreviewUnavailable('reference_expired') from None


@dataclass(frozen=True)
class OpenDocument:
    path: Path
    root: Path
    vault: Path | None
    attachment: Path | None
    origin: PhoneDocumentOrigin | PhonePathOrigin | None


@dataclass(frozen=True)
class DocumentMedia:
    path: Path
    signature: tuple
    origin: PhoneDocumentOrigin | PhonePathOrigin | None


def media_signature(info):
    return info.st_dev,info.st_ino,info.st_size,info.st_mtime_ns,info.st_ctime_ns


class ReferenceStore:
    def __init__(self,*,image_roots=(),workspace_roots=(),ttl=900,max_refs=16384,clock=time.monotonic,max_pixels=MAX_INPUT_PIXELS):
        self.image_roots=tuple(root for value in image_roots if (root:=root_path(value)))
        self.workspace_roots=tuple(root for value in workspace_roots if (root:=root_path(value)))
        self.ttl,self.max_refs,self.clock,self.max_pixels=ttl,max_refs,clock,max_pixels
        self.refs=OrderedDict();self.by_key={};self.lock=threading.RLock()
        self.uploads=OrderedDict()
        self.step_images=OrderedDict()
        self.documents=OrderedDict()
        self.document_media=OrderedDict()
        self.vault_files=OrderedDict()

    def remember_upload(self,name,relative,path):
        """A verified composer upload also covers providers with no native cwd."""
        with self.lock:
            key=(name,relative.removeprefix('./'))
            self.uploads[key]=Path(path)
            self.uploads.move_to_end(key)
            while len(self.uploads)>1024:self.uploads.popitem(last=False)

    def prune(self):
        # Bounded by count, not by time: a Reader keeps its rows for as long as
        # it is open. Every read checks the agent, record and file again.
        while len(self.refs)>self.max_refs:
            _,oldest=self.refs.popitem(last=False)
            self.by_key.pop(oldest['key'],None)

    def policy(self,value,cwd,*,shown=False,show_files=False,document_media=False,mobile=False):
        if (not isinstance(value,str) or re.search(r'[\x00-\x1f\x7f]|://|^~',value)
                or '..' in Path(value).parts):raise PreviewUnavailable('preview_path_denied')
        if not os.path.isabs(value):
            if cwd is None:raise PreviewUnavailable('preview_path_denied')
            path=cwd/value
        else:path=Path(value)
        # OS が置いた固定の別名だけを比較前に展開する。Linux 等で
        # 別名が無い場合はそのままにし、利用者の symlink は後段で拒否する。
        for alias,target in (('/tmp','/private/tmp'),('/var','/private/var'),('/etc','/private/etc')):
            prefix=Path(alias)
            if (path.is_relative_to(prefix) and prefix.is_symlink()
                    and prefix.lstat().st_uid==0 and prefix.resolve()==Path(target)):
                path=Path(target)/path.relative_to(prefix)
                break
        canonical=path.resolve()
        # Reject any symlink rather than using its target as a grant. A late
        # replacement is also rejected by the descriptor walk in read_file.
        if canonical!=path:raise PreviewUnavailable('preview_path_denied')
        roots=(*self.workspace_roots,cwd) if cwd is not None else self.workspace_roots
        is_image=path.suffix.lower() in IMAGE_EXT
        allowed=(show_files and os.path.isabs(value)) or any(path.is_relative_to(root) for root in roots)
        # A recorded show_files call grants its absolute paths. Other explicit
        # delivery calls grant their raster images, as before.
        if not allowed and is_image:allowed=shown or any(path.is_relative_to(root) for root in self.image_roots)
        if not allowed:raise PreviewUnavailable('preview_path_denied')
        allowed_types=TEXT_EXT | (MEDIA_EXT if document_media else VIDEO_EXT | ({'.pdf'} if show_files and mobile else set()))
        if not is_image and path.suffix.lower() not in allowed_types and path.name not in {'Makefile','Dockerfile','LICENSE'}:
            raise PreviewUnavailable('preview_type_denied')
        return path

    def document_preview(self,path,result,*,origin=None,parent=None,boundary=None):
        if path.suffix.lower() not in MARKDOWN_EXT or result['kind']!='text':
            return result
        result=dict(result,document_path=str(path))
        if parent is None:
            root,vault=document_scope(path,boundary=boundary)
            if root_path(root)!=root:return result
        else:
            # A linked note retains the initial document's authorization scope.
            root,vault,origin=parent.root,parent.vault,parent.origin
        attachment=None
        if vault is not None:
            # Obsidian's setting is a lookup hint within the already admitted
            # vault. Its path never changes the grants used by policy().
            try:
                with open_file(vault/'.obsidian'/'app.json') as (fd,info):
                    if info.st_size<=65536:
                        config=json.loads(os.read(fd,65537))
                        if isinstance(config,dict):
                            attachment=attachment_directory(vault,path,config.get('attachmentFolderPath'))
            except (ValueError,RecursionError):
                pass
        token=secrets.token_urlsafe(24)
        with self.lock:
            self.documents[token]=(self.clock()+self.ttl,OpenDocument(path,root,vault,attachment,origin))
            while len(self.documents)>256:
                self.documents.popitem(last=False)
        return dict(result,document=token)

    def read_mail_path(self,value):
        """An explicit Mail click can preview a supported file under the local home."""
        if not isinstance(value,str) or len(value)>2000 or not value.startswith(('/','~/')):
            raise PreviewUnavailable('preview_path_denied')
        home=Path.home().resolve(strict=True)
        path=home/value[2:] if value.startswith('~/') else Path(value)
        if not path.is_relative_to(home):raise PreviewUnavailable('preview_outside_home')
        if path.suffix.lower() not in MARKDOWN_EXT | MEDIA_EXT:raise PreviewUnavailable('preview_type_denied')
        path=self.policy(str(path),home,document_media=True)
        if path.suffix.lower() in MEDIA_MIME:
            return self.grant_media(path)
        return self.document_preview(path,self.read_file(path),boundary=home)

    def _fixed_grant(self,table,token):
        with self.lock:
            entry=table.get(token)
            if entry is None:
                raise PreviewUnavailable('reference_expired')
            if entry[0]<=self.clock():
                del table[token]
                raise PreviewUnavailable('reference_expired')
            return entry[1]

    def _phone_grant(self,token):
        grant=self._fixed_grant(self.documents,token)
        if grant.origin is None:raise PreviewUnavailable('reference_expired')
        return grant

    def phone_document_owner(self,token):
        return self._phone_grant(token).origin.owner[0]

    def media_context(self,token):
        return self._fixed_grant(self.document_media,token)

    def open_phone_media(self,token,row):
        grant=self.media_context(token)
        if grant.origin is None:raise PreviewUnavailable('reference_expired')
        grant.origin.verify(row)
        return grant

    def document_context(self,token,*,mobile=False,row=None):
        if mobile:
            context=self._phone_grant(token)
            context.origin.verify(row)
            return context
        with self.lock:
            entry=self.documents.get(token)
            if entry is None or entry[1].origin is not None:
                raise PreviewUnavailable('reference_expired')
            expiry,context=entry
            if expiry<=self.clock():
                # A quiet desktop preview can remain open past the active
                # window. Revalidate its original note before renewing.
                try:
                    path=self.policy(str(context.path),context.root)
                    with open_file(path):
                        pass
                except (OSError,ValueError,RuntimeError):
                    raise PreviewUnavailable('reference_expired') from None
            self.documents[token]=(self.clock()+self.ttl,context)
            self.documents.move_to_end(token)
            return context

    def vault_file_index(self,vault):
        with self.lock:
            index=self.vault_files.get(vault)
            if index is None:
                index=VaultFileIndex(vault,self.clock,MARKDOWN_EXT | MEDIA_EXT)
                self.vault_files[vault]=index
            self.vault_files.move_to_end(vault)
            while len(self.vault_files)>8:
                self.vault_files.popitem(last=False)
            return index

    def first_document_file(self,candidates,context,*,media=False):
        for candidate in candidates:
            # Resolve ".." lexically before policy checks the resulting path and
            # open_file rejects symlinks component by component.
            candidate=Path(os.path.normpath(candidate))
            if not candidate.is_relative_to(context.root):
                raise PreviewUnavailable('preview_path_denied')
            path=self.policy(str(candidate),context.root,document_media=media)
            try:
                info=path.lstat()
            except (FileNotFoundError,NotADirectoryError):
                continue
            if not stat.S_ISREG(info.st_mode) or info.st_nlink!=1:
                raise PreviewUnavailable('preview_type_denied')
            return path
        return None

    def first_wiki_file(self,targets,context,*,media=False):
        vault=context.vault
        attachment_dirs=(context.attachment,vault/'attachments') if media and vault is not None else ()
        candidates=wiki_candidates(targets,context.path,context.root,attachment_dirs)
        if path:=self.first_document_file(candidates,context,media=media):
            return path
        if vault is not None and len(targets[0].parts)==1:
            index=self.vault_file_index(vault)
            names=tuple(target.name for target in targets)
            for refresh in (False,True):
                if path:=self.first_document_file(index.lookup(names,refresh=refresh),context,media=media):
                    return path
        return None

    def document_media_path(self,token,target,*,wiki):
        return self.resolve_document_attachment(self.document_context(token),target,wiki=wiki)

    def resolve_document_attachment(self,context,target,*,wiki):
        value=target_path(target,wiki=wiki)
        if value is None:
            raise PreviewUnavailable('preview_path_denied')
        if value.suffix.lower() not in MEDIA_EXT:
            raise PreviewUnavailable('preview_type_denied')
        path=(self.first_wiki_file((value,),context,media=True) if wiki else
              self.first_document_file((context.path.parent/value,),context,media=True))
        if path is not None:return path
        raise PreviewUnavailable('preview_not_found')

    def read_phone_attachment(self,token,target,*,wiki,kind,row):
        context=self.document_context(token,mobile=True,row=row)
        path=self.resolve_document_attachment(context,target,wiki=wiki)
        if kind=='image' and path.suffix.lower() in IMAGE_EXT:
            return self.read_file(path,mobile=True)
        suffix=path.suffix.lower()
        if suffix not in MEDIA_MIME or kind!=('pdf' if suffix=='.pdf' else 'video'):
            raise PreviewUnavailable('preview_type_denied')
        return self.grant_media(path,origin=context.origin)

    def grant_media(self,path,*,origin=None,mobile=False):
        suffix=path.suffix.lower()
        with open_file(path) as (fd,info):
            if suffix=='.pdf' and (mobile or origin is not None) and info.st_size>MAX_PDF:
                raise PreviewUnavailable('preview_too_large')
            if suffix in VIDEO_EXT and info.st_size>MAX_VIDEO:
                raise PreviewUnavailable('preview_too_large')
            if not media_header_matches(suffix,os.pread(fd,64,0)):
                raise PreviewUnavailable('preview_type_denied')
            grant=DocumentMedia(path,media_signature(info),origin)
        token=secrets.token_urlsafe(24)
        with self.lock:
            self.document_media[token]=(self.clock()+self.ttl,grant)
            while len(self.document_media)>256:self.document_media.popitem(last=False)
        return dict(kind='pdf' if suffix=='.pdf' else 'video',mime=MEDIA_MIME[suffix],
                    label=path.name[:160],media=token)

    def document_link_path(self,context,target,*,wiki):
        try:
            value=target_path(target,wiki=wiki)
            if value is None or not value.name:return None
            suffix=value.suffix.lower()
            if not wiki:
                if value.is_absolute() or suffix not in MARKDOWN_EXT | MEDIA_EXT:return None
                return self.first_document_file((context.path.parent/value,),context,media=suffix in MEDIA_EXT)
            if suffix in MARKDOWN_EXT | MEDIA_EXT:
                path=self.first_wiki_file((value,),context,media=suffix in MEDIA_EXT)
                if path is not None or suffix in MARKDOWN_EXT:return path
            return self.first_wiki_file(
                (value.with_name(value.name+'.md'),value.with_name(value.name+'.markdown')),context)
        except (OSError,ValueError,RuntimeError):
            return None

    def document_links(self,token,targets,*,mobile=False,row=None):
        context=self.document_context(token,mobile=mobile,row=row)
        return [self.document_link_path(context,target if isinstance(target,str) else target['target'],
                                        wiki=isinstance(target,str)) is not None for target in targets]

    def read_document_link(self,token,target,*,wiki=True,mobile=False,row=None):
        context=self.document_context(token,mobile=mobile,row=row)
        path=self.document_link_path(context,target,wiki=wiki)
        if path is None:raise PreviewUnavailable('preview_not_found')
        suffix=path.suffix.lower()
        if suffix in MEDIA_MIME:
            if mobile:return self.grant_media(path,origin=context.origin)
            return dict(kind='pdf' if suffix=='.pdf' else 'video',mime=MEDIA_MIME[suffix],label=path.name[:160])
        return self.document_preview(path,self.read_file(path,mobile=mobile),parent=context)

    def decorate_all(self,row,stream,events):
        """decorate() for one page: the workspace roots are resolved once."""
        missing=object();cwd=missing;attachment_cwd=missing;records={};images={}
        provider=getattr(stream,'provider',None)
        failed=set()
        if provider in {'claude','dsh','hermes'}:
            for event in events:
                step=event.get('step') or {}
                if step.get('phase')=='result' and step.get('status')=='failed' and isinstance(step.get('id'),str):
                    failed.add(step['id'])
        elif provider=='antigravity':
            pending=[]
            for event in events:
                step=event.get('step') or {}
                if event.get('kind')=='tool' and isinstance(step.get('id'),str):
                    pending.append(step)
                elif event.get('kind')=='tool_result':
                    call=pending.pop(0) if pending else None
                    if (call and event.get('failed') is True
                            and SHOW_FILES.fullmatch(str(call.get('tool') or ''))):
                        failed.add(call['id'])
        for event in events:
            if cwd is missing:
                try:cwd=workspace(stream)
                except (PreviewUnavailable,ValueError):cwd=None
            if attachment_cwd is missing:
                # Composer uploads are also valid for an agent rooted at $HOME.
                # attachment_trailer still admits only the .orrery-input-* store.
                attachment_cwd=cwd
                if attachment_cwd is None:
                    try:attachment_cwd=workspace(stream,allow_home=True)
                    except (PreviewUnavailable,ValueError):attachment_cwd=None
            self.decorate(row,stream,event,cwd=cwd,attachment_cwd=attachment_cwd,
                          records=records,images=images,failed=failed)
        self.decorate_step_details(row,stream,events,records)

    def decorate_step_details(self,row,stream,events,records):
        provider=getattr(stream,'provider',None)
        supported=lambda tool:step_detail.supported_tool(provider,tool)
        calls={}
        results={step['id'] for event in events if (step:=event.get('step',{})).get('phase')=='result'} if provider=='dsh' else set()
        paired=provider in {'claude','dsh','hermes'}
        if paired:
            seen={step['id']:event for event in events if (step:=event.get('step',{})).get('phase')=='call'}
            calls={key:(event['id'],event['step']['tool']) for key,event in seen.items() if supported(event['step'].get('tool'))}
            missing=[event for event in events if (step:=event.get('step',{})).get('phase')=='result'
                     and step['id'] not in seen]
            if provider=='claude':
                positions={event['step']['id']:int(event['id'].split(':',1)[0]) for event in missing}
                calls.update(stream.claude_step_calls_before(positions,supported))
            else:
                calls.update(stream.native_step_calls_before(missing))
        owner,inode=binding(row),identity(stream)
        grants=[]
        for event in events:
            step=event.get('step',{})
            phase,tool=step.get('phase'),step.get('tool')
            native_mcp=step.pop('native_mcp',False)
            call=None
            if paired and phase=='result':
                match=calls.get(step.get('id'))
                if match is None:continue
                call,tool=match
            elif not (provider=='dsh' and phase=='call' and step['id'] not in results or not paired and phase=='complete'):
                continue
            if not native_mcp and not supported(tool):continue
            try:
                inputs,digests=_step_inputs(stream,event['id'],call,records)
                detail=step_detail.recorded_detail(provider,inputs)
                if detail is None:continue
            except (OSError,ValueError,TypeError,KeyError,RecursionError):
                continue
            grants.append((event,call,digests,detail.reference_kind,detail.fields))
        if not grants:return
        with self.lock:
            self.prune()
            for event,call,digests,kind,fields in grants:
                event_id=event['id']
                key=(owner,inode,kind,event_id,call,digests)
                ref=self.by_key.get(key)
                if ref not in self.refs or self.refs[ref]['key']!=key:ref=secrets.token_urlsafe(24)
                self.by_key[key]=ref
                self.refs[ref]=dict(key=key,row=owner,inode=inode,step=(kind,event_id,call,digests))
                self.refs.move_to_end(ref)
                fields['diff_ref' if kind=='step_diff' else 'detail_ref']=ref
                event['step']=dict(event['step'],**fields)
            self.prune()

    def decorate(self,row,stream,event,*,cwd=False,attachment_cwd=False,records=None,images=None,failed=None):
        """Only called on selected events from an already pinned bound transcript."""
        try:
            offset=event['id'] if hasattr(stream,'provider') and stream.provider!='codex' else int(event['id'])
            targets=reader_targets(event)
            if targets:
                self.decorate_markdown(row,stream,event,offset,targets,records,images)
            if event.get('kind')=='mail' or event.get('kind')=='text' and event.get('role')=='assistant':return
            item,digest=record_at(stream,offset,records)
            projection=extract_artifacts(item)
            if cwd is False:cwd=workspace(stream)
            if attachment_cwd is False:attachment_cwd=cwd
        except ValueError:return
        if event.get('kind')=='text' and event.get('role')=='user':
            attachments=self.decorate_attachments(row,stream,event,digest,attachment_cwd)
            self.decorate_input(row,stream,event,item,digest,exclude=attachments)
            return
        if projection['diff']:
            event['diff']=terminal_display(projection['diff']);event['diff_status']=projection['diff_status']
        step=event.get('step',{})
        failed_call=(step.get('status')=='failed'
                     or isinstance(step.get('id'),str) and step.get('id') in (failed or ()))
        failed_show_files=failed_call and SHOW_FILES.fullmatch(str(step.get('tool') or ''))
        if getattr(stream,'provider',None)=='antigravity' and failed_show_files and step.get('phase')=='complete':
            step=dict(step,status='failed');event['step']=step
        show_image=not failed_show_files and step.get('phase') in {'call','complete'} and step.get('status')!='failed'
        image=step_image_path(item) if show_image else None
        image_requested=show_image and (image is not None or step.get('tool') in IMAGE_ACTIONS)
        paths=[] if failed_show_files else [(value,False) for value in projection['paths']]
        if image is not None:paths.append((image,True))
        refs=[]
        with self.lock:
            self.prune()
            for index,(value,step_image) in enumerate(paths):
                try:
                    path=(self.available_step_image(value,cwd) if step_image else
                          self.policy(value,cwd,shown=value in projection['shown_paths'],
                                      show_files=value in projection.get('show_files_paths',()),mobile=True))
                    if path is None:continue
                except (OSError,ValueError):continue
                key=(binding(row),identity(stream),event['id'],digest,index,step_image,str(path))
                ref=self.by_key.get(key)
                if ref not in self.refs or self.refs[ref]['key']!=key:ref=secrets.token_urlsafe(24)
                self.by_key[key]=ref
                self.refs[ref]=dict(key=key,row=binding(row),inode=identity(stream),offset=offset,digest=digest,
                                    index=index,step_image=step_image)
                self.refs.move_to_end(ref)
                reference=dict(id=ref,label=path.name[:160],kind='image' if path.suffix.lower() in IMAGE_EXT else 'file')
                if path.suffix.lower()=='.html':reference['format']='html'
                if path.suffix.lower()=='.md':reference['file']=str(path)
                if step_image:event['step']=dict(step,image=reference)
                else:refs.append(reference)
            self.prune()
        if image_requested and 'image' not in event['step']:
            event['step']=dict(step,image_unavailable=True)
        if refs:event['references']=refs

    def available_step_image(self,value,cwd):
        # Caller holds the store lock. Preview clicks still revalidate live.
        key=(cwd,value)
        now=self.clock()
        checked=self.step_images.get(key)
        if checked is None or checked[0]<=now:
            try:
                path=self.policy(value,cwd,shown=True,show_files=True)
                if not path.is_file():path=None
            except (OSError,ValueError,RuntimeError):
                path=None
            checked=self.step_images[key]=(now+10,path)
        self.step_images.move_to_end(key)
        while len(self.step_images)>1024:self.step_images.popitem(last=False)
        return checked[1]

    def markdown_image_path(self,target):
        """Check a pinned local raster header before offering a reference."""
        if not local_image_target(target):raise PreviewUnavailable('preview_type_denied')
        original,path=resolve_clicked_path(target)
        with open_file(path) as (fd,info):
            if info.st_size>MAX_IMAGE_INPUT:raise PreviewUnavailable('preview_too_large')
            try:
                with warnings.catch_warnings(),os.fdopen(os.dup(fd),'rb') as file:
                    warnings.simplefilter('error',Image.DecompressionBombWarning)
                    with Image.open(file,formats=RASTER_FORMATS) as image:
                        width,height=image.size
                        if max(width,height)>MAX_INPUT_SIDE or width*height>self.max_pixels:
                            raise PreviewUnavailable('preview_too_large')
            except PreviewUnavailable:raise
            except (OSError,ValueError,SyntaxError,Image.DecompressionBombError,Image.DecompressionBombWarning):
                raise PreviewUnavailable('preview_not_image') from None
        if original.resolve(strict=True)!=path:raise PreviewUnavailable('preview_changed')
        return path

    def decorate_markdown(self,row,stream,event,offset,targets,records,images):
        # A page may have been read before an in-place transcript edit. Only
        # targets also present in the record we actually pin may grant an ID.
        try:current,digest=record_at(stream,offset,records,normalized=True)
        except ValueError:return
        allowed=set(reader_targets(current))
        images={} if images is None else images
        grants=[]
        for target in targets:
            if target not in allowed:continue
            if target not in images:
                try:
                    if Path(target).suffix.lower() in VIDEO_EXT:
                        images[target]=self.policy(str(Path(target).expanduser()),workspace(stream))
                    else:images[target]=self.markdown_image_path(target)
                except (OSError,ValueError,RuntimeError):images[target]=None
            if images[target] is not None:grants.append((target,images[target]))
        if not grants:return
        owner,inode=binding(row),identity(stream)
        refs=[]
        with self.lock:
            self.prune()
            for target,path in grants:
                key=(owner,inode,event['id'],digest,'markdown_image',target,str(path))
                ref=self.by_key.get(key)
                if ref not in self.refs or self.refs[ref]['key']!=key:ref=secrets.token_urlsafe(24)
                self.by_key[key]=ref
                self.refs[ref]=dict(key=key,row=owner,inode=inode,offset=offset,digest=digest,
                                    markdown_image=target)
                self.refs.move_to_end(ref)
                if path.suffix.lower() in VIDEO_EXT:
                    event.setdefault('references',[]).append(dict(id=ref,label=path.name[:160],kind='file',target=target))
                else:refs.append(dict(target=target,id=ref))
            self.prune()
        if refs:event['markdown_images']=refs

    @staticmethod
    def image_key(image):
        return hashlib.sha256(json.dumps(image,sort_keys=True).encode()).digest()

    def decorate_attachments(self,row,stream,event,digest,cwd):
        if event.get('truncated'):return set()
        text=event['text'];suffix=''
        if event.get('input_image_marker')=='suffix' and text.endswith('\n[image attachment]'):
            suffix='\n[image attachment]';text=text.removesuffix(suffix)
        if cwd is None:
            # Only the composer's private .orrery-input-* trailers may resolve
            # inside $HOME; arbitrary home files stay outside root_path().
            try:cwd=workspace(stream,allow_home=True)
            except (OSError,ValueError,TypeError,KeyError):cwd=None
        # Most records use their bound native workspace, including after a
        # bridge restart. The small upload cache also covers agy and cd'd panes.
        uploads={}
        if COMPOSER_ATTACHMENT.fullmatch(text.rstrip().rsplit('\n',1)[-1]):
            with self.lock:
                uploads={value:path for (agent,value),path in self.uploads.items() if agent==row.get('name')}
        caption,attachments=attachment_trailer(text,cwd,uploads)
        if not attachments:return set()
        event['input_display_text']=caption+suffix
        if any(attachment['kind']=='image' for attachment in attachments):event['input_images']=True
        refs=[]
        with self.lock:
            self.prune()
            for index,attachment in enumerate(attachments):
                key=(binding(row),identity(stream),event['id'],digest,'attachment',index,self.image_key(attachment))
                ref=self.by_key.get(key)
                if ref not in self.refs or self.refs[ref]['key']!=key:ref=secrets.token_urlsafe(24)
                self.by_key[key]=ref
                offset=event['id'] if hasattr(stream,'provider') and stream.provider!='codex' else int(event['id'])
                extension=attachment['extension']
                label=attachment['label'] or f"Attachment {index+1}"+('.'+extension if extension else '')
                self.refs[ref]=dict(key=key,row=binding(row),inode=identity(stream),offset=offset,
                                    digest=digest,attachment=attachment,label=label)
                self.refs.move_to_end(ref)
                projected=dict(id=ref,label=label,kind=attachment['kind'])
                if attachment['kind']=='image':projected['input_image']=True
                refs.append(projected)
            self.prune()
        event['references']=refs
        return {attachment['path'] for attachment in attachments}

    def decorate_input(self,row,stream,event,item,digest,*,exclude=()):
        refs=[]
        with self.lock:
            self.prune()
            for index,image in enumerate(input_images(item)):
                if image.get('path') in exclude:continue
                key=(binding(row),identity(stream),event['id'],digest,index,self.image_key(image))
                ref=self.by_key.get(key)
                if ref not in self.refs or self.refs[ref]['key']!=key:ref=secrets.token_urlsafe(24)
                self.by_key[key]=ref
                self.refs[ref]=dict(key=key,row=binding(row),inode=identity(stream),offset=event['id'] if hasattr(stream,'provider') and stream.provider!='codex' else int(event['id']),
                                    digest=digest,index=index,input_image=True)
                self.refs.move_to_end(ref)
                projected=dict(id=ref,label=f'Input image {index+1}.png',kind='image',input_image=True)
                if 'slot' in image:projected['input_image_slot']=image['slot']
                refs.append(projected)
            self.prune()
        if refs:event['references']=(refs+event.get('references',[]))[:8];event['input_images']=True

    def read_input(self,image,stream,*,thumbnail=False,mobile=False):
        if image['kind']=='data':
            data=base64.b64decode(image['url'].split(',',1)[1],validate=True)
            if len(data)>MAX_IMAGE_INPUT:raise PreviewUnavailable('preview_too_large')
            return self.raster(data,thumbnail=thumbnail,mobile=mobile)
        if image['kind']=='dsh':
            path=dsh_image_path(stream.path,image['digest'])
            if path is None:raise PreviewUnavailable('preview_unavailable')
            return self.read_file(path,thumbnail=thumbnail,mobile=mobile,image_digest=image['digest'])
        path=saved_path(image['path'])
        if path is None:raise PreviewUnavailable('reference_expired')
        result=self.read_file(path,thumbnail=thumbnail,mobile=mobile)
        if result['kind']!='image' or saved_path(image['path'])!=path:raise PreviewUnavailable('reference_expired')
        return result

    def read(self,ref,row,*,reveal=False,thumbnail=False,mobile=False,html=False):
        with self.lock:
            self.prune();entry=self.refs.get(ref)
            if not entry or 'step' in entry or binding(row)!=entry['row']:raise PreviewUnavailable('reference_expired')
            entry=dict(entry)
        try:
            with open_reader(row) as stream:
                stream.assert_identity()
                if identity(stream)!=entry['inode']:raise PreviewUnavailable('reference_expired')
                item,digest=record_at(stream,entry['offset'])
                if digest!=entry['digest']:raise PreviewUnavailable('reference_expired')
                markdown=entry.get('markdown_image')
                attachment=entry.get('attachment')
                if html and (markdown or attachment or entry.get('input_image')):
                    raise PreviewUnavailable('preview_type_denied')
                if markdown:
                    if reveal:raise PreviewUnavailable('preview_unavailable')
                    original,path=resolve_clicked_path(markdown)
                    if str(path)!=entry['key'][-1] or path.suffix.lower() not in READER_MEDIA:
                        raise PreviewUnavailable('reference_expired')
                    if path.suffix.lower() in VIDEO_EXT:
                        if self.policy(str(original),workspace(stream))!=path:raise PreviewUnavailable('reference_expired')
                        result=self.read_video(path,entry,mobile,thumbnail)
                    else:result=self.read_file(path,thumbnail=thumbnail,mobile=mobile)
                elif attachment:
                    path=Path(attachment['path'])
                    cwd=path.parent.parent  # Already admitted when this bound reference was issued.
                    if reveal or stored_attachment(path,cwd)!=attachment:raise PreviewUnavailable('reference_expired')
                    result=self.read_file(path,thumbnail=thumbnail,mobile=mobile)
                    result=dict(result,label=entry['label'],notice='Recorded input attachment')
                elif entry.get('input_image'):
                    if reveal:raise PreviewUnavailable('preview_unavailable')
                    images=input_images(item)
                    if entry['index']>=len(images) or self.image_key(images[entry['index']])!=entry['key'][-1]:raise PreviewUnavailable('reference_expired')
                    result=self.read_input(images[entry['index']],stream,thumbnail=thumbnail,mobile=mobile)
                    result=dict(result,label=f"Input image {entry['index']+1}.png",notice='Recorded input image')
                else:
                    if entry.get('step_image'):
                        value=step_image_path(item)
                        if value is None:raise PreviewUnavailable('reference_expired')
                        options=dict(shown=True,show_files=True)
                    else:
                        projection=extract_artifacts(item);paths=projection['paths']
                        if entry['index']>=len(paths):raise PreviewUnavailable('reference_expired')
                        value=paths[entry['index']]
                        options=dict(shown=value in projection['shown_paths'],
                                     show_files=value in projection.get('show_files_paths',()))
                    document_cwd=workspace(stream)
                    path=self.policy(value,document_cwd,mobile=mobile,**options)
                    if str(path)!=entry['key'][-1]:raise PreviewUnavailable('reference_expired')
                    if html and path.suffix.lower()!='.html':raise PreviewUnavailable('preview_type_denied')
                    if path.suffix.lower() in VIDEO_EXT or (mobile and path.suffix.lower()=='.pdf'):
                        result=self.read_video(path,entry,mobile,thumbnail)
                    elif html and reveal:
                        with open_file(path):pass
                    else:result=self.read_file(path,thumbnail=thumbnail,mobile=mobile,html=html)
                # Revalidate both the source record and file descriptor identity
                # before publishing; append-only transcript growth is allowed.
                if record_at(stream,entry['offset'])[1]!=entry['digest']:raise PreviewUnavailable('reference_expired')
                if markdown:
                    if original.resolve(strict=True)!=path:raise PreviewUnavailable('reference_expired')
                elif attachment:
                    if stored_attachment(path,cwd)!=attachment:raise PreviewUnavailable('reference_expired')
                elif not entry.get('input_image') and self.policy(value,workspace(stream),mobile=mobile,**options)!=path:raise PreviewUnavailable('reference_expired')
                stream.assert_identity()
            if reveal:return path
            if html:return result
            if not thumbnail and not entry.get('input_image'):
                origin=(PhoneDocumentOrigin(entry['row'],entry['inode'],entry['offset'],entry['digest'])
                        if mobile and result['kind']=='text' and path.suffix.lower() in MARKDOWN_EXT else None)
                return self.document_preview(path,result,origin=origin)
            return result
        except (HistoryUnavailable,OSError,ValueError,KeyError,TypeError) as exc:
            if isinstance(exc,PreviewUnavailable):raise
            raise PreviewUnavailable('reference_expired') from None

    def read_video(self,path,entry,mobile,thumbnail):
        if thumbnail:raise PreviewUnavailable('preview_type_denied')
        origin=PhoneDocumentOrigin(entry['row'],entry['inode'],entry['offset'],entry['digest']) if mobile else None
        return self.grant_media(path,origin=origin)

    def read_step_diff(self,ref,row):
        return self.read_step(ref,row,'step_diff')

    def read_step_command(self,ref,row):
        return self.read_step(ref,row,'step_command')

    def read_step(self,ref,row,kind):
        with self.lock:
            self.prune()
            entry=self.refs.get(ref)
            pinned=entry and entry.get('step')
            if not pinned or pinned[0]!=kind or binding(row)!=entry['row']:
                raise PreviewUnavailable('reference_expired')
        _,event_id,call_id,expected=pinned
        try:
            with open_reader(row,expect_inode=entry['inode']) as stream:
                inputs,digests=_step_inputs(stream,event_id,call_id)
                if digests!=expected:raise PreviewUnavailable('reference_expired')
                detail=step_detail.recorded_detail(stream.provider,inputs)
                if detail is None or detail.reference_kind!=kind:
                    raise PreviewUnavailable('reference_expired')
                result=detail.response()
                if _step_inputs(stream,event_id,call_id)[1]!=expected:
                    raise PreviewUnavailable('reference_expired')
                stream.assert_identity()
                return result
        except (OSError,ValueError,TypeError,KeyError,RecursionError):
            raise PreviewUnavailable('reference_expired') from None

    def owner(self,ref):
        with self.lock:
            self.prune();entry=self.refs.get(ref)
            if not entry:raise PreviewUnavailable('reference_expired')
            return entry['row'][0]

    def read_file(self,path,*,thumbnail=False,mobile=False,image_digest=None,html=False):
        is_image=image_digest is not None or path.suffix.lower() in IMAGE_EXT
        maximum=MAX_IMAGE_INPUT if is_image else MAX_HTML if html else MAX_TEXT*4
        too_large='preview_too_large' if is_image or html else 'preview_text_too_large'
        with open_file(path) as (fd,info):
            if info.st_size>maximum:raise PreviewUnavailable(too_large)
            data=os.read(fd,maximum+1)
            if len(data)>maximum:raise PreviewUnavailable(too_large)
            if image_digest is not None and hashlib.sha256(data).hexdigest()!=image_digest:raise PreviewUnavailable('preview_changed')
            if is_image:result=self.raster(data,thumbnail=thumbnail,mobile=mobile)
            else:
                try:text=data.decode('utf-8')
                except UnicodeError:raise PreviewUnavailable('preview_not_text') from None
                if not html and len(text)>MAX_TEXT:raise PreviewUnavailable(too_large)
                if any(ord(c)<32 and c not in '\n\r\t' for c in text):raise PreviewUnavailable('preview_not_text')
                result=dict(kind='html',mime='text/html',text=text) if html else dict(kind='text',mime='text/plain',text=text)
            after=os.fstat(fd)
            with open_file(path) as (_,current):
                signature=lambda st:(st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns)
                if signature(info)!=signature(after) or signature(info)!=signature(current):raise PreviewUnavailable('preview_changed')
        return dict(result,label=path.name[:160],notice='Current file · may differ from the recorded edit')

    def animation(self,image,mobile,count):
        """Rebuild composited GIF frames as PNG for the existing phone relay."""
        limit=MOBILE_IMAGE_BYTES if mobile else MAX_IMAGE
        # Above the pixel limit, scale and keep only every step-th frame.
        step=-(-count*image.width*image.height//MAX_GIF_PIXELS)
        # Bound all retained RGBA frames together before Pillow copies them.
        budget=MAX_IMAGE_PIXELS//-(-count//step)
        frames=[];durations=[]
        loop=image.info.get('loop')
        width,height=image.size
        for index in range(count):
            image.seek(index)
            if image.size!=(width,height):raise PreviewUnavailable('preview_type_denied')
            image.load()
            duration=min(65535,image.info.get('duration',100))
            if index%step:
                durations[-1]=min(65535,durations[-1]+duration)
                continue
            frame=image.convert('RGBA')
            frame.info.clear()
            frames.append(resize_to_pixels(frame,budget))
            del frame
            durations.append(duration)
        image.close()
        # Keep a readable size: first fewer colors, then half the frames. The last
        # retry has room for RGBA, row filters and per-frame chunks.
        attempts=['rgba','shrink']
        if all(frame.getextrema()[3][0]==255 for frame in frames):
            attempts=['rgba']*(step==1)+['palette']+['halve']*(len(frames)>8)+['shrink']
        size=0
        for attempt in attempts:
            # Skip a retry that cannot save enough.
            if size>limit*{'palette':8,'halve':2}.get(attempt,size):continue
            if attempt=='halve':frames,durations=halve_frames(frames,durations)
            if attempt=='shrink':frames=[resize_to_pixels(frame,limit//(6*len(frames))) for frame in frames]
            shown=shared_palette(frames) if attempt in ('palette','halve') else frames
            output=io.BytesIO()
            shown[0].save(output,format='PNG',save_all=True,append_images=shown[1:],
                           duration=durations,loop=1 if loop is None else loop+1 if loop else 0)
            size=output.tell()
            if size<=limit:break
        else:raise PreviewUnavailable('preview_too_large')
        return dict(kind='image',mime='image/png',data=base64.b64encode(output.getvalue()).decode('ascii'),
                    width=frames[0].width,height=frames[0].height)

    def raster(self,data,*,thumbnail=False,mobile=False):
        with _RASTER_SLOT:
            return self._raster(data,thumbnail,mobile)

    def _raster(self,data,thumbnail,mobile):
        try:
            count=gif_frame_count(data,self.max_pixels) if data[:6] in (b'GIF87a',b'GIF89a') else 0
            with warnings.catch_warnings():
                warnings.simplefilter('error',Image.DecompressionBombWarning)
                with Image.open(io.BytesIO(data)) as image:
                    if image.format not in RASTER_FORMATS:raise PreviewUnavailable('preview_type_denied')
                    width,height=image.size
                    if max(width,height)>MAX_INPUT_SIDE or width*height>self.max_pixels:raise PreviewUnavailable('preview_too_large')
                    if not thumbnail and image.format=='GIF' and count>1:
                        return self.animation(image,mobile,count)
                    image.seek(0)
                    # Ask JPEG to decode at reduced resolution before loading.
                    if thumbnail:
                        image.draft(None,(320,200))
                        image.thumbnail((320,200),Image.Resampling.LANCZOS)
                    image.load()
                    budget=MOBILE_IMAGE_PIXELS if mobile else MAX_IMAGE_PIXELS
                    if image.mode in ('RGBA','P') or 'transparency' not in image.info:
                        pixels=resize_to_pixels(image,budget)
                    else:
                        pixels=resize_to_pixels(image.convert('RGBA'),budget)
                    if pixels.mode!='RGBA':pixels=pixels.convert('RGBA')
                    if pixels is not image:image.close()
                    pixels.info.clear()
                    limit=MOBILE_IMAGE_BYTES if mobile else MAX_IMAGE
                    output=io.BytesIO();pixels.save(output,format='PNG')
                    if output.tell()>limit:
                        # Allow for four RGBA bytes per pixel, PNG row filters
                        # and compression overhead even for noisy images.
                        pixels=resize_to_pixels(pixels,limit//5)
                        output=io.BytesIO();pixels.save(output,format='PNG')
                    if output.tell()>limit:raise PreviewUnavailable('preview_too_large')
                    # The relay checks its reported dimensions against the PNG header.
                    if mobile or not thumbnail:width,height=pixels.size
            return dict(kind='image',mime='image/png',data=base64.b64encode(output.getvalue()).decode('ascii'),width=width,height=height)
        except PreviewUnavailable:
            raise
        except (EOFError,OSError,ValueError,struct.error,OverflowError,Image.DecompressionBombError,Image.DecompressionBombWarning):
            raise PreviewUnavailable('preview_type_denied') from None
