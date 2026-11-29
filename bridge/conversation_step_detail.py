"""Inputs and outputs recorded by native tools. Never runs a tool."""
from dataclasses import dataclass
import json
import re

from conversation_steps import codex_completed_item, image_read_path
from terminal_display import SECRET_KEYS

import conversation_step_command as command
import conversation_step_diff as diff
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
READ_TOOLS = frozenset({'Read', 'read', 'read_file', 'view_file'})
WEB_TOOLS = frozenset({
    'WebSearch', 'WebFetch', 'web_search', 'web_fetch', 'web_extract',
    'search_web', 'read_url_content', 'web.run', 'web.search', 'browser_subagent',
})
IMAGE_TOOLS = frozenset({'read_image', 'view_image', 'vision_analyze'})
READ_INPUT = frozenset({
    'path', 'file_path', 'Path', 'AbsolutePath', 'offset', 'limit',
    'start_line', 'end_line', 'StartLine', 'EndLine', 'LineOffset', 'LineLimit',
})
WEB_INPUT = frozenset({
    'query', 'queries', 'q', 'url', 'urls', 'URL', 'Url', 'prompt', 'pattern', 'type',
    'query_text', 'search_term', 'SearchTerm', 'SearchQuery', 'Query', 'domains', 'allowed_domains',
    'blocked_domains', 'max_results', 'num_results', 'recency', 'timeout',
})
TEXT_RESULT = frozenset({
    'output', 'text', 'result', 'results', 'content', 'error', 'message', 'matches',
    'status', 'success', 'path', 'url', 'title', 'total_lines', 'file_size',
})
EDIT_INPUT = frozenset({
    'path', 'file_path', 'Path', 'AbsolutePath', 'content', 'Content',
    'old_string', 'new_string', 'old_text', 'new_text', 'old', 'new',
    'patch', 'diff', 'edits', 'changes', 'TargetContent', 'ReplacementContent',
    'ReplacementChunks', 'IsArtifact', 'Overwrite', 'mode', 'replace_all',
})
EDIT_OUTPUT = frozenset({
    'output', 'message', 'result', 'status', 'success', 'error', 'bytes_written',
    'files_modified', 'resolved_path', 'dirs_created', 'verified', 'lint',
    'created', 'updated', 'path', 'exit_code',
})


@dataclass
class NativeStep:
    tool: str
    arguments: dict
    output: object
    metadata: dict
    failed: bool = False
    truncated: bool = False


@dataclass
class RecordedDetail:
    """One classification used for issuing a ref and producing its reply."""
    kind: str
    value: object
    fields: dict

    @property
    def reference_kind(self):
        return 'step_diff' if self.kind == 'diff' else 'step_command'

    def response(self):
        if self.kind == 'diff':
            return diff.detail(self.value)
        if self.kind == 'command':
            return command.detail(self.value)
        return tool_detail(*self.value)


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
        args = _mapping(call.get('data'))
        reply = _mapping(result.get('data')) if result is not None else {}
        message = _mapping(reply.get('message'))
        if call.get('type') != 'tool/call':
            return None
        if result is not None and (result.get('type') != 'tool/result'
                or not args.get('callId') or args['callId'] != message.get('toolCallId')):
            return None
        tool, arguments = args.get('name'), args.get('arguments')
        output, metadata = _blocks(message.get('content')), reply.get('meta', {})
        failed, truncated = bool(message.get('isError')), False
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
        if tool == 'tool_call':
            tool = result.get('tool_name')
            calls = _mapping(_json(arguments)).get('calls')
            if not isinstance(tool, str) or not isinstance(calls, list):
                return None
            matching = [entry for entry in calls if isinstance(entry, dict) and entry.get('name') == tool]
            if len(matching) != 1:
                return None
            arguments = matching[0].get('arguments')
        output, metadata = _json(result.get('content')), {}
        failed = isinstance(output, dict) and bool(output.get('error') or output.get('is_error')
                                                    or output.get('success') is False)
        truncated = result.get('content_truncated') is True
        if truncated and type(result.get('result_exit_code')) is int:
            metadata = {'exit_code': result['result_exit_code']}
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
        failed, truncated = False, False
    else:
        return None
    arguments = _json(arguments)
    if not isinstance(tool, str) or not isinstance(arguments, dict):
        return None
    return NativeStep(tool, arguments, output, _mapping(metadata), failed, truncated)


def supported_tool(provider, tool):
    if provider == 'claude' and tool in command.CLAUDE_COMMAND_TOOLS | diff.CLAUDE_EDIT_TOOLS:
        return True
    if provider == 'codex' and tool in ('Shell', 'apply_patch'):
        return True
    if tool in SHELL_TOOLS.get(provider, ()) or tool in EDIT_TOOLS.get(provider, ()):
        return True
    return generic_tool(tool) or provider == 'hermes' and tool == 'tool_call'


def _fields(value, allowed):
    return {key: part for key, part in value.items() if key in allowed} if isinstance(value, dict) else value


def recorded_detail(provider, inputs):
    if provider == 'claude':
        shell, changes = command.claude_command(*inputs), diff.claude_diff(*inputs)
    elif provider == 'codex':
        shell, changes = command.codex_command(*inputs), diff.codex_diff(*inputs)
    else:
        step = inputs[0]
        shell = command.native_command(provider, step) if step.tool in SHELL_TOOLS.get(provider, ()) else None
        changes = diff.dsh_diff(step) if provider == 'dsh' and step.tool in EDIT_TOOLS['dsh'] and not step.failed else []
    if shell is not None:
        fields = {'detail_kind': 'command'}
        if shell.exit_code is not None:
            fields['exit_code'] = shell.exit_code
        if shell.interrupted or shell.exit_code not in (None, 0):
            fields['status'] = 'failed'
        return RecordedDetail('command', shell, fields)
    if (stat := diff.stat(changes)) is not None:
        return RecordedDetail('diff', changes, {'diff_stat': stat})
    if provider in EDIT_TOOLS and step.tool in EDIT_TOOLS[provider]:
        values = (_fields(step.arguments, EDIT_INPUT), _fields(step.output, EDIT_OUTPUT), step.truncated)
        return RecordedDetail('tool', values, {'detail_kind': 'tool'})
    if (tool := recorded_tool(provider, inputs)) is not None:
        return RecordedDetail('tool', tool, {'detail_kind': 'tool'})
    return None


def generic_tool(tool):
    if not isinstance(tool, str):
        return False
    return (tool in READ_TOOLS or tool in WEB_TOOLS
            or tool == 'call_mcp_tool' or tool.startswith(('mcp__', 'mcp:', 'mcp_')))


def _is_image_read(tool, arguments):
    if tool in IMAGE_TOOLS:
        return True
    if tool not in READ_TOOLS:
        return False
    path = arguments.get('Path') or arguments.get('AbsolutePath')
    return bool(image_read_path(tool, arguments) or image_read_path(tool, {'path': path}))


def _mcp_result(value, *, recorded_body=False):
    if not isinstance(value, dict):
        return value
    if 'Err' in value:
        return _fields(value['Err'], TEXT_RESULT)
    value = value.get('Ok', value)
    if not isinstance(value, dict):
        return value
    if value.get('structuredContent') is not None:
        return value['structuredContent']
    if isinstance(value.get('content'), list):
        return _blocks(value['content'])
    return value if recorded_body else _fields(value, TEXT_RESULT)


def recorded_tool(provider, inputs):
    truncated = False
    if provider == 'claude':
        call, result, _ = inputs
        tool, arguments = call.get('name'), call.get('input')
        if not generic_tool(tool) or not isinstance(arguments, dict):
            return None
        output = _blocks(result.get('content'))
    elif provider == 'codex':
        item = codex_completed_item(inputs[0])
        if item is None:
            return None
        kind, tool = item.get('type'), item.get('tool')
        if kind == 'McpToolCall':
            arguments = _json(item.get('arguments'))
            output = item.get('result')
        elif kind == 'WebSearch' or kind == 'Extension' and item.get('kind') == 'web.search':
            tool = 'web_search'
            arguments = item.get('action') or _json(item.get('arguments'))
            if not isinstance(arguments, dict):
                arguments = {'query': item['query']} if isinstance(item.get('query'), str) else {}
            output = item.get('result', item.get('results'))
        else:
            return None
        if not isinstance(arguments, dict) or not isinstance(tool, str):
            return None
    else:
        step = inputs[0]
        tool, arguments, output = step.tool, step.arguments, step.output
        truncated = step.truncated
        if not generic_tool(tool):
            return None
    if _is_image_read(tool, arguments):
        return None
    if provider == 'codex' and kind == 'McpToolCall':
        output = _mcp_result(output)
    if tool in READ_TOOLS:
        arguments, output = _fields(arguments, READ_INPUT), _fields(output, TEXT_RESULT)
    elif tool in WEB_TOOLS:
        arguments, output = _fields(arguments, WEB_INPUT), _fields(output, TEXT_RESULT)
    elif provider != 'codex':
        output = _mcp_result(output, recorded_body=provider == 'hermes')
    return arguments, output, truncated


def _display_value(value):
    if isinstance(value, dict):
        cleaned = {}
        for key, part in value.items():
            label = _clean(key)
            cleaned[label] = ('[redacted]' if re.sub(r'[^a-z]', '', label.lower()) in SECRET_KEYS
                              else _display_value(part))
        return cleaned
    if isinstance(value, list):
        return [_display_value(part) for part in value]
    if isinstance(value, str):
        if value.lstrip().startswith(('{', '[')):
            decoded = _json(value)
            if isinstance(decoded, (dict, list)):
                return json.dumps(_display_value(decoded), ensure_ascii=False)
        return _clean(value)
    return value


def _text(value):
    decoded = _json(value)
    if isinstance(decoded, (dict, list)):
        return json.dumps(_display_value(decoded), ensure_ascii=False, indent=2)
    return _clean(value) if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def tool_detail(arguments, output, truncated=False):
    inputs, input_cut = _cap_bytes(_text(arguments), MAX_COMMAND_BYTES)
    lines = _text(output).split('\n', MAX_LINES) if output is not None else []
    rendered, output_cut = _cap_bytes('\n'.join(lines[:MAX_LINES]), MAX_OUTPUT_BYTES)
    return dict(ok=True, kind='tool', input=inputs, output=rendered if output is not None else None,
                truncated=truncated or input_cut or output_cut or len(lines) > MAX_LINES)
