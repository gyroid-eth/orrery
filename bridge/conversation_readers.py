"""Native provider adapters. Bound paths only, no discovery or provider imports.

JSONL cursors address a record/block; Zstd cursors address a frame/line/block.
Hermes is a bounded active-segment snapshot because native rows can be rewritten.
"""
from __future__ import annotations

import hashlib
import html
import io
import json
import os
import re
import sqlite3
import stat
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote
from conversation_mail import QUEUED_HEADER, received_input, sent
from conversation_images import hermes_content, native_image
from conversation_steps import claude_call, claude_result, image_read_path, mark_step_boundary, opaque, tool_call, tool_result
from conversation_artifacts import result_error

from conversation_history import (AGY_PROGRAMS, HistoryUnavailable, MAX_SCAN, MAX_TEXT, PAGE_SIZE, agy_full_transcript, agy_full_usable,
    open_bound_transcript, assert_transcript_identity, conversation_binding, read_codex_page, recorded_model)

try:
    import zstandard as zstd
except ImportError:
    zstd = None

MAX_RECORD = 1024 * 1024
MAX_BLOCKS = 64
NATIVE_CURSOR = re.compile(r'([a-f0-9]{24}):(\d{1,20}):(\d{1,10}):(\d{1,3})\Z')
MAGIC = b'\x28\xb5\x2f\xfd'
CLAUDE_COMPACTION_PREFIX = ('This session is being continued from a previous conversation that ran out of context. '
                            'The summary below covers')
HERMES_SYSTEM_KINDS = frozenset({'model_switch', 'personality_switch', 'async_delegation_complete',
                               'process_complete', 'auto_continue'})


def provider(row):
    p = row.get('program')
    if p in AGY_PROGRAMS:
        return 'antigravity'
    return {'codex':'codex','codex-cli':'codex','claude':'claude','claude-code':'claude',
            'dsh':'dsh','hermes':'hermes'}.get(p)


def parse(raw):
    try:
        value=json.loads(raw)
        return value if isinstance(value,dict) else {}
    except (ValueError,UnicodeError,RecursionError):return {}


def epoch(value, divisor=1):
    try:
        if isinstance(value,bool):return ''
        return datetime.fromtimestamp(float(value)/divisor,timezone.utc).isoformat().replace('+00:00','Z')
    except (ValueError,TypeError,OverflowError,OSError):return ''


def text_event(text,role,ts,*,queued=False):
    if not isinstance(text,str) or not text.strip():return None
    event=dict(kind='text',role=role,text=text[:MAX_TEXT],truncated=len(text)>MAX_TEXT,ts=ts)
    return received_input(event, queued=queued)


def input_event(content, provider, ts):
    images = sum(native_image(block,provider) for block in content[:MAX_BLOCKS]) if isinstance(content,list) else 0
    text = blocks_text(content)
    event = text_event(text or ('[image attachment]' if images else ''),'user',ts)
    if event and images:
        marker = 'prefix' if provider=='dsh' else 'none'
        event.update(input_image_count=images, input_image_marker=marker if text else 'single')
    return event


def tool_event(name,ts,*,result=False,failed=False):
    if not isinstance(name,str):name='Tool'
    # Keep the PC/mobile image renderers on the established delivery name.
    if name=='mcp__agentstack__show_files':name='mcp__orrery_mail__show_files'
    return dict(kind='tool_result' if result else 'tool',role='assistant',
                text=(name[:160]+(' · failed' if failed else ' · completed')) if result else name[:160],ts=ts)


def recorded_call(name, args, call_id, ts):
    event = sent(tool_event(name, ts), name, args)
    step = tool_call(call_id, name, parse(args) if isinstance(args, str) else args, ts)
    if step:
        event['step'] = step
    return event


def recorded_result(name, call_id, ts, *, failed):
    event = tool_event(name, ts, result=True, failed=failed)
    step = tool_result(call_id, ts, failed=failed)
    if step:
        event['step'] = step
    return event


def blocks_text(content):
    if isinstance(content,str):return content
    if not isinstance(content,list):return ''
    # One character over the limit tells the caller that the text was cut, so no part is dropped before that.
    return '\n'.join(b['text'][:MAX_TEXT+1] for b in content if isinstance(b,dict)
        and b.get('type')=='text' and isinstance(b.get('text'),str))[:MAX_TEXT+1]


def is_claude_summary(text, item):
    origin = item.get('origin')
    human = isinstance(origin, dict) and origin.get('kind') == 'human'
    return item.get('isCompactSummary') is True or ('isCompactSummary' not in item and
        not human and isinstance(text, str) and text.lstrip().startswith(CLAUDE_COMPACTION_PREFIX))


def compacted_context(ts):
    return dict(kind='system', role='system', text='Context compacted', ts=ts,
                system_detail='Earlier context was summarized.')


def claude_pasted_text(text):
    """Unwrap one native paste envelope; leave mixed or nested text literal."""
    match = re.fullmatch(r'\s*<pasted_content id="([A-Za-z0-9_-]{1,128})">(.*)</pasted_content id="\1">\s*',
                         text, re.DOTALL)
    if not match or re.search(r'</?pasted_content\b', match[2]):
        return text
    return re.sub(r'\A\r?\n|\r?\n\Z', '', match[2])


def claude_text(text, role, ts, item, *, queued=False):
    """Keep harness notices out of human prompts and send matching."""
    if role != 'user' or not isinstance(text, str):
        return text_event(text, role, ts)
    origin = item.get('origin')
    origin = origin.get('kind') if isinstance(origin, dict) else None
    body = text.lstrip()[:MAX_TEXT]
    # The native marker is authoritative. Only unmarked older records need
    # the stock prefix; an explicitly human prompt stays a human prompt.
    if is_claude_summary(text, item):
        return dict(kind='system', role='system', text='Context compacted', ts=ts,
                    system_detail=text[:MAX_TEXT], truncated=len(text)>MAX_TEXT)
    # An explicit human origin wins over tag-looking text in a prompt. Older
    # CLI versions lack origin, so only a leading known tag is a fallback.
    if origin == 'human' or not (item.get('promptSource') == 'system' or
            origin in {'task-notification', 'system'} or
            body.startswith(('<task-notification>', '<system-reminder>'))):
        return text_event(claude_pasted_text(text), role, ts, queued=queued)
    def field(name):
        start = body.find('<' + name + '>')
        if start < 0:
            return ''
        start += len(name) + 2
        end = body.find('</' + name + '>', start)
        return html.unescape(body[start:end]).strip() if end >= 0 else ''
    status = None
    if body.startswith('<task-notification>') or origin == 'task-notification':
        status = field('status')
        title = {'completed': 'Background task completed', 'failed': 'Background task failed',
                 'running': 'Background task running'}.get(status, 'Background task update')
        summary = field('summary')
        name = re.match(r'Background (?:command|task) "([^"\n]{1,200})"', summary)
        if name:
            short = ' '.join(name[1].split())
            title += ' · ' + short[:48] + ('…' if len(short) > 48 else '')
        detail = '\n'.join(value for value in [summary,
            'Status: ' + status if status else '',
            'Output: ' + field('output-file') if field('output-file') else ''] if value)
    else:
        title = 'System notice'
        detail = field('system-reminder') or body
    event = dict(kind='system', role='system', text=title, ts=ts,
                 system_detail=detail[:MAX_TEXT], truncated=len(text)>MAX_TEXT)
    if status == 'failed':
        event['task_failed'] = True
    return event


def claude_queued_prompt(item, *, include_notices=False):
    if item.get('type') != 'attachment':
        return None
    queued = item.get('attachment')
    if (not isinstance(queued, dict) or queued.get('type') != 'queued_command'
            or queued.get('isMeta') or not isinstance(queued.get('origin'), dict)):
        return None
    mode, origin = queued.get('commandMode'), queued['origin'].get('kind')
    if mode == 'prompt' and origin == 'human':
        return queued
    # Notices share delivery IDs with remove receipts, but must never be
    # used as the source of an input image or other user attachment.
    if include_notices and mode == origin == 'task-notification' and isinstance(queued.get('prompt'), str):
        return queued
    return None


def claude_queue_id(value):
    return opaque(value) if isinstance(value, str) and value.isprintable() else None


def claude_queue_operation(item, sid):
    if item.get('sessionId', sid) != sid or item.get('isSidechain') or item.get('isMeta'):
        return None
    operation, content = item.get('operation'), item.get('content')
    ts = item.get('timestamp')
    if not isinstance(ts, str) or not ts:
        return None
    if operation == 'popAll' and content is None:
        return dict(kind='queue_withdraw', text='', ts=ts[:128])
    raw = blocks_text(content)
    text = claude_pasted_text(raw)
    if not text.strip() or len(text) > MAX_TEXT:
        return None
    # The queue has no origin on older CLIs. A paste or a mention of the
    # opening tag is not a notification. Never match a notice to a typed send.
    body = raw.strip()
    origin = item.get('origin')
    # A peer's meta attachment arrives later. Suppress both queue records
    # immediately, but keep explicit human input and questions quoting the tag.
    if (body.endswith('</agent-message>') and
            re.match(r'<agent-message\s+from="[^"<>]+"[^>]*>\s*\[Subagent hand-back\]', body) and
            not (isinstance(origin, dict) and origin.get('kind') == 'human')):
        return None
    marked = isinstance(origin, dict) and origin.get('kind') in ('task-notification', 'system')
    wrapped = any(body.startswith('<' + tag + '>') and body.endswith('</' + tag + '>')
                  for tag in ('task-notification', 'system-reminder'))
    notice = None
    if marked or wrapped or item.get('promptSource') == 'system':
        projected = claude_text(raw, 'user', ts[:128], item)
        if projected['kind'] == 'system':
            if operation != 'remove' or item.get('reason') != 'absorbed_mid_turn':
                return None
            notice = projected
    if operation == 'enqueue':
        return dict(kind='queue_enqueue', text=text, ts=ts[:128])
    if operation in ('popOne', 'popAll') or (operation == 'remove' and item.get('reason') != 'absorbed_mid_turn'):
        return dict(kind='queue_withdraw', text=text, ts=ts[:128])
    if operation == 'remove':
        delivery = claude_queue_id(item.get('deliveryId') or item.get('commandUuid'))
        if delivery:
            event = notice or dict(kind='text', role='user', text=text, ts=ts[:128])
            return dict(event, step_boundary=True, queue_delivery=delivery, queue_fallback=True)
    return None


AGY_REQUEST_START = '<USER_REQUEST>\n'
AGY_REQUEST_END = '\n</USER_REQUEST>'
# Gemini can go on after its answer and write the next input itself, whole and in the
# form of this record. It is set apart, so that it is not taken for a received message.
# An answer that shows this form goes on after it, or closes its code block.
AGY_MADE_UP = re.compile(r'(?:^|\n)(user\n<USER_REQUEST>\n(?:(?!</USER_REQUEST>).)*</USER_REQUEST>'
                         r'(?:\n<ADDITIONAL_METADATA>(?:(?!</ADDITIONAL_METADATA>).)*</ADDITIONAL_METADATA>)?)\s*\Z', re.S)
MADE_UP_DETAIL = ('The answer ends with this text, in the form of a received message. It was not '
                  'compared with the Mail history, and it can be a quotation. '
                  'The agent may act on it, so check what it does next.\n\n')
AGY_NOTICE_CUT = re.compile(r'\n<truncated [0-9]+ bytes>\r?(?:\n[^\n]*|\Z)')
AGY_LAUNCH_TRIGGER = re.compile(r'Begin the ORRERY task [a-f0-9]{12}\Z')
AGY_UUID = re.compile(r'[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}\Z')
AGY_TRANSCRIPTS = frozenset({'transcript.jsonl','transcript_full.jsonl'})
AGY_TOOL_NAME = re.compile(r'[A-Za-z0-9_.:-]{1,160}\Z')
AGY_RESULT_HEADER = re.compile(r'\ACreated At: [^\n]+\nCompleted At: [^\n]+(?:\n|$)')


def agy_field(args, key, kind=str):
    """Read one argument; newer records store each value as JSON text.

    Decode once, and only to the expected type. A plain value stays as it is.
    """
    value = args.get(key)
    if isinstance(value, str) and value[:1] == ('"' if kind is str else '{'):
        try:
            decoded = json.loads(value)
        except (ValueError, RecursionError):
            return value
        if isinstance(decoded, kind):
            return decoded
    return value


def agy_tool(call):
    if not isinstance(call, dict):
        return None, None
    name, args = call.get('name'), call.get('args')
    if not isinstance(name, str) or not AGY_TOOL_NAME.fullmatch(name):
        return None, None
    if name == 'call_mcp_tool' and isinstance(args, dict):
        server, tool = agy_field(args, 'ServerName'), agy_field(args, 'ToolName')
        if all(isinstance(value, str) and AGY_TOOL_NAME.fullmatch(value) for value in (server, tool)):
            prefix = 'mcp__' + server.replace('-', '_') if server in ('orrery-mail', 'agentstack') else 'mcp:' + server
            return prefix + '__' + tool, agy_field(args, 'Arguments', dict)
    if name == 'read_file' and isinstance(args, dict):
        return name, {'path': agy_field(args, 'Path') or agy_field(args, 'path')}
    if name in {'view_file', 'view_image'} and isinstance(args, dict):
        return name, {'path': agy_field(args, 'AbsolutePath') or agy_field(args, 'Path') or agy_field(args, 'path')}
    return name, args


def agy_input_events(request, ts):
    """Keep queued prompts together between single-line Telemetry notices."""
    events = []
    notices = []
    line = 0
    start = 0
    for header in QUEUED_HEADER.finditer(request):
        at = header.start()
        if at < start or (at and request[at - 1] != '\n'):
            continue
        if request.endswith(AGY_REQUEST_START, 0, at):
            continue  # A copied record inside a prompt, not a notice of its own.
        end = request.find('\n', at)
        if end < 0:
            end = len(request)
        elif cut := AGY_NOTICE_CUT.match(request, end):
            # Antigravity inserts the byte count and the notice's remaining tail.
            end = cut.end()
        notice = text_event(request[at:end], 'user', ts)
        if notice['kind'] != 'mail':
            continue
        prompt = text_event(request[start:at].removesuffix('\n'), 'user', ts)
        # Reserve a cursor slot for the remainder of an unusually long batch.
        needed = 2 if prompt else 1
        if end + 1 < len(request):
            needed += 1
        if len(events) + needed > MAX_BLOCKS:
            rest = request[start:]
            events.append(dict(kind='text', role='user', text=rest[:MAX_TEXT],
                               truncated=len(rest) > MAX_TEXT, ts=ts))
            return list(enumerate(events))
        if prompt:
            events.append(prompt)
        events.append(notice)
        # Line spans survive a browser's UTF-16 indexing and CRLF normalization.
        first = line + request.count('\n', start, at)
        line = first + request.count('\n', at, end) + 1
        notices.append((first, line))
        start = end + 1
    if tail := text_event(request[start:], 'user', ts):
        events.append(tail)
    # Keep each prompt's own cursor. Only the reader with pending sends knows
    # whether a notice belongs to a literal paste or separates two prompts.
    if start and '\n' in request and len(request) <= MAX_TEXT:
        events[0].update(input_text=request, input_notices=notices)
    return list(enumerate(events))


def agy_normalize(item):
    """Provider log projection. Hide model-only scaffolding and tool payloads."""
    if type(item.get('step_index')) is not int or item['step_index'] < 0:
        return []
    kind, source, status = (item.get(key) for key in ('type', 'source', 'status'))
    if status != 'DONE':
        return []  # The interactive transcript publishes confirmed steps.
    ts = item.get('created_at')
    if not isinstance(ts, str) or len(ts) > 128:
        return []
    content = item.get('content')
    truncated = item.get('truncated_fields')
    cut_content = isinstance(truncated, list) and 'content' in truncated
    if kind == 'USER_INPUT' and source == 'USER_EXPLICIT':
        if not isinstance(content, str) or not content.startswith(AGY_REQUEST_START):
            return []
        request, close, suffix = content[len(AGY_REQUEST_START):].rpartition(AGY_REQUEST_END)
        if not close and cut_content:
            return [(0, dict(kind='text', role='user', ts=ts, truncated=True,
                             text='Input shortened by Antigravity.'))]
        if not close or suffix and not suffix.startswith('\n<ADDITIONAL_METADATA>'):
            return []
        if request.strip() == '/compact':
            return []  # The confirmed checkpoint is the visible event.
        return agy_input_events(request, ts)
    if kind == 'PLANNER_RESPONSE' and source == 'MODEL':
        made_up = AGY_MADE_UP.search(content) if isinstance(content, str) and not cut_content else None
        event = text_event(content[:made_up.start()] if made_up else content, 'assistant', ts)
        events = [(0, event)] if event else []
        model = recorded_model(item.get('model'))
        if event and model:
            event['model'] = model
        if event and cut_content:
            event['truncated'] = True
        slot, calls = 0, item.get('tool_calls')
        for slot, call in enumerate(calls[:MAX_BLOCKS-1] if isinstance(calls, list) else [], 1):
            name, args = agy_tool(call)
            if name:
                event = recorded_call(name, args, f"antigravity:{item['step_index']}:{slot}", ts)
                # The record proves the request. Generic results have no call ID.
                if step := event.get('step'):
                    step.update(phase='complete', status='observed')
                events.append((slot, event))
        if made_up:  # Last, so that the number of a call stays its place in tool_calls.
            detail = MADE_UP_DETAIL + made_up[1]
            events.append((slot + 1, dict(kind='system', role='system', ts=ts, task_failed=True,
                                          text='Looks like a received message · written by the agent',
                                          system_detail=detail[:MAX_TEXT], truncated=len(detail) > MAX_TEXT)))
        return events
    if kind == 'GENERIC' and source == 'MODEL' and isinstance(content, str) and AGY_RESULT_HEADER.match(content):
        # agy 1.5.16 does not put a call ID or exit verdict in this record.
        body = AGY_RESULT_HEADER.sub('', content, count=1)
        event = dict(kind='tool_result', role='assistant', text='Tool result', ts=ts)
        if result_error(body):
            event['failed'] = True
        return [(0, event)]
    if kind == 'CHECKPOINT' and source == 'SYSTEM':
        return [(0, dict(kind='system', role='system', text='Context compacted', ts=ts,
                         system_detail='Antigravity recorded a context checkpoint.'))]
    return []


def agy_first_task(records, end):
    """Coalesce the launch trigger and the immediately injected first request."""
    if not records or records[0][0] != 0:
        return records, end
    first = parse(records[0][2])
    if (first.get('step_index') != 0 or first.get('type') != 'USER_INPUT'
            or first.get('source') != 'USER_EXPLICIT'):
        return records, end
    events = agy_normalize(first)
    if not events or not AGY_LAUNCH_TRIGGER.fullmatch(events[0][1]['text']):
        return records, end
    if len(records) == 1:
        # The SDK can append the second row after a reader has polled. Keep
        # the cursor at the trigger until its replacement (or the next row) arrives.
        return [], 0
    injected = parse(records[1][2])
    if (type(injected.get('step_index')) is int and injected['step_index'] == 1
            and injected.get('type') == 'USER_INPUT'
            and injected.get('source') == 'SYSTEM_SDK'):
        request = dict(injected, step_index=0, source='USER_EXPLICIT', created_at=first['created_at'])
        if agy_normalize(request):
            records[:2] = [(0, 0, json.dumps(request).encode(), records[1][3])]
    return records, end


def normalize(item,p,sid):
    """Return (block-index,event) pairs; hidden/reasoning/raw tool bodies excluded."""
    if p == 'antigravity':
        # The step index survives a preceding JSONL line changing length.
        return [(slot, dict(event, step_index=item['step_index'])) for slot, event in agy_normalize(item)]
    out=[]
    def add(index,event):
        if event:out.append((index,mark_step_boundary(event) if p=='claude' else event))
    if p=='claude':
        if (item.get('sessionId')!=sid or item.get('isSidechain') or
                item.get('isMeta') and not (item.get('type')=='user' and item.get('isCompactSummary') is True)):return []
        role=item.get('type');message=item.get('message')
        queued=claude_queued_prompt(item, include_notices=True)
        if role=='attachment':
            if queued is None:
                return []
            role='user';message=dict(role=role,content=queued.get('prompt'))
            item=dict(item,origin=queued['origin'],timestamp=queued.get('timestamp') or item.get('timestamp'))
        if role not in {'user','assistant'} or not isinstance(message,dict) or message.get('role')!=role:return []
        content=message.get('content');ts=str(item.get('timestamp') or '')[:128]
        summary=blocks_text(content) if role=='user' and isinstance(content,list) else None
        if summary is not None and is_claude_summary(summary,item):
            add(0,claude_text(summary,role,ts,item));return out
        if isinstance(content,str):add(0,claude_text(content,role,ts,item,queued=queued is not None))
        elif isinstance(content,list):
            images=[]
            first_text=None
            for i,b in enumerate(content[:MAX_BLOCKS]):
                if not isinstance(b,dict):continue
                if b.get('type')=='text':
                    event=claude_text(b.get('text'),role,ts,item,queued=queued is not None)
                    if first_text is None and event and event['role']=='user' and event['kind']=='text':first_text=i
                    add(i,event)
                elif b.get('type')=='thinking' and role=='assistant' and item.get('thinkingDisplay')=='updates':
                    event=text_event(b.get('thinking'),role,ts)
                    if event:
                        event['variant']='update'
                        add(i,event)
                elif b.get('type')=='tool_use' and role=='assistant':
                    event=sent(tool_event(b.get('name'),ts),b.get('name'),b.get('input'))
                    step=claude_call(b,ts)
                    if step:event['step']=step
                    add(i,event)
                elif b.get('type')=='tool_result' and role=='user':
                    event=tool_event('Tool result',ts,result=True,
                                     failed=bool(b.get('is_error')) or result_error(b.get('content')))
                    step=claude_result(b,ts)
                    if step:event['step']=step
                    add(i,event)
                elif b.get('type')=='image' and role=='user':images.append(i)
                elif b.get('type') in ('image','document'):add(i,text_event('[attachment]',role,ts))
            if images:
                # Keep the text block's original ID. With image-only input,
                # the first attachment already owned the visible record.
                if first_text is None:
                    add(images[0],text_event('[attachment]',role,ts));out.sort(key=lambda pair:pair[0])
                owner=images[0] if first_text is None else first_text
                event=next(event for index,event in out if index==owner)
                event.update(input_image_count=len(images),input_image_marker='single' if first_text is None else 'prefix',
                             input_image_blocks=[index for index in images if index!=owner])
    elif p=='dsh':
        if item.get('surfaceOp','append')!='append':return []
        kind=item.get('type');data=item.get('data');ts=epoch(item.get('time'),1000)
        if not isinstance(data,dict):return []
        if (kind=='compaction/end' and isinstance(data.get('compactionId'),str)
                and data['compactionId'] and 'error' not in data):
            add(0,compacted_context(ts))
        elif kind=='user/message' and isinstance(data.get('source'),dict) and data['source'].get('kind')=='user':
            content=data.get('content')
            add(0,input_event(content,'dsh',ts))
        elif kind=='assistant/message' and isinstance(data.get('message'),dict):
            add(0,text_event(blocks_text(data['message'].get('content')),'assistant',ts))
        elif kind=='tool/call':
            add(0,recorded_call(data.get('name'),data.get('arguments'),data.get('callId'),ts))
        elif kind=='tool/result' and isinstance(data.get('message'),dict):
            result=data['message']
            add(0,recorded_result('Tool result',result.get('toolCallId'),ts,
                                  failed=bool(result.get('isError')) or result_error(result.get('content'))))
    elif p=='hermes':
        ts=epoch(item.get('timestamp'));role=item.get('role')
        if item.get('_compressed_summary')==1:
            return [(0,compacted_context(ts))]
        if role=='user' and item.get('display_kind') in HERMES_SYSTEM_KINDS and isinstance(item.get('content'),str):
            text=item['content']
            add(0,dict(kind='system',role='system',text='System notice',ts=ts,
                       system_detail=text[:MAX_TEXT],truncated=len(text)>MAX_TEXT))
        elif role=='user':
            content=hermes_content(item.get('content'))
            add(0,input_event(content,'hermes',ts))
        elif role=='assistant':add(0,text_event(item.get('content'),role,ts))
        if role=='assistant':
            calls=item.get('tool_calls')
            if isinstance(calls,str):
                try:calls=json.loads(calls)
                except ValueError:calls=[]
            for i,call in enumerate(calls[:MAX_BLOCKS] if isinstance(calls,list) else []):
                if isinstance(call,dict) and isinstance(call.get('function'),dict):
                    function=call['function']
                    add(i+1,recorded_call(function.get('name'),function.get('arguments'),call.get('id'),ts))
        elif role=='tool':
            failed=result_error(item.get('content'))
            add(0,recorded_result(item.get('tool_name') or 'Tool result',item.get('tool_call_id'),ts,failed=failed))
    # Model metadata belongs to the record, even when it has many text blocks.
    assistant_text=[event for _,event in out if event.get('kind')=='text' and event.get('role')=='assistant']
    if assistant_text:
        if p=='claude':value=item['message'].get('model')
        elif p=='dsh':value=item['data']['message'].get('model')
        else:value=item.get('model') or parse(item.get('display_metadata') or '{}').get('model')
        model=recorded_model(value)
        if model:
            for event in assistant_text:event['model']=model
    return out


def artifact_item(item,p,index,event=None):
    """既知の tool と入力画像の記録だけを渡す。通常の文を引数と解釈しない。"""
    name=value=None
    queued=claude_queued_prompt(item) if p=='claude' else None
    if p=='claude' and (item.get('type')=='user' or queued is not None):
        content=queued.get('prompt') if queued is not None else item.get('message',{}).get('content')
        if isinstance(content,list):
            attachments=(event or {}).get('input_image_blocks')
            if attachments:content=[content[block] for block in sorted([index,*attachments])]
            else:content=content[index:index+1]
        return dict(type='recorded_user_input',provider=p,content=content)
    if p=='dsh' and item.get('type')=='user/message' and item.get('data',{}).get('source',{}).get('kind')=='user':
        return dict(type='recorded_user_input',provider=p,content=item['data'].get('content'))
    if p=='hermes' and item.get('role')=='user' and index==0:
        return dict(type='recorded_user_input',provider=p,content=hermes_content(item.get('content')))
    if p=='claude':
        content=item.get('message',{}).get('content')
        if isinstance(content,list) and index<len(content) and isinstance(content[index],dict):
            block=content[index]
            if block.get('type')=='tool_use':name,value=block.get('name'),block.get('input')
    elif p=='dsh':
        data=item.get('data',{})
        if item.get('type')=='tool/call':name,value=data.get('name'),data.get('arguments')
        elif item.get('type')=='tool/result':
            # Only dsh-tool-fs's documented result diff shape, never generic meta.
            return dict(type='recorded_fs_result',diffs=data.get('meta',{}).get('diffs',[]) if isinstance(data.get('meta'),dict) else [])
    elif p=='hermes' and index:
        calls=item.get('tool_calls')
        if isinstance(calls,str):
            try:calls=json.loads(calls)
            except ValueError:return {}
        if isinstance(calls,list) and index<=len(calls) and isinstance(calls[index-1],dict):
            f=calls[index-1].get('function',{})
            if isinstance(f,dict):name,value=f.get('name'),f.get('arguments')
    elif p=='antigravity' and index and item.get('type')=='PLANNER_RESPONSE':
        calls=item.get('tool_calls')
        if isinstance(calls,list) and index<=len(calls):
            call=calls[index-1]
            name,value=agy_tool(call)
            if image := image_read_path(name, value):
                return dict(type='recorded_image_read',path=image)
            if (not isinstance(call,dict) or call.get('name')!='call_mcp_tool'
                    or name not in ('mcp__orrery_mail__show_files','mcp__agentstack__show_files')
                    or not isinstance(value,dict)):
                return {}
    if not isinstance(name,str):return {}
    return dict(type='response_item',payload=dict(type='function_call',name=name,
                arguments=value if isinstance(value,str) else json.dumps(value)))


# (device, inode, session id) -> cwd of a compacted Claude file's first message.
COMPACTED_CWD={}


class Reader:
    def __init__(self,row,stream):
        self.row,self.stream,self.path=row,stream,row['transcript_path']
        self.provider=provider(row);self.sid=row.get('history_session_id');self.cwd=None;self.db=None;self.frames={};self.data_start=(0,0,0);self.last_fingerprint=None
        st=os.fstat(stream.fileno())
        binding=conversation_binding(row) if self.provider=='claude' else row.get('history_receipt_ts')
        self.binding_id=hashlib.sha256(json.dumps([self.path,self.sid,binding,self.provider]).encode()).hexdigest()[:24]
        self.file_id=hashlib.sha256(json.dumps([self.path,st.st_dev,st.st_ino,self.sid,
             binding,self.provider]).encode()).hexdigest()[:24]
        self.size=st.st_size
        if self.provider=='codex':return
        if not isinstance(self.sid,str) or not self.sid or len(self.sid)>256:raise HistoryUnavailable('invalid_binding')
        if self.provider=='hermes':self.open_db()
        else:self.check_header()

    def fileno(self):return self.stream.fileno()
    def cursor(self,loc):return self.file_id+':'+':'.join(map(str,loc))
    def location(self,value):
        if value is None:return None
        match=NATIVE_CURSOR.fullmatch(value)
        if not match:raise HistoryUnavailable('invalid_cursor')
        pos,line,block=map(int,match.groups()[1:])
        if block>MAX_BLOCKS or line>MAX_SCAN:raise HistoryUnavailable('invalid_cursor')
        if match[1]!=self.file_id or pos>self.size:raise HistoryUnavailable('history_changed')
        return pos,line,block

    def assert_source_path(self):
        """Current regular pathname and no-follow walk must match the pinned FD."""
        try:
            pinned=os.fstat(self.fileno());current=os.lstat(self.path)
            if (not stat.S_ISREG(current.st_mode) or
                    (pinned.st_dev,pinned.st_ino)!=(current.st_dev,current.st_ino)):
                raise HistoryUnavailable('history_unconfirmed')
            with open_bound_transcript(self.path) as stream:
                walked=os.fstat(stream.fileno())
                if (pinned.st_dev,pinned.st_ino)!=(walked.st_dev,walked.st_ino):
                    raise HistoryUnavailable('history_unconfirmed')
        except (OSError,HistoryUnavailable):
            raise HistoryUnavailable('history_unconfirmed') from None

    def assert_identity(self):
        if self.provider=='hermes':self.assert_source_path()
        else:
            # Avoid the Codex filename/header check for other native providers.
            with open_bound_transcript(self.path) as current:
                a,b=os.fstat(self.fileno()),os.fstat(current.fileno())
                if (a.st_dev,a.st_ino)!=(b.st_dev,b.st_ino):raise HistoryUnavailable('history_changed')
        if self.provider=='codex':assert_transcript_identity(self.path,self.stream)
        elif self.provider!='hermes':self.check_header()
        elif not self.db.execute('SELECT 1 FROM sessions WHERE id=? AND source=?',(self.sid,'cli')).fetchone():
            raise HistoryUnavailable('history_changed')

    def frame(self,offset,*,data=None,decode=True):
        """Bound physical block walk before bounded streaming decompression.

        Zstd format: 3-byte little-endian block header, last/type/size bits.
        https://github.com/facebook/zstd/blob/dev/doc/zstd_compression_format.md
        A torn final frame stays pending and never advances the cursor.
        """
        if zstd is None:raise HistoryUnavailable('dsh_decoder_unavailable')
        data=os.pread(self.fileno(),MAX_SCAN+1,offset) if data is None else data
        if len(data)<5:return None
        if data[:4]!=MAGIC:raise HistoryUnavailable('history_format_unsupported')
        try:
            header=zstd.frame_header_size(data[:18])
            if len(data)<header:return None
            params=zstd.get_frame_parameters(data[:header])
            if params.window_size>MAX_SCAN:raise HistoryUnavailable('record_too_large')
        except zstd.ZstdError:raise HistoryUnavailable('history_format_unsupported') from None
        end=header
        while True:
            if end+3>len(data):return None
            bits=int.from_bytes(data[end:end+3],'little');end+=3
            last,kind,length=bits&1,(bits>>1)&3,bits>>3
            if kind==3:raise HistoryUnavailable('history_format_unsupported')
            end+=1 if kind==1 else length
            if end>MAX_SCAN:raise HistoryUnavailable('record_too_large')
            if end>len(data):return None
            if last:break
        end+=4 if params.has_checksum else 0
        if end>len(data):return None
        if not decode:return offset+end
        try:
            with zstd.ZstdDecompressor(max_window_size=MAX_SCAN).stream_reader(io.BytesIO(data[:end])) as reader:
                decoded=reader.read(MAX_SCAN+1)
            if len(decoded)>MAX_SCAN:raise HistoryUnavailable('record_too_large')
            return decoded,offset+end
        except zstd.ZstdError:raise HistoryUnavailable('history_format_unsupported') from None

    def check_header(self):
        if self.provider=='antigravity':
            # No UUID header. The authoritative receipt binds the UUID-named
            # directory, and the reader pins and revalidates its regular file.
            self.cwd=self.row.get('history_workspace')
            return
        if self.provider=='dsh' and self.path.endswith('.zstd'):
            frame=self.frame(0)
            if frame is None:raise HistoryUnavailable('history_pending')
            raw=frame[0][:MAX_RECORD].split(b'\n',1)[0];header=parse(raw)
            first_line=frame[0].find(b'\n')+1
            self.data_start=(0,first_line,0) if first_line<len(frame[0]) else (frame[1],0,0)
            if header.get('type')!='session' or header.get('version')!=4:raise HistoryUnavailable('history_format_unsupported')
            if header.get('id')!=self.sid:raise HistoryUnavailable('history_changed')
        else:
            data=os.pread(self.fileno(),min(MAX_SCAN,256*1024),0)
            header=None
            for raw in data.splitlines()[:64]:
                item=parse(raw)
                if self.provider=='dsh':header=item;break
                # A compacted Claude file copies large file snapshots ahead of
                # its first message; `derived-from` names the file before them.
                if item.get('type') in {'user','assistant'} or (
                        self.provider=='claude' and item.get('type')=='derived-from' and 'sessionId' in item):
                    header=item;break
            if header is None:raise HistoryUnavailable('history_pending')
            if self.provider=='claude':
                if header.get('sessionId')!=self.sid:raise HistoryUnavailable('history_changed')
                # Previews resolve relative paths from the first message's cwd.
                if header.get('type')=='derived-from':header=self.first_claude_message()
            else:
                if header.get('type')!='session' or header.get('version')!=4:raise HistoryUnavailable('history_format_unsupported')
                if header.get('id')!=self.sid:raise HistoryUnavailable('history_changed')
                self.data_start=(data.find(b'\n')+1,0,0)
        self.cwd=header.get('cwd')

    def first_claude_message(self):
        # Every page checks the header several times: scan the megabytes once
        # per file. A miss is not kept, the message may still be on its way.
        info=os.fstat(self.fileno());key=(info.st_dev,info.st_ino,self.sid)
        if key not in COMPACTED_CWD:
            for raw in os.pread(self.fileno(),MAX_SCAN,0).split(b'\n'):
                item=parse(raw)
                if item.get('type') in {'user','assistant'} and item.get('sessionId')==self.sid:
                    COMPACTED_CWD[key]=item.get('cwd');break
        return {'cwd':COMPACTED_CWD.get(key)}

    def open_db(self):
        # SQLite ro supports committed WAL. immutable=1 would hide WAL records.
        # Pin/check the DB and existing sidecars; never instantiate Hermes/migrate.
        for suffix in ('-wal','-shm'):
            side=self.path+suffix
            if os.path.lexists(side):
                with open_bound_transcript(side):pass
        # A same-UID process already able to read the DB can hide an ABA inside
        # connect. These path checks do not claim to prevent that case.
        self.assert_source_path()
        self.db=sqlite3.connect('file:'+quote(self.path,safe='/')+'?mode=ro',uri=True,timeout=.15,check_same_thread=False)
        try:
            self.assert_source_path()
            self.db.execute('PRAGMA query_only=ON');self.db.execute('PRAGMA trusted_schema=OFF')
            self.db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH,MAX_SCAN)
            deadline=time.monotonic()+.5;steps=[0]
            def budget():
                steps[0]+=1000
                return int(steps[0]>500_000 or time.monotonic()>deadline)
            self.db.set_progress_handler(budget,1000)
            for table in ('sessions','messages'):
                if self.db.execute('SELECT type FROM sqlite_master WHERE name=?',(table,)).fetchone()!=('table',):
                    raise HistoryUnavailable('history_format_unsupported')
            self.db.execute('BEGIN')
            columns={row[1] for row in self.db.execute('PRAGMA table_info(sessions)')}
            if {'ended_at','end_reason'}<=columns:
                meta=self.db.execute('''SELECT cwd, CASE WHEN end_reason='compression' THEN ended_at END
                    FROM sessions WHERE id=? AND source=?''',(self.sid,'cli')).fetchone()
            else:
                meta=self.db.execute('SELECT cwd, NULL FROM sessions WHERE id=? AND source=?',(self.sid,'cli')).fetchone()
            if not meta:raise HistoryUnavailable('history_unconfirmed')
            self.cwd=meta[0];self.compression_end=meta[1];self.assert_identity()
        except BaseException:
            self.db.close();self.db=None;raise

    def json_records(self,start,end,forward=False):
        data=os.pread(self.fileno(),max(0,end-start),start)
        if forward and len(data)>=MAX_SCAN and b'\n' not in data:
            raise HistoryUnavailable('record_too_large')
        if start and os.pread(self.fileno(),1,start-1)!=b'\n':
            n=data.find(b'\n')
            if n<0:return [],start,start
            start+=n+1;data=data[n+1:]
        records=[];pos=start
        for raw in data.splitlines(keepends=True):
            if not raw.endswith(b'\n'):break
            nxt=pos+len(raw)
            records.append((pos,0,raw,nxt))
            pos=nxt
        if self.provider == 'antigravity':
            records,pos = agy_first_task(records,pos)
        return records,start,pos

    def zstd_records(self,start,end,forward):
        frames=[];decoded_bytes=0;first=last=start
        if forward:
            data=os.pread(self.fileno(),end-start,start)
            pos=start
            for _ in range(512):
                if pos>=end:break
                frame=self.frame(pos,data=memoryview(data)[pos-start:])
                if frame is None:
                    if pos==start and end<self.size:raise HistoryUnavailable('record_too_large')
                    break
                raw,nxt=frame
                if nxt>end or decoded_bytes+len(raw)>MAX_SCAN:break
                decoded_bytes+=len(raw);frames.append((pos,raw,nxt));last=nxt;pos=nxt
        else:
            data=os.pread(self.fileno(),end-start,start);candidates=[];at=len(data)
            # Examine at most 8192 recent candidates, never a list proportional
            # to arbitrarily dense magic bytes in a corrupt compressed block.
            for _ in range(8192):
                at=data.rfind(MAGIC,0,at)
                if at<0:break
                candidates.append(start+at)
            chain_end=None;last=None
            for pos in candidates:
                candidate=memoryview(data)[pos-start:]
                try:nxt=self.frame(pos,data=candidate,decode=False)
                except HistoryUnavailable:
                    continue  # Possible magic bytes inside a compressed block.
                if nxt is None:
                    if chain_end is None:chain_end=pos;last=pos
                    continue
                if chain_end is not None and nxt!=chain_end:continue
                if chain_end is None and nxt!=end:
                    # Once a valid frame identifies the next native boundary,
                    # corruption there is an error; a torn last frame is pending.
                    if self.frame(nxt,data=memoryview(data)[nxt-start:],decode=False) is not None:continue
                    chain_end=nxt;last=nxt
                raw,_=self.frame(pos,data=candidate)
                if decoded_bytes+len(raw)>MAX_SCAN or len(frames)>=512:break
                decoded_bytes+=len(raw);frames.append((pos,raw,nxt));chain_end=pos;first=pos
                if last is None:last=nxt
            frames.reverse()
            if last is None:
                if start==0:self.frame(0)  # Explicit corruption/unsupported error.
                return [],start,start
        records=[]
        self.frames={frame:(raw,nxt) for frame,raw,nxt in frames}
        for frame,raw,nxt in frames:
            offset=0
            for line in raw.splitlines(keepends=True):
                if not line.endswith(b'\n'):raise HistoryUnavailable('history_format_unsupported')
                records.append((frame,offset,line,nxt))
                offset+=len(line)
        return records,first,last

    def zstd_backward(self,start,end,bounds):
        """Records of the frame chain ending at `end`, newest first, decoded lazily.

        The same chain walk and budgets as zstd_records(forward=False); a caller
        that stops early leaves older frames undecoded. `bounds` receives the
        oldest decoded frame and the chain end, as zstd_records returns them.
        """
        data=os.pread(self.fileno(),end-start,start);candidates=[];at=len(data)
        bounds.update(first=start,last=start)
        for _ in range(8192):
            at=data.rfind(MAGIC,0,at)
            if at<0:break
            candidates.append(start+at)
        chain_end=None;last=None;decoded_bytes=0;count=0;self.frames={}
        for pos in candidates:
            candidate=memoryview(data)[pos-start:]
            try:nxt=self.frame(pos,data=candidate,decode=False)
            except HistoryUnavailable:
                continue  # Possible magic bytes inside a compressed block.
            if nxt is None:
                if chain_end is None:chain_end=pos;last=pos;bounds['last']=pos
                continue
            if chain_end is not None and nxt!=chain_end:continue
            if chain_end is None and nxt!=end:
                if self.frame(nxt,data=memoryview(data)[nxt-start:],decode=False) is not None:continue
                chain_end=nxt;last=nxt;bounds['last']=nxt
            raw,_=self.frame(pos,data=candidate)
            if decoded_bytes+len(raw)>MAX_SCAN or count>=512:break
            decoded_bytes+=len(raw);count+=1;chain_end=pos;bounds['first']=pos
            if last is None:last=nxt;bounds['last']=nxt
            self.frames[pos]=(raw,nxt)
            lines=[];offset=0
            for line in raw.splitlines(keepends=True):
                if not line.endswith(b'\n'):raise HistoryUnavailable('history_format_unsupported')
                lines.append((pos,offset,line,nxt));offset+=len(line)
            yield from reversed(lines)
        if last is None:
            if start==0:self.frame(0)  # Explicit corruption/unsupported error.
            bounds.update(first=start,last=start)

    def read_page(self,*,before=None,after=None,limit=PAGE_SIZE):
        if before is not None and after is not None:raise HistoryUnavailable('invalid_cursor')
        if not 1<=limit<=200:raise HistoryUnavailable('invalid_limit')
        self.assert_identity()
        if self.provider=='codex':return read_codex_page(self.path,before=before,after=after,limit=limit,stream=self.stream)
        if self.provider=='hermes':return self.snapshot(before,after,limit)
        b,a=self.location(before),self.location(after)
        compressed=self.provider=='dsh' and self.path.endswith('.zstd')
        end=self.size if b is None else min(self.size,b[0]+MAX_SCAN if b[1:]!=(0,0) else b[0])
        if compressed and b is not None and b[1:]!=(0,0):
            # Spend the reverse page's frame/decode budget only on the cursor's
            # frame and its predecessors, never later appended frames.
            frame_end=self.frame(b[0],decode=False)
            if frame_end is None:raise HistoryUnavailable('history_changed')
            end=frame_end
        start=a[0] if a else max(0,end-MAX_SCAN)
        end=min(end,start+MAX_SCAN)
        if not compressed:
            for loc in (a,b):
                if loc and (loc[1] or loc[0] and os.pread(self.fileno(),1,loc[0]-1)!=b'\n'):
                    raise HistoryUnavailable('invalid_cursor')
        entries=[]
        def located(event,loc,next_loc,item):
            row=dict(event,id=':'.join(map(str,loc)),cursor_before=self.cursor(loc),cursor_after=self.cursor(next_loc))
            if self.provider == 'claude' and (queued := claude_queued_prompt(item, include_notices=True)):
                delivery = claude_queue_id(queued.get('delivery_id') or queued.get('source_uuid'))
                row.update(queue_attachment=True, queue_delivery=delivery)
            aliases=row.pop('input_image_blocks',())
            if aliases:
                row['input_image_aliases']=[':'.join(map(str,(*loc[:2],index))) for index in aliases]
            return row
        def record_events(item):
            if self.provider == 'claude' and item.get('type') == 'queue-operation':
                operation = claude_queue_operation(item, self.sid)
                return [(0, operation)] if operation else []
            return normalize(item, self.provider, self.sid)
        if a is not None:
            records,first,last=self.zstd_records(start,end,True) if compressed else self.json_records(start,end,True)
            for n,(pos,line,raw,nxt) in enumerate(records):
                item=parse(raw);events=record_events(item)
                for k,(index,event) in enumerate(events):
                    loc=(pos,line,index)
                    if k+1<len(events):next_loc=(pos,line,events[k+1][0])
                    elif compressed and n+1<len(records) and records[n+1][0]==pos:next_loc=(pos,records[n+1][1],0)
                    else:next_loc=(nxt,0,0)
                    if b is not None and loc>=b or loc<a:continue
                    entries.append(located(event,loc,next_loc,item))
        else:
            # Newest first, stopping at the page limit: the same page as the
            # whole window's last `limit` events, without parsing (or for
            # dsh, decompressing) the older records of the window.
            if compressed:
                bounds={};newest=self.zstd_backward(start,end,bounds)
            else:
                records,first,last=self.json_records(start,end,False);newest=reversed(records)
            later=None
            for pos,line,raw,nxt in newest:
                item=parse(raw);events=record_events(item)
                for k in range(len(events)-1,-1,-1):
                    index,event=events[k];loc=(pos,line,index)
                    if k+1<len(events):next_loc=(pos,line,events[k+1][0])
                    elif compressed and later is not None and later[0]==pos:next_loc=(pos,later[1],0)
                    else:next_loc=(nxt,0,0)
                    if b is not None and loc>=b:continue
                    entries.append(located(event,loc,next_loc,item))
                later=(pos,line)
                if len(entries)>=limit:break
            entries.reverse()
            if compressed:first,last=bounds['first'],bounds['last']
        chosen=entries[:limit] if a is not None else entries[-limit:]
        oldest=chosen[0]['cursor_before'] if chosen else self.cursor((first,0,0))
        newest=(chosen[-1]['cursor_after'] if len(entries)>limit and a is not None else self.cursor((last,0,0)))
        self.assert_identity()
        queue_events=[event for event in chosen if event['kind'] in ('queue_enqueue', 'queue_withdraw') or event.get('queue_fallback')]
        events=[event for event in chosen if event['kind'] not in ('queue_enqueue', 'queue_withdraw') and not event.get('queue_fallback')] if queue_events else chosen
        return dict(events=events,before=oldest,after=newest,has_older=self.location(oldest)>self.data_start,
                    has_newer=a is not None and self.location(newest)[0]<self.size and newest!=after,
                    skipped_large_record=False,mode='cursor',binding_id=self.binding_id,
                    notice='Recorded append timeline · not the current model context' if self.provider=='dsh' else '',
                    **({'queue_events': queue_events} if queue_events else {}))

    def snapshot_rows(self):
        """The rows a snapshot shows: (rows newest first, limited, boundary id).

        The one scan behind both snapshot() and session_fingerprint(): the same
        SQL, the same MAX_SCAN byte budget and 200-row cap, the same model_only
        exclusion except for a redacted compaction marker. Rows past the
        budget are never read, so a session with very
        large rows costs what the snapshot costs.
        """
        self.db.row_factory=sqlite3.Row
        rows=self.db.execute('''SELECT id,role,timestamp,COALESCE(_compressed_summary,0) AS _compressed_summary,
            CASE WHEN _compressed_summary=1 THEN NULL
                WHEN substr(CAST(content AS BLOB),1,6)=X'006a736f6e3a'
                THEN CAST(substr(CAST(content AS BLOB),1,65537) AS TEXT)
                ELSE substr(content,1,65537) END AS content,
            CASE WHEN _compressed_summary=1 THEN NULL ELSE substr(tool_calls,1,1048576) END AS tool_calls,
            tool_call_id,tool_name,display_kind,
            CASE WHEN _compressed_summary=1 THEN NULL ELSE display_metadata END AS display_metadata
            FROM messages WHERE session_id=? AND active=1 AND (
                _compressed_summary=1 OR (
                    COALESCE(_compressed_summary,0)=0 AND role IN ('user','assistant','tool')
                    AND COALESCE(display_kind,'')!='hidden'
                    AND CASE WHEN display_metadata IS NULL THEN 1 WHEN json_valid(display_metadata)
                        THEN COALESCE(json_extract(display_metadata,'$.model_only'),0)=0 ELSE 0 END
                )
            )
            ORDER BY id DESC LIMIT 201''',(self.sid,))
        # A rotated parent can still be the exact bound segment. Its own end
        # reason is enough to show the marker without reading its successor.
        visible=[dict(id='compaction-end',timestamp=self.compression_end,_compressed_summary=1)] if self.compression_end is not None else []
        budget=0;limited=False;boundary=None
        for row in rows:
            item=dict(row);size=len(json.dumps(item).encode())
            if budget+size>MAX_SCAN or len(visible)>=200:limited=True;boundary=item['id'];break
            budget+=size
            metadata=parse(item.get('display_metadata') or '{}')
            if metadata.get('model_only'):continue
            visible.append(item)
        return visible,limited,boundary

    @staticmethod
    def rows_digest(visible,limited,boundary):
        """Digest of the shown rows and where the window stopped."""
        digest=hashlib.sha256(json.dumps([limited,boundary]).encode())
        for item in visible:
            digest.update(json.dumps(item,sort_keys=True,default=str).encode());digest.update(b'\n')
        return digest.hexdigest()

    def snapshot(self,before,after,limit):
        marker=self.file_id+':snapshot'
        if before is not None or after not in {None,marker}:raise HistoryUnavailable('history_changed')
        visible,limited,boundary=self.snapshot_rows()
        # The same scan's digest: a full read needs no second query for it.
        self.last_fingerprint=self.rows_digest(visible,limited,boundary)
        events=[]
        for item in reversed(visible):
            for index,event in normalize(item,'hermes',self.sid):
                events.append(dict(event,id=f"{item['id']}:0:{index}"))
        self.assert_identity()
        return dict(events=events[-200:],before=None,after=marker,has_older=False,has_newer=False,
                    mode='snapshot',limited=limited or len(events)>200,
                    notice='Hermes · active bound segment snapshot (up to 200 events); earlier/compacted segments are not included')

    def session_fingerprint(self):
        """Hermes: the digest of exactly what a snapshot would show now.

        Another session writing to the shared state.db changes the file but
        not this; any change to a shown row of this session does (a same-length
        edit, a role or tool change, the budget's boundary moving). A row past
        the budget is not shown, so its change does not count. Never published:
        it only lets a held poll tell "nothing new for this session" from
        "read again".
        """
        if self.provider!='hermes':return None
        return self.rows_digest(*self.snapshot_rows())

    def _located_record(self,event_id,cache):
        """`cache` (one page's decoration only) shares a record among its blocks."""
        try:pos,line,index=map(int,event_id.split(':'))
        except (ValueError,AttributeError):raise HistoryUnavailable('reference_expired') from None
        if cache is not None:
            if (pos,line) not in cache:
                try:cache[(pos,line)]=self.record((pos,line),include_events=True)
                except HistoryUnavailable as exc:cache[(pos,line)]=exc
            found=cache[(pos,line)]
            if isinstance(found,HistoryUnavailable):raise HistoryUnavailable(str(found))
            item,raw,events=found
        else:item,raw,events=self.record((pos,line),include_events=True)
        if index not in events:raise HistoryUnavailable('reference_expired')
        return item,raw,index,events[index]

    def record_at(self,event_id,cache=None,*,normalized=False):
        item,raw,index,event=self._located_record(event_id,cache)
        projection=event if normalized else artifact_item(item,self.provider,index,event)
        return projection,hashlib.sha256(raw).digest()

    def claude_step_at(self,event_id,cache=None):
        item,raw,index,event=self._located_record(event_id,cache)
        if self.provider!='claude' or not event.get('step'):raise HistoryUnavailable('reference_expired')
        blocks=item['message']['content']
        block=blocks[index]
        # A message-level result object is ambiguous with several tool results.
        metadata=None
        if block['type']=='tool_result' and sum(isinstance(value,dict) and value.get('type')=='tool_result'
                                                for value in blocks)==1:
            metadata=item.get('toolUseResult')
        return block,metadata,hashlib.sha256(raw).digest()

    def claude_step_calls_before(self,positions,supported):
        """One bounded lookup for results arriving on a later page or poll."""
        if self.provider!='claude' or not positions:return {}
        end=max(positions.values())
        records,_,_=self.json_records(max(0,end-MAX_SCAN),end)
        found={}
        for pos,_,raw,_ in reversed(records):
            if b'"tool_use"' not in raw:
                continue
            for index,event in normalize(parse(raw),'claude',self.sid):
                step=event.get('step',{})
                key=step.get('id')
                if (step.get('phase')=='call' and key in positions and key not in found
                        and pos<positions[key] and supported(step.get('tool'))):
                    found[key]=(f'{pos}:0:{index}',step['tool'])
            if len(found)==len(positions):break
        return found

    def native_step_at(self,event_id,cache=None):
        item,raw,index,event=self._located_record(event_id,cache)
        if event.get('step',{}).get('phase') not in {'call','result','complete'}:
            raise HistoryUnavailable('reference_expired')
        return item,index,hashlib.sha256(raw).digest()

    def native_step_calls_before(self,events):
        """Find earlier calls for results that were delivered by a later poll."""
        if not events:return {}
        positions={event['step']['id']:tuple(map(int,event['id'].split(':'))) for event in events}
        found={}
        end=max(positions.values())
        if self.provider=='hermes':
            self.db.row_factory=sqlite3.Row
            rows=self.db.execute("""SELECT id,role,substr(tool_calls,1,1048576) AS tool_calls
                FROM messages WHERE session_id=? AND id<? AND active=1 AND role='assistant'
                AND tool_calls IS NOT NULL AND COALESCE(display_kind,'')!='hidden'
                AND COALESCE(_compressed_summary,0)=0
                AND CASE WHEN display_metadata IS NULL THEN 1 WHEN json_valid(display_metadata)
                    THEN COALESCE(json_extract(display_metadata,'$.model_only'),0)=0 ELSE 0 END
                ORDER BY id DESC LIMIT 256""",(self.sid,end[0]))
            budget=0
            for row in rows:
                item=dict(row);budget+=len(item['tool_calls'].encode('utf-8'))
                if budget>MAX_SCAN:break
                self._collect_native_calls(item,item['id'],0,positions,found)
                if len(found)==len(positions):break
        elif self.provider=='dsh':
            try:
                if self.path.endswith('.zstd'):
                    limit=self.frame(end[0],decode=False)
                    if limit is None:return {}
                    records=self.zstd_backward(max(0,limit-MAX_SCAN),limit,{})
                else:
                    limit=end[0]
                    records=reversed(self.json_records(max(0,limit-MAX_SCAN),limit)[0])
                for pos,line,raw,_ in records:
                    if b'"tool/call"' in raw:
                        self._collect_native_calls(parse(raw),pos,line,positions,found)
                    if len(found)==len(positions):break
            except (OSError,ValueError):
                pass
        return found

    def _collect_native_calls(self,item,pos,line,positions,found):
        for index,event in normalize(item,self.provider,self.sid):
            step=event.get('step',{})
            key=step.get('id')
            if (step.get('phase')=='call' and key in positions and key not in found
                    and (pos,line,index)<positions[key]):
                found[key]=(f'{pos}:{line}:{index}',step['tool'])

    def record(self,location,*,include_events=False):
        pos,line=location
        if self.provider=='hermes':
            self.db.row_factory=sqlite3.Row
            found=self.db.execute('''SELECT id,role,
                CASE WHEN role='tool' AND length(CAST(content AS BLOB))>262144 THEN NULL
                    WHEN role='tool' THEN content
                    WHEN substr(CAST(content AS BLOB),1,6)=X'006a736f6e3a'
                    THEN CAST(substr(CAST(content AS BLOB),1,65537) AS TEXT)
                    ELSE substr(content,1,65537) END AS content,
                role='tool' AND length(CAST(content AS BLOB))>262144 AS content_truncated,
                CASE WHEN role='tool' AND length(CAST(content AS BLOB)) BETWEEN 262145 AND 4194304
                    AND json_valid(content) THEN json_extract(content,'$.exit_code') END AS result_exit_code,
                substr(tool_calls,1,1048576) AS tool_calls,tool_call_id,tool_name,timestamp,display_kind,display_metadata
                FROM messages WHERE session_id=? AND id=? AND active=1 AND role IN ('user','assistant','tool')
                AND COALESCE(display_kind,'')!='hidden' AND COALESCE(_compressed_summary,0)=0
                AND CASE WHEN display_metadata IS NULL THEN 1 WHEN json_valid(display_metadata)
                    THEN COALESCE(json_extract(display_metadata,'$.model_only'),0)=0 ELSE 0 END''',(self.sid,pos)).fetchone()
            if not found:raise HistoryUnavailable('reference_expired')
            item=dict(found)
            item['content_truncated']=item['content_truncated']==1
            if parse(item.get('display_metadata') or '{}').get('model_only'):raise HistoryUnavailable('reference_expired')
            raw=json.dumps(item,sort_keys=True,ensure_ascii=False).encode()
        elif self.provider=='dsh' and self.path.endswith('.zstd'):
            frame=self.frames.get(pos) or self.frame(pos)
            if frame is None:raise HistoryUnavailable('reference_expired')
            decoded=frame[0]
            if line and decoded[line-1:line]!=b'\n':raise HistoryUnavailable('reference_expired')
            raw=decoded[line:].split(b'\n',1)[0];item=parse(raw)
        else:
            if line or pos and os.pread(self.fileno(),1,pos-1)!=b'\n':raise HistoryUnavailable('reference_expired')
            raw=os.pread(self.fileno(),MAX_RECORD+1,pos).split(b'\n',1)[0];item=parse(raw)
        if len(raw)>MAX_RECORD:raise HistoryUnavailable('reference_expired')
        events=dict(normalize(item,self.provider,self.sid))
        return item,raw,events if include_events else frozenset(events)

    def close(self):
        if self.db is not None:self.db.close()


class InodeMismatch(HistoryUnavailable):
    """The opened file is not the (dev, inode) the caller confirmed; nothing was read."""


@contextmanager
def open_reader(row,expect_inode=None):
    """`expect_inode`: compare the bare descriptor before the Reader reads a byte."""
    if row.get('history_binding')!='bound':
        raise HistoryUnavailable('history_stale' if row.get('history_binding')=='stale' else 'history_unconfirmed')
    p=provider(row);path=row.get('transcript_path');full=False
    if p is None:raise HistoryUnavailable('provider_unavailable')
    if not isinstance(path,str) or (p in {'codex','claude'} and not path.endswith('.jsonl')
        or p=='dsh' and not path.endswith(('.jsonl','.jsonl.zstd'))
        or p=='hermes' and not path.endswith('/state.db')):raise HistoryUnavailable('invalid_binding')
    if p == 'antigravity':
        sid = row.get('history_session_id')
        transcript = Path(path)
        if (not isinstance(sid, str) or not AGY_UUID.fullmatch(sid)
                or transcript.parts[-6:-1] != ('antigravity-cli','brain',sid,'.system_generated','logs')
                or transcript.name not in AGY_TRANSCRIPTS):
            raise HistoryUnavailable('invalid_binding')
        path = agy_full_transcript(path)
        full = path != row['transcript_path']
        row = dict(row, transcript_path=path)
    reader=None
    try:
        with open_bound_transcript(path) as stream:
            # Replaced since it was chosen: the next read chooses again.
            if full and not agy_full_usable(os.fstat(stream.fileno())):raise HistoryUnavailable('history_changed')
            if expect_inode is not None:
                info=os.fstat(stream.fileno())
                if (info.st_dev,info.st_ino)!=tuple(expect_inode):raise InodeMismatch('history_changed')
            reader=Reader(row,stream);yield reader
    except sqlite3.Error:raise HistoryUnavailable('history_unreadable') from None
    finally:
        if reader:reader.close()
