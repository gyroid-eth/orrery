"""Inputs and outputs recorded by native tools. Never runs a tool."""
from dataclasses import dataclass
import json

from conversation_step_command import (
    MAX_COMMAND_BYTES, MAX_LINES, MAX_OUTPUT_BYTES, _cap_bytes, _clean,
)


SHELL_TOOLS = {
    'dsh': frozenset({'bash', 'shell'}),
    'hermes': frozenset({'terminal'}),
    'antigravity': frozenset({'run_command'}),
}
EDIT_TOOLS = {
    'dsh': frozenset({'edit', 'write', 'patch'}),
    'hermes': frozenset({'patch', 'write_file', 'edit_file'}),
    'antigravity': frozenset({
        'apply_patch', 'write_file', 'write_to_file', 'replace_file_content', 'multi_replace_file_content',
    }),
}


@dataclass
class NativeStep:
    tool: str
    arguments: dict
    output: object
    metadata: dict


def _json(value):
    if not isinstance(value, str):
        return value
    try:
        return json.loads(value)
    except (ValueError, RecursionError):
        return value


def _blocks(value):
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return '\n'.join(block['text'] for block in value if isinstance(block, dict)
                         and block.get('type') == 'text' and isinstance(block.get('text'), str))
    return None


def _mapping(value):
    return value if isinstance(value, dict) else {}


def native_step(provider, call, index, result):
    """Read the indicated call slot and, where available, its linked result."""
    if provider == 'dsh':
        args, reply = _mapping(call.get('data')), _mapping(result.get('data'))
        message = _mapping(reply.get('message'))
        if call.get('type') != 'tool/call' or result.get('type') != 'tool/result':
            return None
        if not args.get('callId') or args['callId'] != message.get('toolCallId'):
            return None
        tool, arguments = args.get('name'), args.get('arguments')
        output, metadata = _blocks(message.get('content')), reply.get('meta', {})
    elif provider == 'hermes':
        calls = _json(call.get('tool_calls'))
        if not isinstance(calls, list) or not 1 <= index <= len(calls):
            return None
        entry = calls[index-1]
        if not isinstance(entry, dict) or result.get('role') != 'tool':
            return None
        if not entry.get('id') or entry['id'] != result.get('tool_call_id'):
            return None
        function = _mapping(entry.get('function'))
        tool, arguments = function.get('name'), function.get('arguments')
        output, metadata = _json(result.get('content')), {}
    elif provider == 'antigravity':
        # The interactive record's GENERIC results have no call ID.
        calls = call.get('tool_calls')
        if not isinstance(calls, list) or not 1 <= index <= len(calls):
            return None
        entry = calls[index-1]
        if not isinstance(entry, dict) or call.get('type') != 'PLANNER_RESPONSE':
            return None
        tool, arguments = entry.get('name'), entry.get('args')
        output, metadata = None, {}
    else:
        return None
    arguments = _json(arguments)
    if not isinstance(tool, str) or not isinstance(arguments, dict):
        return None
    return NativeStep(tool, arguments, output, metadata if isinstance(metadata, dict) else {})


def _text(value):
    return _clean(value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=2))


def tool_detail(arguments, output):
    inputs, input_cut = _cap_bytes(_text(arguments), MAX_COMMAND_BYTES)
    lines = _text(output).split('\n', MAX_LINES) if output is not None else []
    rendered, output_cut = _cap_bytes('\n'.join(lines[:MAX_LINES]), MAX_OUTPUT_BYTES)
    return dict(ok=True, kind='tool', input=inputs, output=rendered if output is not None else None,
                truncated=input_cut or output_cut or len(lines) > MAX_LINES)
