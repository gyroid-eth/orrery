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
import platform
import re
import secrets
import shlex
import stat
import struct
import subprocess
import tempfile
import threading
import time
import warnings
from collections import OrderedDict
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageOps
import office_preview
import workbook
from conversation_artifacts import SHOW_FILES, completed_show_files, extract_artifacts, result_error
from conversation_document_media import (
    MARKDOWN_EXT, MEDIA_EXT, MEDIA_MIME, VaultFileIndex, attachment_directory, document_scope, media_header_matches, note_links_to, open_directory, target_path, wiki_candidates,
)
from conversation_history import codex_event, codex_user_content, open_bound_transcript, assert_transcript_identity, HistoryUnavailable, open_reader, MAX_SCAN
from conversation_history import conversation_binding as binding
from conversation_images import input_images, saved_path, dsh_image_path
from conversation_markdown_images import IMAGE_EXT, local_image_target, markdown_image_targets
from conversation_steps import IMAGE_ACTIONS, step_image_path
import conversation_step_detail as step_detail
from terminal_display import terminal_display
from mobile_attachment_store import ATTACHMENT_NAME, DIRECTORIES, FILE_SUFFIX, attachment_label, valid_extension

PDF_FILES = {'.pdf'} | office_preview.EXT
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
MESH_EXT={'.stl','.obj','.step','.stp'}
READER_FILES=VIDEO_EXT | MESH_EXT
READER_MEDIA=IMAGE_EXT | READER_FILES
MAX_MESH=80*1024*1024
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


def location_of(path):
    """Tell documents apart by where they are, on which machine, without naming the path."""
    if path.suffix.lower() not in PDF_FILES | {'.html'}:return {}
    return dict(location=hashlib.sha256(f'{platform.node()}\0{path}'.encode('utf-8','surrogateescape')).hexdigest())


def pdf_contents(path):
    """The digest of one PDF's bytes, and the signature of the file they were read from."""
    with open_file(path) as (fd,info):
        digest=hashlib.sha256();offset=0
        while offset<info.st_size and (chunk:=os.pread(fd,min(1024*1024,info.st_size-offset),offset)):
            digest.update(chunk);offset+=len(chunk)
        if media_signature(os.fstat(fd))!=media_signature(info):raise PreviewUnavailable('preview_changed')
    return digest.hexdigest(),media_signature(info)


def pdf_pin_key(key):
    return hashlib.sha256(b'reader-pdf-pin-v1\0'+ascii(key).encode('ascii')).hexdigest()


class ShownPdfs:
    """What each recorded PDF held when the Reader last opened it, for finding it renamed.

    Two digests per PDF: its recorded link and its contents. The page sends neither.
    A file that cannot be read or written only turns the search off.
    """
    LIMIT=512

    def __init__(self,path=None):
        self.path=path;self.lock=threading.Lock()

    def _load(self):
        if self.path is None:return {}
        try:
            fd=os.open(self.path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
            with os.fdopen(fd,'rb') as source:
                if not private_attachment(os.fstat(fd)):return {}
                items=json.loads(source.read(256*self.LIMIT))
            if not isinstance(items,list) or len(items)>self.LIMIT:return {}
            if any(not isinstance(item,list) or len(item)!=2 or any(
                    not isinstance(value,str) or not re.fullmatch(r'[a-f0-9]{64}',value) for value in item) for item in items):return {}
            return dict(items)
        except (OSError,ValueError,RecursionError):return {}

    def get(self,key):
        with self.lock:return self._load().get(key)

    def remember(self,key,contents):
        if self.path is None:return
        with self.lock:
            items=self._load()
            if items and list(items.items())[-1]==(key,contents):return
            items.pop(key,None);items[key]=contents
            temporary=None
            try:
                self.path.parent.mkdir(parents=True,exist_ok=True)
                fd,temporary=tempfile.mkstemp(prefix='.shown-pdfs-',dir=self.path.parent)  # Always 0600.
                with os.fdopen(fd,'w') as target:json.dump(list(items.items())[-self.LIMIT:],target)
                os.replace(temporary,self.path)
            except OSError:
                if temporary is not None:Path(temporary).unlink(missing_ok=True)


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
    # The page opens the same PDF among those shown in the conversation. This reads and grants nothing.
    if path.suffix.lower() in PDF_FILES and not mobile:return dict(kind='pdf',label=path.name[:160],**location_of(path))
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
        if store and path.suffix.lower() in MARKDOWN_EXT | IMAGE_EXT:
            try:
                # An explicit file preview may follow a symlink. Derive a
                # document scope only from the file itself, never its alias.
                if store.policy(str(original),None,show_files=True)==path:
                    if row is not None:
                        _,vault=document_scope(path)
                        if vault is None:return result
                        if path.suffix.lower() in IMAGE_EXT:return dict(result,document_path=str(path))
                        origin=PhonePathOrigin(binding(row),path,vault)
                        return store.document_preview(path,result,origin=origin,boundary=vault)
                    if path.suffix.lower() in IMAGE_EXT:
                        return result if mobile else dict(result,document_path=str(path))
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
    return markdown_image_targets(event)+markdown_image_targets(event,extensions=READER_FILES)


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
    def relative_attachment(value):
        # Both desktop spellings share the same exact store-relative grammar.
        # A verified upload belongs to this agent even after a directory change.
        key=value.removeprefix('./')
        uploaded=(uploads or {}).get(key)
        if uploaded is not None:
            return stored_attachment(uploaded,uploaded.parent.parent)
        return stored_attachment(cwd/key,cwd) if cwd is not None else None

    parts=text.rstrip().rsplit('\n\n',1)
    lines=parts[-1].splitlines()
    if 0<len(lines)<=8 and all(COMPOSER_ATTACHMENT.fullmatch(line) for line in lines):
        displayed=[];attachments=[]
        for line in lines:
            attachment=relative_attachment(COMPOSER_ATTACHMENT.fullmatch(line)[1])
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
        value=paths[0]
        if value.startswith('./') and COMPOSER_ATTACHMENT.fullmatch(value):
            attachment=relative_attachment(value)
        elif Path(value).is_absolute():
            attachment=stored_attachment(Path(value),cwd)
        else:break
        if not attachment or attachment['kind']!=marker[1]:break
        attachments.append(attachment);remaining=remaining[:marker.start()]
    # Never project the last eight crops into the first eight slots.
    if len(attachments)==8 and PHONE_ATTACHMENT.search(remaining):return text,[]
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


def claude_show_files_succeeded(stream, event_id):
    """The direct call at event_id has a successful result under the same id.

    Reads forward from the call only, and stops at its first result.
    """
    block,_,_=stream.claude_step_at(event_id)
    call=block.get('id')
    if (block.get('type')!='tool_use' or not SHOW_FILES.fullmatch(str(block.get('name')))
            or not isinstance(call,str) or not call):return False
    offset=int(event_id.split(':',1)[0]);end=min(stream.size,offset+MAX_SCAN);pending=b''
    while offset<end:
        chunk=os.pread(stream.fileno(),min(65536,end-offset),offset)
        if not chunk:break
        offset+=len(chunk)
        *lines,pending=(pending+chunk).split(b'\n')
        for raw in lines:
            if b'"tool_result"' not in raw or call.encode() not in raw:continue
            try:
                record=json.loads(raw)
                if record.get('type')!='user' or record.get('isSidechain') or record.get('isMeta'):continue
                for value in record['message']['content']:
                    if value.get('type')=='tool_result' and value.get('tool_use_id')==call:
                        return not value.get('is_error') and not result_error(value.get('content'))
            except (ValueError,KeyError,TypeError,AttributeError,RecursionError):continue
    return False


def recorded_show_files_pdf_call(stream, item, event_id, result_id=None, records=None):
    """A verified completion or a direct AGY request. No sibling paths are granted."""
    if getattr(stream,'provider',None)=='claude':
        return claude_show_files_succeeded(stream,event_id)
    if getattr(stream,'provider',None) in {'dsh','hermes'}:
        if not result_id or tuple(map(int,event_id.split(':')))>=tuple(map(int,result_id.split(':'))):
            return False
        call=record_at(stream,event_id,records,normalized=True)[0].get('step',{})
        result=record_at(stream,result_id,records,normalized=True)[0].get('step',{})
        return (call.get('phase')=='call' and SHOW_FILES.fullmatch(str(call.get('tool')))
                and result.get('phase')=='result' and result.get('status')=='done'
                and result.get('id')==call['id'])
    if completed_show_files(item) is not None:
        return True
    if getattr(stream,'provider',None)!='antigravity' or item.get('type')!='response_item':
        return False
    payload=item.get('payload')
    return (isinstance(payload,dict) and payload.get('type')=='function_call'
            and payload.get('name') in ('mcp__orrery_mail__show_files','mcp__agentstack__show_files'))


def recorded_pdf_options(stream):
    # AGY records the request only. Only confirmed completions grant an outside path.
    return dict(document_media=True,show_files=stream.provider in {'claude','codex','dsh','hermes'})


class RecordedDesktopPdfOrigin(PhoneDocumentOrigin):
    """A local show_files PDF, bound to its original transcript."""


@dataclass(frozen=True)
class OpenDocument:
    path: Path
    root: Path
    vault: Path | None
    attachment: Path | None
    origin: PhoneDocumentOrigin | PhonePathOrigin | None


@dataclass(frozen=True)
class LinkedDesktopPdfOrigin:
    """A PDF that a note open on this Mac links to, bound to that note and link."""
    document: str
    target: str
    wiki: bool
    note: OpenDocument


@dataclass(frozen=True)
class DocumentMedia:
    path: Path
    signature: tuple
    origin: PhoneDocumentOrigin | PhonePathOrigin | LinkedDesktopPdfOrigin | None
    projection: office_preview.Projection | None = None


def media_signature(info):
    return info.st_dev,info.st_ino,info.st_size,info.st_mtime_ns,info.st_ctime_ns


RECORDED_PDF_TTL=12*3600
# Looking for a renamed PDF: names in its folder, PDFs among them, and bytes to read.
PDF_SEARCH_NAMES=5000
PDF_SEARCH_FILES=64
PDF_SEARCH_BYTES=512*1024*1024


class ReferenceStore:
    def __init__(self,*,image_roots=(),workspace_roots=(),ttl=900,max_refs=16384,clock=time.monotonic,max_pixels=MAX_INPUT_PIXELS,shown_pdfs=None):
        self.image_roots=tuple(root for value in image_roots if (root:=root_path(value)))
        self.workspace_roots=tuple(root for value in workspace_roots if (root:=root_path(value)))
        self.ttl,self.max_refs,self.clock,self.max_pixels=ttl,max_refs,clock,max_pixels
        self.refs=OrderedDict();self.by_key={};self.lock=threading.RLock()
        self.ink_peers={}
        self.ink_rooms={}
        self.ink_tickets={}
        self.uploads=OrderedDict()
        self.shown_pdfs=ShownPdfs(shown_pdfs)
        self.pdf_reads=OrderedDict()
        self.step_images=OrderedDict()
        self.documents=OrderedDict()
        self.document_media=OrderedDict()
        self.vault_files=OrderedDict()

    def ink_writer(self, token, name, write):
        async def dispatch(*args, **kwargs):
            ticket = self.ink_tickets.get(token) if isinstance(token,str) else None
            if not ticket or ticket[0] != name:
                return 'refused'
            return await ticket[1](write, args, kwargs)
        return dispatch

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
        allowed_types=TEXT_EXT | (MESH_EXT if not document_media and (not mobile or show_files) else set()) | (MEDIA_EXT | office_preview.EXT if document_media else VIDEO_EXT | (PDF_FILES if show_files and mobile else set()))
        if show_files:allowed_types=allowed_types | {'.xlsx'}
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

    def clicked_reference(self,row,event_id,value,*,mobile=False):
        """Bind an explicit Reader click to its original message, like a file chip."""
        if (not isinstance(value,str) or len(value)>2000 or not value.startswith(('/','~/'))
                or not isinstance(event_id,str) or not 0<len(event_id)<=160):
            raise PreviewUnavailable('invalid_query')
        path=Path(value).expanduser()
        suffix=path.suffix.lower()
        if suffix not in PDF_FILES | READER_FILES | {'.xlsx'} and not (mobile and suffix=='.html'):
            raise PreviewUnavailable('preview_type_denied')
        with open_reader(row) as stream:
            offset=int(event_id) if stream.provider=='codex' else event_id
            event,digest=record_at(stream,offset,normalized=True)
            text=event.get('text','') if event else ''
            if path.name not in text:
                raise PreviewUnavailable('reference_expired')
            path=self.policy(str(path),None,show_files=True,mobile=mobile,document_media=suffix in PDF_FILES)
            owner,inode=binding(row),identity(stream)
            stream.assert_identity()
        key=(owner,inode,event_id,digest,'click',mobile,str(path))
        with self.lock:
            ref=self.by_key.get(key) or secrets.token_urlsafe(24)
            self.by_key[key]=ref
            self.refs[ref]=dict(key=key,row=owner,inode=inode,offset=offset,digest=digest,clicked=str(path),mobile=mobile)
            self.refs.move_to_end(ref)
            self.prune()
        return dict(id=ref,label=path.name[:160],kind='file',**location_of(path))

    def shown_ref(self,value,refs):
        """Match only the Reader's existing show_files chips, newest first."""
        if not isinstance(refs,list) or not isinstance(value,str) or not value.startswith('/'):
            raise PreviewUnavailable('invalid_query')
        path=str(Path(value).resolve())
        with self.lock:
            for ref in refs:
                if isinstance(ref,str) and self.refs.get(ref,{}).get('shown_path')==path:
                    return ref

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
        if grant.origin is None or isinstance(grant.origin, (RecordedDesktopPdfOrigin, LinkedDesktopPdfOrigin)):
            raise PreviewUnavailable('reference_expired')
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


    def linked_pdf_path(self,token,target,*,wiki):
        """Where the PDF an open note links to is, for showing it in the file manager."""
        return self._linked_pdf_path(
            LinkedDesktopPdfOrigin(token,target,wiki,self.document_context(token)),listed=True)

    def _linked_pdf_path(self,origin,*,listed):
        note=self.document_context(origin.document)
        if note is not origin.note:raise PreviewUnavailable('reference_expired')
        # The link may lead anywhere in the note's scope only if the note says so.
        if listed and not note_links_to(self.read_file(note.path)['text'],origin.target,wiki=origin.wiki):
            raise PreviewUnavailable('preview_path_denied')
        path=self.resolve_document_attachment(note,origin.target,wiki=origin.wiki)
        if path.suffix.lower()!='.pdf':raise PreviewUnavailable('preview_type_denied')
        return path

    def verify_linked_pdf(self,grant,*,listed=True):
        """The same note, link and file as when the PDF was opened."""
        if self._linked_pdf_path(grant.origin,listed=listed)!=grant.path:
            raise PreviewUnavailable('preview_changed')
        with open_file(grant.path) as (_,info):
            if media_signature(info)!=grant.signature:raise PreviewUnavailable('preview_changed')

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
            return dict(self.read_file(path,mobile=True),document_path=str(path))
        suffix=path.suffix.lower()
        if suffix not in MEDIA_MIME or kind!=('pdf' if suffix=='.pdf' else 'video'):
            raise PreviewUnavailable('preview_type_denied')
        return self.grant_media(path,origin=context.origin,include_path=True)

    def sticker_document(self,value):
        path=self.policy(value,None,mobile=True,show_files=True)
        suffix=path.suffix.lower()
        if suffix in office_preview.EXT:return self.grant_media(path,mobile=True)
        if suffix=='.xlsx':return self.read_workbook(path)
        if suffix in ('.stl','.obj'):return self.read_visual(path,{},True,False,None)
        raise PreviewUnavailable('preview_type_denied')

    @staticmethod
    def read_workbook(path):
        with open_file(path) as (fd,info):
            if info.st_size>office_preview.LIMIT:raise PreviewUnavailable('preview_too_large')
            if os.pread(fd,4,0)==b'\xd0\xcf\x11\xe0':raise PreviewUnavailable('office_locked')
            signature=media_signature(info)
            try:result=workbook.read(fd,signature)
            except ValueError as exc:raise PreviewUnavailable(str(exc)) from None
            with open_file(path) as (_,current):
                if signature!=media_signature(current):raise PreviewUnavailable('preview_changed')
            result.update(label=path.name[:160],document_path=str(path),
                          version=hashlib.sha256(repr(signature).encode()).hexdigest())
        return result

    def grant_media(self,path,*,origin=None,mobile=False,include_path=False):
        suffix=path.suffix.lower()
        with open_file(path) as (fd,info):
            if (suffix=='.pdf' and (mobile or origin is not None)
                    and not isinstance(origin,(RecordedDesktopPdfOrigin,LinkedDesktopPdfOrigin)) and info.st_size>MAX_PDF):
                raise PreviewUnavailable('preview_too_large')
            if suffix in VIDEO_EXT and info.st_size>MAX_VIDEO:
                raise PreviewUnavailable('preview_too_large')
            signature=media_signature(info)
            projection=None
            if suffix in office_preview.EXT:
                if info.st_size>office_preview.LIMIT:raise PreviewUnavailable('preview_too_large')
                header=os.pread(fd,8,0)
                if header.startswith(b'\xd0\xcf\x11\xe0'):raise PreviewUnavailable('office_locked')
                if not header.startswith(b'PK\x03\x04'):raise PreviewUnavailable('preview_type_denied')
                try:projection=office_preview.projection(fd,signature,suffix)
                except ValueError as exc:raise PreviewUnavailable(str(exc)) from None
                except (OSError,subprocess.SubprocessError):raise PreviewUnavailable('office_failed') from None
                with open_file(path) as (_,saved):
                    if media_signature(saved)!=signature:raise PreviewUnavailable('preview_changed')
                suffix='.pdf'
            elif not media_header_matches(suffix,os.pread(fd,64,0)):
                raise PreviewUnavailable('preview_type_denied')
            grant=DocumentMedia(path,signature,origin,projection)
        token=secrets.token_urlsafe(24)
        # Listening to a paper or collecting notes on it takes longer than the usual
        # lifetime. Every use still rechecks the conversation, its record and the file.
        ttl=max(self.ttl,RECORDED_PDF_TTL) if type(origin) in (RecordedDesktopPdfOrigin,LinkedDesktopPdfOrigin) else self.ttl
        with self.lock:
            self.document_media[token]=(self.clock()+ttl,grant)
            while len(self.document_media)>256:self.document_media.popitem(last=False)
        return dict(kind='pdf' if suffix=='.pdf' else 'video',mime=MEDIA_MIME[suffix],
                    label=path.name[:160],media=token,**location_of(path),
                    **(dict(video_version=hashlib.sha256(repr(grant.signature).encode()).hexdigest())
                       if suffix in VIDEO_EXT and origin is None else {}),
                    **(dict(document_path=str(path)) if include_path else {}))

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
            if mobile or suffix in VIDEO_EXT:
                return self.grant_media(path,origin=context.origin if mobile else None,include_path=True)
            return dict(kind='pdf',mime=MEDIA_MIME[suffix],label=path.name[:160],
                        **location_of(path),document_path=str(path))
        return self.document_preview(path,self.read_file(path,mobile=mobile),parent=context)

    def decorate_all(self,row,stream,events,*,local_recorded_pdf=False):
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
                          records=records,images=images,failed=failed,local_recorded_pdf=local_recorded_pdf)
        if provider=='claude' and local_recorded_pdf:
            self.decorate_claude_pdf_results(row,stream,events,cwd,records)
        self.decorate_step_details(row,stream,events,records,cwd,local_recorded_pdf)
        if events or local_recorded_pdf:
            return self.file_pins(row,events,local=local_recorded_pdf)

    def file_pins(self,row,events,*,local=True):
        """Match a bookmark to a fresh grant. Neither digest authorizes a read."""
        session=row.get('history_session_id') or row.get('native_session_id') or row['transcript_path']
        conversation=(platform.node(),row.get('project_key'),row['name'],row.get('program'),session)
        scope=hashlib.sha256(ascii(conversation).encode()).hexdigest()
        owner=binding(row)
        with self.lock:
            for event in events:
                groups=(event.get('references',()),event.get('markdown_images',()),
                        [event.get('step',{}).get('image')])
                for kind,refs in enumerate(groups):
                    for index,ref in enumerate(refs):
                        if not ref:continue
                        entry=self.refs.get(ref['id'])
                        if not entry or entry['row']!=owner:continue
                        key=(scope,event['id'],entry['key'][1:])
                        if local:
                            ref['file_pin_key']=hashlib.sha256(ascii(key).encode()).hexdigest()
                        if (kind or ref.get('kind') in {'image','markdown','document'}
                                or Path(ref.get('file') or ref.get('label','')).suffix.lower() in MARKDOWN_EXT):
                            # Unlike a bookmark, a staged crop cannot cross a launch.
                            origin=(key,kind,index,len(refs),row.get('created'),row.get('mail_instance_id'),
                                    row.get('mail_agent_id'),row.get('session_action_revision'))
                            ref['image_origin']=hashlib.sha256(ascii(origin).encode()).hexdigest()
        return scope if local else None

    def decorate_claude_pdf_results(self,row,stream,events,cwd,records):
        """Claude records success after the call, often on a later page or poll.

        The PDF chip therefore goes on the result; its grant stays on the call.
        """
        results={step['id']:event for event in events
                 if (step:=event.get('step',{})).get('phase')=='result' and step.get('status')!='failed'}
        if not results:return
        calls={step['id']:(event['id'],step.get('tool')) for event in events
               if (step:=event.get('step',{})).get('phase')=='call'}
        # Any tool ends the backward lookup, so other tools' results stay cheap.
        calls.update(stream.claude_step_calls_before(
            {key:int(event['id'].split(':',1)[0]) for key,event in results.items() if key not in calls},
            lambda tool:True))
        for key,event in results.items():
            call_id,tool=calls.get(key,(None,None))
            if not SHOW_FILES.fullmatch(str(tool or '')):continue
            call=dict(id=call_id,kind='tool_result')
            self.decorate(row,stream,call,cwd=cwd,attachment_cwd=cwd,records=records,local_recorded_pdf=True)
            refs=[ref for ref in call.get('references',()) if 'pdf_pin_key' in ref]
            if refs:event['references']=refs

    def decorate_step_details(self,row,stream,events,records,cwd,local_recorded_pdf):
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
                # Reuse the native result-to-call lookup, including calls on an earlier page.
                if (local_recorded_pdf and provider in {'dsh','hermes'} and step.get('status')=='done'
                        and SHOW_FILES.fullmatch(str(tool))):
                    source=dict(id=call,kind='tool_result')
                    self.decorate(row,stream,source,cwd=cwd,records=records,local_recorded_pdf=True,
                                  result_id=event['id'])
                    refs=[ref for ref in source.get('references',()) if 'pdf_pin_key' in ref]
                    if refs:event.setdefault('references',[]).extend(refs)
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

    def decorate(self,row,stream,event,*,cwd=False,attachment_cwd=False,records=None,images=None,failed=None,
                 local_recorded_pdf=False,result_id=None):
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
        # A Claude call gets its PDF chip through its result (see decorate_all).
        claude_call_row=getattr(stream,'provider',None)=='claude' and event.get('kind')!='tool_result'
        try:
            completed_pdf=(local_recorded_pdf and not failed_show_files and not claude_call_row
                           and any(Path(value).suffix.lower() in PDF_FILES for value in projection.get('show_files_paths',()))
                           and recorded_show_files_pdf_call(stream,item,event['id'],result_id,records))
        except (OSError,ValueError):completed_pdf=False
        paths=[] if failed_show_files else [(value,False) for value in projection['paths']]
        if image is not None:paths.append((image,True))
        refs=[]
        with self.lock:
            self.prune()
            for index,(value,step_image) in enumerate(paths):
                try:
                    shown=value in projection.get('show_files_paths',())
                    pdf=completed_pdf and not step_image and shown and Path(value).suffix.lower() in PDF_FILES
                    path=(self.available_step_image(value,cwd) if step_image else
                          self.policy(value,cwd,**recorded_pdf_options(stream)) if pdf else
                          self.policy(value,cwd,shown=value in projection['shown_paths'],
                                      show_files=shown,mobile=not local_recorded_pdf))
                    if path is None:continue
                except (OSError,ValueError):continue
                key=(binding(row),identity(stream),event['id'],digest,index,step_image,str(path))
                ref=self.by_key.get(key)
                if ref not in self.refs or self.refs[ref]['key']!=key:ref=secrets.token_urlsafe(24)
                # The phone registers the same call without its desktop result.
                proof=result_id if pdf else self.refs.get(ref,{}).get('result_id')
                self.by_key[key]=ref
                self.refs[ref]=dict(key=key,row=binding(row),inode=identity(stream),offset=offset,digest=digest,
                                    index=index,step_image=step_image,result_id=proof)
                if shown and not step_image:self.refs[ref]['shown_path']=str(path)
                self.refs.move_to_end(ref)
                reference=dict(id=ref,label=path.name[:160],kind='image' if path.suffix.lower() in IMAGE_EXT else 'file')
                if pdf:
                    # A pin matches a freshly authorized reference; it never grants access.
                    reference['pdf_pin_key']=pdf_pin_key(key)
                    # Which PDFs are one path, and which share a folder, without naming either.
                    reference['pdf_location']=location_of(path)['location']
                    reference['pdf_folder']=hashlib.sha256(
                        f'{platform.node()}\0{path.parent}'.encode('utf-8','surrogateescape')).hexdigest()
                if path.suffix.lower()=='.html':
                    reference.update(format='html',html_location=location_of(path)['location'])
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
                    if Path(target).suffix.lower() in READER_FILES:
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
                if path.suffix.lower() in READER_FILES:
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
        if './.orrery-input-' in text:
            with self.lock:
                uploads={value:path for (agent,value),path in self.uploads.items() if agent==row.get('name')}
        caption,attachments=attachment_trailer(text,cwd,uploads)
        if not attachments:return set()
        if (caption=='Read the attached conversation quotes and reply:'
                and attachments[0]['label']=='orrery-conversation-quotes.txt' and attachments[0]['extension']=='txt'):
            attachment=attachments[0]
            path=Path(attachment['path'])
            try:
                body=self.read_file(path)['text']
            except PreviewUnavailable:
                body=''
            if body.startswith('Reference: ') and stored_attachment(path,path.parent.parent)==attachment:
                caption=body
                attachments=attachments[1:]
        event['input_display_text']=caption+suffix
        if not attachments:return set()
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

    def read_input(self,image,stream,*,thumbnail=False,mobile=False,raw_image=False):
        if image['kind']=='data':
            data=base64.b64decode(image['url'].split(',',1)[1],validate=True)
            if len(data)>MAX_IMAGE_INPUT:raise PreviewUnavailable('preview_too_large')
            return data if raw_image else self.raster(data,thumbnail=thumbnail,mobile=mobile)
        if image['kind']=='dsh':
            path=dsh_image_path(stream.path,image['digest'])
            if path is None:raise PreviewUnavailable('preview_unavailable')
            return self.read_file(path,thumbnail=thumbnail,mobile=mobile,image_digest=image['digest'],raw_image=raw_image)
        path=saved_path(image['path'])
        if path is None:raise PreviewUnavailable('reference_expired')
        result=self.read_file(path,thumbnail=thumbnail,mobile=mobile,raw_image=raw_image)
        if (not raw_image and result['kind']!='image') or saved_path(image['path'])!=path:raise PreviewUnavailable('reference_expired')
        return result

    def read_image_bytes(self,ref,row):
        return self.read(ref,row,raw_image=True)

    def read(self,ref,row,*,reveal=False,thumbnail=False,mobile=False,html=False,phone_html=False,local_recorded_pdf=False,
             find_renamed=False,raw_image=False,mesh=None,with_image_path=False):
        recorded_pdf=False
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
                    if path.suffix.lower() in READER_FILES:
                        if raw_image:raise PreviewUnavailable('preview_type_denied')
                        if self.policy(str(original),workspace(stream))!=path:raise PreviewUnavailable('reference_expired')
                        result=self.read_visual(path,entry,mobile,thumbnail,mesh)
                    else:result=self.read_file(path,thumbnail=thumbnail,mobile=mobile,raw_image=raw_image)
                elif attachment:
                    path=Path(attachment['path'])
                    cwd=path.parent.parent  # Already admitted when this bound reference was issued.
                    if reveal or stored_attachment(path,cwd)!=attachment:raise PreviewUnavailable('reference_expired')
                    if path.suffix.lower() in VIDEO_EXT and not raw_image:
                        result=self.read_visual(path,entry,mobile,thumbnail,mesh)
                    else:
                        result=self.read_file(path,thumbnail=thumbnail,mobile=mobile,raw_image=raw_image)
                    if not raw_image:result=dict(result,label=entry['label'],notice='Recorded input attachment')
                elif entry.get('input_image'):
                    if reveal:raise PreviewUnavailable('preview_unavailable')
                    images=input_images(item)
                    if entry['index']>=len(images) or self.image_key(images[entry['index']])!=entry['key'][-1]:raise PreviewUnavailable('reference_expired')
                    result=self.read_input(images[entry['index']],stream,thumbnail=thumbnail,mobile=mobile,raw_image=raw_image)
                    if not raw_image:result=dict(result,label=f"Input image {entry['index']+1}.png",notice='Recorded input image')
                else:
                    clicked=entry.get('clicked')
                    if clicked:
                        if entry['mobile'] and phone_html and reveal and html:mobile=True
                        if (mobile!=entry['mobile'] or thumbnail or raw_image or find_renamed
                                or not mobile and (not local_recorded_pdf or html)):
                            raise PreviewUnavailable('preview_type_denied')
                        value=clicked
                        options=dict(show_files=True)
                    elif entry.get('step_image'):
                        value=step_image_path(item)
                        if value is None:raise PreviewUnavailable('reference_expired')
                        options=dict(shown=True,show_files=True)
                    else:
                        projection=extract_artifacts(item);paths=projection['paths']
                        if entry['index']>=len(paths):raise PreviewUnavailable('reference_expired')
                        value=paths[entry['index']]
                        options=dict(shown=value in projection['shown_paths'],
                                     show_files=value in projection.get('show_files_paths',()))
                    recorded_pdf=(not mobile and not entry.get('step_image') and options['show_files']
                                  and Path(value).suffix.lower() in PDF_FILES
                                  and (bool(clicked) or recorded_show_files_pdf_call(stream,item,entry['offset'],entry.get('result_id'))))
                    if recorded_pdf:
                        if not local_recorded_pdf or thumbnail or html:
                            raise PreviewUnavailable('preview_type_denied')
                        options=dict(show_files=True,document_media=True) if clicked else recorded_pdf_options(stream)
                    document_cwd=workspace(stream)
                    path=self.policy(value,document_cwd,mobile=mobile,**options)
                    if str(path)!=entry['key'][-1]:raise PreviewUnavailable('reference_expired')
                    if html and path.suffix.lower()!='.html':raise PreviewUnavailable('preview_type_denied')
                    if path.suffix.lower()=='.xlsx':
                        if not options.get('show_files') or thumbnail or mesh or entry.get('step_image'):
                            raise PreviewUnavailable('preview_type_denied')
                        if not mobile and not clicked and (not local_recorded_pdf or not recorded_show_files_pdf_call(stream,item,entry['offset'])):
                            raise PreviewUnavailable('reference_expired')
                        result=self.read_workbook(path)
                    elif recorded_pdf:
                        moved=entry.get('moved')
                        if find_renamed and path.suffix.lower()=='.pdf':
                            contents=self.shown_pdfs.get(pdf_pin_key(entry['key']))
                            state,moved=self.find_renamed_pdf(path,document_cwd,contents)
                        elif moved:self.check_renamed_pdf(path,document_cwd,*moved)
                        target=moved[0] if moved else path
                        if reveal:
                            with open_file(target):pass
                    elif path.suffix.lower() in READER_FILES or (mobile and path.suffix.lower() in PDF_FILES):
                        if raw_image:raise PreviewUnavailable('preview_type_denied')
                        result=self.read_visual(path,entry,mobile,thumbnail,mesh)
                    elif html and reveal:
                        with open_file(path):pass
                    else:result=self.read_file(path,thumbnail=thumbnail,mobile=mobile,html=html,raw_image=raw_image)
                # Revalidate both the source record and file descriptor identity
                # before publishing; append-only transcript growth is allowed.
                if record_at(stream,entry['offset'])[1]!=entry['digest']:raise PreviewUnavailable('reference_expired')
                if markdown:
                    if original.resolve(strict=True)!=path:raise PreviewUnavailable('reference_expired')
                elif attachment:
                    if stored_attachment(path,cwd)!=attachment:raise PreviewUnavailable('reference_expired')
                elif not entry.get('input_image') and self.policy(value,workspace(stream),mobile=mobile,**options)!=path:raise PreviewUnavailable('reference_expired')
                stream.assert_identity()
            if raw_image:
                if recorded_pdf or html or not isinstance(result,bytes):raise PreviewUnavailable('preview_type_denied')
                if with_image_path:
                    if entry.get('input_image'):raise PreviewUnavailable('preview_type_denied')
                    return path,result,PhoneDocumentOrigin(entry['row'], entry['inode'], entry['offset'], entry['digest'])
                return result
            if find_renamed:
                if not recorded_pdf:raise PreviewUnavailable('preview_type_denied')
                return dict(self.renamed_reference(entry,moved) if moved else {},state=state,contents=contents or '')
            if reveal:return target if recorded_pdf else path
            if recorded_pdf:
                origin=RecordedDesktopPdfOrigin(entry['row'],entry['inode'],entry['offset'],entry['digest'])
                result=self.grant_media(target,origin=origin,include_path=True)
                signature=self.media_context(result['media']).signature
                if moved:
                    if signature!=moved[1]:raise PreviewUnavailable('preview_changed')
                    return dict(result,pdf_contents=moved[2])
                if clicked or signature[2]>PDF_SEARCH_BYTES:return result
                contents=self.read_pdf_contents(target,signature)
                if path.suffix.lower()=='.pdf':self.shown_pdfs.remember(pdf_pin_key(entry['key']),contents)
                return dict(result,pdf_contents=contents)
            if mesh is not None:
                if not isinstance(result,bytes):raise PreviewUnavailable('preview_type_denied')
                return result
            if html:return result
            if not thumbnail and not entry.get('input_image'):
                # A standalone media line also uses a Markdown reference. Echo
                # only the exact absolute path already present in the record,
                # never the expanded home directory or a symlink destination.
                expose_path=result['kind']=='image' or (not mobile and result['kind']=='video')
                if expose_path and not attachment and (not markdown or markdown==str(path)):
                    return dict(result,document_path=str(path))
                origin=(PhoneDocumentOrigin(entry['row'],entry['inode'],entry['offset'],entry['digest'])
                        if mobile and result['kind']=='text' and path.suffix.lower() in MARKDOWN_EXT else None)
                return self.document_preview(path,result,origin=origin)
            return result
        except (HistoryUnavailable,OSError,ValueError,KeyError,TypeError) as exc:
            if isinstance(exc,PreviewUnavailable):raise
            raise PreviewUnavailable('reference_expired') from None

    def read_pdf_contents(self,path,signature):
        """Read a PDF once, and again only when its file changed."""
        with self.lock:known=self.pdf_reads.get(path)
        if known and known[0]==signature:return known[1]
        contents,seen=pdf_contents(path)
        if seen!=signature:raise PreviewUnavailable('preview_changed')
        with self.lock:
            self.pdf_reads[path]=(signature,contents);self.pdf_reads.move_to_end(path)
            while len(self.pdf_reads)>256:self.pdf_reads.popitem(last=False)
        return contents

    def find_renamed_pdf(self,path,cwd,contents):
        """The one PDF with these contents directly in the folder of a recorded PDF that is gone."""
        self.assert_missing(path)
        if contents is None:return 'unknown',None
        names=[];size=0
        with open_directory(path.parent) as folder,os.scandir(folder) as items:
            for count,item in enumerate(items):
                if count>=PDF_SEARCH_NAMES:return 'limit',None
                if not item.name.lower().endswith('.pdf') or not item.is_file(follow_symlinks=False):continue
                names.append(item.name);size+=item.stat(follow_symlinks=False).st_size
                if len(names)>PDF_SEARCH_FILES or size>PDF_SEARCH_BYTES:return 'limit',None
        found=[]
        for name in names:
            try:
                target=self.policy(str(path.parent/name),cwd,document_media=True)
                digest,signature=pdf_contents(target)
            except PreviewUnavailable:continue
            if digest==contents:found.append((target,signature,digest))
        self.assert_missing(path)
        if len(found)!=1:return 'several' if found else 'none',None
        return 'found',found[0]

    def assert_missing(self,path):
        try:path.lstat()
        except FileNotFoundError:return
        raise PreviewUnavailable('preview_changed')

    def check_renamed_pdf(self,path,cwd,target,signature,_contents):
        """The recorded PDF is still gone, and the found one is still the file that was read."""
        self.assert_missing(path)
        if self.policy(str(target),cwd,document_media=True)!=target:raise PreviewUnavailable('preview_changed')
        with open_file(target) as (_,info):
            if media_signature(info)!=signature:raise PreviewUnavailable('preview_changed')

    def renamed_reference(self,entry,moved):
        """A link to the found file that still depends on the same record."""
        target,signature,_=moved
        key=('renamed-pdf',str(target),signature,*entry['key'])
        ref=secrets.token_urlsafe(24)
        with self.lock:
            self.by_key[key]=ref
            self.refs[ref]=dict(entry,key=key,moved=moved)
            self.prune()
        return dict(ref=ref,label=target.name[:160],**location_of(target))

    def read_visual(self,path,entry,mobile,thumbnail,mesh):
        suffix=path.suffix.lower()
        if suffix in MESH_EXT:
            if thumbnail or (mobile and (mesh is not None or entry.get('markdown_image'))):
                raise PreviewUnavailable('preview_type_denied')
            with open_file(path) as (fd,info):
                if suffix in {'.step','.stp'}:raise PreviewUnavailable('mesh_step')
                if info.st_size>(4*1024*1024 if mobile else MAX_MESH):raise PreviewUnavailable('preview_too_large')
                signature=media_signature(info)
                version=hashlib.sha256(str(signature).encode()).hexdigest()
                if mesh is None and not mobile:
                    return dict(kind='mesh',format=suffix[1:],mesh_version=version,
                                label=path.name[:160],document_path=str(path))
                if not mobile and version!=mesh:raise PreviewUnavailable('preview_changed')
                with os.fdopen(fd,'rb',closefd=False) as stream:
                    data=stream.read(info.st_size)
                if len(data)!=info.st_size or media_signature(os.fstat(fd))!=signature:
                    raise PreviewUnavailable('preview_changed')
                if mobile:
                    return dict(kind='mesh',format=suffix[1:],mesh_version=version,
                                label=path.name[:160],document_path=str(path),data=base64.b64encode(data).decode('ascii'))
                return data
        if mesh is not None:raise PreviewUnavailable('preview_type_denied')
        if thumbnail:raise PreviewUnavailable('preview_type_denied')
        origin=PhoneDocumentOrigin(entry['row'],entry['inode'],entry['offset'],entry['digest']) if mobile else None
        recorded=entry.get('markdown_image')
        return self.grant_media(path,origin=origin,include_path=mobile and not entry.get('attachment')
                                and (not recorded or recorded==str(path)))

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

    def read_file(self,path,*,thumbnail=False,mobile=False,image_digest=None,html=False,raw_image=False):
        is_image=image_digest is not None or path.suffix.lower() in IMAGE_EXT
        if raw_image and not is_image:raise PreviewUnavailable('preview_type_denied')
        maximum=MAX_IMAGE_INPUT if is_image else MAX_HTML if html else MAX_TEXT*4
        too_large='preview_too_large' if is_image or html else 'preview_text_too_large'
        with open_file(path) as (fd,info):
            if info.st_size>maximum:raise PreviewUnavailable(too_large)
            data=os.read(fd,maximum+1)
            if len(data)>maximum:raise PreviewUnavailable(too_large)
            if image_digest is not None and hashlib.sha256(data).hexdigest()!=image_digest:raise PreviewUnavailable('preview_changed')
            if raw_image:result=data
            elif is_image:result=self.raster(data,thumbnail=thumbnail,mobile=mobile)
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
        if raw_image:return result
        return dict(result,label=path.name[:160],notice='Current file · may differ from the recorded edit')

    def animation(self,image,mobile,count,*,image_version=None):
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
        result=dict(kind='image',mime='image/png',data=base64.b64encode(output.getvalue()).decode('ascii'),
                    width=frames[0].width,height=frames[0].height,orig_width=width,orig_height=height,
                    animated=True,frames=count)
        if image_version:result['image_version']=image_version
        return result

    def raster(self,data,*,thumbnail=False,mobile=False):
        with _RASTER_SLOT:
            return self._raster(data,thumbnail,mobile)

    def _raster(self,data,thumbnail,mobile):
        try:
            count=gif_frame_count(data,self.max_pixels) if data[:6] in (b'GIF87a',b'GIF89a') else 0
            version=None if thumbnail else hashlib.sha256(data).hexdigest()
            with warnings.catch_warnings():
                warnings.simplefilter('error',Image.DecompressionBombWarning)
                if not thumbnail and data[:6] in (b'GIF87a',b'GIF89a') and count>1:
                    with Image.open(io.BytesIO(data)) as image:
                        return self.animation(image,mobile,count,image_version=version)
                oriented,orig_w,orig_h=_open_oriented_image(data,self.max_pixels,thumbnail=thumbnail)
                png,pw,ph=_encode_png_bounded(
                    oriented,
                    MOBILE_IMAGE_BYTES if mobile else MAX_IMAGE,
                    MOBILE_IMAGE_PIXELS if mobile else MAX_IMAGE_PIXELS,
                    force_rgba=True,
                )
            width,height=(pw,ph) if (mobile or not thumbnail) else (orig_w,orig_h)
            result=dict(kind='image',mime='image/png',data=base64.b64encode(png).decode('ascii'),
                        width=width,height=height,orig_width=orig_w,orig_height=orig_h)
            if version:result['image_version']=version
            return result
        except PreviewUnavailable:
            raise
        except (EOFError,OSError,ValueError,struct.error,OverflowError,Image.DecompressionBombError,Image.DecompressionBombWarning):
            raise PreviewUnavailable('preview_type_denied') from None


def _open_oriented_image(data, max_pixels, *, thumbnail=False):
    """Open, bound-check, load frame 0, and EXIF-transpose any supported raster format."""
    with Image.open(io.BytesIO(data)) as image:
        if image.format not in RASTER_FORMATS:
            raise PreviewUnavailable('preview_type_denied')
        w, h = image.size
        if max(w, h) > MAX_INPUT_SIDE or w * h > max_pixels:
            raise PreviewUnavailable('preview_too_large')
        image.seek(0)
        orig_w, orig_h = w, h
        if thumbnail:
            try:
                if image.getexif().get(274) in (5, 6, 7, 8):
                    orig_w, orig_h = orig_h, orig_w
            except Exception:
                pass
            image.draft(None, (320, 200))
            image.thumbnail((320, 200), Image.Resampling.LANCZOS)
        image.load()
        oriented = ImageOps.exif_transpose(image)
        if oriented is None or oriented is image:
            oriented = image.copy()
        if not thumbnail:
            orig_w, orig_h = oriented.size
        return oriented, orig_w, orig_h


def _encode_png_bounded(image, byte_limit, pixel_limit, *, force_rgba=False):
    """Resize and encode PNG within byte/pixel budgets, preserving transparency."""
    if force_rgba or image.mode in ('RGBA', 'P') or 'transparency' in image.info:
        target_mode = 'RGBA'
    else:
        target_mode = 'RGB'
    pixels = resize_to_pixels(image.convert(target_mode) if image.mode != target_mode else image, pixel_limit)
    if pixels is not image:
        image.close()
    pixels.info.clear()
    output = io.BytesIO()
    pixels.save(output, format='PNG')
    if output.tell() > byte_limit:
        pixels = resize_to_pixels(pixels, byte_limit // 5)
        output = io.BytesIO()
        pixels.save(output, format='PNG')
    if output.tell() > byte_limit:
        raise PreviewUnavailable('preview_too_large')
    size = pixels.size
    pixels.close()
    return output.getvalue(), size[0], size[1]


def crop_image_region(data, *, expected_version, box=None, max_pixels=MAX_INPUT_PIXELS, mobile=False):
    """Verify raw image bytes against SHA-256 and optionally crop normalized [0..10000] box."""
    if not isinstance(data, (bytes, bytearray)):
        raise PreviewUnavailable('preview_unavailable')
    digest = hashlib.sha256(data).hexdigest()
    if not isinstance(expected_version, str) or digest != expected_version:
        raise PreviewUnavailable('preview_changed')
    if box is None:
        return {}
    if (not isinstance(box, (list, tuple)) or len(box) != 4
            or any(type(v) is not int or not 0 <= v <= 10000 for v in box)
            or box[0] >= box[2] or box[1] >= box[3]):
        raise PreviewUnavailable('invalid_query')
    with _RASTER_SLOT:
        try:
            if data[:6] in (b'GIF87a', b'GIF89a') and gif_frame_count(data, max_pixels) > 1:
                raise PreviewUnavailable('image_animated')
            with warnings.catch_warnings():
                warnings.simplefilter('error', Image.DecompressionBombWarning)
                oriented, orig_w, orig_h = _open_oriented_image(data, max_pixels)
                px0 = min(orig_w - 1, max(0, round(box[0] * orig_w / 10000)))
                py0 = min(orig_h - 1, max(0, round(box[1] * orig_h / 10000)))
                px1 = max(px0 + 1, min(orig_w, round(box[2] * orig_w / 10000)))
                py1 = max(py0 + 1, min(orig_h, round(box[3] * orig_h / 10000)))
                cropped = oriented.crop((px0, py0, px1, py1))
                oriented.close()
                png, cw, ch = _encode_png_bounded(
                    cropped,
                    MOBILE_IMAGE_BYTES if mobile else MAX_IMAGE,
                    MOBILE_IMAGE_PIXELS if mobile else MAX_IMAGE_PIXELS,
                )
        except PreviewUnavailable:
            raise
        except (EOFError, OSError, ValueError, struct.error, OverflowError,
                Image.DecompressionBombError, Image.DecompressionBombWarning):
            raise PreviewUnavailable('preview_type_denied') from None
    return dict(kind='image-crop', mime='image/png', data=base64.b64encode(png).decode('ascii'),
                crop_width=cw, crop_height=ch, pixels=[px0, py0, px1, py1],
                orig_width=orig_w, orig_height=orig_h, image_version=digest)
