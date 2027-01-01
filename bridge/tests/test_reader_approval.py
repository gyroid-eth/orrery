"""Approval parsing and delivery: synthetic prompts, never a live agent."""
import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from reader_approval import (ApprovalCoordinator, parse_hermes_approval, parse_permission_screen, parse_screen,
                             permission_matches)

MCP = '''Field 1/1
Allow the orrery-mail MCP server to run tool "acknowledge_message"?
message_id: 9
› 1. Allow
  2. Allow for this session
  3. Always allow
  4. Cancel
enter to submit | esc to cancel'''
COMMAND = '''Would you like to run the following command?
Environment: local
Reason: Read a generated fixture outside the sandbox.
$ /bin/bash ~/fixture/run.sh
› 1. Yes, proceed (y)
  2. Yes, and don't ask again for commands that start with `/bin/bash ~/fixture/run.sh` (p)
  3. No, and tell Codex what to do differently (esc)
Press enter to confirm or esc to cancel'''
READ = '''────────────────────
Read outside the working directories
Read(~/fixture/PUBLIC.json)
Allow this read outside the working directories?
❯ 1. Yes, and keep allowing any reads outside the working directories
  2. No, and block reads outside the working directories from now on
  3. No, and ask again next time
  4. Yes, but ask again next time
Esc to cancel · Tab to amend'''
CHOICE2 = '''"Fixture artifact" was made by someone else. Let Claude read it for the rest of this conversation?
  This artifact was created outside your organization.
  https://example.invalid/artifact
  (shared with anyone with the link)
❯ 1. Yes
  2. No'''
CHOICE3 = '''Do you want to proceed?
❯ 1. Yes
  2. Yes, and don't ask again for npm commands in ./project
  3. No, and tell Claude what to do differently (esc)
Esc to cancel · Tab to amend'''
CHOICE4 = '''Allow this tool to run?
  1. Allow once
  2. Allow for this session
❯ 3. Always allow
  4. No
Esc to cancel'''
FIXTURES = Path(__file__).parent / 'fixtures'
# Auto mode asks when a project rule overrides it, and posts this note between
# the rule and the prompt. The fixture keeps only the dialog and that note.
AUTO_MODE = (FIXTURES / 'reader_auto_mode_notice.txt').read_text()
AUTO_MODE_DESCRIPTION = 'Create approval test file 1 in /tmp/fixture/work'
AUTO_MODE_COMMAND = 'touch /tmp/fixture/work/approval-test-1'
AUTO_NOTE = [' Rule Bash(touch:*) from project local settings overrides auto mode.',
             ' /permissions to let auto mode decide']
HOOK_LINE = ' Hook PreToolUse:Bash requires confirmation for this command:'
DIALOG_RULE = '─' * 20
AUTO_THEN_HOOK = '\n'.join([' Bash command', DIALOG_RULE, ' touch /tmp/fixture/work/approval-test-1',
    DIALOG_RULE, *AUTO_NOTE, HOOK_LINE, ' Update the generated fixture.', '',
    ' Do you want to proceed?', ' ❯ 1. Yes', '   2. No', '', ' Esc to cancel · Tab to amend'])
HOOK_THEN_AUTO = '\n'.join([' Bash command', DIALOG_RULE, ' touch /tmp/fixture/work/approval-test-1',
    DIALOG_RULE, HOOK_LINE, ' Update the generated fixture.', DIALOG_RULE, *AUTO_NOTE, '',
    ' Do you want to proceed?', ' ❯ 1. Yes', '   2. No', '', ' Esc to cancel · Tab to amend'])


@pytest.mark.parametrize('text,command,kind,default',[(MCP,'codex','mcp',1),(COMMAND,'codex','command',1),(READ,'claude','read',4)])
def test_complete_prompts(text,command,kind,default):
    value=parse_screen(text,command)
    assert value['kind']==kind and value['default']==default
    assert value['text']==text and value['selected']==1


def test_auto_mode_notice_is_not_part_of_the_command():
    value=parse_permission_screen(AUTO_MODE,'claude','claude')
    assert value['visible']==[AUTO_MODE_DESCRIPTION,AUTO_MODE_COMMAND]
    assert value['description_lines']==[AUTO_MODE_DESCRIPTION]
    assert value['command_lines']==[AUTO_MODE_COMMAND]
    assert value['hook'] is None


def test_auto_mode_screen_matches_the_recorded_command():
    value=parse_permission_screen(AUTO_MODE,'claude','claude')
    record=dict(state='ready',name='Bash',body=AUTO_MODE_COMMAND,
                description=AUTO_MODE_DESCRIPTION,digest='raw-digest')
    assert permission_matches(value,record)


def test_other_notices_below_the_rule_stay_part_of_the_command():
    text=AUTO_MODE.replace('/permissions to let auto mode decide','/permissions opens the settings menu')
    value=parse_permission_screen(text,'claude','claude')
    assert value['visible'][-2:]==['Rule Bash(touch:*) from project local settings overrides auto mode.',
                                  '/permissions opens the settings menu']


@pytest.mark.parametrize('text',[AUTO_THEN_HOOK,HOOK_THEN_AUTO])
def test_auto_mode_note_pairs_with_a_hook_note(text):
    value=parse_permission_screen(text,'claude','claude')
    assert value['visible']==['touch /tmp/fixture/work/approval-test-1']
    assert value['hook']=='Update the generated fixture.'


def test_a_different_note_keeps_the_hook_fail_closed():
    text=AUTO_THEN_HOOK.replace('/permissions to let auto mode decide','/permissions opens the settings menu')
    value=parse_permission_screen(text,'claude','claude')
    assert value['hook'] is None
    assert value['visible']==['touch /tmp/fixture/work/approval-test-1',
                              'Rule Bash(touch:*) from project local settings overrides auto mode.',
                              '/permissions opens the settings menu',
                              'Hook PreToolUse:Bash requires confirmation for this command:',
                              'Update the generated fixture.']


def test_single_rule_dialog_drops_the_auto_mode_note():
    text='\n'.join([' Bash command',' touch /tmp/fixture/work/approval-test-1',DIALOG_RULE,
        *AUTO_NOTE,'',' Do you want to proceed?',' ❯ 1. Yes','   2. No','',' Esc to cancel · Tab to amend'])
    value=parse_permission_screen(text,'claude','claude')
    assert value['visible']==['touch /tmp/fixture/work/approval-test-1']
    assert value['hook'] is None


DESCRIBED_COMMAND = '\n'.join(['echo one','echo two','echo three','echo four'])


def description_dialog(description, command, *, folded=False):
    rows=[' Bash command',*(' '+line for line in description),DIALOG_RULE]
    rows+=[' '+line for line in command]
    rows+= [DIALOG_RULE,'',' Do you want to proceed?',' ❯ 1. Yes','   2. No']
    if folded:
        rows.append(' ↑ 1 more line')
    rows+=['',' Esc to cancel · Tab to amend']
    return '\n'.join(rows)


@pytest.mark.parametrize('wrapped,folded',[(False,False),(True,False),(False,True),(True,True)])
def test_description_matches_single_or_wrapped_lines(wrapped,folded):
    description=([AUTO_MODE_DESCRIPTION] if not wrapped
                 else ['Create approval test file 1','in /tmp/fixture/work'])
    visible=(DESCRIBED_COMMAND.splitlines() if not folded
             else ['echo one','echo two','echo four'])
    value=parse_permission_screen(description_dialog(description,visible,folded=folded),'claude','claude')
    record=dict(state='ready',name='Bash',body=DESCRIBED_COMMAND,description=AUTO_MODE_DESCRIPTION)
    assert permission_matches(value,record)


def test_description_mismatch_or_missing_is_refused():
    command=DESCRIBED_COMMAND.splitlines()[0]
    value=parse_permission_screen(description_dialog([AUTO_MODE_DESCRIPTION],[command]),'claude','claude')
    for record in (dict(state='ready',name='Bash',body=command,description='A different description'),
                   dict(state='ready',name='Bash',body=command)):
        assert not permission_matches(value,record)


def test_a_record_description_without_a_screen_description_still_matches():
    text='\n'.join([' Bash command',DIALOG_RULE,' '+AUTO_MODE_COMMAND,DIALOG_RULE,'',
        ' Do you want to proceed?',' ❯ 1. Yes','   2. No','',' Esc to cancel · Tab to amend'])
    value=parse_permission_screen(text,'claude','claude')
    assert value['visible']==[AUTO_MODE_COMMAND]
    record=dict(state='ready',name='Bash',body=AUTO_MODE_COMMAND,
                description=AUTO_MODE_DESCRIPTION)
    assert permission_matches(value,record)


def test_a_command_with_dashes_matches_without_a_description():
    command='grep -- --- /tmp/fixture/work/file'
    text='\n'.join([' Bash command',DIALOG_RULE,' '+command,DIALOG_RULE,'',
        ' Do you want to proceed?',' ❯ 1. Yes','   2. No','',' Esc to cancel · Tab to amend'])
    value=parse_permission_screen(text,'claude','claude')
    assert value['visible']==[command]
    assert 'description_lines' not in value
    assert permission_matches(value,dict(state='ready',name='Bash',body=command))


def test_permission_footer_accepts_report_prompt_clause():
    footer = 'Esc to cancel · Tab to amend · ctrl+x r to report unwanted prompt'
    text = AUTO_MODE.replace('Esc to cancel · Tab to amend', footer)
    value = parse_permission_screen(text, 'claude', 'claude')
    assert value is not None and value['command_lines'] == [AUTO_MODE_COMMAND]
    read = parse_screen(READ.replace('Esc to cancel · Tab to amend', footer), 'claude')
    assert read is not None and read['kind'] == 'read'


def test_permission_footer_rejects_unknown_trailing_clause():
    footer = 'Esc to cancel · Tab to amend · ctrl+x z to unknown action'
    assert parse_permission_screen(AUTO_MODE.replace('Esc to cancel · Tab to amend', footer), 'claude', 'claude') is None
    read = parse_screen(READ.replace('Esc to cancel · Tab to amend', footer), 'claude')
    assert read is None or read['kind'] != 'read'


def approval_record_for(tmp_path,monkeypatch,pending):
    import orrery_backend as backend
    from test_reader_approval_folded import claude, write_reader
    row=write_reader(tmp_path,[claude('user','run it'),claude('assistant',[pending])])
    async def bound(request,name):return row
    monkeypatch.setattr(backend,'conversation_bound_row',bound)
    bridge=SimpleNamespace(config=SimpleNamespace(session='Fixture'),
                           panes={'%3':SimpleNamespace(pane_id='%3',window_index=0,pane_index=0)})
    return asyncio.run(backend.approval_record(object(),bridge,'%3'))


def test_approval_record_carries_the_bash_description(tmp_path,monkeypatch):
    pending=dict(type='tool_use',id='described',name='Bash',
                 input={'command':'touch /tmp/fixture/work/approval-test-1',
                        'description':'Create approval test file 1 in /tmp/fixture/work'})
    value=approval_record_for(tmp_path,monkeypatch,pending)
    assert value['state']=='ready' and value['body']=='touch /tmp/fixture/work/approval-test-1'
    assert value['description']=='Create approval test file 1 in /tmp/fixture/work'


def test_approval_record_omits_a_missing_description(tmp_path,monkeypatch):
    pending=dict(type='tool_use',id='plain',name='Bash',input={'command':'echo hi'})
    value=approval_record_for(tmp_path,monkeypatch,pending)
    assert value['state']=='ready' and 'description' not in value


@pytest.mark.parametrize('description',['x'*4097,'has\x00nul','has\ufffdreplacement'])
def test_approval_record_omits_an_unsafe_description(tmp_path,monkeypatch,description):
    pending=dict(type='tool_use',id='unsafe',name='Bash',
                 input={'command':'echo hi','description':description})
    value=approval_record_for(tmp_path,monkeypatch,pending)
    assert value['state']=='ready' and 'description' not in value


def test_approval_record_keeps_a_description_at_the_limit(tmp_path,monkeypatch):
    description='x'*4096
    pending=dict(type='tool_use',id='limit',name='Bash',
                 input={'command':'echo hi','description':description})
    value=approval_record_for(tmp_path,monkeypatch,pending)
    assert value['description']==description


@pytest.mark.parametrize('text,selected,labels',[
    (CHOICE2,1,['Yes','No']),
    (CHOICE3,1,['Yes',"Yes, and don't ask again for npm commands in ./project",
                'No, and tell Claude what to do differently (esc)']),
    (CHOICE4,3,['Allow once','Allow for this session','Always allow','No']),
])
def test_numbered_choice_menu_shows_every_option(text,selected,labels):
    from question_screen import question_candidate
    value=parse_screen(text,'node','claude')
    assert value['kind']=='question' and value['mode']=='choice'
    assert value['harness']=='claude' and value['multiple'] is False
    assert [choice['id'] for choice in value['choices']]==list(range(1,len(labels)+1))
    assert [choice['label'] for choice in value['choices']]==labels
    assert value['selected']==selected and value['default']==selected
    assert value['body'].endswith('?')
    assert question_candidate(text),'the Reader and phone must inspect this screen'


def test_numbered_choice_keeps_the_dialog_detail_lines():
    value=parse_screen(CHOICE2,'node','claude')
    assert value['body']=='"Fixture artifact" was made by someone else. Let Claude read it for the rest of this conversation?'
    assert value['context'].splitlines()==['This artifact was created outside your organization.',
        'https://example.invalid/artifact','(shared with anyone with the link)']


@pytest.mark.parametrize('harness',['claude','codex','hermes','dsh','agy'])
def test_numbered_choice_is_read_for_each_known_harness(harness):
    value=parse_screen(CHOICE3,'node',harness)
    assert value['harness']==harness and value['mode']=='choice'


@pytest.mark.parametrize('harness',[None,'unknown','zsh'])
def test_numbered_choice_needs_a_known_harness(harness):
    assert parse_screen(CHOICE3,'node',harness) is None


@pytest.mark.parametrize('text',[
    CHOICE3.replace('❯ ','  '),                      # no focused row
    CHOICE3.replace('❯ 1.','› 1.').replace('  2.','❯ 2.'),
    CHOICE3.replace('Do you want to proceed?','Choose an action'),
    CHOICE3+'\nnext line of output',
    '❯ 1. Yes\n   2. No\nDo you want to proceed?',
    'Here is a numbered list from the conversation:\n1. Yes\n2. No',
    CHOICE4.replace('Allow once','Allow on…'),
])
def test_incomplete_or_ambiguous_numbered_menu_has_no_choices(text):
    assert parse_screen(text,'node','claude') is None


def test_numbered_choice_with_a_gap_offers_only_cancel():
    value=parse_screen(CHOICE3.replace('  3. No','  4. No'),'node','claude')
    assert value['kind']=='cancel' and value['selected']==1
    assert [choice['label'] for choice in value['choices']]==['Cancel (Esc)']


RUNNING = '• Running /bin/bash ~/fixture/run.sh'


@pytest.mark.parametrize('prefix', [
    'Example of a previous screen:', '> ' + RUNNING, '  ' + RUNNING,
    '• Running /bin/bash ~/fixture/run.sh extra', RUNNING + '\nOther output',
    '~~~', '```', '~~~sh\n' + RUNNING, '```bash\n' + RUNNING,
    '```\n' + RUNNING, '~~~\n' + RUNNING, '› ```\n' + RUNNING,
])
def test_codex_command_rejects_quoted_or_mismatched_history(prefix):
    assert parse_screen(prefix + '\n\n' + COMMAND, 'codex', 'codex') is None


def test_numbered_choice_keeps_the_existing_known_menu_path():
    # The complete menus above stay on their own kinds and keys.
    assert parse_screen(READ,'claude','claude')['kind']=='read'
    assert parse_screen(MCP,'codex','codex')['kind']=='mcp'
    assert parse_screen('Example of a previous screen:\n'+MCP,'codex','codex') is None


@pytest.mark.parametrize('text,command',[
    (MCP,'zsh'),(READ,'codex'),(MCP.replace('message_id: 9','message_id: …'),'codex'),
    (MCP.split('\n',1)[1],'codex'),(MCP.rsplit('\n',1)[0],'codex'),
    (MCP.replace('Always allow','Always approve'),'codex'),(MCP+'\n❯ write here','codex'),
    ('    '+MCP.replace('\n','\n    '),'codex'),(MCP+'\n'+MCP,'codex'),
    (READ.replace('❯ ','  '),'claude'),(MCP.replace('message_id: 9','message_id: {"partial":'),'codex'),
    (COMMAND.replace('~/fixture/run.sh`','…`'),'codex'),('x'*65537,'codex'),
])
def test_incomplete_or_ambiguous_has_no_choices(text,command):
    assert parse_screen(text,command) is None


class Bridge:
    def __init__(self,tmp_path):
        self.config=SimpleNamespace(session='Fixture',session_created=1,history_dir=tmp_path)
        self._incarnation='bridge-one';self._write_lock=asyncio.Lock();self._closed=False;self.master_fd=1
        self.panes={'%1':True};self.screen=MCP;self.command='codex';self.writes=[];self.unknown=False
    async def approval_capture_locked(self,pane,*,styled=False):
        return {'text':self.screen,'command':self.command,'identity':['$1','%1','123','80','24','0','1']}
    async def approval_keys_locked(self,pane,keys,proof=None,*,authorize=None):
        if authorize is not None:
            assert authorize()
        self.writes.append(keys)
        if self.unknown:raise TimeoutError()


BYPASS = """WARNING: Claude Code running in Bypass Permissions mode
In Bypass Permissions mode, Claude Code will not ask for your approval before running potentially dangerous commands.
This mode should only be used in a sandboxed container/VM that has restricted internet access and can easily be restored if damaged.
By proceeding, you accept all responsibility for actions taken while running in Bypass Permissions mode.
 ❯ No, exit
   Yes, I accept
 Enter to confirm · Esc to cancel"""
TRUST = """Accessing workspace:
/fixture/workspace
Quick safety check: Is this a project you created or one you trust?
Claude Code'll be able to read, edit, and execute files here.
 ❯ No, exit
   Yes, I trust this folder
 Enter to confirm · Esc to cancel"""
CODEX_TRUST = """Folder access
/fixture/workspace
Trust this folder? Codex can read, edit, and run files here, subject to your
permission settings. Folder settings can run code automatically, even without
a model request. Continue only if you trust these files. Your trust decision will be saved.
› 1. Trust and continue
  2. Quit
enter continue · esc quit"""


MAC_BYPASS = """WARNING: Claude Code running in Bypass Permissions mode
In Bypass Permissions mode, Claude Code will not ask for your approval before running potentially dangerous commands.
This mode should only be used in a sandboxed container/VM that has restricted internet access and can easily be restored if damaged.
By proceeding, you accept all responsibility for actions taken while running
in Bypass Permissions mode.

https://code.claude.com/docs/en/security

❯ No, exit
  Yes, I accept

enter to confirm · esc to cancel"""

CHROME_STARTUP = """Claude in Chrome extension detected
Browser access allows the assistant to use signed-in tabs.
❯ No, keep browser tools off
  Yes, use my browser
Enter to confirm · Esc to keep browser tools off"""


@pytest.mark.parametrize('harness,screen', [
    ('claude', MAC_BYPASS.replace('\n'.join(MAC_BYPASS.splitlines()[1:3]), '')),
    ('codex', 'Trust this folder?\n/fixture/workspace\nYour trust decision will be saved.\n'
     + CODEX_TRUST.split('\n', 5)[5]),
    ('claude', TRUST.replace(TRUST.splitlines()[3], 'Your choice will be saved.')),
    ('claude', CHROME_STARTUP.replace(CHROME_STARTUP.splitlines()[1], 'Chrome is already installed.')),
    ('codex', CODEX_TRUST.replace('Codex can read, edit, and run files here, subject to your\npermission settings. ', '')),
])
def test_missing_startup_risk(harness, screen):
    assert parse_screen(screen, harness) is None


@pytest.mark.parametrize('harness,screen,changed', [
    ('claude', MAC_BYPASS.replace(MAC_BYPASS.splitlines()[1], 'Commands may run without approval.'),
     'Commands may run without approval.'),
    ('claude', MAC_BYPASS.replace(MAC_BYPASS.splitlines()[2], 'Use only in an isolated environment.'),
     'Use only in an isolated environment.'),
    ('claude', MAC_BYPASS, 'https://code.claude.com/docs/en/security'),
    ('claude', BYPASS.replace('In Bypass Permissions mode,', 'Help: https://example.org/guide\nIn Bypass Permissions mode,'), 'Help: https://example.org/guide'),
    ('codex', CODEX_TRUST.replace('Folder access', 'Trust this folder?'), '/fixture/workspace'),
    ('claude', MAC_BYPASS.replace('will not ask', 'will no longer ask'), 'will no longer ask'),
    ('claude', TRUST.replace("Claude Code'll be able to", 'This allows Claude to'), 'This allows Claude to'),
    ('codex', CODEX_TRUST.replace('decision will be saved', 'choice persists across visits'), 'choice persists across visits'),
    ('claude', CHROME_STARTUP, 'Browser access allows the assistant to use signed-in tabs.'),
])
def test_startup_displays_current_prose(harness, screen, changed):
    view = parse_screen(screen, harness)
    assert view['_submit'] and changed in view['body']
    assert view['body'].splitlines() == [s.strip() for s in screen.splitlines() if s.strip()][:-3]


@pytest.mark.parametrize('harness,screen', [
    ('claude', MAC_BYPASS.splitlines()[0]+'\nhttps://example.org/help\n'+BYPASS.split('\n',4)[4]),
    ('claude', TRUST.replace('/fixture/workspace','/fixture/...')),
    ('claude', TRUST.replace('❯', ' ')),
    ('claude', TRUST.replace('   Yes', ' ❯ Yes')),
    ('claude', MAC_BYPASS.replace('esc to cancel', 'esc')),
    ('codex', CODEX_TRUST.replace('/fixture/workspace\n','')),
    ('codex', CODEX_TRUST.replace('workspace','work\nspace')),
    ('codex', CODEX_TRUST.replace('Trust this folder?', 'Trust applies to the repository root:\nTrust this folder?')),
])
def test_incomplete_startup_structure(harness, screen):
    assert parse_screen(screen, harness) is None


def test_rate_reminder(tmp_path):
    screen = """  Approaching rate limits
  Switch to model-a for lower credit usage?
› 1. Switch to model-a    Fast and affordable model for easier
                          tasks.
  2. Keep current model
  3. Keep current model (never show again)  Hide future rate limit reminders
                                            about switching models
  enter select · esc back"""
    for other in (screen + '\n› Ready', screen.replace('Approaching rate limits', 'Usage limit reached'),
                  screen.replace('› 1.', '  1.'), screen.replace('esc back', 'esc cancel')):
        assert not parse_screen(other, 'codex')
    assert not parse_screen(screen, 'bash', 'codex')
    assert parse_screen(COMMAND, 'codex')['kind'] == 'command'

    async def run():
        b = Bridge(tmp_path)
        b.screen, b.command = screen, 'codex'
        coordinator, owner = ApprovalCoordinator(b), object()
        view = await coordinator.inspect('%1', owner)
        assert view['state'] == 'ready' and not b.writes
        assert [item['label'] for item in view['choices']] == ['Close']
        b.screen = COMMAND
        stale = await coordinator.answer('%1', owner, view['token'], 1, 'stale')
        assert stale['state'] in ('changed', 'refused') and not b.writes
        b.screen = screen
        view = await coordinator.inspect('%1', owner)
        for _ in range(2):
            await coordinator.answer('%1', owner, view['token'], 1, 'close')
        assert b.writes == [['Escape']]

    asyncio.run(run())


@pytest.mark.parametrize('harness,screen,category', [
    ('claude', MAC_BYPASS, 'bypass_permissions'),
    ('claude', BYPASS, 'bypass_permissions'),
    ('claude', TRUST, 'folder_trust'),
    ('codex', CODEX_TRUST, 'folder_trust'),
    ('claude', """Claude in Chrome extension detected
Claude will use your Chrome browser by default.
❯ No, keep browser tools off
  Yes, use my browser
Enter to confirm · Esc to keep browser tools off""", 'claude_in_chrome'),
])
def test_startup_confirmation_rechecks_the_current_choice(tmp_path, harness, screen, category):
    from question_screen import question_candidate
    assert question_candidate(screen)
    assert not parse_screen(screen+'\n❯ Ready', harness)
    async def run():
        b=Bridge(tmp_path)
        b.screen=screen
        b.command=harness
        coordinator=ApprovalCoordinator(b)
        owner=object()
        view=await coordinator.inspect('%1', owner)
        assert view['startup']==category and not b.writes
        assert view['selected']==1 and len(view['choices'])==2
        b.screen=screen.replace('/fixture/workspace', '/fixture/other') if '/fixture/workspace' in screen else screen+'\n❯ Ready'
        stale=await coordinator.answer('%1', owner, view['token'], 1, 'stale')
        assert stale['state'] in ('changed','refused') and not b.writes
        b.screen=screen
        view=await coordinator.inspect('%1', owner)
        result=await coordinator.answer('%1', owner, view['token'], 1, 'confirm')
        assert result['state']=='sent' and b.writes==[['Enter']]
        assert json.loads((tmp_path/'approval-actions.jsonl').read_text().splitlines()[-1])['startup_question']==category
    asyncio.run(run())


@pytest.mark.parametrize('harness,screen,missing', [
    ('claude', TRUST, [1, 2, 3]),
    ('claude', TRUST, [1]),
    ('claude', TRUST, [3]),
    ('codex', CODEX_TRUST, [1]),
    ('codex', CODEX_TRUST, [3]),
    ('codex', CODEX_TRUST, [2, 3, 4]),
    ('claude', MAC_BYPASS, [1, 2]),
    ('claude', BYPASS, [1, 2, 3]),
    ('claude', BYPASS, [1]),
    ('claude', BYPASS, [2]),
    ('claude', BYPASS, [3]),
])
def test_incomplete_consent_cannot_reuse_a_ready_token(tmp_path, harness, screen, missing):
    async def run():
        bridge = Bridge(tmp_path)
        bridge.command, bridge.screen = harness, screen
        coordinator = ApprovalCoordinator(bridge)
        owner = object()
        ready = await coordinator.inspect('%1', owner)
        bridge.screen = '\n'.join(line for i,line in enumerate(screen.splitlines()) if i not in missing)
        assert parse_screen(bridge.screen, harness) is None
        clipped = await coordinator.inspect('%1', owner)
        assert clipped['state'] == 'terminal' and not clipped.get('choices') and 'token' not in clipped
        result = await coordinator.answer('%1', owner, ready['token'], 2, 'stale')
        assert result['state'] in ('changed', 'refused') and not bridge.writes
    asyncio.run(run())


@pytest.mark.parametrize('frame,answerable', [
    ('0.158-trust-frame', True), ('0.167-trust-frame', True),
    ('0.172-trust-frame', True), ('0.174-trust-frame', True),
    ('0.174-trust-frame-wrapped', False), ('0.177-trust-frame', False),
])
def test_recorded_codex_startup_targets(frame, answerable):
    import os
    root = os.environ.get('ORRERY_TEST_TELEMETRY_ROOT')
    if not root:
        pytest.skip('Set ORRERY_TEST_TELEMETRY_ROOT for the recorded Codex screens')
    text = (Path(root) / 'tests' / 'fixtures' / f'codex-{frame}.txt').read_text()
    parsed = parse_screen(text, 'codex')
    if answerable:
        assert parsed and parsed['_submit'] and parsed['startup'] == 'folder_trust'
    else:
        assert parsed is None


def test_codex_repository_trust_requires_the_second_target():
    note = ("Note: You’re in a subdirectory of a Git project. Trusting will\n"
            "apply to the repository root:\n/fixture/repository\n")
    screen = CODEX_TRUST.replace('Trust this folder?', note + 'Trust this folder?')
    assert '/fixture/repository' in parse_screen(screen, 'codex')['body']
    assert parse_screen(screen.replace('/fixture/repository', ''), 'codex') is None


def test_bare_codex_trust_heading_cannot_become_a_numbered_question():
    assert parse_screen('Trust this folder?\n› 1. Trust and continue\n  2. Quit\nenter continue · esc quit', 'codex') is None


def test_startup_menu_replaced_after_down_never_gets_enter(tmp_path):
    async def run():
        bridge = Bridge(tmp_path)
        bridge.command, bridge.screen = 'claude', BYPASS
        async def move(pane, keys):
            bridge.writes.append(keys)
            bridge.screen = TRUST
        bridge.approval_keys_locked = move
        coordinator = ApprovalCoordinator(bridge)
        owner = object()
        view = await coordinator.inspect('%1', owner)
        result = await coordinator.answer('%1', owner, view['token'], 2, 'consent')
        assert result['state'] != 'sent' and bridge.writes == [['Down']]
    asyncio.run(run())


def test_shared_question_choice_preserves_validation_and_write_in_identity():
    import question_choice
    import question_screen

    assert question_screen.valid_choice is question_choice.valid_choice
    assert question_screen.same_question is question_choice.same_question
    assert all(question_choice.valid_choice(value) for value in (0, 9, [1, 9]))
    assert not any(question_choice.valid_choice(value) for value in (
        False, [True], [], [0], [9, 1], [1, 1], 10,
    ))

    option = {'id': 1, 'label': 'Summary', 'description': 'Brief output'}
    choice = {'harness': 'dsh', 'body': 'Which report?', 'position': 0, 'count': 1,
              'multiple': True, 'mode': 'choice', 'choices': [option]}
    write_in = {**choice, 'multiple': False, 'mode': 'other',
                'choices': [option, {'id': 2, 'label': 'Custom answer', 'other': True}]}
    assert question_choice.same_question(choice, write_in)
    assert not question_choice.same_question(choice, {**write_in, 'choices': [
        {**option, 'description': 'Detailed output'},
    ]})


HERMES_COMMAND = 'printf hermes-fixture'
HERMES_REASON = 'Review this synthetic command.'
HERMES_MENU = ('Allow once', 'Allow for this session', 'Add to permanent allowlist', 'Deny')
# Panel, hint and prompt from the Hermes classic renderer at d923a5eb487.
HERMES_JA_APPROVAL = (Path(__file__).parent / 'fixtures' / 'hermes-classic-approval-ja.txt').read_text(encoding='utf-8')


def hermes_approval(*, command=HERMES_COMMAND, reason=HERMES_REASON, labels=HERMES_MENU,
                    selected=1, compact=False):
    width = 56
    gaps = [] if compact else ['']
    options = [f"{'❯ ' if i == selected else '  '}{i}. {label}" for i, label in enumerate(labels, 1)]
    content = ['⚠️  Dangerous Command', *gaps, *command.splitlines(), *gaps, *options, *gaps, reason]
    rule = '─' * 80
    return '\n'.join(['╭' + '─' * (width - 2) + '╮',
        *('│ ' + row.ljust(width - 4) + ' │' for row in content),
        '╰' + '─' * (width - 2) + '╯', '',
        '  💻 printf hermes-fixture  (  0.4s · ↓ 2 tok)',
        '  ↑/↓ to select, Enter to confirm  (298s)',
        ' ☤ fixture-model │ Context 0%', rule, '⚠ ❯', rule])


@pytest.mark.parametrize('labels', [HERMES_MENU, HERMES_MENU[:2] + HERMES_MENU[-1:],
                                  HERMES_MENU[:1] + HERMES_MENU[-1:]])
@pytest.mark.parametrize('compact', [False, True])
def test_hermes_classic_approval_accepts_only_native_once_and_deny(labels, compact):
    screen = hermes_approval(labels=labels, selected=len(labels), compact=compact)
    parsed = parse_hermes_approval(screen, 'hermes', 'python3.12')
    assert parsed['body'] == HERMES_COMMAND and parsed['reason'] == HERMES_REASON
    assert parsed['selected'] == len(labels) and parsed['default'] == 1
    assert parsed['choices'] == [{'id': 1, 'label': 'Allow once'}, {'id': len(labels), 'label': 'Deny'}]


@pytest.mark.parametrize('screen,header', [
    (hermes_approval(), '│ ⚠️   Dangerous Command                                │'),
    (HERMES_JA_APPROVAL, '│ ⚠️   危険なコマンド                                    │'),
], ids=['en', 'ja'])
def test_hermes_tmux_warning_padding_only(screen, header):
    original = screen.splitlines()[1]
    captured = screen.replace(original, header, 1)
    def parse(text):
        return parse_hermes_approval(text, 'hermes', 'node')
    assert parse(captured) == parse(screen) is not None
    assert parse(captured.replace('⚠️   ', '⚠️    ', 1)) is None
    assert parse(captured.replace('⚠️   ', '⚠️ x ', 1)) is None
    assert parse(captured.replace(HERMES_COMMAND, HERMES_COMMAND + ' ', 1)) is None


def test_hermes_classic_japanese_uses_native_selection_and_actions():
    screen = HERMES_JA_APPROVAL.replace('│ ❯ 1.', '│   1.').replace('│   3.', '│ ❯ 3.')
    parsed = parse_hermes_approval(screen, 'hermes', 'python3.12')
    assert parsed['title'] == '危険なコマンド'
    assert parsed['body'] == HERMES_COMMAND and parsed['reason'] == HERMES_REASON
    assert parsed['selected'] == 3 and parsed['default'] == 1
    assert parsed['choices'] == [{'id': 1, 'label': '今回のみ許可'}, {'id': 4, 'label': '拒否'}]


@pytest.mark.parametrize('old,new', [
    ('危険なコマンド', 'Dangerous Command'),
    ('拒否', 'Deny'),
    ('↑/↓ で選択、Enter で確定', '↑/↓ to select, Enter to confirm'),
    (HERMES_REASON, '… (説明を切り詰めました)'),
])
def test_hermes_classic_japanese_requires_matching_locale_and_full_screen(old, new):
    width = max(len(old), len(new))
    screen = HERMES_JA_APPROVAL.replace(old if old.startswith('↑') else old.ljust(width), new.ljust(width))
    assert screen != HERMES_JA_APPROVAL
    assert parse_hermes_approval(screen, 'hermes', 'python3') is None


@pytest.mark.parametrize('change', [
    'top', 'bottom', 'wrapped', 'view', 'long-reason', 'missing-reason',
    'two-selections', 'missing-selection', 'choice-gap', 'expired', 'ordinary-prompt',
])
def test_hermes_classic_incomplete_or_noncurrent_panel_does_not_offer_choices(change):
    screen = hermes_approval()
    if change == 'top':
        screen = '\n'.join(screen.splitlines()[3:])
    elif change == 'bottom':
        screen = '\n'.join(row for row in screen.splitlines() if not row.startswith('╰'))
    elif change == 'wrapped':
        screen = hermes_approval(command='printf first\nprintf second')
    elif change == 'view':
        screen = hermes_approval(labels=HERMES_MENU + ('View full command',))
    elif change == 'long-reason':
        screen = hermes_approval(reason='Reason…')
    elif change == 'missing-reason':
        screen = hermes_approval(reason='')
    elif change == 'two-selections':
        screen = screen.replace('│   2.', '│ ❯ 2.')
    elif change == 'missing-selection':
        screen = screen.replace('│ ❯ 1.', '│   1.')
    elif change == 'choice-gap':
        screen = screen.replace('│   4.', '│   5.')
    elif change == 'expired':
        screen = screen.replace('(298s)', '(0s)')
    else:
        screen = screen + '\n☤ other output\n❯'
    assert parse_hermes_approval(screen, 'hermes', 'hermes') is None


def test_hermes_permission_needs_a_verified_hermes_harness_and_current_command():
    screen = hermes_approval()
    assert parse_screen(screen, 'hermes') is None
    assert parse_screen(screen, 'hermes', 'dsh') is None
    assert parse_hermes_approval(screen, 'hermes', 'zsh') is None


def hermes_coordinator(bridge):
    async def harness(_):
        return 'hermes'
    return ApprovalCoordinator(bridge, harness_resolver=harness)


@pytest.mark.parametrize('kind', ['hermes', 'command', 'mcp'])
@pytest.mark.parametrize('late_change,reason', [
    ('redraw', 'screen_revision_changed'), ('authorization', 'admission_refused'),
    ('pane-mode', 'admission_refused'),
])
def test_live_approval_rechecks_before_first_key_byte(tmp_path, monkeypatch, kind, late_change, reason):
    import control_server
    from test_mobile_input import bridge_fixture

    async def run():
        bridge = bridge_fixture(tmp_path)
        pane = '%3'
        text, command = {'hermes': (hermes_approval(), 'hermes'),
                         'command': (COMMAND, 'codex'), 'mcp': (MCP, 'codex')}[kind]
        coordinator = hermes_coordinator(bridge) if kind == 'hermes' else ApprovalCoordinator(bridge)
        owner = object()
        writes = []
        live = True

        async def capture_command(args, *, limit=65536):
            if args[0] == 'display-message':
                return [f'$2\t{bridge.config.session}\t{pane}\t123\t80\t24\t0\t0\t{command}']
            assert args[0] == 'capture-pane'
            return text.splitlines()

        def read_ready():
            if late_change == 'redraw':
                bridge._approval_revisions[pane] = 1
            elif late_change == 'pane-mode':
                bridge._handle_line(f'%pane-mode-changed {pane}')

        async def write(payload, *, before_first=None):
            nonlocal live
            if late_change == 'authorization':
                live = False
            if before_first is not None:
                before_first()
            writes.append(payload)
            bridge._pending_blocks.popleft().set_result(control_server.CommandResult(True, []))

        monkeypatch.setattr(control_server, 'admit_command', lambda *args, **kwargs: None)
        monkeypatch.setattr(bridge, '_approval_command_locked', capture_command)
        monkeypatch.setattr(bridge, '_read_ready', read_ready)
        monkeypatch.setattr(bridge, '_write_master', write)
        view = await coordinator.inspect(pane, owner)
        assert view['state'] == 'ready'
        result = await coordinator.answer(pane, owner, view['token'], 1, 'late-change', valid=lambda: live)
        assert result['state'] == ('terminal' if kind == 'hermes' else 'refused')
        assert not writes and not bridge._pending_blocks
        log = (tmp_path / 'approval-actions.jsonl').read_text().splitlines()
        assert json.loads(log[-1])['refusal_reason'] == reason

    asyncio.run(run())


@pytest.mark.parametrize('choice,expected_keys', [(1, ['Enter']), (4, ['Down'] * 3 + ['Enter'])])
def test_hermes_permission_uses_original_menu_indices_and_sends_once(tmp_path, choice, expected_keys):
    async def run():
        bridge = Bridge(tmp_path)
        bridge.command, bridge.screen = 'hermes', hermes_approval()
        coordinator = hermes_coordinator(bridge)
        owner, other = object(), object()
        view = await coordinator.inspect('%1', owner)
        other_view = await coordinator.inspect('%1', other)
        assert view['state'] == other_view['state'] == 'ready'
        assert view['token'] != other_view['token']
        stale = await coordinator.answer('%1', other, view['token'], choice, 'wrong-owner')
        remembered = await coordinator.answer('%1', owner, view['token'], 2, 'remembered')
        assert stale['state'] == remembered['state'] == 'refused' and not bridge.writes
        bridge.screen = bridge.screen.replace('(298s)', '(297s)')
        receipt = await coordinator.answer('%1', owner, view['token'], choice, 'once')
        assert receipt['state'] == 'sent'
        assert await coordinator.answer('%1', owner, view['token'], choice, 'once') == receipt
        assert (await coordinator.answer('%1', other, other_view['token'], choice, 'second'))['state'] == 'refused'
        assert bridge.writes == [expected_keys]
    asyncio.run(run())


@pytest.mark.parametrize('change', ['command', 'reason', 'selection', 'cut', 'already-inspected'])
def test_hermes_permission_change_requires_terminal_until_closed(tmp_path, change):
    async def run():
        bridge = Bridge(tmp_path)
        bridge.command, bridge.screen = 'hermes', hermes_approval()
        coordinator = hermes_coordinator(bridge)
        view = await coordinator.inspect('%1', 'peer')
        assert view['state'] == 'ready'
        if change == 'reason':
            bridge.screen = hermes_approval(reason='A different reason.')
        elif change == 'selection':
            bridge.screen = hermes_approval(selected=2)
        elif change == 'cut':
            bridge.screen = '\n'.join(bridge.screen.splitlines()[-5:])
        else:
            bridge.screen = hermes_approval(command='printf different')
        if change == 'already-inspected':
            assert (await coordinator.inspect('%1', 'other'))['state'] == 'ready'
        stale = await coordinator.answer('%1', 'peer', view['token'], 1, 'stale')
        assert stale['state'] == 'terminal' and 'token' not in stale and not bridge.writes
        terminal = await coordinator.inspect('%1', 'peer')
        assert terminal['state'] == 'terminal' and terminal['choices'] == []
        bridge.screen = 'Terminal ready.\n❯'
        assert (await coordinator.inspect('%1', 'peer'))['state'] == 'none'
        bridge.screen = hermes_approval()
        assert (await coordinator.inspect('%1', 'peer'))['state'] == 'ready'
    asyncio.run(run())


DSH_APPROVAL = """    ────────────── Awaiting approval · bash ──────────────

      printf fixture
    Allow this operation with danger-full-access permissions: Fixture reason
    Allow this operation?

    ❯1. Yes, allow once
     2. No

    ↑/↓ select · Enter confirm · Esc reject
                                                      60/131k 0.0%
   deepseek-v4.1-flash · high · cache 0.0% · work      ctx 0.0% (60/131k)
   esc to interrupt"""


@pytest.mark.parametrize('screen', [
    DSH_APPROVAL,
    DSH_APPROVAL.split('    Allow this operation with')[0] + '      printf …',
    DSH_APPROVAL[DSH_APPROVAL.index('    Allow this operation with'):],
    '    Allow this operation?\n    ❯ 1. Yes, allow once\n      2. No',
    DSH_APPROVAL.split('    ↑/↓')[0].replace('Awaiting approval', '⏳ 等待审批')
    .replace('Allow this operation?', '要允许这次操作吗？')
    .replace('Yes, allow once', '允许（仅本次）').replace('2. No', '2. 拒绝'),
], ids=['complete', 'clipped-controls', 'clipped-title', 'numbered-tail', 'chinese'])
def test_dsh_approval_needs_terminal_and_never_sends_reader_keys(tmp_path, screen):
    async def run():
        b=Bridge(tmp_path);b.command='node';b.screen=CHOICE3

        async def harness(pane):
            return 'dsh'

        owner=object()
        coordinator=ApprovalCoordinator(b,harness_resolver=harness)
        previous=await coordinator.inspect('%1',owner)
        assert previous['state']=='ready' and previous['kind']=='question'
        b.screen=screen
        assert parse_screen(screen,'node','dsh') is None
        stale=await coordinator.answer('%1',owner,previous['token'],1,'old-question')
        assert stale['state']=='changed'
        value=await coordinator.inspect('%1',owner)
        assert (value['state'],value['kind'],value['harness'])==('terminal','permission','dsh')
        assert value['body']=='' and value['choices']==[] and 'token' not in value
        fabricated=await coordinator.answer('%1',owner,'fixture-key',1,'fabricated')
        assert fabricated['state']=='refused'
        assert b.writes==[]

    asyncio.run(run())


DSH_COMPOSERS = (
    '  ╭──────────────────────────────╮\n  ⌸ ❯                           ⛶\n  ╰──────────────────────────────╯',
    '  ╭──────────────────────────────╮\n  ⌸ ❯\n  ╰──────────────────────────────╯',
    ('  ╭────────────────── Fixture ──╮\n  \x1b[1m⌸ ❯ INSERT\x1b[0m a draft'
     '\n    ❯1. Draft continuation\n  ╰──────────────────────────────╯'),
)


@pytest.mark.parametrize('composer', DSH_COMPOSERS, ids=['expand-button', 'no-expand-button', 'draft'])
def test_dsh_history_above_current_composer_is_not_a_prompt(tmp_path, composer):
    from question_screen import dsh_approval_candidate

    async def run():
        b=Bridge(tmp_path);b.command='node';b.screen=DSH_APPROVAL
        async def harness(_):
            return 'dsh'

        owner=object()
        coordinator=ApprovalCoordinator(b,harness_resolver=harness)
        assert (await coordinator.inspect('%1',owner))['kind']=='permission'

        b.screen=DSH_APPROVAL+'\n'+composer+'\n   25/131k 0.0%'
        assert not dsh_approval_candidate(b.screen)
        assert parse_screen(b.screen,'node','dsh') is None
        assert await coordinator.inspect('%1',owner)==dict(state='none',message='Prompt closed')
        assert not coordinator.tokens and not b.writes

        # A complete new panel below the composer is still current.
        b.screen=composer+'\n'+DSH_APPROVAL
        assert (await coordinator.inspect('%1',owner))['kind']=='permission'
        b.screen=DSH_APPROVAL+'\n'+composer+'\n'+CHOICE3
        ready=await coordinator.inspect('%1',owner)
        assert ready['state']=='ready' and ready['kind']=='question'
        assert len(ready['choices'])==3 and not b.writes

    asyncio.run(run())


def hermes_question(*, other=False, draft='', question='Which generated report should we use?'):
    width=56
    title='╭─ Hermes Agent needs your input '
    other_label='Other (type below)' if other else 'Other (type your answer)'
    body=['1 question', '▸ '+question, '  '+('  ' if other else '❯ ')+'1. Summary report',
          '    2. Detailed report', '    3. No report', '  '+('❯ ' if other else '  ')+'4. '+other_label]
    hint='type your answer and press Enter' if other else '↑/↓ to select, Enter to lock, Tab next question'
    return '\n'.join([title+'─'*(width-len(title)-1)+'╮',*('│ '+row.ljust(width-4)+' │' for row in body),
        '╰'+'─'*(width-2)+'╯',hint+'  (3474',' ☤ fixture-model · 0% · 15s','─'*width,
        ('✎ '+draft) if other else '?'])


@pytest.mark.parametrize('case',['choice','other','changed','occupied','old-view','newline'])
def test_hermes_question_revalidates_and_sends_only_the_confirmed_answer(tmp_path,case):
    async def run():
        b=Bridge(tmp_path)
        b.screen=hermes_question(other=case in ('occupied','newline'),draft='Another answer' if case=='occupied' else '')
        b.command='zsh'
        async def capture(pane,*,styled=False):
            assert styled
            return await Bridge.approval_capture_locked(b,pane)
        async def send(pane,keys,*,proof=None):
            b.writes.append(keys)
            if keys==['4']:b.screen=hermes_question(other=True,draft='\x1b[0;3mtype your answer here and press Enter\x1b[0m')
            if keys[0]=='-H':
                assert bytes(int(k,16) for k in keys[1:])==b'\x1b[200~custom answer\x1b[201~'
                b.screen=hermes_question(other=True,draft='custom answer')
        async def harness(pane):return 'hermes'
        b.approval_capture_locked=capture
        b.approval_keys_locked=send
        coordinator=ApprovalCoordinator(b,harness_resolver=harness)
        if case=='old-view':
            b.screen+='\n❯ Ordinary command'
            assert (await coordinator.inspect('%1','peer'))['state']=='terminal'
            return
        view=await coordinator.inspect('%1','peer')
        assert view['kind']=='question' and 'draft' not in view
        if case=='changed':
            b.screen=hermes_question(question='Use a different generated report?')
        elif case=='choice':
            b.screen=b.screen.replace('(3474','(3473')
        answer=await coordinator.answer('%1','peer',view['token'],
            2 if case=='choice' else 0 if case=='occupied' else 4,'answer-once',
            text=None if case=='choice' else 'line one\nline two' if case=='newline' else 'custom answer')
        if case=='newline':
            assert answer['state']=='refused' and not b.writes
        elif case in ('changed','occupied'):
            assert answer['state'] in ('changed','refused') and not b.writes
        elif case=='choice':
            assert answer['state']=='sent' and b.writes==[['2']]
        else:
            assert answer['state']=='sent' and [operation[0] for operation in b.writes]==['4','-H','Enter']
            assert 'custom answer' not in (tmp_path/'approval-actions.jsonl').read_text()
    asyncio.run(run())


def test_recheck_deduplicate_and_log(tmp_path):
    async def run():
        b=Bridge(tmp_path);c=ApprovalCoordinator(b)
        first=await c.inspect('%1','peer')
        assert first['state']=='ready'
        result=await c.answer('%1','peer',first['token'],2,'operation-one')
        assert result['state']=='sent' and b.writes==[['Down','Enter']]
        assert await c.answer('%1','peer',first['token'],2,'operation-one')==result
        assert (await c.inspect('%1','other'))['state']=='sent'
        assert (await c.answer('%1','other',first['token'],1,'operation-two'))['state']=='refused'
        rows=[json.loads(s) for s in (tmp_path/'approval-actions.jsonl').read_text().splitlines()]
        assert rows[-1]['state']=='sent' and rows[-1]['keys']==['Down','Enter']
        assert 'message_id' not in json.dumps(rows)
    asyncio.run(run())


@pytest.mark.parametrize('change',['text','selection','pane','owner','identity'])
def test_changed_target_sends_no_keys(tmp_path,change):
    async def run():
        b=Bridge(tmp_path);c=ApprovalCoordinator(b);first=await c.inspect('%1','peer')
        if change=='text':b.screen=MCP.replace('9','10')
        if change=='selection':b.screen=MCP.replace('› 1.','  1.').replace('  2.','› 2.')
        if change=='pane':b.panes.clear()
        if change=='identity':b._incarnation='new-bridge'
        result=await c.answer('%1','different' if change=='owner' else 'peer',first['token'],1,'operation')
        assert result['state'] in {'changed','refused','unavailable'} and not b.writes
    asyncio.run(run())


@pytest.mark.parametrize('text,command,choice,keys',[(MCP,'codex',4,['Down']*3+['Enter']),
    (READ,'claude',4,['Down']*3+['Enter']),(COMMAND,'codex',1,['y']),
    (COMMAND,'codex',2,['p']),(COMMAND,'codex',3,['Escape'])])
def test_key_mapping(tmp_path,text,command,choice,keys):
    async def run():
        b=Bridge(tmp_path);b.screen=text;b.command=command;c=ApprovalCoordinator(b)
        first=await c.inspect('%1','peer')
        assert (await c.answer('%1','peer',first['token'],choice,'operation'))['state']=='sent'
        assert b.writes==[keys]
    asyncio.run(run())


def test_log_failure_does_not_block_and_unknown_never_retries(tmp_path):
    async def run():
        b=Bridge(tmp_path);c=ApprovalCoordinator(b);first=await c.inspect('%1','peer')
        (tmp_path/'approval-actions.jsonl').mkdir();b.unknown=True
        result=await c.answer('%1','peer',first['token'],1,'operation')
        assert result['state']=='unknown' and result['logWarning']
        await c.answer('%1','peer',first['token'],1,'another-operation')
        assert len(b.writes)==1 and (await c.inspect('%1','peer'))['state']=='unknown'
    asyncio.run(run())


from approval_fixture import fake_pane


@pytest.mark.parametrize('text,choice,selected,key',[(MCP,i,i,'\r') for i in range(1,5)]+[(READ,i,i,'\r') for i in range(1,5)]+[
    (COMMAND,1,1,'y'),(COMMAND,2,1,'p'),(COMMAND,3,1,'\x1b'),
    (COMMAND.replace('Read a generated fixture outside the sandbox.','生成した検証用ファイルを読み取ります。'*30),1,1,'y')])
def test_real_control_bridge_keys(fake_pane,tmp_path,text,choice,selected,key):
    from control_server import TmuxControlBridge,ControlConfig
    async def run():
        b=TmuxControlBridge(ControlConfig('127.0.0.1',0,'ApprovalFixture',str(fake_pane.wrapper),history_dir=tmp_path/'history'))
        await b.start()
        try:
            fake_pane.change(text)
            # Let the fake TUI finish its initial control-client resize redraw.
            await asyncio.sleep(.1)
            c=ApprovalCoordinator(b, harness_resolver=fake_pane.harness)
            for _ in range(80):
                value=await c.inspect(fake_pane.pane,run)
                if value.get('text')==text.replace('❯','›'):break
                await asyncio.sleep(.025)
            assert value['state']=='ready',value
            result=await c.answer(fake_pane.pane,run,value['token'],choice,'real-keys')
            assert result['state']=='sent',result
            for _ in range(80):
                if fake_pane.result.exists():break
                await asyncio.sleep(.025)
            actual=json.loads(fake_pane.result.read_text())
            assert actual==dict(selected=selected,key=key)
            raw=b''.join(bytes(json.loads(line)) for line in fake_pane.keys.read_text().splitlines())
            if key!='\r':assert raw==key.encode()
            else:assert b'[200~' not in raw and raw.endswith(b'\r')
        finally:await b.stop()
    asyncio.run(run())


def test_real_bridge_rechecks_changed_screen(fake_pane,tmp_path):
    from control_server import TmuxControlBridge,ControlConfig
    async def run():
        b=TmuxControlBridge(ControlConfig('127.0.0.1',0,'ApprovalFixture',str(fake_pane.wrapper),history_dir=tmp_path/'history'))
        await b.start()
        try:
            c=ApprovalCoordinator(b, harness_resolver=fake_pane.harness);value=await c.inspect(fake_pane.pane,run)
            assert value['state']=='ready',value
            fake_pane.change(MCP.replace('message_id: 9','message_id: 10'))
            for _ in range(80):
                if 'message_id: 10' in fake_pane.capture():break
                await asyncio.sleep(.025)
            result=await c.answer(fake_pane.pane,run,value['token'],1,'stale-screen')
            assert result['state']=='changed',result
            assert not fake_pane.keys.exists()
            fake_pane.change(MCP.replace('  4. Cancel\n',''))
            for _ in range(80):
                if '4. Cancel' not in fake_pane.capture():break
                await asyncio.sleep(.025)
            value=await c.inspect(fake_pane.pane,run)
            assert value['state']=='terminal' and 'choices' not in value
        finally:await b.stop()
    asyncio.run(run())


def test_identical_prompt_after_observed_close_is_a_new_approval(tmp_path):
    async def run():
        b=Bridge(tmp_path);c=ApprovalCoordinator(b)
        first=await c.inspect('%1',run)
        assert (await c.answer('%1',run,first['token'],1,'first'))['state']=='sent'
        b.screen='Response received\nWaiting.'
        assert (await c.inspect('%1',run))['state']=='none'
        b.screen=MCP
        next_=await c.inspect('%1',run)
        assert next_['state']=='ready' and next_['token']!=first['token']
        assert (await c.answer('%1',run,next_['token'],1,'second'))['state']=='sent'
        assert b.writes==[['Enter'],['Enter']]
    asyncio.run(run())


def test_two_tabs_racing_can_only_send_once(tmp_path):
    async def run():
        b=Bridge(tmp_path);c=ApprovalCoordinator(b);a=object();z=object()
        first=await c.inspect('%1',a);second=await c.inspect('%1',z)
        results=await asyncio.gather(c.answer('%1',a,first['token'],1,'first'),c.answer('%1',z,second['token'],4,'second'))
        assert sorted(r['state'] for r in results)==['refused','sent']
        assert b.writes==[['Enter']]
    asyncio.run(run())


def test_input_refused_before_first_byte_is_reported_as_unsent(tmp_path):
    from reader_approval import ApprovalNotSent
    async def run():
        b=Bridge(tmp_path);c=ApprovalCoordinator(b);value=await c.inspect('%1',run)
        async def refused(*args,**kwargs):raise ApprovalNotSent('input refused')
        b.approval_keys_locked=refused
        result=await c.answer('%1',run,value['token'],1,'refused')
        assert result['state']=='refused' and not b.writes
    asyncio.run(run())


@pytest.mark.parametrize('text,command',[(MCP,'codex'),(COMMAND,'codex'),(READ,'claude')])
def test_known_two_column_screen_gutter(text,command):
    padded='\n'.join('  '+line for line in text.splitlines())
    assert parse_screen(padded,command)['default']==(4 if command=='claude' else 1)


def test_selection_can_move_up_to_once(tmp_path):
    async def run():
        b=Bridge(tmp_path);b.screen=MCP.replace('› 1.','  1.').replace('  4.','› 4.')
        c=ApprovalCoordinator(b);value=await c.inspect('%1',run)
        assert (await c.answer('%1',run,value['token'],1,'move-up'))['state']=='sent'
        assert b.writes==[['Up','Up','Up','Enter']]
    asyncio.run(run())


@pytest.mark.parametrize('kind', ['approval-answer', 'approval-inspect'])
def test_closing_approval_transport_distinguishes_answer_from_inspect(tmp_path, capsys, kind):
    from orrery_backend import SessionBridgeManager

    async def run():
        bridge = Bridge(tmp_path)
        bridge.config.tmux_bin = 'unused-fixture'
        manager = SessionBridgeManager(bridge.config.tmux_bin, history_dir=tmp_path)
        manager.states['Fixture'] = SimpleNamespace(bridge=bridge)

        async def closed(peer, frame):
            if kind == 'approval-answer':
                assert frame['state'] == 'refused'
            raise ConnectionResetError('Cannot write to closing transport')

        bridge.send_json = closed
        await manager.handle_message(object(), {'Fixture'}, dict(
            type=kind, paneId='%1', token='private-token', operation='answer-one', choice=1, text='private-answer'))
        assert not bridge.writes

    asyncio.run(run())
    log = capsys.readouterr().err
    assert 'private-' not in log
    records = [json.loads(line.removeprefix('[orrery action] ')) for line in log.splitlines()
               if line.startswith('[orrery action] ')]
    assert records[-1]['operation'] == kind + '-reply'
    assert records[-1]['status'] == 'failed'
    if kind == 'approval-answer':
        assert len(records) == 2
        assert records[0]['operation'] == kind and records[0]['status'] == 'refused'
        assert 'expired' in records[0]['reason']
    else:
        assert len(records) == 1


def test_lost_answer_reply_does_not_repeat_input(tmp_path, capsys):
    from orrery_backend import SessionBridgeManager

    async def run():
        bridge = Bridge(tmp_path)
        bridge.config.tmux_bin = 'unused-fixture'
        manager = SessionBridgeManager(bridge.config.tmux_bin, history_dir=tmp_path)
        manager.states['Fixture'] = SimpleNamespace(bridge=bridge)
        coordinator = bridge._approval_coordinator = ApprovalCoordinator(bridge)
        peer = object()
        view = await coordinator.inspect('%1', peer)
        request = dict(type='approval-answer', paneId='%1', token=view['token'], operation='once', choice=1)

        async def closed(peer, frame):
            raise ConnectionResetError('Cannot write to closing transport')

        bridge.send_json = closed
        await manager.handle_message(peer, {'Fixture'}, request)
        assert len(bridge.writes) == 1
        log = capsys.readouterr().err
        assert log.index('"status": "sent"') < log.index('approval-answer-reply')
        await manager.handle_message(peer, {'Fixture'}, request)
        assert len(bridge.writes) == 1

    asyncio.run(run())


def test_unattached_approval_gets_an_explicit_unsent_reply(tmp_path):
    from orrery_backend import SessionBridgeManager
    async def run():
        class Peer:
            def __init__(self):self.frames=[]
            async def send_json(self,value):self.frames.append(value)
        manager=SessionBridgeManager('unused-fixture',history_dir=tmp_path);peer=Peer()
        await manager.handle_message(peer,set(),dict(type='approval-answer',paneId='%1',session='Fixture',requestId='request'))
        assert peer.frames==[dict(type='approval',paneId='%1',session='Fixture',requestId='request',state='unavailable',message='Pane unavailable')]
    asyncio.run(run())

@pytest.mark.parametrize('harness,screen,labels,multiple', [
    ('codex', """  Question 1/1 (1 unanswered)
  Which report?
  › 1. Summary            Use the short report.
    2. Detailed           Use the complete report.
    3. None of the above  Optionally, add details in notes (tab)
  tab to add notes | enter to submit answer | esc to interrupt""",
        ['Summary', 'Detailed', 'None of the above'], False),
    ('dsh', """    ─────────────▾  📋 Question 1/1   ─────────────
    ◈ Reports
    Which report?
    ❯○ Summary
       Use the short report.
     ◉ Detailed
       Use the complete report.
     ✎ Custom answer： Type directly…
    ↑/↓ select · Space multi-select · Ctrl+V paste · Type text to attach an answer · Enter submit · Esc
    cancel · Ctrl+K to fold / click the header
   108/131k 0.1%
   esc to interrupt""",
        ['Summary', 'Detailed', 'Custom answer'], True),
    ('agy', """Question
────────────────────────────────────────────────────
Question 1/1: Which report?
> 1. [ ] Summary
  2. [x] Detailed
  3. Write-in...
  ↑/↓ Navigate · space Toggle · enter Submit · esc Skip
esc to cancel                           plan · Gemini 3.1 Pro · low""",
        ['Summary', 'Detailed', 'Write-in...'], True),
])
def test_native_question_options_require_current_controls(harness,screen,labels,multiple):
    result=parse_screen(screen,'zsh',harness)
    assert result['kind']=='question' and result['multiple'] is multiple
    assert result['body']=='Which report?'
    assert [item['label'] for item in result['choices']]==labels
    assert result['choices'][-1]['other']
    assert not parse_screen(screen+'\n❯ Ordinary composer', 'zsh', harness)
    assert not parse_screen(screen, 'zsh', 'unknown')
    if harness == 'dsh':
        same_prompt = parse_screen(screen.replace('Which report?', 'Allow this operation?'), 'zsh', harness)
        assert same_prompt['kind'] == 'question'
    if multiple:
        assert [item['id'] for item in result['choices'] if item['checked']]==[2]


def _choice_coordinator(b):
    async def harness(pane):return 'claude'
    return ApprovalCoordinator(b,harness_resolver=harness)


def test_numbered_choice_answer_sends_the_pressed_row(tmp_path):
    async def run():
        b=Bridge(tmp_path);b.screen=CHOICE2;b.command='claude'
        coordinator=_choice_coordinator(b)
        view=await coordinator.inspect('%1','peer')
        assert view['state']=='ready' and view['kind']=='question' and view['mode']=='choice'
        assert view['body'].startswith('"Fixture artifact"')
        assert view['context'].startswith('This artifact was created outside your organization.')
        assert [choice['label'] for choice in view['choices']]==['Yes','No']
        result=await coordinator.answer('%1','peer',view['token'],2,'choose-two')
        assert result['state']=='sent',result
        assert b.writes==[['Down','Enter']]
    asyncio.run(run())


def test_auto_mode_screen_offers_yes_and_no(tmp_path):
    async def run():
        b=Bridge(tmp_path);b.screen=AUTO_MODE;b.command='claude'
        async def harness(pane):return 'claude'
        async def record(pane,partial):
            return dict(state='ready',name='Bash',body=AUTO_MODE_COMMAND,
                        description=AUTO_MODE_DESCRIPTION,digest='raw-digest')
        coordinator=ApprovalCoordinator(b,harness_resolver=harness,record_resolver=record)
        view=await coordinator.inspect('%1','peer')
        assert view['state']=='ready' and view['kind']=='permission'
        assert view['body']==AUTO_MODE_COMMAND
        assert [choice['label'] for choice in view['choices']]==['Yes','No']
    asyncio.run(run())


def test_numbered_choice_survives_redraw_but_not_a_changed_dialog(tmp_path):
    async def run():
        b=Bridge(tmp_path);b.screen=CHOICE2;b.command='claude'
        coordinator=_choice_coordinator(b)
        view=await coordinator.inspect('%1','peer')
        # Unrelated output above the dialog does not invalidate the token.
        b.screen='previous output\n'+CHOICE2
        result=await coordinator.answer('%1','peer',view['token'],1,'redraw')
        assert result['state']=='sent' and b.writes==[['Enter']]
        # A different dialog on the same pane cannot use the old token.
        b.screen=CHOICE2.replace('Fixture artifact','Another artifact')
        other=await coordinator.inspect('%1','peer')
        assert other['state']=='ready' and other['token']!=view['token']
        b.screen=CHOICE3
        refused=await coordinator.answer('%1','peer',other['token'],2,'changed')
        assert refused['state'] in ('changed','refused') and b.writes==[['Enter']]
    asyncio.run(run())


@pytest.mark.parametrize('screen', [
    DSH_APPROVAL + '\n' + DSH_COMPOSERS[0],
    DSH_APPROVAL + '\nnew output',
    DSH_APPROVAL.replace('2. No', '2. No\n     3. Always allow'),
    DSH_APPROVAL.replace('allow once', 'always allow'),
    DSH_APPROVAL.replace(' 2. No', '❯2. No'),
    DSH_APPROVAL.replace('❯', ' '),
    DSH_APPROVAL.replace('printf fixture', 'printf …'),
    DSH_APPROVAL.replace('Fixture reason', 'Fixture...'),
    DSH_APPROVAL.replace('Fixture reason', 'Fixture\u202ereason'),
    DSH_APPROVAL.split('\n', 1)[1],
])
def test_dsh_incomplete_or_old_approval(screen):
    assert parse_screen(screen, 'dsh', 'dsh') is None


@pytest.mark.parametrize('model', ['glm-5.3', 'nemochonk-compact', 'local-model…'])
def test_dsh_model_status(model):
    screen = DSH_APPROVAL.replace('deepseek-v4.1-flash', model)
    assert parse_screen(screen, 'dsh', 'dsh')['body'] == 'printf fixture'


@pytest.mark.parametrize('extra', [-1, 0, 1])
def test_dsh_command_cell_boundary(extra):
    # Include six leading cells and count the wide character as two.
    width = len(DSH_APPROVAL.splitlines()[0])
    command = 'echo 界' + 'x' * (width - 6 - 7 + extra)
    screen = DSH_APPROVAL.replace('printf fixture', command)
    card = parse_screen(screen, 'dsh', 'dsh')
    if extra < 0:
        assert card['body'] == command
    else:
        assert card is None


@pytest.mark.parametrize('old,new', [
    ('· bash', '· edit'), ('deepseek-', 'bad model-'), ('deepseek-', 'bad·model-'),
    ('deepseek-', 'bad\u202emodel-'), ('Fixture reason', 'Fixture\n    continued…'),
    ('Fixture reason', 'Fixture\n    continued...'), ('Fixture reason', 'Fixture\n    bad\tvalue'),
    ('Fixture reason', 'Fixture\n\n    more'), ('Fixture reason', 'Fixture\n    3. Always allow'),
    ('printf fixture', 'printf fixture\n      continued'),
])
def test_dsh_ambiguous_request(old, new):
    assert parse_screen(DSH_APPROVAL.replace(old, new), 'dsh', 'dsh') is None
