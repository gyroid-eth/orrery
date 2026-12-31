"""Private pasted originals. Only the owning Cockpit opens this store."""
import asyncio
import base64
import contextlib
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import re
import secrets
import stat
import struct
import tempfile
import time

from PIL import Image

DAY = 86400
MIB = 1 << 20
LIMIT = 256 * MIB
MIMES = {'PNG': 'image/png', 'JPEG': 'image/jpeg', 'WEBP': 'image/webp'}
STATUS = dict(invalid_request=400, forbidden=403, version_conflict=409, busy=409,
              already_sent=409, expired=410, removed=410, image_limit=413, room_limit=413,
              store_limit=413, notes_limit=413, image_invalid=422, unsupported=501, unavailable=503)


class Refusal(Exception):
    pass


def require(value, error='invalid_request'):
    if not value:
        raise Refusal(error)


def integer(n, minimum=1):
    return type(n) is int and minimum <= n < 2**53


def opaque(value, length=48):
    return isinstance(value, str) and len(value) == length and re.fullmatch('[a-f0-9]+', value)


def fields(obj, *names):
    require(isinstance(obj, dict) and set(obj) == set(names))


def packed(value):
    return json.dumps(value, separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode()


def binary(value):
    require(isinstance(value, str) and value)
    data = base64.b64decode(value, validate=True)
    require(base64.b64encode(data).decode() == value)
    return data


def inspect_image(body):
    require(opaque(body['sha256'], 64) and body['mime'] in MIMES.values())
    data = binary(body['data'])
    require(len(data) <= 10*MIB, 'image_limit')
    require(hashlib.sha256(data).hexdigest() == body['sha256'], 'image_invalid')
    try:
        with Image.open(io.BytesIO(data), formats=list(MIMES)) as image:
            require(MIMES.get(image.format) == body['mime'] and getattr(image, 'n_frames', 1) == 1,
                    'image_invalid')
            w, h = image.size
            require(w*h <= 24_000_000, 'image_limit')
            if image.getexif().get(274) in (5, 6, 7, 8):
                w, h = h, w
            image.load()
    except Image.DecompressionBombError:
        raise Refusal('image_limit') from None
    except (ValueError, OSError, SyntaxError, OverflowError, EOFError, struct.error):
        raise Refusal('image_invalid') from None
    return data, dict(sha256=body['sha256'], mime=body['mime'], bytes=len(data), width=w, height=h)


def check_notes(notes):
    require(isinstance(notes, list))
    require(len(notes) <= 256, 'notes_limit')
    seen = set()
    for note in notes:
        fields(note, 'id', 'box', 'comment', 'lines')
        uid, box, text, lines = (note[k] for k in ('id', 'box', 'comment', 'lines'))
        require(opaque(uid) and uid not in seen)
        seen.add(uid)
        require(isinstance(text, str) and isinstance(lines, list))
        require(len(text.encode()) <= 16384, 'notes_limit')
        require(isinstance(box, list) and len(box) == 4 and all(integer(x, 0) and x <= 10000 for x in box)
                and box[0] < box[2] and box[1] < box[3] and (not lines or box == [0,0,10000,10000]))
        for line in lines:
            require(isinstance(line, list) and len(line) == 4)
            ident, page, pen, raw = line
            require(opaque(ident) and ident not in seen and integer(page) and page == 1)
            seen.add(ident)
            require(isinstance(pen, dict) and set(pen) <= {'type','color','w','alpha','dark'}
                    and integer(pen['type'], 0) and pen['type'] <= 2
                    and isinstance(pen['color'], str) and re.fullmatch('#[a-fA-F0-9]{6}', pen['color'])
                    and type(pen.get('dark', False)) is bool)
            for key, low, high in [('w',1,30), ('alpha',10,100)]:
                require(type(pen[key]) in (int, float) and low <= pen[key] <= high)
            points = binary(raw)
            require(len(points)%8 == 0 and all(0 <= x <= 760 and 0 <= y <= 1000000
                                               for x,y in struct.iter_unpack('<ff', points)))
    return seen


def private(path, directory=False):
    info = path.lstat()
    require((stat.S_ISDIR if directory else stat.S_ISREG)(info.st_mode)
            and info.st_uid == os.getuid() and not info.st_mode & 0o077
            and (directory or info.st_nlink == 1), 'unavailable')


def replace(path, data):
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix='.stage-')
    try:
        with os.fdopen(fd, 'wb') as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        os.replace(tmp, path)
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        Path(tmp).unlink(missing_ok=True)


class Store:
    def __init__(self, home=None):
        self.home = Path(home or os.environ.get('AGENTSTACK_HOME') or Path.home()/'.agentstack')
        self.root = self.home/'runtime'/'pasted-images'/'v1'
        self.boot = secrets.token_hex(24)

    @contextlib.contextmanager
    def locked(self):
        require(self.home.is_absolute() and self.home.resolve() == self.home, 'unavailable')
        for path in (self.home, self.home/'runtime', self.root.parent, self.root):
            path.mkdir(mode=0o700, exist_ok=True)
            info = path.lstat()
            require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid(), 'unavailable')
            if path in (self.root.parent, self.root):
                private(path, True)
        fd = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            os.close(fd)

    def load(self, folder):
        private(folder, True)
        path = folder/'index.json'
        for child in folder.iterdir():
            private(child)
        if not path.exists():
            return dict(seq=0, live={}, dead={})
        return json.loads(path.read_bytes())

    def save(self, folder, state):
        replace(folder/'index.json', packed(state))

    def sweep(self, folder, state, now):
        changed = False
        # Subscriptions have a hard one-day lifetime. Keep an extra hour
        # beyond that horizon for in-flight operations and delivery tickets.
        for uid, record in list(state['dead'].items()):
            if now-record['at'] > DAY+3600:
                del state['dead'][uid]
                changed = True
        for uid, entry in list(state['live'].items()):
            item = entry['item']
            if item['state'] == 'busy':
                # Never release an unconfirmed write, even after its ticket expires.
                if entry['pid'] != os.getpid():
                    try:
                        os.kill(entry['pid'], 0)
                        continue
                    except ProcessLookupError:
                        pass
                elif entry['boot'] == self.boot:
                    continue
                item['state'] = 'unknown'
                state['seq'] += 1
                changed = True
            if item['state'] == 'ready' and item['expires'] <= now:
                self.drop(state, uid, 'expired', now)
                changed = True
        if changed:
            self.save(folder, state)
        for path in folder.iterdir():
            if path.name.startswith('.stage-') or path.suffix == '.blob' and path.stem not in state['live']:
                path.unlink()

    @staticmethod
    def drop(state, uid, reason, now):
        old = state['live'].pop(uid, None)
        terminal = dict(id=uid, rev=old['item']['rev']+1 if old else 1, reason=reason)
        state['dead'][uid] = dict(drop=terminal, at=now, seq=state['seq']+1)
        state['seq'] += 1
        return terminal

    def run(self, room=None, op='snapshot', *, device=None, body=None, image=None, ticket=None, with_state=False):
        with self.locked():
            now = int(time.time())
            total = 0
            state = None
            for folder in self.root.iterdir():
                require(opaque(folder.name,64), 'unavailable')
                index = self.load(folder)
                self.sweep(folder,index,now)
                total += sum(e['item']['bytes'] for e in index['live'].values())
                if folder.name == room:
                    state = index
            if room is None:
                return
            require(opaque(room,64))
            folder = self.root/room
            if state is None:
                folder.mkdir(mode=0o700)
                state = self.load(folder)
            rows = state['live']
            dead = state['dead']

            def finish(result=None):
                # Return the committed room to the broker under this same lock.
                return (result, state) if with_state else result

            def find(uid, rev):
                if uid in dead:
                    reason = dead[uid]['drop']['reason']
                    raise Refusal('already_sent' if reason == 'sent' else reason)
                require(uid in rows and rows[uid]['item']['rev'] == rev, 'version_conflict')
                return rows[uid]['item']

            def save():
                items = [e['item'] for e in rows.values()]
                require(len(packed(items)) <= 480000, 'notes_limit')
                state['seq'] += 1
                self.save(folder, state)

            if op == 'snapshot':
                return finish(state)
            if op in ('claim','busy','sent','release','unknown'):
                items = [find(p['id'],p['rev']) for p in body]
                for item in items:
                    entry = rows[item['id']]
                    if op in ('claim','busy'):
                        require(item['state'] == 'ready', 'busy')
                    else:
                        require(entry.get('ticket') == ticket and item['state'] == 'busy', 'busy')
                if op == 'claim':
                    return finish()
                for item in items:
                    uid = item['id']
                    if op == 'sent':
                        self.drop(state, uid, 'sent', now)
                    else:
                        item['state'] = 'ready' if op == 'release' else op
                        if op == 'busy':
                            rows[uid].update(ticket=ticket, boot=self.boot, pid=os.getpid())
                        state['seq'] += 1
                self.save(folder, state)
                if op == 'sent':
                    for item in items:
                        (folder/(item['id']+'.blob')).unlink(missing_ok=True)
                return finish()
            uid, rev = body['id'], body['rev']
            require(opaque(uid) and integer(rev,0))
            path = folder/(uid+'.blob')
            if op == 'put':
                require(rev == 0)
                if uid in rows or uid in dead:
                    item = find(uid, rows.get(uid,{}).get('item',{}).get('rev'))
                    require(rows[uid]['device'] == device and item['sha256'] == body['sha256']
                            and item['mime'] == body['mime'], 'version_conflict')
                    return finish(dict(item=item))
                raw, meta = image
                require(len(rows)<5 and sum(e['item']['bytes'] for e in rows.values())+len(raw)<=50*MIB, 'room_limit')
                require(total+len(raw)<=LIMIT, 'store_limit')
                item = dict(id=uid,rev=1,expires=now+DAY,state='ready',notes=[],**meta)
                rows[uid] = dict(item=item,device=device)
                replace(path,raw)
                save()
                return finish(dict(item=item))
            if op == 'remove' and rev == 0 and uid not in rows and uid not in dead:
                result = self.drop(state,uid,'removed',now)
                self.save(folder,state)
                return finish(result)
            item = find(uid,rev or 1)
            if op == 'get':
                require(rev>0)
                private(path)
                raw = path.read_bytes()
                require(hashlib.sha256(raw).hexdigest()==item['sha256'], 'unavailable')
                return finish(dict(item=item,data=base64.b64encode(raw).decode()))
            require(item['state']=='ready', 'busy')
            if op == 'remove':
                require(rev or rows[uid]['device']==device,'forbidden')
                require(not item['notes'] or body['confirmed'],'version_conflict')
                result = self.drop(state,uid,'removed',now)
                self.save(folder,state)
                path.unlink(missing_ok=True)
                return finish(result)
            require(op=='push' and rev>0)
            seen = check_notes(body['notes'])
            for key, other in rows.items():
                if key!=uid:
                    require(not seen.intersection(check_notes(other['item']['notes'])))
            item.update(notes=body['notes'],rev=rev+1,expires=now+DAY)
            save()
            return finish(dict(item=item))


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs))
    return obj


class Broker:
    """The disk revision is authoritative. Notifications carry no original bytes."""
    def __init__(self, store=None):
        self.store = store or Store()
        self.clients = {}
        self.registering = {}
        self.lock = asyncio.Lock()

    async def change(self, room, op='snapshot', **args):
        async with self.lock:
            result, state = await asyncio.to_thread(self.store.run, room, op, with_state=True, **args)
            for peer in self.clients.values():
                if peer.room == room:
                    peer.update(state)
            return result


class Subscription:
    def __init__(self, room, identity, state):
        self.room, self.identity = room, identity
        self.seq = state['seq']
        self.items = {k:v['item'] for k,v in state['live'].items()}
        self.events = []
        self.wake = asyncio.Event()
        self.waiting = self.stale = False
        self.last = time.monotonic()
        self.expires = time.time()+DAY

    def expired(self):
        return time.time() >= self.expires

    def update(self,state):
        if self.seq == state['seq'] or self.stale:
            return
        current = {k:v['item'] for k,v in state['live'].items()}
        changes = [('set',v) for k,v in current.items() if self.items.get(k)!=v]
        changes.extend(('drop',v['drop']) for k,v in state['dead'].items()
                       if v['seq']>self.seq)
        if len(changes)!=state['seq']-self.seq or len(self.events)+len(changes)>64:
            self.stale = True
        else:
            for action,value in changes:
                self.seq += 1
                self.events.append(packed(['paste',self.seq,action,value]).decode())
            if len(packed(self.events))>4_000_000:
                self.stale = True
        self.items = current
        self.wake.set()

    def drain(self):
        require(not self.stale,'version_conflict')
        result = []
        while self.events and len(packed(result+[self.events[0]]))<999900:
            result.append(self.events.pop(0))
        if not self.events:
            self.wake.clear()
        require(result or not self.events,'notes_limit')
        return dict(events=result)


def validate(body, mobile, original):
    name_key = 'name' if mobile else 'session'
    name = body[name_key]
    require(isinstance(name,str) and re.fullmatch('[A-Za-z][A-Za-z0-9_-]{0,95}',name))
    require(opaque(body['key']) and opaque(body['device']))
    op = body['action']
    extra = ({'put':['id','rev','sha256','mime','data'], 'get':['id','rev'],
              'remove':['id','rev','confirmed']} if original else
             {'join':['client','target'],'push':['delta'],'wait':[],'leave':[],'claim':['pastes','ids']})
    require(op in extra)
    keys = ['action','key','device',name_key,*extra[op]]
    if op != 'join':
        keys.append('room')
        require(opaque(body['room'],64))
    fields(body,*keys)
    if op == 'join':
        t = body['target']
        fields(t,'pasted','mail_instance_id','mail_agent_id')
        require(opaque(body['client']) and type(t['pasted']) is int and t['pasted']==1
                and opaque(t['mail_instance_id'],32) and integer(t['mail_agent_id']))
    elif original:
        require(opaque(body['id']) and integer(body['rev'],1 if op=='get' else 0))
        if op=='put':
            require(body['rev']==0)
        if op=='remove':
            require(type(body['confirmed']) is bool)
    elif op=='push':
        delta = body['delta']
        fields(delta,'id','rev','notes')
        require(opaque(delta['id']) and integer(delta['rev']))
        check_notes(delta['notes'])
    elif op=='claim':
        ids, pastes = body['ids'], body['pastes']
        require(isinstance(ids,list) and len(ids)<=4000 and all(opaque(i) for i in ids) and len(ids)==len(set(ids)))
        require(isinstance(pastes,list) and 1<=len(pastes)<=5)
        for p in pastes:
            fields(p,'id','rev')
            require(opaque(p['id']) and integer(p['rev']))
        require(len({p['id'] for p in pastes})==len(pastes))
    return name
