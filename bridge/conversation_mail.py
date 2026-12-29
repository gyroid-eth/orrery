"""Inert projection of recorded ORRERY notifications and send requests.

No Mail API, DB, inbox, credentials, acknowledgements or recipient discovery.
A recognized notification is recorded text, not proof of authenticated delivery.
"""
import json
import re
from conversation_artifacts import MAX_INPUT,static_calls

MAX_BODY=65536
MAX_ITEMS=8
MAX_TOTAL=131072
MAIL_TOOLS=frozenset({'mcp__orrery_mail__send_message','mcp__orrery-mail__send_message',
    'mcp_orrery_mail_send_message','mcp__agentstack__send_message','mcp_agentstack_send_message'})
HEADER=re.compile(r'\AORRERY Mail notification: message (?:#(?P<id>[0-9]+) )?from ([A-Za-z][A-Za-z0-9_-]{0,95}(?:@[A-Za-z0-9][A-Za-z0-9._-]{0,63})?) \[(low|normal|high|urgent)\]: ')
QUEUED_HEADER=re.compile(HEADER.pattern.removeprefix(r'\A'))
PREVIEW_TRAILERS=(' Fetch inbox to read the rest.',
                  ' Call the ORRERY Mail fetch_inbox tool to read the rest.')
UNAVAILABLE_MARKERS=('. Please call fetch_inbox to read it.',
                     '. Please call the ORRERY Mail fetch_inbox tool to read it.')
MARKERS=(('. Body (complete; no inbox fetch needed): ','complete'),('. Body preview: ','preview'),
         *((marker,'unavailable') for marker in UNAVAILABLE_MARKERS))
NOTICE_END=re.compile('|'.join(map(re.escape, (*UNAVAILABLE_MARKERS,*PREVIEW_TRAILERS))))
# Telemetry ends the first notice after a resume with this sentence for the agent.
# It is not part of the Mail. A notice is one line; spaces may pad it.
RESUMED=(' [ORRERY: you were closed and resumed. Your file reservations have ended; '
         'reserve files again before you edit.]')
RESUMED_LINE=re.compile(r'\A([^\r\n]*)'+re.escape(RESUMED)+r'(?=[^\S\r\n]*(?:[\r\n]|\Z))')
REPLY_START=re.compile(r'Reference: [^\r\n·]+ · \S+(?: · '
    r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d))?\r?\n'
    r'Recorded message: \S+\r?\n(?:> [^\r\n]*\r?\n)+\r?\n(?=[\s\S]*\S)')


def safe(value,limit):
    return value[:limit] if isinstance(value,str) else ''


def received(event):
    if event.get('kind')!='text' or event.get('role')!='user':return event
    text=event.get('text','')
    # Claude may wrap the hook's complete notification in a system-reminder.
    # Arbitrary preceding user prose/quotes are not classified as notifications.
    if text.startswith('<system-reminder>\n') and text.endswith('\n</system-reminder>'):
        text=text[len('<system-reminder>\n'):-len('\n</system-reminder>')]
    match=HEADER.match(text)
    if not match:return event
    rest=RESUMED_LINE.sub(r'\1',text[match.end():])
    found=[(rest.find(marker),marker,coverage) for marker,coverage in MARKERS if marker in rest]
    if not found:return event
    offset,marker,coverage=min(found)
    subject=rest[:offset]
    if not subject or len(subject)>1024:return event
    body=rest[offset+len(marker):]
    if coverage=='unavailable' and body.strip():return event
    if coverage=='preview':
        for trailer in PREVIEW_TRAILERS:
            if body.endswith(trailer):
                body=body.removesuffix(trailer).removesuffix(' ...')
                break
    raw_id=match[1]
    # The notification is unauthenticated text.  Only a 1-18 digit positive
    # id can be a Mail id; a longer or zero-leading value is just text, and
    # int() would raise above Python's digit limit for a forged 5000-digit id.
    message_id=int(raw_id) if raw_id and len(raw_id)<=18 and raw_id[0]!='0' else None
    mail=dict(direction='received',sender=match[2],recipients=[],subject=safe(subject,512),
        importance=match[3],coverage=coverage,body=safe(body,MAX_BODY),
        message_id=message_id,
        truncated=bool(event.get('truncated') or len(body)>MAX_BODY),source='recorded')
    return dict(event,kind='mail',text=mail['subject'],mail=[mail])


def received_queued(event):
    """Recover boundaries from consumed Claude input without guessing a full body's end."""
    text=event['text']
    normal=received(event)
    if event.get('truncated') or not isinstance(text,str):
        return normal
    header=QUEUED_HEADER.search(text)
    if header is None or QUEUED_HEADER.search(text,header.end()):
        return normal
    if header.start():
        prefix=text[:header.start()]
        candidate=received(dict(event,text=text[header.start():]))
        # A matching send receipt must corroborate the prefix. Ordinary user
        # prompts that quote the entire notice remain literal text.
        if prefix.strip() and candidate.get('mail'):
            return dict(event,queued_notice=dict(prefix=prefix,mail=candidate['mail'][0]))
        return normal
    ends=[(m.end(),'unavailable' if m.group().startswith('.') else 'preview')
          for m in NOTICE_END.finditer(text)]
    reference=REPLY_START.search(text,header.end())
    if reference:
        ends.append((reference.start(),'complete'))
    for at,coverage in sorted(ends):
        notice,reply=text[:at].rstrip(),text[at:].removeprefix(RESUMED).strip('\r\n')
        if not reply.strip() or '\n' in notice or '\r' in notice:
            continue
        candidate=received(dict(event,text=notice))
        if candidate.get('mail') and candidate['mail'][0]['coverage']==coverage:
            return dict(event,text=reply,mail=candidate['mail'])
    if normal.get('mail') and normal['mail'][0]['coverage']=='complete':
        return dict(normal,queued_notice={})
    return normal


def received_input(event, *, queued=False):
    """Keep complete multi-line input for exact receipts across native readers."""
    text = event['text']
    result = received_queued(event) if queued else received(event)
    if (result['kind'] == 'mail' and not event['truncated']
            and text.startswith('ORRERY Mail ') and '\n' in text.strip()):
        result['input_text'] = text
    return result


def call(name,arguments):
    """Only named fields from a qualified Mail call, never its auth/raw result."""
    if not isinstance(name,str) or name not in MAIL_TOOLS:return None
    if isinstance(arguments,str):
        if len(arguments)>MAX_INPUT:return None
        try:arguments=json.loads(arguments)
        except (ValueError,UnicodeError):return None
    if not isinstance(arguments,dict) or not isinstance(arguments.get('subject'),str):return None
    recipients=[]
    for key in ('to','cc','bcc','to_agent_ids','recipients'):
        values=arguments.get(key,[])
        for item in values[:24] if isinstance(values,list) else []:
            if isinstance(item,str):label=safe(item,160)
            elif type(item) is int and item>0:label='agent #'+str(item)
            elif isinstance(item,dict):
                label=safe(item.get('name') or item.get('agent_name'),160)
                if not label and type(item.get('agent_id')) is int:label='agent #'+str(item['agent_id'])
            else:continue
            if label and label not in recipients:recipients.append(label)
            if len(recipients)>=24:break
    importance=arguments.get('importance','normal')
    if not isinstance(importance,str) or importance not in {'low','normal','high','urgent'}:importance='normal'
    body=arguments.get('body_md')
    return dict(direction='sent',sender='',recipients=recipients[:24],subject=safe(arguments['subject'],512),
        importance=importance,coverage='request',body=safe(body,MAX_BODY),source='recorded',
        truncated=isinstance(body,str) and len(body)>MAX_BODY)


def sent(event,name,arguments):
    if not event or not isinstance(name,str):return event
    items=[];wrapper=name in {'functions.exec','exec'}
    if name in {'functions.exec','exec'}:
        code=arguments
        if isinstance(code,dict):code=code.get('code')
        if not isinstance(code,str) or len(code)>MAX_INPUT:return event
        # Ordinary exec traffic needs no JS-literal scan. Also accept the
        # structured {code: ...} form without unquoting arbitrary JS strings.
        names=tuple(name for name in MAIL_TOOLS if re.fullmatch(r'[A-Za-z_$][\w$]*',name))
        if not any('tools.'+name in code for name in names):return event
        if code.lstrip().startswith('{'):
            try:value=json.loads(code)
            except ValueError:value=None
            if isinstance(value,dict) and isinstance(value.get('code'),str):code=value['code']
        candidates=static_calls(code,names)
    else:candidates=[(name,arguments)]
    budget=MAX_TOTAL
    for name,value in candidates:
        item=call(name,value)
        if not item:continue
        if len(item['body'])>budget:item['body']=item['body'][:budget];item['truncated']=True
        budget-=len(item['body']);items.append(item)
        if len(items)>=MAX_ITEMS or budget<=0:break
    if not items:return event
    # An exec may also contain edits/read calls. Preserve its original tool
    # projection so the existing reference/diff extractor still decorates it.
    if wrapper:return dict(event,mail=items)
    return dict(event,kind='mail',text=' · '.join(item['subject'] for item in items)[:1024],mail=items)
