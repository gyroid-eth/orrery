"""Opt-in pane terminal: finite snapshots and confirmed input.

Importing observes nothing. Existing cockpit manager/boundary supply targets;
no registration DB, launch binding, provider identity or fallback transport.
"""
from __future__ import annotations
import asyncio
import contextlib
import errno
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import sys
import threading
import time
import unicodedata
from urllib.parse import unquote

from question_screen import dsh_approval_candidate, question_candidate, valid_choice
from terminal_display import clean_terminal_text, mask_terminal_text, terminal_display

CONTRACT='orrery-mobile-pane-v1'
RECEIPT_HEADER='X-ORRERY-Mobile-Receipt'
RECEIPT_OPERATIONS=frozenset({'commit','cancel','status'})
QUEUE_REFUSALS=frozenset({'editor-not-empty','editor-not-ready','editor-changed','editor-shell-mode',
    'input-not-found','input_target_changed','input_busy','input_unavailable','pane-locked','pane-changed',
    'antigravity-mcp-preparing','paste-unavailable','terminal-unavailable','terminal-timed-out'})
# Leave half a second for the response on the relay's seven-second connection.
COMMIT_TIMEOUT=6.5
APPROVAL_KINDS = ('permission', 'command', 'mcp')
MAX_TEXT_BYTES=4096
KEYS={'up':'Up','down':'Down','left':'Left','right':'Right','enter':'Enter','esc':'Escape',
      'tab':'Tab','backspace':'BSpace','ctrl-c':'C-c','pageup':'PPage','pagedown':'NPage'}
# A remote viewer's wheel: what it becomes depends on the pane's live modes.
WHEEL_KEYS=('wheelup','wheeldown')
WHEEL_STEPS=3
KEY_BURST_LIMIT=60
KEY_BURST_SECONDS=5
KEY_ERRORS=frozenset({'input_key_invalid','input_key_rate_limited','input_command_mismatch','input_busy','input_disabled',
    'input_choice_unavailable','input_target_changed','input_epoch_changed'})
MAX_JSON_BYTES=16384
MAX_CAPTURE_BYTES=65536
# 200 rows x 220 CJK columns x 3 bytes = 132 KiB; leave room for ANSI and
# wider panes. A paging snapshot keeps this much; older captured lines drop.
MAX_PREVIEW_CAPTURE_BYTES=262144
# tmux's default 2000 history rows at 800 CJK columns is about 4.8 MiB.
# Read the full pane once at this bound, then keep only 256 KiB above.
MAX_SNAPSHOT_CAPTURE_BYTES=16*1024*1024
MAX_PREVIEW_BYTES=16384
MAX_PREVIEW_LINES=200
PREVIEW_LIMIT=re.compile(r'([0-9]{1,5})/([0-9]{1,5})\Z')
SNAPSHOT=re.compile(r'[a-f0-9]{32}\Z')
NAME=re.compile(r'[A-Za-z][A-Za-z0-9_-]{0,95}\Z')
REVISION=re.compile(r'[a-f0-9]{64}\Z')
MAIL_INSTANCE_ID=re.compile(r'(?:[0-9a-f]{32}|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})')
EPOCH=re.compile(r'[a-f0-9]{32}\Z')

def _integer(value,minimum=1):return type(value) is int and value>=minimum
class InputRefused(ValueError):pass

def _matches(pattern,value):return isinstance(value,str) and pattern.fullmatch(value) is not None

def valid_key(value):
    return isinstance(value,str) and (value in KEYS or value in WHEEL_KEYS or
        len(value)==1 and unicodedata.category(value) not in {'Cc','Cf','Cs','Zl','Zp'})

async def wheel_command(bridge,pane_id,key):
    """Send wheel reports only while the pane has mouse tracking enabled."""
    result=await bridge.send_command(['display-message','-p','-t',pane_id,
        '#{mouse_any_flag}\t#{mouse_sgr_flag}\t#{pane_width}\t#{pane_height}'],
        wait=True,timeout=3)
    if result is None or not result.ok or not result.lines:return None
    fields=result.lines[0].split('\t')
    if len(fields)!=4 or fields[0]!='1' or not fields[2].isdigit() or not fields[3].isdigit():return None
    _,sgr,width,height=fields
    button=64 if key=='wheelup' else 65
    x,y=max(1,int(width)//2),max(1,int(height)//2)
    report=(f'\x1b[<{button};{x};{y}M'.encode('ascii') if sgr=='1' else
            b'\x1b[M'+bytes((32+button,32+min(x,95),32+min(y,95))))
    return ['send-keys','-t',pane_id,'-H']+[f'{byte:02x}' for byte in report*WHEEL_STEPS]

def encode_json(value):
    try:data=json.dumps(value,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode('utf-8')
    except (TypeError,ValueError,UnicodeError):raise InputRefused('input_json_invalid') from None
    if len(data)>MAX_JSON_BYTES:raise InputRefused('input_json_too_large')
    return data

def _approval_preview(approval, envelope):
    title = approval.get('title')
    full_reason = approval.get('reason') or ''
    reason = full_reason[:4096]
    legacy_permission = approval['kind'] == 'permission' and approval.get('harness') not in ('hermes', 'dsh')
    visible_reason = reason if legacy_permission else terminal_display(reason)
    if not legacy_permission and '\n' in reason:
        # A terminal wrap can split a key or its value. Never expose the unmasked tail.
        joined = (reason.replace('\n', ' '), reason.replace('\n', ''))
        if visible_reason != reason or any(terminal_display(text) != text for text in joined):
            visible_reason = ''
    message = 'Approval needs terminal review — the command is too long to review here'
    incomplete = 'Approval needs terminal review — the complete request cannot be shown here'
    if approval['state'] == 'ready':
        body = approval['body']
        choices = approval['choices']
        # These prompts may contain credentials in the request or an option.
        # Require the same text the Reader can show before enabling a choice.
        display = [body, *(choice['label'] for choice in choices)]
        exact = legacy_permission or (
            visible_reason == reason == full_reason and all(terminal_display(text) == text for text in display))
        if not exact:
            message = incomplete
        elif len(body.encode('utf-8')) <= 8192 and all(len(choice['label']) <= 400 for choice in choices):
            # Phone IDs are positions among visible choices. A hidden focus has
            # no button; use the default for display only, never for navigation.
            positions = {item['id']: i for i, item in enumerate(choices, 1)}
            default = positions[approval['default']]
            ready = dict(state='ready', title=title, body=body, reason=reason, token=approval['token'],
                         choices=[dict(item, id=i) for i, item in enumerate(choices, 1)],
                         selected=positions.get(approval['selected'], default), default=default)
            try:
                encode_json(dict(envelope, approval=ready))
            except InputRefused:
                message = incomplete
            else:
                return ready

    terminal = dict(state='terminal', title=title, body='', reason=visible_reason,
                    message=(approval.get('message') or message)[:512])
    try:
        encode_json(dict(envelope, approval=terminal))
    except InputRefused as exc:
        if str(exc) != 'input_json_too_large':
            raise
        terminal['reason'] = ''
        room = MAX_JSON_BYTES - len(encode_json(dict(envelope, approval=terminal)))
        ellipsis = '…'
        # A JSON character can take up to six bytes when it is escaped.
        limit = (room - len(ellipsis.encode('utf-8'))) // 6
        if limit > 0:
            terminal['reason'] = visible_reason[:limit] + ellipsis
    return terminal

def revision(value):
    """64 hex digits: who the target is (32), then all of its present state (32).

    Sends compare the whole value. A sticker waits for its answer, so it compares
    the first half: the same process keeps it when its window is resized, the
    bridge reconnects or the cockpit restarts."""
    who={k:v for k,v in value.items() if k not in ('height','width','incarnation')}
    for key in ('pane_birth','server_birth'):
        # The last number on Linux is the inode of /proc/<pid>, not a birth.
        if key in who:who[key]=re.sub(r'^(linux:.*):[0-9]+$',r'\1',who[key])
    return ''.join(hashlib.sha256(encode_json(part)).hexdigest()[:32] for part in (who,value))

def terminal_text(lines, *, max_lines=40, max_bytes=6144):
    if not isinstance(lines,list) or not all(isinstance(x,str) for x in lines):raise InputRefused('preview_unavailable')
    text='\n'.join(lines[-max_lines:]);original=text
    text=clean_terminal_text(text).replace('\t','')
    removed=text!=original
    text=mask_terminal_text(text)
    raw=text.encode('utf-8');shortened=len(lines)>max_lines or len(raw)>max_bytes
    if len(raw)>max_bytes:text=raw[-max_bytes:].decode('utf-8','ignore')
    return text,shortened,removed

def snapshot_lines(lines, *, limit=MAX_PREVIEW_CAPTURE_BYTES):
    """One stable copy of a pane: newest bytes that fit, display-ready lines."""
    if not isinstance(lines,list) or not all(isinstance(x,str) for x in lines):
        raise InputRefused('preview_unavailable')
    if not lines:return [],False,False
    total=0;start=len(lines)
    while start>0:
        add=len(lines[start-1].encode('utf-8'))+1
        if total+add>limit:break
        total+=add;start-=1
    if start==len(lines):start=len(lines)-1
    kept=list(lines[start:]);clipped=start>0
    if kept and len(kept[0].encode('utf-8'))>limit:
        kept=[kept[0].encode('utf-8')[-limit:].decode('utf-8','ignore')];clipped=True
    original='\n'.join(kept)
    text=clean_terminal_text(original).replace('\t','')
    removed=text!=original
    text=mask_terminal_text(text)
    return (text.split('\n') if kept else []),clipped,removed

def validate_text(value, *, allow_newline=False):
    if not isinstance(value,str) or not value or not value.strip():
        raise InputRefused('input_text_invalid')
    try: raw=value.encode('utf-8',errors='strict')
    except UnicodeError: raise InputRefused('input_text_invalid') from None
    forbidden='\u2028\u2029\u061c\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069'
    if len(raw)>MAX_TEXT_BYTES:
        raise InputRefused('input_text_invalid')
    for c in value:
        if c == '\n' and allow_newline:
            continue
        if unicodedata.category(c) in {'Cc','Cs'} or c in forbidden:
            raise InputRefused('input_text_invalid')
    return raw

@contextlib.asynccontextmanager
async def _held_admission(admission,deadline):
    """A cancelled validator can finish reading, but can never dispatch later.

    One worker owns its synchronous proof context. Its lock stays owned until
    the event-loop caller signals release in finally, including cancellation.
    Do not time out that ownership independently of the actual write interval.
    """
    precheck = getattr(admission, 'before_admission', None)
    if precheck is not None:
        await precheck(deadline)
    loop=asyncio.get_running_loop(); ready=loop.create_future(); release=threading.Event()
    def publish(value=None,error=None):
        if ready.done(): return
        if release.is_set(): ready.cancel()
        elif error is not None: ready.set_exception(error)
        else: ready.set_result(value)
    def worker():
        try:
            with admission(deadline) as proof:
                loop.call_soon_threadsafe(publish,proof)
                release.wait()
        except Exception as error:
            loop.call_soon_threadsafe(publish,None,error)
            raise
    work=loop.run_in_executor(None,worker)
    cancelled=False
    try:
        proof=await asyncio.shield(ready)
        yield proof
    finally:
        release.set()
        while not work.done():
            try: await asyncio.shield(work)
            except asyncio.CancelledError: cancelled=True
        # Retrieve both exceptions even when the request disappeared while the
        # worker was acquiring its bounded lock. No detached write continuation.
        if ready.done() and not ready.cancelled(): ready.exception()
        if not work.cancelled(): work.result()
        if cancelled: raise asyncio.CancelledError

@contextlib.asynccontextmanager
async def _deadline(deadline):
    # Use the monotonic deadline shared with the admission worker.
    task=asyncio.current_task()
    timer=asyncio.get_running_loop().call_later(max(0,deadline-time.monotonic()),task.cancel)
    try: yield
    finally: timer.cancel()


async def _unsafe_enter(bridge,pane_id):
    import pane_submission as submission
    screen,revision=await bridge._approval_command_locked(
        submission.screen_command(pane_id),limit=262144,observe_pane=pane_id)
    plain=[submission.SGR.sub('',line) for line in screen]
    sensitive=submission.SENSITIVE_SLASH_COMMANDS
    if not any((option:=re.match(r'^(?:\s*[›❯>»║]\s+|\s{2,})(/\w+)(?=\s|$)',line))
               and option[1].casefold() in sensitive for line in plain):
        return False
    meta=await bridge._approval_command_locked(submission.metadata_command(pane_id))
    if len(meta)!=1:
        return True
    view=submission.frame(meta[0],screen,pane_id)
    if view and view.selected_command:
        return (view.selected_command.casefold() in sensitive
                and (revision!=bridge._approval_generation(pane_id)
                     or not view.draft or view.draft.strip()!=view.selected_command))
    # An unstyled or clipped menu may not have a provable selection.
    cursor=int(meta[0].split('\t')[4])
    match=re.match(r'^\s*[›❯>»]\s*(/\w*)(?=\s|$)',plain[cursor]) if 0<=cursor<len(plain) else None
    return bool(match and any(cmd.startswith(match[1].casefold()) and cmd!=match[1].casefold()
                              for cmd in sensitive))


async def confirmed_key(bridge,pane_id,key,*,admission,valid,claim,deadline=None):
    """Send a named key or one literal character after pane admission."""
    from control_server import make_tmux_command
    if not valid_key(key):return 'refused'
    name=KEYS.get(key)
    started=False;deadline=time.monotonic()+5 if deadline is None else deadline
    try:
        if not isinstance(pane_id,str) or not re.fullmatch(r'%[0-9]+',pane_id):return 'refused'
        if deadline<=time.monotonic() or deadline>time.monotonic()+5.01 or not valid():return 'refused'
        if key in WHEEL_KEYS:
            command=await wheel_command(bridge,pane_id,key)
            if command is None:return 'refused'
        else:
            command=['send-keys','-t',pane_id]
            command += [name] if name else ['-l','--',key]
        incarnation=bridge._incarnation
        async with _deadline(deadline):
            async with bridge._write_lock:
                if not valid() or bridge.master_fd is None or bridge._closed:return 'refused'
                async with _held_admission(admission,deadline) as proof:
                    if key=='enter' and await _unsafe_enter(bridge,pane_id):
                        return 'command-mismatch'
                    if (not valid() or time.monotonic()>=deadline or bridge._closed
                            or bridge.master_fd is None or bridge._incarnation!=incarnation
                            or proof['session']!=bridge.config.session
                            or proof['pane_id']!=pane_id or proof['incarnation']!=incarnation
                            or not claim()):return 'refused'
                    future=asyncio.get_running_loop().create_future()
                    bridge._pending_blocks.append(future)
                    started=True
                    await bridge._write_master((make_tmux_command(command)+'\n').encode('utf-8'))
            result=await asyncio.wait_for(future,3)
            return 'accepted' if result.ok else 'unknown'
    except (Exception,asyncio.CancelledError):
        if started:
            bridge._abort_mobile_stream()
            return 'unknown'
        return 'refused'

def decode_json(data, *, max_bytes=MAX_JSON_BYTES):
    if not isinstance(data,bytes) or len(data)>max_bytes:
        raise InputRefused('input_json_invalid')
    def pairs(items):
        value={}
        for key,item in items:
            if key in value: raise InputRefused('input_json_invalid')
            value[key]=item
        return value
    def constant(value): raise InputRefused('input_json_invalid')
    try:
        value=json.loads(data.decode('utf-8'),object_pairs_hook=pairs,parse_constant=constant)
    except (ValueError,UnicodeError,RecursionError):
        raise InputRefused('input_json_invalid') from None
    if not isinstance(value,dict): raise InputRefused('input_json_invalid')
    return value

class OSObserver:
    """Only process metadata. No argv, environment, transcripts or credentials."""
    def parent_pid(self): return os.getppid()

    def process(self,pid, *, terminal=False, allow_unlinked_agy=False):
        if not _integer(pid): return None
        try:
            if sys.platform == 'darwin':
                return self._darwin(pid, terminal=terminal, allow_unlinked_agy=allow_unlinked_agy)
            if sys.platform.startswith('linux'):
                directory = Path('/proc') / str(pid)
                before = directory.stat()
                text = (directory/'stat').read_text()
                left,right = text.index('('),text.rindex(')')
                fields = text[right+2:].split()
                if fields[0] not in {'R','S','D'}: return None
                boot = Path('/proc/sys/kernel/random/boot_id').read_text().strip()
                if not re.fullmatch(r'[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}',boot): return None
                if int(text[:left].strip()) != pid or not fields[19].isdigit() or int(fields[19]) <= 0: return None
                after = directory.stat()
                if (before.st_dev,before.st_ino,before.st_uid) != (after.st_dev,after.st_ino,after.st_uid): return None
                result = dict(pid=int(text[:left].strip()),ppid=int(fields[1]),uid=after.st_uid,
                              comm=text[left+1:right],birth='linux:'+boot+':'+fields[19]+':'+str(after.st_ino))
                if terminal:
                    result.update(group=int(fields[2]), tty=int(fields[4]) & 0xffffffff,
                                  foreground=int(fields[5]), executable=os.readlink(directory / 'exe'))
                return result
        except (OSError,ValueError,IndexError,UnicodeError,AttributeError): pass
        return None

    @staticmethod
    def _darwin(pid, *, terminal=False, allow_unlinked_agy=False):
        # Public macOS SDK sys/proc_info.h proc_bsdinfo / PROC_PIDTBSDINFO=3;
        # use kernel timeval, not ps lstart's second-resolution display.
        import ctypes as c
        class BSD(c.Structure):
            _fields_ = [(n,c.c_uint32) for n in ('flags','status','xstatus','pid','ppid','uid','gid','ruid','rgid','svuid','svgid','reserved')]+[
                ('comm',c.c_char*16),('name',c.c_char*32)]+[(n,c.c_uint32) for n in ('nfiles','pgid','jobc','tdev','tpgid')]+[
                ('nice',c.c_int32),('sec',c.c_uint64),('usec',c.c_uint64)]
        # Fail closed on another ABI instead of reading a shifted timestamp.
        if c.sizeof(BSD) != 136 or BSD.sec.offset != 120 or BSD.usec.offset != 128: return None
        system = c.CDLL('/usr/lib/libSystem.B.dylib',use_errno=True)
        sysctl = system.sysctlbyname
        sysctl.argtypes = [c.c_char_p,c.c_void_p,c.POINTER(c.c_size_t),c.c_void_p,c.c_size_t]
        sysctl.restype = c.c_int
        boot = c.create_string_buffer(64); boot_size = c.c_size_t(c.sizeof(boot))
        if sysctl(b'kern.bootsessionuuid',boot,c.byref(boot_size),None,0) != 0: return None
        if boot_size.value != 37 or boot.raw[36:37] != b'\0': return None
        boot_id = boot.raw[:36].decode('ascii')
        if not re.fullmatch(r'[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}',boot_id): return None
        library = c.CDLL('/usr/lib/libproc.dylib',use_errno=True)
        fn = library.proc_pidinfo
        fn.argtypes = [c.c_int,c.c_int,c.c_uint64,c.c_void_p,c.c_int]; fn.restype = c.c_int
        info = BSD()
        if fn(pid,3,0,c.byref(info),c.sizeof(info)) != c.sizeof(info) or info.status not in {2,3}: return None
        if info.pid != pid or info.ppid == 0 or info.sec == 0 or info.usec >= 1000000: return None
        result = dict(pid=info.pid,ppid=info.ppid,uid=info.uid,comm=bytes(info.comm).decode(),
                      birth='darwin:'+boot_id+':'+str(info.sec)+':'+str(info.usec))
        if terminal:
            path = c.create_string_buffer(4096)
            proc_pidpath = library.proc_pidpath
            proc_pidpath.argtypes = [c.c_int, c.c_void_p, c.c_uint32]
            proc_pidpath.restype = c.c_int
            c.set_errno(0)
            if proc_pidpath(pid, path, c.sizeof(path)) > 0:
                executable = os.fsdecode(path.value)
            elif (allow_unlinked_agy and c.get_errno() == errno.ENOENT
                    and bytes(info.comm) == b'agy' and bytes(info.name) in {b'', b'agy'}):
                # Unlinked agy binaries (e.g. during an in-place update) fail
                # vn_getpath with ENOENT; expose empty executable only when
                # opted in for agy steer and kernel proc_bsdinfo names match.
                executable = ''
            else:
                return None
            result.update(group=info.pgid, tty=info.tdev, foreground=info.tpgid,
                          executable=executable)
        return result

class PaneResolver:
    """Legacy shared-helper admission plus kernel birth."""
    def __init__(self,boundary,observer=None):
        self.boundary=boundary;self.observer=OSObserver() if observer is None else observer

    def read(self,bridge,pane_id,deadline,*,single_pane=False):
        boundary=self.boundary;shared=boundary.shared;transport=boundary.transport
        if (shared is None or transport is None or shared.get('CONTRACT')!='orrery-tmux-target-v1'
                or bridge._closed or bridge.master_fd is None):raise InputRefused('input_helper_unavailable')
        start_incarnation=bridge._incarnation
        before=shared['validate_socket'](transport.path)
        selector={'session':bridge.config.session} if single_pane else {'pane':pane_id}
        proof=shared['legacy_admission'](transport,boundary.home,
            **selector,operation='input',deadline=deadline)
        shared['check_pinned_transport'](boundary.pin,proof)
        rows=proof.get('panes',[])
        if (proof.get('allowed') is not True or len(rows)!=1 or rows[0].get('pane_id')!=pane_id
                or rows[0].get('session')!=bridge.config.session):raise InputRefused('input_target_unavailable')
        row=rows[0]
        info=bridge.panes.get(pane_id)
        if (info is None or info.session_id!=row['session_id'] or not _integer(info.height)
                or info.height>10000):raise InputRefused('input_target_changed')
        def process(pid):
            if not _integer(pid):raise InputRefused('input_process_unavailable')
            value=self.observer.process(pid)
            if (not isinstance(value,dict) or value.get('pid')!=pid or value.get('uid')!=os.getuid()
                    or not isinstance(value.get('birth'),str) or not 1<=len(value['birth'])<=256):
                raise InputRefused('input_process_unavailable')
            return value
        server=process(proof['server_pid']);pane=process(row['pid'])
        after=shared['legacy_admission'](transport,boundary.home,
            **selector,operation='input',deadline=deadline)
        if (after!=proof or before!=shared['validate_socket'](transport.path)
                or process(server['pid'])!=server or process(pane['pid'])!=pane
                or bridge._incarnation!=start_incarnation or bridge._closed
                or bridge.master_fd is None or time.monotonic()>=deadline):raise InputRefused('input_target_changed')
        return dict(session=row['session'],session_id=row['session_id'],pane_id=pane_id,
                    pane_pid=pane['pid'],pane_birth=pane['birth'],server_pid=server['pid'],server_birth=server['birth'],
                    uid=os.getuid(),socket_identity=list(before),socket_path=proof['socket_path'],
                    transport=proof['transport'],incarnation=start_incarnation,height=info.height,width=info.width)

    @contextlib.contextmanager
    def admission(self,row,deadline):
        single_pane=row.get('ref') is not None
        proof=(self.read(row['bridge'],row['pane_id'],deadline,single_pane=True)
               if single_pane else self.read(row['bridge'],row['pane_id'],deadline))
        if proof!=row['proof']:raise InputRefused('input_target_changed')
        yield proof


class InputCoordinator:
    """One reader/owner scoped, bounded, memory-only pane/confirmation authority."""
    def __init__(self,resolver,get_bridge,*,enabled=False,clock=time.monotonic,image_workspace=None,
                 approval_for=None, session_controls=None, viewport=None, audit=None,
                 instance_identity=None, verify_instance_target=None, ink_store=None):
        self.ink_store=ink_store
        # viewport(bridge, pane_id, cols, rows, holder) -> alternate screen?
        self.viewport=viewport
        self.resolver=resolver;self.get_bridge=get_bridge;self.enabled=enabled;self.clock=clock
        self.image_workspace=image_workspace
        self.approval_for=approval_for
        self.session_controls=session_controls
        self.audit=audit
        self.instance_identity=instance_identity
        self.verify_instance_target=verify_instance_target
        self.epoch=secrets.token_hex(16);self.choices={};self.intents={};self.busy=set();self.rates={};self.previews=set()

    def _finish(self,row,state,error=None):
        timer=row.pop('timer',None)
        if timer is not None:timer.cancel()
        row.update(state=state,text=None,descriptor=None,finished=self.clock())
        if error:row['error']=error
        row.pop('question',None)

    def _prune(self):
        now=self.clock()
        for key,row in tuple(self.choices.items()):
            if now>=row['expires']:del self.choices[key]
        for key,row in tuple(self.intents.items()):
            if row['state']=='prepared' and now>=row['expires']:self._finish(row,'expired')
            if row['state'] not in {'prepared','pending','dispatching'} and now-row['finished']>=600:del self.intents[key]
        for key,times in tuple(self.rates.items()):
            self.rates[key]=[t for t in times if now-t<60]
            if not self.rates[key]:del self.rates[key]

    def close(self):
        self.enabled=False;self.choices.clear()
        if self.session_controls is not None:self.session_controls.clear()
        for row in self.intents.values():
            row['cancelled']=True
            if row['state']=='prepared':self._finish(row,'cancelled')

    def set_enabled(self,value):
        """Settings turns "Send from phone" on or off without a restart; off
        drops every pending choice and cancels prepared sends, as on shutdown."""
        if type(value) is not bool:raise TypeError('enabled must be a bool')
        if value:self.enabled=True
        else:self.close()

    @staticmethod
    def _public(row):
        value = dict(contract=CONTRACT,epoch=row['epoch'],intent=row['intent'],target=dict(row['target']),
                     state='pending' if row['state']=='dispatching' else row['state'])
        if row.get('mode') == 'steer':
            value['mode'] = 'steer'
        if row.get('error'):
            value['error'] = row['error']
        return value

    def _reply(self,**value):
        result=dict(contract=CONTRACT,epoch=self.epoch,**value);encode_json(result);return result

    async def _choice(self,key,scope):
        row=self.choices.get(key) if _matches(REVISION,key) else None
        if row is None or row['scope']!=scope or self.clock()>=row['expires']:raise InputRefused('input_choice_unavailable')
        bridge=await self._bridge(row)
        if (bridge is not row['bridge'] or bridge._incarnation!=row['incarnation'] or bridge._closed
                or row['pane_id'] not in bridge.panes):raise InputRefused('input_target_changed')
        return row

    async def _bridge(self,row):
        return await self.get_bridge(row['name'])

    @staticmethod
    def _valid_pane(pane_id,info):
        return (info is not None and re.fullmatch(r'%[0-9]+',pane_id) is not None
                and _integer(info.height) and info.height<=10000)

    @classmethod
    def _single_pane_matches(cls,bridge,pane_id,incarnation):
        return (not bridge._closed and bridge.master_fd is not None
                and bridge._incarnation==incarnation and len(bridge.panes)==1
                and cls._valid_pane(pane_id,bridge.panes.get(pane_id)))

    async def _verify_legacy_instance(self,row,*,error='input_target_changed'):
        if row.get('ref') is None:
            return
        if (self.verify_instance_target is None
                or not self._single_pane_matches(row['bridge'],row['pane_id'],row['incarnation'])
                or not await self.verify_instance_target(row['name'],row['ref'])
                or not self._single_pane_matches(row['bridge'],row['pane_id'],row['incarnation'])):
            raise InputRefused(error)

    def _admission(self,descriptor,valid):
        def admit(deadline):
            return self.resolver.admission(descriptor,deadline)
        if descriptor['ref'] is not None:
            async def before_admission(deadline):
                remaining=deadline-time.monotonic()
                if remaining<=0 or not valid():
                    raise InputRefused('input_target_changed')
                try:
                    async with asyncio.timeout(remaining):
                        await self._verify_legacy_instance(descriptor)
                except TimeoutError:
                    raise InputRefused('input_target_changed') from None
                if time.monotonic()>=deadline or not valid():
                    raise InputRefused('input_target_changed')
            admit.before_admission=before_admission
            admit.registration = descriptor['ref']
        return admit

    async def _read(self,row,deadline):
        kwargs={'single_pane':True} if row.get('ref') is not None else {}
        return await asyncio.wait_for(asyncio.to_thread(self.resolver.read,row['bridge'],row['pane_id'],deadline,**kwargs),
                                      max(.001,deadline-time.monotonic()))

    async def request(self,operation,payload, *, expanded_preview=False, preview_lines=None, preview_bytes=None,
                      attachment_label=None, session_capability=False, session_resume_capability=False,
                      managed_send=False, permission_batch=False, exit_after_turn=False, steer_capability=False,
                      viewport_capability=False, instance_identity_capability=False, session_speed_capability=False, ink=None):
        if ink is not None and self.ink_store is None:
            raise InputRefused("input_unavailable")
        fields={'capability':set(),'targets':{'name'},'preview':{'choice'},'prepare':{'choice','revision','text'},
                'commit':{'intent','confirmation'},'cancel':{'intent'},'status':{'intent'},
                'image':{'choice','revision','image'},'file':{'choice','revision','file'},
                'keys':{'choice','revision','key'},'interrupt':{'choice','revision'}}
        if operation == 'queue' and isinstance(payload, dict):
            from pane_submission import QUEUE_MODES, plain_steer_text, composed_steer_text

            action = payload.get('action')
            validate = composed_steer_text if steer_capability == 2 else plain_steer_text
            if action == 'capability':
                fields['queue'] = {'action'}
            elif isinstance(action, str) and action in QUEUE_MODES and validate(payload.get('text')):
                fields['queue'] = {'action', 'choice', 'revision', 'text'}
                if action != 'queue' and steer_capability == 2:
                    if not _matches(EPOCH, payload.get('queueId')):
                        raise InputRefused('input_request_invalid')
                    fields['queue'].add('queueId')
        if operation=='session' and isinstance(payload,dict):
            from mobile_session import valid
            session_request={key:value for key,value in payload.items()
                             if key not in {'contract','owner','reader_epoch','epoch'}}
            if valid(session_request):fields['session']=set(session_request)
        if operation=='prepare' and isinstance(payload,dict) and 'question' in payload:
            fields['prepare'].add('question')
        steer = operation == 'prepare' and isinstance(payload, dict) and 'mode' in payload
        if steer:
            from pane_submission import plain_steer_text, composed_steer_text
            validate = composed_steer_text if steer_capability == 2 else plain_steer_text

            if (not steer_capability or payload['mode'] != 'steer' or 'question' in payload
                    or not validate(payload.get('text'))):
                raise InputRefused('input_request_invalid')
            fields['prepare'].add('mode')
        if operation=='targets' and isinstance(payload,dict) and ('mail_instance_id' in payload or 'mail_agent_id' in payload):
            if not instance_identity_capability:
                raise InputRefused('input_request_invalid')
            fields['targets']|={'mail_instance_id','mail_agent_id'}
            if not _matches(MAIL_INSTANCE_ID,payload.get('mail_instance_id')) or not _integer(payload.get('mail_agent_id')):
                raise InputRefused('input_target_invalid')
        common={'contract','owner','reader_epoch'}|({'epoch'} if operation!='capability' else set())
        required=common|fields[operation] if operation in fields else set()
        optional={'offset','snapshot','lines','bytes','cols','rows'} if operation=='preview' else set()
        if (operation not in fields or not isinstance(payload,dict) or not required<=set(payload)
                or not set(payload)<=required|optional
                or payload.get('contract')!=CONTRACT or not _matches(EPOCH,payload.get('reader_epoch'))):raise InputRefused('input_request_invalid')
        offset=0
        requested_snapshot=None
        paging=operation=='preview' and ('offset' in payload or 'snapshot' in payload)
        if operation=='preview':
            offset=payload.get('offset',0);requested_snapshot=payload.get('snapshot')
            max_lines=payload.get('lines',preview_lines if preview_lines is not None else
                                  (MAX_PREVIEW_LINES if expanded_preview else 40))
            max_bytes=payload.get('bytes',preview_bytes if preview_bytes is not None else
                                  (MAX_PREVIEW_BYTES if expanded_preview else 6144))
            if (type(max_lines) is not int or not 1<=max_lines<=MAX_PREVIEW_LINES
                    or type(max_bytes) is not int or not 4<=max_bytes<=MAX_PREVIEW_BYTES
                    or paging and (type(offset) is not int or not 0<=offset<=1000000
                                   or requested_snapshot is not None
                                   and not _matches(SNAPSHOT,requested_snapshot))):
                raise InputRefused('input_request_invalid')
        sized=operation=='preview' and ('cols' in payload or 'rows' in payload)
        if sized and (self.viewport is None or paging
                      or type(payload.get('cols')) is not int or not 20<=payload['cols']<=500
                      or type(payload.get('rows')) is not int or not 5<=payload['rows']<=200):
            raise InputRefused('input_request_invalid')
        # A viewer that pages scrollback needs two screens per poll, not the
        # whole tail; a wider window must not make each poll heavier.
        if sized:max_lines=min(max_lines,2*payload['rows'])
        owner=payload.get('owner')
        if (not isinstance(owner,str) or not 1<=len(owner)<=254 or not owner.isascii()
                or any(ord(c)<=32 or ord(c)>=127 for c in owner)):raise InputRefused('input_request_invalid')
        self._prune();scope=(owner,payload['reader_epoch'])
        if operation=='capability':
            features={'session_controls':True} if session_capability and self.session_controls is not None else {}
            if features and session_resume_capability:features['session_resume']=True
            if features and session_speed_capability:features['session_speed']=True
            if steer_capability:features['steer']=True
            if viewport_capability and self.viewport is not None:features['viewport']=True
            if instance_identity_capability and self.instance_identity is not None:
                verified_instance=await self.instance_identity()
                if _matches(MAIL_INSTANCE_ID,verified_instance):
                    features['instance_identity']=True
            return self._reply(api=31,enabled=self.enabled,
                supported='legacy-managed-pane',ack='tmux-command-accepted',**features)
        if payload['epoch']!=self.epoch:raise InputRefused('input_epoch_changed')
        if operation=='session':
            if self.session_controls is None:raise InputRefused('input_unavailable')
            return self._reply(**await self.session_controls.request(session_request,scope,managed_send=managed_send,
                                                                    permission_batch=permission_batch,
                                                                    exit_after_turn=exit_after_turn))
        if operation in {'targets','preview','prepare','image','file','keys','interrupt','queue'} and not self.enabled:raise InputRefused('input_disabled')
        if operation == 'queue' and action == 'capability':
            return self._reply(native_queue=True)
        if operation in {'image','file'}:
            import mobile_image
            import mobile_file
            row=await self._choice(payload['choice'],scope)
            await self._verify_legacy_instance(row)
            proof=await self._read(row,time.monotonic()+3)
            if (row['proof'] is None or proof!=row['proof'] or payload['revision']!=revision(proof)):
                raise InputRefused('input_target_changed')
            target=dict(row['target'],revision=revision(proof))
            supported=operation=='file' or mobile_image.available()
            root=(await self.image_workspace(row)) if supported and self.image_workspace else None
            # Resolve the same pane again after the workspace binding read.
            if (not self.enabled or self.choices.get(payload['choice']) is not row or self.clock()>=row['expires']
                    or await self._bridge(row) is not row['bridge'] or await self._read(row,time.monotonic()+3)!=proof):
                raise InputRefused('input_target_changed')
            await self._verify_legacy_instance(row)
            upload=payload[operation]
            if upload is None:return self._reply(target=target,enabled=root is not None)
            if root is None:raise InputRefused(operation+'_workspace_unavailable')
            save=mobile_image.save_image if operation=='image' else mobile_file.save_file
            options={'label':attachment_label} if attachment_label is not None else {}
            try:path=await asyncio.to_thread(save,root,upload,**options)
            except (ValueError,OSError) as error:raise InputRefused(str(error) if isinstance(error,ValueError) else operation+'_save_failed') from None
            return self._reply(target=target,enabled=True,path=path)
        if operation=='targets':
            name=payload['name']
            if not _matches(NAME,name):raise InputRefused('input_target_invalid')
            ref={k:payload[k] for k in ('mail_instance_id','mail_agent_id')} if 'mail_instance_id' in payload else None
            if ref is not None:
                if self.verify_instance_target is None or not await self.verify_instance_target(name,ref):
                    raise InputRefused('input_target_unavailable')
            bridge=await self.get_bridge(name)
            if not self.enabled:raise InputRefused('input_disabled')
            if (bridge is None or bridge._closed or bridge.master_fd is None or bridge.config.session!=name):raise InputRefused('input_target_unavailable')
            strict_legacy=ref is not None
            if strict_legacy and len(bridge.panes)!=1:
                raise InputRefused('input_target_unavailable')
            # Readers sharing a relay scope may still hold the previous catalog.
            # Keep their proofs until the existing lease expires. A repeated
            # catalog can reuse unverified choices without filling the cache.
            self._prune()
            unverified={(row['pane_id'],row['target']['pane_label']):key for key,row in self.choices.items()
                        if row['scope']==scope and row['bridge'] is bridge
                        and row['incarnation']==bridge._incarnation and row['proof'] is None
                        and row['ref']==ref}
            targets=[]
            for pane_id,info in sorted(bridge.panes.items()):
                if not self._valid_pane(pane_id,info):
                    if strict_legacy:raise InputRefused('input_target_unavailable')
                    continue
                label=f'Window {info.window_index} · pane {info.pane_index}'
                # No paths, commands, process metadata or terminal content.
                label,_,_=terminal_text([label]);label=label[:96]
                previous=unverified.get((pane_id,label))
                if not previous and len(self.choices)>=128:continue
                choice=previous or secrets.token_hex(32)
                target={'name':name,'pane_label':label,'choice':choice}
                if ref is not None:
                    target.update(ref)
                if previous and self.choices[previous]['target']!=target:
                    previous=None;choice=target['choice']=secrets.token_hex(32)
                if not previous and len(self.choices)>=128:continue
                try:self._reply(targets=targets+[target],truncated=True)
                except InputRefused:break
                if previous:
                    self.choices[choice]['expires']=self.clock()+30
                else:
                    self.choices[choice]=dict(scope=scope,name=name,bridge=bridge,pane_id=pane_id,
                        height=info.height,incarnation=bridge._incarnation,expires=self.clock()+30,
                        target=target,proof=None,
                        ref=dict(ref) if ref is not None else None)
                targets.append(target)
            if strict_legacy and len(targets)!=1:
                raise InputRefused('input_target_unavailable')
            return self._reply(targets=targets,truncated=len(targets)<len(bridge.panes))
        if operation=='keys':
            key=payload['key']
            if not valid_key(key):raise InputRefused('input_key_invalid')
            row=await self._choice(payload['choice'],scope)
            deadline=time.monotonic()+3
            proof=await self._read(row,deadline)
            if (not self.enabled or self.clock()>=row['expires'] or self.choices.get(payload['choice']) is not row
                    or row['proof'] is None or payload['revision']!=revision(proof)):
                raise InputRefused('input_target_changed')
            await self._verify_legacy_instance(row)
            target=dict(row['target'],revision=revision(proof))
            busy=(id(row['bridge']),row['incarnation'],row['pane_id'])
            if busy in self.busy:raise InputRefused('input_busy')
            # Typing uses a short burst budget independent of prompt and interrupt limits.
            rate_key=(*busy,'keys')
            times=[t for t in self.rates.get(rate_key,[]) if self.clock()-t<KEY_BURST_SECONDS]
            if len(times)>=KEY_BURST_LIMIT:raise InputRefused('input_key_rate_limited')
            descriptor={k:row[k] for k in ('bridge','pane_id','name','incarnation','ref')}
            descriptor['proof']=proof
            self.busy.add(busy);claimed=False
            def valid():return (self.enabled and self.clock()<row['expires'] and self.choices.get(payload['choice']) is row
                                and (row['ref'] is None or self._single_pane_matches(row['bridge'],row['pane_id'],row['incarnation'])))
            def claim():
                nonlocal claimed
                if claimed or not valid():return False
                claimed=True;self.rates[rate_key]=times+[self.clock()];return True
            try:
                outcome=await confirmed_key(row['bridge'],row['pane_id'],key,
                    admission=self._admission(descriptor,valid),
                    valid=valid,claim=claim,
                    deadline=time.monotonic()+min(5,max(0,row['expires']-self.clock())))
            finally:self.busy.discard(busy)
            if outcome=='command-mismatch':raise InputRefused('input_command_mismatch')
            return self._reply(target=target,state=outcome,key=key)
        if operation in {'interrupt', 'queue'}:
            row=await self._choice(payload['choice'],scope)
            deadline=time.monotonic()+3
            proof=await self._read(row,deadline)
            if (not self.enabled or self.clock()>=row['expires'] or self.choices.get(payload['choice']) is not row
                    or row['proof'] is None or payload['revision']!=revision(proof)):
                raise InputRefused('input_target_changed')
            await self._verify_legacy_instance(row)
            target=dict(row['target'],revision=revision(proof))
            busy=(id(row['bridge']),row['incarnation'],row['pane_id'])
            if busy in self.busy:raise InputRefused('input_busy')
            descriptor={k:row[k] for k in ('bridge','pane_id','name','incarnation','ref')}
            descriptor['proof']=proof
            self.busy.add(busy);claimed=False
            def valid():return (self.enabled and self.clock()<row['expires'] and self.choices.get(payload['choice']) is row
                                and (row['ref'] is None or self._single_pane_matches(row['bridge'],row['pane_id'],row['incarnation'])))
            def claim():
                nonlocal claimed
                if claimed or not valid():return False
                times=[t for t in self.rates.get(busy,[]) if self.clock()-t<60]
                # A stop is a one-off operator intent; it never retries by itself.
                if len(times)>=6:return False
                claimed=True;self.rates[busy]=times+[self.clock()];return True
            try:
                options = dict(admission=self._admission(descriptor,valid),
                               valid=valid, claim=claim,
                               deadline=time.monotonic()+min(5,max(0,row['expires']-self.clock())))
                if operation == 'queue':
                    diagnostics = {'queueId':payload.get('queueId')} if action != 'queue' else {}
                    write = row['bridge'].send_confirmed_input
                    if ink:write = self.ink_store.ink_writer(ink,descriptor['name'],write)
                    outcome = await write(row['pane_id'], payload['text'], mode=action,
                                                                      diagnostics=diagnostics, **options)
                    if action == 'queue' and outcome == 'refused':
                        reason = diagnostics.get('reason')
                        return self._reply(state=outcome, error=reason if reason in QUEUE_REFUSALS else 'input_unavailable')
                    if steer_capability == 2 and outcome == 'accepted' and diagnostics.get('queueId'):
                        return self._reply(state=outcome,queueId=diagnostics['queueId'])
                    return self._reply(state=outcome)
                outcome=await row['bridge'].send_confirmed_interrupt(row['pane_id'], **options)
            finally:self.busy.discard(busy)
            return self._reply(target=target,
                state={'accepted':'accepted','sent':'accepted','refused':'refused','unknown':'unknown'}.get(outcome,'unknown'))
        if operation in {'preview','prepare'}:
            key=payload['choice'];row=await self._choice(key,scope)
            preview_key=(id(row['bridge']),row['incarnation'],row['pane_id'])
            if operation=='preview' and preview_key in self.previews:raise InputRefused('preview_busy')
            if row['proof'] is None and sum(v['proof'] is not None for v in self.choices.values())>=16:raise InputRefused('input_capacity')
            if operation=='preview':self.previews.add(preview_key)
            try:
                await self._verify_legacy_instance(row)
                alternate=(await self.viewport(row['bridge'],row['pane_id'],payload['cols'],payload['rows'],key)
                           if sized else None)
                deadline=time.monotonic()+3
                proof=await self._read(row,deadline)
                previous=row['proof']
                if previous is not None:
                    # A resize alone does not retire the choice. The pane, its
                    # process and the session must still match.
                    previous=dict(previous,**{k:proof[k] for k in ('height','width') if k in proof})
                if (not self.enabled or self.clock()>=row['expires'] or self.choices.get(key) is not row
                        or previous is not None and previous!=proof):raise InputRefused('input_target_changed')
                target=dict(row['target'],revision=revision(proof))
            except BaseException:
                if operation=='preview':self.previews.discard(preview_key)
                raise
            if operation=='preview':
                try:
                    if not paging:
                        want_history='lines' in payload or 'bytes' in payload
                        read_history=getattr(row['bridge'],'read_mobile_history_size',None)
                        history_size=(await read_history(row['pane_id'],deadline=deadline)
                                      if want_history and read_history is not None else None)
                        result=await row['bridge'].capture_mobile_preview(
                            row['pane_id'],proof['height'],deadline=deadline,max_lines=max_lines)
                        after=await self._read(row,deadline)
                        if (not self.enabled or after!=proof or self.choices.get(key) is not row
                                or self.clock()>=row['expires']
                                or await self._bridge(row) is not row['bridge']):
                            raise InputRefused('input_target_changed')
                        await self._verify_legacy_instance(row)
                        text,truncated,controls=terminal_text(result.lines,max_lines=max_lines,max_bytes=max_bytes)
                        fields_=dict(target=target,text='',truncated=truncated,controls_removed=controls,
                            observed_at=int(time.time()),max_lines=max_lines,max_bytes=max_bytes)
                        # Older relays validate the tail reply without new keys.
                        # A client that sends the limits in the body opts in.
                        if want_history:fields_['history']=bool((history_size or 0)>0)
                        if sized:fields_['alternate']=bool(alternate)
                        value=self._reply(**fields_)
                        shown,row['question']=row.get('question'),None
                        if self.approval_for and (question_candidate(text) or dsh_approval_candidate(text)):
                            owner=row.setdefault('question_owner',object())
                            refreshed = row['question_refresh'] = asyncio.Event()
                            try:
                                question=await self.approval_for(row['bridge']).inspect(row['pane_id'],owner)
                            finally:
                                row.pop('question_refresh', None)
                                refreshed.set()
                            if (question.get('state') in ('terminal','unavailable') and not question.get('kind')
                                    and shown and shown['kind']=='question' and not shown.get('half')):
                                question=dict(shown,half=True)  # Half drawn: keep it once. Sending reads the live screen.
                            if question.get('state')=='ready' and question.get('kind')=='question':
                                row['question']=question
                                value['question']={k:question[k] for k in
                                    ('token','kind','harness','mode','body','choices','draft_empty','multiple')}
                            elif question.get('kind') in APPROVAL_KINDS and question.get('state') in ('ready','terminal'):
                                value['approval']=_approval_preview(question,value)
                                if value['approval']['state']=='ready':
                                    row['question']=dict(question,mode='choice',multiple=False,draft_empty=True)
                        # Keep the old tail path: the newest bytes win even when
                        # the final line itself is longer than max_bytes.
                        budget=MAX_JSON_BYTES-len(encode_json(value))
                        size=lambda tail:len(json.dumps(tail,ensure_ascii=False).encode('utf-8'))-2
                        if size(text)>budget:
                            low,high=0,len(text)
                            while low<high:
                                middle=(low+high+1)//2
                                if size(text[-middle:])<=budget:low=middle
                                else:high=middle-1
                            text=text[-low:] if low else ''
                            value['truncated']=True
                        value['text']=text
                        encode_json(value)
                        row['proof']=proof;row['expires']=self.clock()+30
                        return value

                    # A page comes from one stable copy, never from a moving
                    # pane bottom. A new or unknown snapshot replaces the old.
                    current=row.get('snapshot')
                    reuse=current is not None and requested_snapshot==current['id']
                    if not reuse:
                        raw=await row['bridge'].capture_mobile_snapshot(row['pane_id'],deadline=deadline)
                        after=await self._read(row,deadline)
                        if (not self.enabled or after!=proof or self.choices.get(key) is not row
                                or self.clock()>=row['expires']
                                or await self._bridge(row) is not row['bridge']):
                            raise InputRefused('input_target_changed')
                        await self._verify_legacy_instance(row)
                        lines,clipped,controls=snapshot_lines(raw.lines)
                        clipped=clipped or bool(getattr(raw,'clipped',False))
                        current={'id':secrets.token_hex(16),'lines':lines,'clipped':clipped,'controls':controls}
                        row['snapshot']=current
                        offset=0
                    else:
                        after=await self._read(row,deadline)
                        if (not self.enabled or after!=proof or self.choices.get(key) is not row
                                or self.clock()>=row['expires']
                                or await self._bridge(row) is not row['bridge']):
                            raise InputRefused('input_target_changed')
                        await self._verify_legacy_instance(row)
                        controls=current['controls']
                    total=len(current['lines']);offset=min(offset,total);base_offset=offset
                    start=total-offset;index=start-1;selected=[];used=0;truncated=False
                    while index>=0 and len(selected)<max_lines:
                        line=current['lines'][index];raw=line.encode('utf-8')
                        extra=len(raw)+(1 if selected else 0)
                        if used+extra>max_bytes:
                            if not selected:
                                # One line can be larger than the whole page.
                                # Return its tail and consume that line.
                                selected=[raw[-max_bytes:].decode('utf-8','ignore')]
                                used=max_bytes;truncated=True;index-=1
                            else:
                                truncated=True
                            break
                        selected.append(line);used+=extra;index-=1
                    selected.reverse()
                    at_top=index<0
                    # The JSON envelope is separate from the page byte cap.
                    # Build the final value (including its offset) before
                    # deciding whether it fits; dropping a line changes offset.
                    def page_value():
                        return dict(contract=CONTRACT,epoch=self.epoch,target=target,
                            text='\n'.join(selected),truncated=truncated,controls_removed=controls,
                            observed_at=int(time.time()),max_lines=max_lines,max_bytes=max_bytes,
                            snapshot=current['id'],offset=min(total,base_offset+len(selected)),
                            at_top=at_top,clipped=current['clipped'])
                    def wire_size(candidate):
                        return len(json.dumps(candidate,separators=(',',':'),ensure_ascii=False,
                                              allow_nan=False).encode('utf-8'))
                    while True:
                        value=page_value()
                        if wire_size(value)<=MAX_JSON_BYTES:break
                        truncated=True
                        if len(selected)>1:
                            selected.pop(0);at_top=False;continue
                        if not selected:break
                        line=selected[0];low,high=0,len(line)
                        while low<high:
                            middle=(low+high+1)//2
                            candidate=dict(contract=CONTRACT,epoch=self.epoch,target=target,
                                text=line[-middle:] if middle else '',truncated=True,
                                controls_removed=controls,observed_at=int(time.time()),
                                max_lines=max_lines,max_bytes=max_bytes,snapshot=current['id'],
                                offset=min(total,base_offset+1),at_top=at_top,
                                clipped=current['clipped'])
                            if wire_size(candidate)<=MAX_JSON_BYTES:low=middle
                            else:high=middle-1
                        selected=[line[-low:] if low else '']
                        break
                    value=page_value()
                    encode_json(value)
                    row['proof']=proof;row['expires']=self.clock()+30
                    return value
                finally:self.previews.discard(preview_key)
            validate_text(payload['text'], allow_newline=(
                'question' not in payload or (row.get('question') or {}).get('harness') == 'claude'))
            answer=None
            if steer and (row.get('question') is not None or row.get('question_refresh') is not None):
                raise InputRefused('input_target_changed')
            # The next poll may still be inspecting the card the reader tapped.
            # Compare its token only after the replacement card has been published.
            refresh = row.get('question_refresh')
            if refresh is not None and 'question' in payload:
                try:
                    await asyncio.wait_for(refresh.wait(), max(0, deadline - time.monotonic()))
                except TimeoutError:
                    raise InputRefused('input_target_changed') from None
                if (not self.enabled or self.choices.get(key) is not row or
                        self.clock() >= row['expires'] or row['proof'] != proof):
                    raise InputRefused('input_target_changed')
            if row.get('question') is not None or 'question' in payload:
                question=row.get('question')
                choice=payload.get('question')
                if (question is None or not isinstance(choice,dict) or set(choice)!={'token','choice'}
                        or choice['token']!=question['token'] or not valid_choice(choice['choice'])):
                    raise InputRefused('input_target_changed')
                selected=choice['choice']
                freeform=question['mode']=='other'
                multiple=question.get('multiple',False) and not freeform
                requested=selected if isinstance(selected,list) else [selected]
                permission=question['kind'] in APPROVAL_KINDS
                options=[item for i,item in enumerate(question['choices'],1)
                         if (i if permission else item['id']) in requested]
                if (multiple!=isinstance(selected,list)
                        or (selected!=0 if freeform else len(options)!=len(requested))
                        or question['draft_empty'] is not True):
                    raise InputRefused('input_target_changed')
                if freeform or any(option.get('other') for option in options):
                    text=payload['text']
                else:
                    if payload['text']!=' · '.join(option['label'] for option in options):
                        raise InputRefused('input_request_invalid')
                    text=None
                answer=dict(choice,owner=row['question_owner'],text=text,permission=permission)
                if permission:
                    answer['choice']=options[0]['id']
            if (row['proof'] is None or not _matches(REVISION,payload['revision'])
                    or payload['revision']!=target['revision']):raise InputRefused('input_target_changed')
            await self._verify_legacy_instance(row)
            self._prune()
            if len(self.intents)>=256 or sum(r['state'] in {'prepared','pending','dispatching'} for r in self.intents.values())>=16:raise InputRefused('input_capacity')
            intent=secrets.token_hex(32);confirmation=secrets.token_hex(32);now=self.clock()
            descriptor={k:row[k] for k in ('bridge','pane_id','proof','name','incarnation','ref')}
            pending=dict(intent=intent,confirmation=confirmation,epoch=self.epoch,scope=scope,target=target,
                descriptor=descriptor,text=payload['text'],state='prepared',expires=now+30,cancelled=False,finished=now)
            if steer:
                pending['mode'] = 'steer'
                pending['expanded'] = steer_capability == 2
            if answer is not None:
                pending['question']=answer
            self.intents[intent]=pending
            def expire():
                if pending['state']=='prepared':self._finish(pending,'expired')
                elif pending['state'] in {'pending','dispatching'}:pending['cancelled']=True
            pending['timer']=asyncio.get_running_loop().call_later(30,expire)
            return dict(self._public(pending),confirmation=confirmation,expires_in=30,text=payload['text'])
        intent=payload['intent'];row=self.intents.get(intent) if _matches(REVISION,intent) else None
        if row is None or row['scope']!=scope:raise InputRefused('input_intent_unavailable')
        if row.get('mode') == 'steer' and (not steer_capability or (
                operation == 'commit' and row.get('expanded') and steer_capability != 2)):
            raise InputRefused('input_intent_unavailable')
        if operation=='cancel':
            row['cancelled']=True
            if row['state']=='prepared':self._finish(row,'cancelled')
            return self._public(row)
        if operation=='status':return self._public(row)
        if not _matches(REVISION,payload['confirmation']) or not secrets.compare_digest(payload['confirmation'],row['confirmation']):raise InputRefused('input_confirmation_invalid')
        if row['state']!='prepared':return self._public(row)
        descriptor=row['descriptor']
        mode=row.get('mode')
        question=row.get('question')
        def finish_commit(state, reason=None):
            self._finish(row,state,reason)
            if self.audit is not None and question is None:
                self.audit('steer-prompt' if mode=='steer' else 'submit-prompt',descriptor['name'],state,reason)
        if not self.enabled:
            finish_commit('refused','input_disabled')
            return self._public(row)
        key=(id(descriptor['bridge']),descriptor['incarnation'],descriptor['pane_id'])
        if key in self.busy:
            finish_commit('refused','input_busy')
            return self._public(row)
        self.busy.add(key);row['state']='pending';claimed=False
        def valid():return (self.enabled and not row['cancelled'] and self.clock()<row['expires']
                            and row['state'] in {'pending','dispatching'}
                            and (descriptor['ref'] is None
                                 or self._single_pane_matches(descriptor['bridge'],descriptor['pane_id'],descriptor['incarnation'])))
        def claim():
            nonlocal claimed
            if claimed or not valid():return False
            times=[t for t in self.rates.get(key,[]) if self.clock()-t<60]
            if len(times)>=6:return False
            claimed=True;self.rates[key]=times+[self.clock()];row['state']='dispatching';return True
        diagnostics={}
        now=time.monotonic()
        remaining=max(0,row['expires']-self.clock())
        paste_deadline=now+min(5,remaining)
        plain=question is None and mode is None
        try:
            async with (asyncio.timeout_at(paste_deadline) if plain else contextlib.nullcontext()):
                bridge=await self._bridge(descriptor)
            if bridge is not descriptor['bridge'] or not valid():
                outcome='refused';diagnostics['reason']='input_target_changed'
            else:
                if descriptor['ref'] is not None:
                    async with asyncio.timeout_at(paste_deadline if plain else now + min(5, remaining)):
                        await self._verify_legacy_instance(descriptor)
                if question:
                    async def check():
                        if descriptor['ref'] is not None:
                            try:
                                await self._verify_legacy_instance(descriptor)
                            except InputRefused as error:
                                diagnostics['reason']=str(error)
                                return False
                        if not valid():
                            return False
                        return (await self._read(descriptor,time.monotonic()+min(3,max(.001,row['expires']-self.clock())))==descriptor['proof']
                                and valid())
                    answer=await self.approval_for(bridge).answer(descriptor['pane_id'],question['owner'],
                        question['token'],question['choice'],row['intent'],
                        text=None if question.get('permission') else question['text'],
                        check=check,claim=claim,valid=valid)
                    outcome={'sent':'accepted','unknown':'unknown'}.get(answer['state'],'refused')
                else:
                    if plain:
                        options = dict(deadline=paste_deadline,
                                       submit_deadline=now + min(COMMIT_TIMEOUT, remaining))
                    else:
                        options = dict(deadline=time.monotonic() + min(5, max(0, row['expires'] - self.clock())),
                                       mode=mode)
                    write=bridge.send_confirmed_input
                    if ink:write=self.ink_store.ink_writer(ink,descriptor['name'],write)
                    outcome=await write(descriptor['pane_id'],row['text'],
                        admission=self._admission(descriptor,valid),valid=valid,claim=claim,
                        diagnostics=diagnostics,**options)
            # Claiming the intent reserves one attempt. The sender can still
            # verify a refusal before dispatching any keys.
            if outcome not in {'accepted','refused','drafted','unknown'}:
                outcome='unknown'
            reason=None if outcome=='accepted' else diagnostics.get('reason') or 'terminal-unavailable'
            if mode=='steer' and outcome=='refused' and reason=='steer-unavailable' and diagnostics.get('detail')=='turn-ended':
                reason='steer-turn-ended'
            if mode=='steer' and outcome=='refused' and diagnostics.get('detail')=='agy-reopen':
                reason='steer-reopen'
        except InputRefused as error:
            outcome='unknown' if claimed else 'refused'
            reason=str(error)
        except (Exception,asyncio.CancelledError):
            outcome='unknown' if claimed else 'refused'
            reason='terminal-unavailable'
        finally:row['text']=None;row['descriptor']=None;self.busy.discard(key)
        finish_commit(outcome,reason)
        return self._public(row)

def install_routes(app,coordinator):
    """Install only the finite loopback protocol, with its own request boundary."""
    from aiohttp import web
    operations={'capability','targets','preview','prepare','commit','cancel','status','image','file','session','keys','interrupt','queue'}
    from mobile_image import MAX_IMAGE_JSON
    from mobile_file import MAX_FILE_JSON
    attachment_limits={'image':MAX_IMAGE_JSON,'file':MAX_FILE_JSON}
    headers={'Cache-Control':'no-store','X-Content-Type-Options':'nosniff',
             'Referrer-Policy':'no-referrer','Content-Security-Policy':"default-src 'none'; frame-ancestors 'none'"}
    def reply(value,status=200):
        try:data=encode_json(value)
        except InputRefused:data=b'{"error":"input_response_too_large"}';status=503
        return web.Response(body=data,status=status,headers=headers,content_type='application/json')
    def admitted(request,operation):
        sock=request.transport.get_extra_info('sockname') if request.transport is not None else None
        if not sock or request.remote!='127.0.0.1' or request.method!='POST' or operation not in operations:
            return False
        if request.raw_path!=f'/_mobile/terminal/{operation}': return False
        expected=f'127.0.0.1:{sock[1]}'
        one=lambda key,value:request.headers.getall(key,[])==[value]
        if (not one('Host',expected) or not one('Origin','http://'+expected)
                or not one('X-ORRERY-Mobile-Contract',CONTRACT)
                or not one('Content-Type','application/json')): return False
        if any(request.headers.getall(key,[]) for key in ('Authority','Transfer-Encoding','Content-Encoding',
                'Upgrade','Expect','X-HTTP-Method-Override','X-Method-Override','X-HTTP-Method',
                'Forwarded','X-Forwarded-Host','X-Forwarded-Proto','Tailscale-User-Login')): return False
        lengths=request.headers.getall('Content-Length',[])
        limit=attachment_limits.get(operation,MAX_JSON_BYTES)
        return (len(lengths)==1 and re.fullmatch(r'[0-9]{1,8}',lengths[0]) is not None and 0<int(lengths[0])<=limit
                and request.headers.get('Sec-Fetch-Site','').lower() in {'','none','same-origin'})
    async def handler(request):
        operation=request.match_info['operation']
        if not admitted(request,operation): return reply({'error':'input_request_denied'},403)
        try:
            limit=attachment_limits.get(operation,MAX_JSON_BYTES)
            data=await asyncio.wait_for(request.content.readexactly(int(request.headers['Content-Length'])),20 if operation in attachment_limits else 5)
            payload=decode_json(data,max_bytes=limit)
        except (Exception,asyncio.CancelledError):
            return reply({'error':'input_request_invalid'},400)
        limits=request.headers.getall('X-ORRERY-Mobile-Preview',[])
        preview_lines=preview_bytes=None
        if limits:
            match=PREVIEW_LIMIT.fullmatch(limits[0]) if len(limits)==1 and operation=='preview' else None
            if match is None:
                return reply({'error':'input_request_denied'},403)
            preview_lines,preview_bytes=(int(match[1]),int(match[2]))
            if (not 1<=preview_lines<=MAX_PREVIEW_LINES or not 4<=preview_bytes<=MAX_PREVIEW_BYTES):
                return reply({'error':'input_request_denied'},403)
        labels=request.headers.getall('X-ORRERY-Attachment-Label',[])
        if labels and (operation not in attachment_limits or payload.get(operation) is None or len(labels)!=1
                       or not re.fullmatch(r'(?:[A-Za-z0-9._~-]|%[A-Fa-f0-9]{2}){1,3072}',labels[0])):
            return reply({'error':'input_request_denied'},403)
        session_capability=request.headers.getall('X-ORRERY-Mobile-Session-Controls',[])
        if session_capability and (operation!='capability' or session_capability!=['1']):
            return reply({'error':'input_request_denied'},403)
        permission_batch=request.headers.getall('X-ORRERY-Mobile-Permission-Batch',[])
        if permission_batch and (operation!='session' or permission_batch!=['1']):
            return reply({'error':'input_request_denied'},403)
        exit_after_turn=request.headers.getall('X-ORRERY-Mobile-Exit-After-Turn',[])
        if exit_after_turn and (operation!='session' or exit_after_turn!=['1']):
            return reply({'error':'input_request_denied'},403)
        session_resume=request.headers.getall('X-ORRERY-Mobile-Session-Resume',[])
        if session_resume and (not session_capability or session_resume!=['1']):
            return reply({'error':'input_request_denied'},403)
        session_speed=request.headers.getall('X-ORRERY-Mobile-Session-Speed',[])
        if session_speed and (not session_capability or session_speed!=['1']):
            return reply({'error':'input_request_denied'},403)
        managed_send=request.headers.getall('X-ORRERY-Mobile-Managed-Send',[])
        if managed_send and (operation!='session' or managed_send!=['1']):
            return reply({'error':'input_request_denied'},403)
        reconfigure = request.headers.getall('X-ORRERY-Mobile-Reconfigure', [])
        action = payload.get('action') if operation == 'session' and isinstance(payload, dict) else None
        if reconfigure and (action not in ('view', 'reconfigure') or reconfigure != ['1']):
            return reply({'error':'input_request_denied'},403)
        if action == 'reconfigure':
            from session_actions import Refused, operator_capability
            auth = request.headers.getall('Authorization', [])
            if not reconfigure or not managed_send or len(auth) != 1 or not auth[0].isascii():
                return reply({'error':'input_request_denied'},403)
            try:
                if not secrets.compare_digest(auth[0], 'Bearer ' + operator_capability()):
                    return reply({'error':'input_request_denied'},403)
            except Refused:
                return reply({'error':'HTTP_OPERATOR_UNAVAILABLE'},503)
        steer_capability = request.headers.getall('X-ORRERY-Mobile-Steer', [])
        if steer_capability and not (
                steer_capability == ['1'] and operation in {'capability','prepare','commit','status','cancel'}
                or steer_capability == ['2'] and operation in {'prepare','commit','queue'}):
            return reply({'error':'input_request_denied'},403)
        viewport_capability=request.headers.getall('X-ORRERY-Mobile-Viewport',[])
        if viewport_capability and (operation!='capability' or viewport_capability!=['1']):
            return reply({'error':'input_request_denied'},403)
        instance_identity_capability=request.headers.getall('X-ORRERY-Mobile-Instance-Identity',[])
        if instance_identity_capability and (
                operation not in {'capability','targets','preview','prepare','commit','cancel',
                                  'status','keys','interrupt','image','file','queue'}
                or instance_identity_capability!=['1']):
            return reply({'error':'input_request_denied'},403)
        receipt = request.headers.getall(RECEIPT_HEADER, [])
        if receipt and (operation not in RECEIPT_OPERATIONS or receipt != ['1']):
            return reply({'error':'input_request_denied'},403)
        try:
            options={'preview_lines':preview_lines,'preview_bytes':preview_bytes} if limits else {}
            if labels:options['attachment_label']=unquote(labels[0],errors='strict')[:256]
            if session_capability:options['session_capability']=True
            if permission_batch:options['permission_batch']=True
            if exit_after_turn:options['exit_after_turn']=True
            if session_resume:options['session_resume_capability']=True
            if session_speed:options['session_speed_capability']=True
            if managed_send:options['managed_send']=True
            if steer_capability:options['steer_capability']=2 if steer_capability==['2'] else True
            if viewport_capability:options['viewport_capability']=True
            if instance_identity_capability:options['instance_identity_capability']=True
            tickets=request.headers.getall('X-ORRERY-Ink-Ticket', [])
            if tickets:
                enqueue = operation == 'queue' and isinstance(payload, dict) and payload.get('action') == 'queue'
                if ((operation != 'commit' and not enqueue) or len(tickets)!=1
                        or not re.fullmatch(r'[0-9a-f]{48}',tickets[0])):
                    raise InputRefused('input_header_invalid')
                options['ink']=tickets[0]
            value=await coordinator.request(operation,payload,**options)
            if action == 'view' and not reconfigure:
                value.pop('reconfigure_v1', None)
            # Older relays require exactly contract, epoch and state for queue.
            if operation=='queue' and request.headers.getall('X-ORRERY-Mobile-Queue-Reason',[])!=['1']:
                value.pop('error',None)
            if operation in RECEIPT_OPERATIONS and not receipt:
                # Older relays validate an exact response schema. Preserve
                # their safe unknown state for a verified, unsubmitted draft.
                value.pop('error',None)
                if value['state']=='drafted':value['state']='unknown'
            return reply(value)
        except InputRefused as error:
            code=str(error)
            reason=code if (operation in attachment_limits and code.startswith(operation+'_')
                            or operation=='keys' and code in KEY_ERRORS) else 'input_unavailable'
            return reply({'error':reason},403)
        except Exception:
            return reply({'error':'input_unavailable'},503)
    app.router.add_route('*','/_mobile/terminal/{operation}',handler)
    async def shutdown(app):
        close=getattr(coordinator,'close',None)
        if close is not None:close()
    app.on_shutdown.append(shutdown)
    return coordinator
