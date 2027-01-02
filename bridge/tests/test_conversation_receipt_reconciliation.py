"""Exercise Reader receipt rendering and reconciliation in Node without a browser."""

import json
from pathlib import Path
import shutil
import subprocess

import pytest


BRIDGE = Path(__file__).resolve().parents[1]

HARNESS = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const bridge = process.argv[1];
const source = fs.readFileSync(path.join(bridge, 'conversation_view.js'), 'utf8');

class Element {
  constructor() {
    this.children = [];
    this.dataset = {};
    this.attributes = new Map();
    this.listeners = new Map();
    this.className = '';
    this.classList = {
      add: name => { this.className += ' ' + name; },
      contains: name => this.className.split(/\s+/).includes(name),
    };
  }
  append(...children) { for (const child of children) this.insertBefore(child, null); }
  appendChild(child) { this.append(child); }
  prepend(child) { this.insertBefore(child, this.firstElementChild); }
  insertBefore(child, next) {
    if (child.fragment) {
      for (const row of [...child.children]) this.insertBefore(row, next);
      return;
    }
    child.remove();
    this.children.splice(next ? this.children.indexOf(next) : this.children.length, 0, child);
    child.parent = this;
  }
  remove() {
    if (!this.parent) return;
    this.parent.children.splice(this.parent.children.indexOf(this), 1);
    this.parent = null;
  }
  replaceWith(child) { this.parent.insertBefore(child, this); this.remove(); }
  get firstElementChild() { return this.children[0] || null; }
  get nextElementSibling() {
    return this.parent?.children[this.parent.children.indexOf(this) + 1] || null;
  }
  set innerHTML(markup) {
    for (const [, name] of markup.matchAll(/<span class="([^"]+)"/g)) {
      const span = new Element();
      span.className = name;
      this.append(span);
    }
  }
  querySelector(selector) {
    for (const child of this.children) {
      if (child.className.split(/\s+/).includes(selector.slice(1))) return child;
      const found = child.querySelector(selector);
      if (found) return found;
    }
    return null;
  }
  contains(element) { return this === element || this.children.some(child => child.contains(element)); }
  setAttribute(key, value) { this.attributes.set(key, value); }
  getAttribute(key) { return this.attributes.get(key); }
  addEventListener(name, listener) { this.listeners.set(name, listener); }
  focus() { document.activeElement = this; }
  click() { this.listeners.get('click')(); }
}

const noop = () => {};
const document = {
  dispatchEvent(event) { assert.equal(event.type, 'oc:prompt-recorded'); return true; },
  createElement: () => new Element(),
  createDocumentFragment: () => Object.assign(new Element(), {fragment: true}),
  activeElement: null,
};
const root = {getSelection: () => null};
const scroll = new Element(), pendingEl = new Element(), timeline = new Element();
timeline.querySelectorAll = () => [];
const promptEvents = new Map();
const start = 1700000000000;
let now = start, timerId = 0;
const timers = new Map();
const context = vm.createContext({
  assert, root, window: root, document, scroll, pendingEl, source: {}, AbortController, TextEncoder,
  CustomEvent: class { constructor(type, {detail}) { this.type = type; this.detail = detail; } },
  promptEvents, screen: {classList: {add: noop, remove: noop}}, queueMicrotask: noop,
  listen(target, type, handler) { assert.equal(target, document); promptEvents.set(type, handler); },
  followSubmitted: noop,
  opened: true, presented: true, enabled: true, providerLabel: 'Antigravity', mode: 'cursor',
  Date: class extends Date { static now() { return now; } },
  setTimeout(callback, delay) {
    timers.set(++timerId, {callback, deadline: now + delay});
    return timerId;
  },
  clearTimeout(id) { timers.delete(id); },
  advance(ms) {
    now += ms;
    for (const [id, task] of [...timers]) {
      if (task.deadline <= now) { timers.delete(id); task.callback(); }
    }
  },
  start, humanBubble: noop, addSubmissionAttachments: noop, showBroadcast: noop,
  showRecordedBroadcast: noop, updateReferenceCards: noop, paintSubmissionExpansion: noop,
  referenceCard: () => new Element(), appendReferences: noop, changeTail: paint => paint(), reserveTail: () => {},
  submissionUrls: new Map(), broadcasted: new Map(), motion: null,
  markSwitches: noop, timeline, eventsEl: timeline, events: new Map(), byteSize: event => event.text.length,
  earlier: new Element(), retry: new Element(), empty: new Element(),
  waiting: new Set(), toolGroups: [], tablePositions: new Map(), BINDING_ERRORS: [], READER_UNAVAILABLE: new Set(),
  WAIT_SECONDS: 25, MAX_WAITING: 4, MAX_EVENTS: 500, MAX_BYTES: 100000,
  OLDER_READS: 3, OLDER_LIMIT: 100, OLDER_EVENTS: 300,
  readerId: 'fixture', agent: 'Fixture', pollMs: 4000, liveKey: 'live',
  preview: null, documentOwner: null, checkDocument: noop, renderEvent: null,
  endOp: noop, opsActive: () => false, paintStatus: noop, getContext: noop,
  nearBottom: () => true, afterSending: () => 'latest', anchor: () => null, restoreAnchor: noop,
  readingPosition: () => null, storedReading: () => null,
  assistantText: event => event.role === 'assistant',
  saveTables: noop, restoreTables: noop, trim: () => false, regroupTools: noop,
  paintActivity: noop, modeMessage: noop, position: noop, remember: noop,
  paintLiveText: noop, plan: noop,
  rawRows: () => [...timeline.children],
  draw(event) {
    const row = new Element();
    row.dataset.eventId = event.id;
    row.textContent = event.text;
    return row;
  },
});
require(path.join(bridge, 'conversation_markdown.js'));
context.markdown = global.OrreryConversationMarkdown;
vm.runInContext(fs.readFileSync(path.join(bridge, 'conversation_reply.js'), 'utf8'), context);
vm.runInContext(fs.readFileSync(path.join(bridge, 'conversation_source.js'), 'utf8'), context);
function section(start, end) {
  const from = source.indexOf(start), to = source.indexOf(end, from);
  assert(from >= 0 && to > from);
  return source.slice(from, to);
}
vm.runInContext(
  'let submissions = [], submissionTimer = 0, flashTimer = 0, coalescingRecord = null, retainedBytes = 0;\n' +
  'let contextKey = ""; const fingerprint = root.OrreryConversationSource.bindingIdentity;\n' +
  'let generation = 1, before = null, after = null, invalidCursor = null, readSequence = 0;\n' +
  'let leaveRecord = null, finder = null, detached = false, landing = null;\n' +
  'let boundContext = {}, filePin = null;\n' +
  'let paused = false, busy = false, controller, holding, automaticOpening, sessionReloadAttempted;\n' +
  'let lastReplyPoll = null, last = {}, hasOlder = false, limited = false, readError, newCount = 0;\n' +
  'let lastUserScrollAt = 0, pendingPosition = null, carried = false;\nconst leaving = () => false;\n' +
  'let liveSample = null, seenLiveText = "", liveRow = null, tableMutating, followPending, pendingAction;\n' +
  'const sending = new Map(), matchedSubmissions = new Set(), observedIds = new Set(), observed = observedIds;\n' +
  section('function sentNotes(', 'function carryCrops(') +
  section('    const normalizePrompt=', '    const activityEl=') +
  section('    function referenceContent(', '    function viewport(') +
  section('    async function readOlder(', '    function context(') +
  section("    listen(document,'oc:prompt-sending'", '    function userScroll(') +
  "function message(text, label) { if (label === 'Read failed') readError = text; }\n" +
  "async function loadPage(direction) {\n" +
  "  assert.equal(await load(direction), true, readError);\n" +
  "}\n" +
  "function userEvent(id, text, delay) {\n" +
  "  return {id, text, role: 'user', kind: 'text', ts: new Date(start + delay).toISOString()};\n" +
  "}\n" +
  "function send(id, raw, delay) {\n" +
  "  const text = normalizePrompt(raw);\n" +
  "  submissions.push({id, raw, text, length: text.length, preview: raw, matchable: true,\n" +
  "    at: start + delay, name: 'Fixture', nextRead: readSequence + 1, known: new Set(observed), uncertain: new Set()});\n" +
  "  renderSubmissions();\n" +
  "}\n" +
  "function record(id, text, delay, extra={}, sequence=1) {\n" +
  "  const event = {...userEvent(id, text, delay), ...extra};\n" +
  "  observed.add(recordKey(event));\n" +
  "  reconcileSubmissions([event], 'newer', sequence);\n" +
  "}\n",
  context,
);
Promise.resolve(vm.runInContext(process.argv[2], context)).catch(error => {
  console.error(error);
  process.exitCode = 1;
});
"""

REFERENCE = """const reference = 'Reference: Fixture · assistant · 2026-01-01T00:00:00Z\\n' +
    'Recorded message: fixture-quote\\n> Earlier text\\n\\n引用テスト';
const followup = 'うん、改善されていると思う';
const combined = reference.replace('00:00:00Z', '00:00:01Z') + '\\n' + followup;
send('first', reference, 20);
send('second', followup, 100);
"""

LOAD_FIXTURE = r"""
const first = 'This is the first message', second = 'This is the follow-up';
const combined = first + '\n' + second;
const cursor = offset => 'a'.repeat(24) + ':' + offset;
function nativeEvent(offset, text, delay) {
  return {...userEvent(offset + ':0:0', text, delay), cursor_before: cursor(offset + ':0:0')};
}
function page(events, next, hasOlder = false) {
  return {mode: 'cursor', provider: 'antigravity', events, before: events[0]?.cursor_before,
    after: cursor(next + ':0:0'), has_older: hasOlder};
}
const invalid = Object.assign(new Error('invalid cursor'), {code: 'invalid_cursor'});
"""


def test_codex_skill_receipt_requires_a_new_matching_user_record():
    run_reader("""
root.OrreryConversationMarkdown = {...markdown, renderText: (text, el) => el.textContent = text};
assert.equal(markdown.skillEcho('/log 引数','Claude'), undefined);
assert.equal(markdown.skillEcho('/compact','Codex'), undefined);
assert.equal(markdown.skillEcho('/log/file','Codex'), undefined);
providerLabel = 'Codex';
record('old', '$log 引数', 1);
send('skill', '/log 引数', 10);
record('old', '$log 引数', 1);
record('other', '$logout 引数', 20);
record('args', '$log 別', 30);
assert.equal(submissions.length, 1);
record('new', '$log 引数', 40);
assert.equal(submissions.length, 0);
""")


def run_reader(script):
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    result = subprocess.run(
        [node, "-e", HARNESS, str(BRIDGE), script],
        capture_output=True, text=True, timeout=10,
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("skew", [-3000, 3000])
@pytest.mark.parametrize("mode", ["cursor", "fresh_tail"])
def test_remote_receipt_uses_new_record_despite_clock_skew(skew, mode):
    run_reader(f"""
getContext = () => ({{isRemote: true}});
mode = '{mode}';
record('old', 'repeat', {skew});
send('pending', 'repeat', 100);
record('old', 'repeat', {skew});
assert.equal(pendingEl.children.length, 1);
record('new', 'repeat', 150 + {skew});
assert.equal(pendingEl.children.length, 0);
""")


def test_local_receipt_rejects_earlier_unseen_record():
    run_reader("""
send('pending', 'repeat', 3100);
record('old', 'repeat', 150);
assert.equal(pendingEl.children.length, 1);
""")


def test_combined_reference_and_plain_receipts_reconcile_before_later_turn():
    run_reader(REFERENCE + """
record('combined', combined, 150);
send('third', '調査して改善したいね', 200);
record('later', '調査して改善したいね', 250);
assert.equal(pendingEl.children.length, 0);
""")


@pytest.mark.parametrize("uncertain", ["partial", "truncated", "outside-window"])
def test_unproven_combination_keeps_receipts_dismissible_after_later_turn(uncertain):
    run_reader(REFERENCE + f"const uncertain = {uncertain!r};" + """
const text = uncertain === 'partial' ? reference + '\\nMaybe ' + followup : combined;
record('combined', text, uncertain === 'outside-window' ? 6000 : 150,
       {truncated: uncertain === 'truncated'});
assert.equal(pendingEl.children.length, 2);
send('third', '調査して改善したいね', 6200);
record('later', '調査して改善したいね', 6250);
assert.equal(pendingEl.children.length, 2);
assert.equal(pendingEl.children[1].dataset.state, 'unmatched');
pendingEl.children[1].querySelector('.conversation-submission-dismiss').click();
assert.equal(pendingEl.children.length, 1);
assert.equal(pendingEl.children[0].dataset.submissionId, 'first');
""")


def test_late_receipt_can_be_dismissed_and_restores_reader_focus():
    run_reader("""
send('first', 'One sent message', 0);
send('second', 'Another sent message', 1000);
advance(59999);
const row = pendingEl.firstElementChild;
assert.equal(row.dataset.state, 'awaiting');
assert.equal(row.querySelector('.conversation-submission-dismiss'), null);
advance(1);
assert.equal(row.dataset.state, 'late');
const button = row.querySelector('.conversation-submission-dismiss');
assert(button);
assert.equal(button.getAttribute('aria-label'), 'Dismiss send receipt');
button.focus();
button.click();
assert.equal(document.activeElement, scroll);
assert.equal(pendingEl.children.length, 1);
assert.equal(pendingEl.firstElementChild.dataset.submissionId, 'second');
""")


def test_plain_short_words_are_not_treated_as_proof_of_coalescing():
    run_reader("""
send('one', 'yes', 20);
send('two', 'ok', 100);
record('two-lines', 'yes\\nok', 150);
assert.equal(pendingEl.children.length, 2);
""")


def test_ambiguous_coalesced_groups_keep_all_receipts():
    run_reader(REFERENCE + """
send('first-again', reference, 200);
send('second-again', followup, 300);
record('combined', combined, 350);
assert.equal(pendingEl.children.length, 4);
""")


def test_later_record_keeps_the_older_receipt_eligible_for_a_delayed_exact_match():
    run_reader("""
send('older', 'Sent first', 20);
send('newer', 'Sent second', 100);
record('later-arrival', 'Sent second', 150);
assert.equal(pendingEl.children.length, 1);
assert.equal(pendingEl.firstElementChild.dataset.state, 'unmatched');
record('delayed-arrival', 'Sent first', 50);
assert.equal(pendingEl.children.length, 0);
""")


def test_later_record_preserves_fifo_for_repeated_identical_sends():
    run_reader("""
send('first', 'Repeated prompt', 20);
send('second', 'Repeated prompt', 100);
record('exact', 'Repeated prompt', 150);
record('exact', 'Repeated prompt', 150);
assert.equal(pendingEl.children.length, 1);
assert.equal(pendingEl.firstElementChild.dataset.submissionId, 'second');
assert.equal(pendingEl.firstElementChild.dataset.state, 'awaiting');
""")


def test_combined_queued_notice_still_recovers_its_single_confirmed_prompt():
    run_reader("""
send('prompt', 'Apply the latest changes', 20);
record('with-notice', '', 100, {
  kind: 'mail',
  mail: [{coverage: 'complete', body: 'A queued notice.\\nApply the latest changes'}],
  queued_notice: {},
});
assert.equal(pendingEl.children.length, 0);
""")


@pytest.mark.parametrize("end", ["", " "])
def test_plain_coalesced_record_confirms_two_consecutive_antigravity_sends(end):
    run_reader(f"const end = {end!r};" + """
send('first', 'This is the first message', 20);
send('second', 'This is the follow-up', 100);
record('E1', 'This is the first message' + end + '\\nThis is the follow-up' + end, 150);
assert.equal(pendingEl.children.length, 0);
""")


@pytest.mark.parametrize("more_mail", [False, True])
def test_antigravity_mail_followed_by_two_queued_prompts_clears_both_receipts(tmp_path, more_mail):
    from test_conversation_antigravity import SID, STAMP, line, page, step

    path = tmp_path / "antigravity-cli/brain" / SID / ".system_generated/logs/transcript.jsonl"
    path.parent.mkdir(parents=True)
    request = ("ORRERY Mail notification: message #42 from Fixture [normal]: Palette. "
               "Body (complete; no inbox fetch needed): Blue ⏎ Green\n"
               "This is the first message\nThis is the follow-up")
    if more_mail:
        request = ("ORRERY Mail notification: message #41 from Fixture [normal]: Grid. "
                   "Body (complete; no inbox fetch needed): Table\n" + request +
                   "\nORRERY Mail notification: message #43 from Fixture [normal]: Legend. "
                   "Body (complete; no inbox fetch needed): Square")
    path.write_bytes(line(step(4, "USER_INPUT", "USER_EXPLICIT", f"<USER_REQUEST>\n{request}\n</USER_REQUEST>")))
    delivered = page(dict(name="Fixture", program="agy", history_binding="bound",
                          history_session_id=SID, history_receipt_ts=STAMP, transcript_path=str(path)))
    run_reader(LOAD_FIXTURE + f"const delivered = {json.dumps(delivered)}, sid = {json.dumps(SID)}, "
               f"moreMail = {json.dumps(more_mail)};" + r"""
(async () => {
  const target = {name: 'Fixture', program: 'agy', terminalPaneId: '%5', history_session_id: sid};
  getContext = () => target;
  contextKey = fingerprint(target);
  source.read = async () => page([], 0, true);
  await loadPage('initial');
  const queued = (id, text) => {
    const detail = {name: target.name, paneId: target.terminalPaneId, attemptId: id + '-attempt', text};
    promptEvents.get('oc:prompt-sending')({detail: {...detail, startedAt: Date.now()}});
    promptEvents.get('oc:prompt-submitted')({detail: {...detail, id, submittedAt: Date.now(),
      broadcastCount: 1, queueAction: () => assert.fail('Do not operate the queue')}});
  };
  const ids = () => Array.from(pendingEl.children, row => row.dataset.submissionId);
  // Both prompts have waited longer than the five-second coalescing window.
  advance(Date.parse(delivered.events[0].ts) - Date.now() - 53000);
  queued('a', first);
  advance(32000);
  queued('b', second);
  assert.deepEqual(ids(), ['a', 'b']);
  advance(21000);
  await loadPage('newer');
  assert.deepEqual(ids(), ['a', 'b']);
  source.read = async () => delivered;
  await loadPage('newer');
  assert.deepEqual(ids(), []);
  advance(61000);
  await loadPage('newer');
  assert.deepEqual(ids(), []);
  const expected = moreMail ? ['Grid', 'Palette', combined, 'Legend'] : ['Palette', combined];
  assert.deepEqual(Array.from(timeline.children, row => row.textContent), expected);
})();
""")


NOTICE = "ORRERY Mail notification: message #42 from Fixture [normal]: Palette. Body (complete; no inbox fetch needed): Blue"
COPIED = (f"The palette is ready.\nuser\n<USER_REQUEST>\n{NOTICE}\n</USER_REQUEST>\n<ADDITIONAL_METADATA>\n"
          "The current local time is: 2026-01-01T00:00:00Z.\n</ADDITIONAL_METADATA>\nIs this one real?")


def antigravity_events(request):
    from test_conversation_antigravity import step
    from conversation_readers import agy_normalize

    item = step(4, "USER_INPUT", "USER_EXPLICIT", f"<USER_REQUEST>\n{request}\n</USER_REQUEST>\n<ADDITIONAL_METADATA>\nx\n</ADDITIONAL_METADATA>")
    return [event for _, event in agy_normalize(item)]


@pytest.mark.parametrize("second", [COPIED, f"What is this?\n{NOTICE}\nIs it real?", f"{NOTICE}\nIs this one real?"],
                         ids=["copied-record", "notice-inside", "notice-first"])
def test_two_joined_sends_are_met_when_one_holds_a_line_like_a_notice(second):
    events = antigravity_events("Is it still running?\n" + second)
    run_reader(f"const second = {json.dumps(second)}, events = {json.dumps(events)};" + """
send('first', 'Is it still running?', 20);
send('second', second, 100);
send('queued', 'This one waits for the next turn', 200);
events.forEach((event, index) => record('4:' + index, event.text, 300, {...event, ts: new Date(start + 300).toISOString()}));
assert.deepEqual(Array.from(pendingEl.children, row => row.dataset.submissionId), ['queued']);
assert.notEqual(pendingEl.children[0].dataset.state, 'unmatched');
""")


@pytest.mark.parametrize("case", ["queued", "early", "early-queued", "early-cancel", "extra", "tie"])
def test_copied_notice_protects_an_unrecorded_question(case):
    copied = NOTICE.replace("#42", "#43") + "\nYes?"
    request = ("" if case in {"early", "early-cancel"} else NOTICE + "\n") + copied
    if case == "extra":
        request = "Another line\n" + request
    records = antigravity_events(request)
    run_reader(LOAD_FIXTURE + f"const scenario={case!r}, copied={json.dumps(copied)}, records={json.dumps(records)};" + """
(async () => {
  source.read = async () => page([], 0);
  await loadPage('initial');
  send('short', 'Yes?', 20);
  const detail = {name:'Fixture', attemptId:'pending', text:copied, startedAt:start + 100};
  const accept = () => promptEvents.get('oc:prompt-submitted')({detail:{...detail, id:'paste',
    submittedAt:detail.startedAt, broadcastCount:1}});
  promptEvents.get('oc:prompt-sending')({detail});
  if (!scenario.startsWith('early')) accept();
  if (scenario==='tie') send('again', copied, 130);
  source.read = async () => page(records.map((e, i) => ({...e, id:'100:0:'+i,
    step_index:4, ts:new Date(start + 150).toISOString()})), 900);
  await loadPage('newer');
  const ids = () => Array.from(pendingEl.children, row => row.dataset.submissionId);
  if (scenario.startsWith('early')) {
    assert.deepEqual(ids(), ['short', 'pending']);
    if (scenario==='early-cancel') {
      promptEvents.get('oc:prompt-send-cancelled')({detail});
      const next = {...detail, text:'A separate question', attemptId:'next', startedAt:start + 200};
      promptEvents.get('oc:prompt-sending')({detail:next});
      promptEvents.get('oc:prompt-submitted')({detail:{...next, id:'later', submittedAt:next.startedAt, broadcastCount:1}});
      assert.deepEqual(ids(), ['short', 'later']);
      return;
    }
    accept();
  }
  assert.deepEqual(ids(), scenario==='extra'?['short','paste']:scenario==='tie'?['short','paste','again']:['short']);
})();
""")


@pytest.mark.parametrize("case", [
    "image", "reference", "append", "image-between", "reference-between", "append-copy", "append-extra", "append-early",
])
def test_a_notice_preserves_native_matching(case):
    first, second = "Check the fixture input", "Tell me the result"
    if case.startswith("reference"):
        first = "Reference: Fixture · assistant · 2026-01-01T00:00:00Z\nRecorded message: sample\n> Earlier\n\n" + first
    if case.startswith("image"):
        second += "\n\n./.orrery-input-images/" + "a" * 32 + ".png"
    if case.startswith("append-"):
        second = NOTICE + "\nYes?"
    prefix = first if case.endswith("-between") or case.startswith("append-") else NOTICE + "\n" + first
    initial = antigravity_events(prefix)
    prefix = prefix.replace("00:00:00Z", "00:00:01Z")
    if case.endswith("-between"):
        prefix += "\n" + NOTICE
    combined = antigravity_events(prefix + "\n" + second + ("\nExtra" if case == "append-extra" else ""))
    if case.startswith("image"):
        combined[-1].update(input_images=True, input_display_text=first + "\nTell me the result",
                            references=[dict(id="tile", kind="image", input_image=True, label="Tiles.png")])
    run_reader(LOAD_FIXTURE + f"const scenario={case!r}, sent={json.dumps([first, second])}, "
               f"initial={json.dumps(initial)}, combinedRecords={json.dumps(combined)};" + """
(async () => {
  const target = {name:'Fixture', program:'agy', terminalPaneId:'%5', history_session_id:'fixture'};
  getContext = () => target;
  contextKey = fingerprint(target);
  source.read = async () => page([], 0);
  await loadPage('initial');
  const press = (id, text, attached) => {
    const detail = {name:'Fixture', paneId:'%5', attemptId:id+'-attempt', text, startedAt:Date.now(),
      attachments:attached?[{kind:'image', name:'Tiles.png'}]:[]};
    promptEvents.get('oc:prompt-sending')({detail});
    const accept = () => promptEvents.get('oc:prompt-submitted')({detail:{...detail, id, submittedAt:detail.startedAt, broadcastCount:1}});
    if (id==='b' && scenario==='append-early') return accept;
    accept();
  };
  const read = async (records, delay) => {
    source.read = async () => page(records.map((e,i) => ({...e,id:'100:0:'+i,step_index:4,
      ts:new Date(start + delay).toISOString()})), 900);
    await loadPage('newer');
  };
  advance(20);
  press('a', sent[0], false);
  const append = scenario.startsWith('append');
  if (append) {
    await read(initial, 50);
    assert.equal(pendingEl.children.length, 0);
  }
  advance(400);
  const accept = press('b', sent[1], scenario.startsWith('image'));
  advance(300);
  await read(combinedRecords, append?50:650);
  if (accept) accept();
  assert.deepEqual(Array.from(pendingEl.children, row => row.dataset.submissionId), scenario==='append-extra'?['b']:[]);
})();
""")


@pytest.mark.parametrize("case", [
    "literal", "turn-time", "third", "notice", "quote-only", "id", "quote", "reply", "incomplete", "other",
])
def test_antigravity_joined_reference_requires_the_entire_quote_and_reply(case):
    first = "Check the fixture input"
    quote = "The as yet unrecorded line"
    second = f"Reference: Fixture · assistant · 2026-01-01T00:00:00Z\nRecorded message: sample\n> {quote}\n\nCheck my reply"
    recorded = second if case == "literal" else second.replace("00:00:00Z", "00:00:01Z")
    sent = [quote, first]
    if case != "quote-only":
        sent.append(second)
    if case == "third":
        sent.append("Then check the last example")
        recorded += "\n" + sent[-1]
    if case == "notice":
        recorded = NOTICE + "\n" + recorded
    if case == "id":
        recorded = recorded.replace("message: sample", "message: other")
    if case == "quote":
        recorded = recorded.replace(quote, "Another quote")
    if case == "reply":
        recorded = recorded.replace("my reply", "another reply")
    if case == "incomplete":
        recorded = recorded.rsplit("\n", 1)[0]
    events = antigravity_events(first + "\n" + recorded)
    expected = ["0"] if case in {"literal", "turn-time", "third", "notice"} else list(map(str, range(len(sent))))
    run_reader(f"const sent={json.dumps(sent)}, records={json.dumps(events)}, expected={json.dumps(expected)};"
               f"providerLabel={'Codex' if case == 'other' else 'Antigravity'!r};" + """
sent.forEach((text, i) => send(String(i), text, 20 + i * 100));
records.forEach((event, i) => record('4:' + i, event.text, 400,
  {...event, ts:new Date(start + 400).toISOString()}));
assert.deepEqual(Array.from(pendingEl.children, row => row.dataset.submissionId), expected);
""")


@pytest.mark.parametrize("case", ["last-line", "first-line", "after", "before", "whole", "multiline"])
def test_queued_claude_notice_does_not_confirm_a_fragment(case, tmp_path):
    from test_conversation_providers import claude, line, page, row
    from test_conversation_queued import queued

    prompt = "Check the fixture"
    recorded, sent, expected = {
        "last-line": (NOTICE + "\nAnother line\nyes", ["yes"], ["0"]),
        "first-line": ("yes\n" + NOTICE + "\nAnother line", ["yes"], ["0"]),
        "after": (NOTICE + prompt, [prompt], []),
        "before": (prompt + NOTICE, [prompt], []),
        "multiline": (NOTICE + "Check\nthe fixture", ["Check\nthe fixture"], []),
        "whole": (NOTICE + "\nAnother line\nyes", ["yes", NOTICE + "\nAnother line\nyes"], ["0"]),
    }[case]
    path = tmp_path / "input.jsonl"
    path.write_bytes(line(claude("assistant", "")) + line(queued(recorded)))
    event, = page(row(path, "claude"))["events"]
    assert event["queue_attachment"]
    run_reader(f"const sent={json.dumps(sent)}, event={json.dumps(event)}, expected={json.dumps(expected)};" + """
providerLabel = 'Claude';
sent.forEach((text, i) => send(String(i), text, 20 + i));
record('queued', event.text, 150, {...event, ts:new Date(start + 150).toISOString()});
assert.deepEqual(Array.from(pendingEl.children, row => row.dataset.submissionId), expected);
""")


@pytest.mark.parametrize("case", ["plain", "queued", "repeat", "other"])
def test_joined_reference_may_arrive_before_ack(case):
    quote = "Reference: Fixture · assistant · 2026-01-01T00:00:00Z\nRecorded message: sample\n> Earlier\n\nMy reply"
    first = quote if case == "repeat" else "Check the fixture input"
    request = (first + "\n" + quote).replace("00:00:00Z", "00:00:01Z")
    if case == "other":
        request = request.replace("message: sample", "message: other")
    event, = antigravity_events(request)
    run_reader(LOAD_FIXTURE + f"const scenario={case!r}, sent={json.dumps([first, quote])}, event={json.dumps(event)};" + """
(async () => {
  source.read = async () => page([], 0);
  await loadPage('initial');
  send('first', sent[0], 20);
  submissions[0].queueHint = scenario==='queued';
  const detail = {name:'Fixture', attemptId:'pending', text:sent[1], startedAt:start + 120};
  promptEvents.get('oc:prompt-sending')({detail});
  source.read = async () => page([{...event,...nativeEvent(100, event.text, 300),step_index:4}], 900);
  await loadPage('newer');
  const ids = () => Array.from(pendingEl.children, row => row.dataset.submissionId);
  assert.deepEqual(ids(), ['first', 'pending']);
  promptEvents.get('oc:prompt-submitted')({detail:{...detail, id:'second', submittedAt:detail.startedAt,
    queueHint:scenario==='queued', broadcastCount:1}});
  assert.deepEqual(ids(), scenario==='other'?['first','second']:[]);
})();
""")


def test_a_copied_record_in_a_prompt_is_shown_as_the_prompt():
    events = antigravity_events("Is it still running?\n" + COPIED)
    assert [(event["kind"], event["text"]) for event in events] == [("text", "Is it still running?\n" + COPIED)]
    # A notice that Telemetry queued before a prompt stays a Mail card.
    assert [event["kind"] for event in antigravity_events(NOTICE + "\nIs it still running?")] == ["mail", "text"]


@pytest.mark.parametrize("case", [
    "interior", "short", "duplicate", "overlap", "between", "first-stamp", "reference",
    "separate", "notice-first", "notice-middle", "notice-later",
])
def test_notice_parts_require_complete_unambiguous_evidence(case):
    from conversation_readers import normalize
    from test_conversation_antigravity import step

    first = "Check the fixture input 📎"
    plain = [first, "Check the second fixture", "Explain the result"]
    second = f"See this example\n{NOTICE}\nWhat does it mean?"
    reference = "Reference: Fixture · assistant · 2026-01-01T00:00:00Z\nRecorded message: fixture\n> Earlier\n\nMy reply"
    sends, request, expected = {
        "interior": (["yes"], f"{NOTICE}\nA different prompt\nyes\nAnother line", ["0"]),
        "short": (["yes", "ok"], f"{NOTICE}\nyes\nok", ["0", "1"]),
        "duplicate": ([first, first], f"{NOTICE}\n{first}", ["1"]),
        "overlap": ([second, "What does it mean?"], second, ["1"]),
        # Without a literal paste in flight, genuine notices separate native prompts.
        "separate": (["yes"], f"Another prompt\n{NOTICE}\nyes\n{NOTICE}", []),
        "notice-first": (plain[:2], "\n".join([NOTICE, *plain[:2]]), []),
        "notice-middle": (plain, "\n".join([first, NOTICE, *plain[1:]]), []),
        "notice-later": (plain, "\n".join([*plain[:2], NOTICE, plain[2]]), []),
        "between": ([first, second], f"{NOTICE}\n{first}\n{NOTICE}\n{second}\n{NOTICE}", []),
        "reference": ([reference], reference.replace("00:00:00Z", "00:00:01Z") + "\n" + NOTICE, []),
        "first-stamp": ([first, second], first + "\n" + second, []),
    }[case]
    item = step(4, "USER_INPUT", "USER_EXPLICIT", f"<USER_REQUEST>\n{request}\n</USER_REQUEST>")
    records = [dict(event, id=f"40:0:{index}") for index, event in normalize(item, "antigravity", None)]
    stamp = 50 if case == "first-stamp" else 300
    run_reader(f"const sends={json.dumps(sends)}, records={json.dumps(records)}, "
               f"expected={json.dumps(expected)}, stamp={stamp};" + """
sends.forEach((text, i) => send(String(i), text, i * 100 + 20));
for (const sequence of [1, 2]) {
  for (const event of records) record(event.id, event.text, stamp,
    {...event, ts:new Date(start + stamp).toISOString()}, sequence);
  assert.deepEqual(Array.from(pendingEl.children, row => row.dataset.submissionId), expected);
}
""")


def test_joined_notice_reconciles_after_ack_of_second_send():
    second = f"{NOTICE}\nCheck the example"
    records = antigravity_events("Check the fixture input\n" + second)
    run_reader(LOAD_FIXTURE + f"const secondText={json.dumps(second)}, records={json.dumps(records)};" + """
(async () => {
  source.read = async () => page([], 0);
  await loadPage('initial');
  send('one', 'Check the fixture input', 20);
  const detail = {name: 'Fixture', attemptId: 'pending', text: secondText, startedAt: start + 100};
  promptEvents.get('oc:prompt-sending')({detail});
  source.read = async () => page(records.map((e, i) => ({...e, ...nativeEvent(100 + i, e.text, 150),
    kind: e.kind, step_index: 4, id: '100:0:' + i})), 900);
  await loadPage('newer');
  promptEvents.get('oc:prompt-submitted')({detail: {...detail, id:'two', submittedAt:detail.startedAt, broadcastCount:1}});
  assert.equal(pendingEl.children.length, 0);
})();
""")


@pytest.mark.parametrize("provider", ["claude", "codex", "dsh", "hermes"])
def test_a_prompt_that_begins_with_a_copied_notice_is_the_persons_text(provider, tmp_path):
    from test_conversation_mail import native

    text = NOTICE + "\nIs this one real?"
    event, = native(tmp_path, provider, text)
    run_reader(LOAD_FIXTURE + f"const text = {json.dumps(text)}, event = {json.dumps(event)}, provider = {provider!r};" + r"""
(async () => {
  const deliver = (...records) => ({...page(records, 900), provider});
  source.read = async () => deliver();
  await loadPage('initial');
  send('partial', 'Is this one real?', 10);
  send('own', text, 20);
  const {id, cursor_before, ts} = nativeEvent(300, '', 90);
  source.read = async () => deliver({...event, id, cursor_before, ts});
  await loadPage('newer');
  assert.deepEqual(Array.from(pendingEl.children, row => row.dataset.submissionId), ['partial']);
  assert.deepEqual(Array.from(timeline.children, row => row.textContent), [text]);
})();
""")


def test_a_held_send_is_not_reported_as_missing_while_the_turn_runs():
    run_reader("""
let state = 'work';
getContext = () => ({act_state: state});
send('held', 'Do this after the running turn', 0);
submissions[0].queueHint = true;
send('typed', 'This one was not held', 10);
advance(61000);
assert.deepEqual(Array.from(pendingEl.children, row => row.dataset.state), ['awaiting', 'late']);
state = 'wait';
renderSubmissions();
assert.deepEqual(Array.from(pendingEl.children, row => row.dataset.state), ['late', 'late']);
""")


@pytest.mark.parametrize("case", [
    "record-first", "row-before-first", "row-before-second", "changed", "cancelled",
])
def test_a_joined_record_meets_a_send_that_is_accepted_after_it(case):
    run_reader(LOAD_FIXTURE + f"const scenario = {json.dumps(case)};" + r"""
(async () => {
  const sends = ['Look at the failing check first', 'はい'];
  const read = async (...records) => {
    source.read = async () => page(records, 900);
    await loadPage('newer');
  };
  const press = (id, text, queueHint) => {
    const detail = {name: 'Fixture', attemptId: id, text, displayText: text, startedAt: Date.now()};
    promptEvents.get('oc:prompt-sending')({detail});
    return () => promptEvents.get('oc:prompt-submitted')({detail: {...detail, id, submittedAt: detail.startedAt,
      broadcastCount: 1, queueHint}});
  };
  const ids = () => Array.from(pendingEl.children, row => row.dataset.submissionId);
  const work = {...nativeEvent(100, 'read_file', 0), role: 'assistant', kind: 'tool'};
  const joined = nativeEvent(300, sends.join('\n'), 31400);
  if (scenario === 'changed') joined.text = joined.text.replace('first', 'First');
  source.read = async () => page([], 0);
  await loadPage('initial');
  advance(400);
  const acceptFirst = press('a', sends[0], false);
  if (scenario === 'row-before-first') await read(work);
  acceptFirst();
  if (!scenario.startsWith('row-before')) await read(work);
  advance(11000);
  const acceptSecond = press('b', sends[1], scenario !== 'row-before-second');
  if (scenario === 'row-before-second') await read(work);
  if (scenario.startsWith('row-before')) acceptSecond();
  advance(20000);
  await read(joined);
  if (!scenario.startsWith('row-before')) {
    assert.deepEqual(ids(), ['a', 'b']);
    if (scenario === 'cancelled') {
      promptEvents.get('oc:prompt-send-cancelled')({detail: {attemptId: 'b'}});
      advance(3000);
      press('retry', sends[1], true)();
      await read(joined);
    } else acceptSecond();
  }
  assert.deepEqual(ids(), scenario === 'changed' ? ['a', 'b'] : scenario === 'cancelled' ? ['a', 'retry'] : []);
})();
""")


@pytest.mark.parametrize("case", [
    "unmarked", "first-unmarked",
    "no-more-work", "read-before-sends", "seen-before", "changed", "reversed", "codex",
])
def test_sends_behind_a_running_turn_meet_their_joined_record_without_queue_marks(case):
    run_reader(LOAD_FIXTURE + f"const scenario = {json.dumps(case)};" + r"""
(async () => {
  const sends = ['Look at the failing check first', 'And the helper is', 'not that'];
  if (scenario === 'codex') sends[0] = 'Reference: Fixture · assistant · 2026-01-01T00:00:00Z\n' +
    'Recorded message: fixture-quote\n> Earlier text\n\n' + sends[0];
  const deliver = (...records) => ({...page(records, 900), provider: scenario === 'codex' ? 'codex' : 'antigravity'});
  const refresh = async (...records) => {
    source.read = async () => deliver(...records);
    await loadPage('newer');
  };
  source.read = async () => deliver();
  await loadPage('initial');
  // A step carries the time it began, here before the sends that wait for its turn.
  const work = {...nativeEvent(100, 'read_file', 0), role: 'assistant', kind: 'tool'};
  if (scenario === 'seen-before') await refresh(work);
  let finishRead, reading;
  if (scenario === 'read-before-sends') {
    source.read = () => new Promise(resolve => { finishRead = resolve; });
    reading = loadPage('newer');
  }
  sends.forEach((text, index) => {
    advance([400, 8000, 4000][index]);
    send(String(index), text, Date.now() - start);
    submissions[index].queueHint = scenario === 'first-unmarked' && index > 0;
  });
  if (reading) {
    finishRead(deliver(work));
    await reading;
  } else if (scenario !== 'no-more-work') await refresh(work);
  assert.equal(pendingEl.children.length, 3);
  advance(20000);
  if (scenario === 'reversed') sends.reverse();
  const joined = sends.join('\n') + (scenario === 'changed' ? '.' : '');
  await refresh(nativeEvent(300, joined, Date.now() - start));
  assert.equal(pendingEl.children.length, scenario.endsWith('unmarked') ? 0 : 3);
})();
""")


@pytest.mark.parametrize("case", [
    "quick", "queued", "no-preview", "repeat", "other-image", "no-image",
    "partial", "suffix-only", "older", "seen", "unrecorded", "other-target",
    "broadcast", "truncated", "ambiguous", "first-stamp", "record-first",
    "reopen", "image-only", "reopen-old", "reopen-seen", "stale-read",
    "cancel-before-ack", "broadcast-at-ack", "reversed", "other-pane", "pane-changed", "gap",
    "three", "three-early", "missing-path", "wrong-kind", "no-queue",
    "duplicate-first", "duplicate-last",
    "codex", "claude", "dsh", "hermes",
])
def test_antigravity_combined_image_receipts(case):
    run_reader(LOAD_FIXTURE + f"const scenario = {json.dumps(case)};" + r"""
(async () => {
  const target = {name: 'Fixture', program: 'agy', terminalPaneId: '%5', history_session_id: 'fixture'};
  getContext = () => target;
  contextKey = fingerprint(target);
  source.read = async () => page([], 0, true);
  await loadPage('initial');
  const caption = 'Check the blue tile\nand count the stars.';
  const file = './.orrery-input-images/' + 'a'.repeat(32) + '.png';
  const other = file.replace('aaaa', 'bbbb');
  const image = {kind: 'image', name: 'Tiles.png'};
  const followup = scenario === 'image-only' ? file : caption + '\n\n' + file;
  const three = scenario.startsWith('three');
  const text = [first, ...(three ? [second] : []), followup].join('\n');
  const entry = {...nativeEvent(100, text, 0), step_index: 4, input_images: true,
    input_display_text: first + '\n' + caption,
    references: [{id: 'tile', kind: 'image', input_image: true, label: image.name}]};
  const ids = () => Array.from(pendingEl.children, row => row.dataset.submissionId);
  function submit(id, raw, attached, name = target.name, delay = false) {
    const detail = {name, text: raw, displayText: attached ? (raw === file ? '' : caption) : raw,
      attemptId: id + '-attempt', paneId: scenario === 'other-pane' && attached ? '%6' : target.terminalPaneId};
    const submittedAt = Date.now();
    const files = scenario === 'missing-path' ? [image, image] : scenario === 'wrong-kind' ? [{kind:'file'}] : [image];
    promptEvents.get('oc:prompt-sending')({detail: {...detail, startedAt: submittedAt, attachments: attached ? files : []}});
    const accept = () => promptEvents.get('oc:prompt-submitted')({detail: {...detail, id, submittedAt,
      broadcastCount: scenario === 'broadcast' || (delay && scenario === 'broadcast-at-ack') ? 2 : 1,
      queueAction: scenario !== 'no-queue' && (!attached || raw === file) ? () => assert.fail('Do not operate the queue') : null}});
    if (!delay) accept();
    return accept;
  }
  if (scenario === 'seen' || scenario === 'reopen-seen') {
    source.read = async () => page([entry], 200);
    await loadPage('newer');
  }
  advance(20);
  if (scenario === 'duplicate-first') { submit('prior', first, false); advance(100); }
  if (scenario !== 'suffix-only') submit('a', first, false);
  if (three) { advance(100); submit('middle', second, false); }
  if (scenario === 'gap') {
    advance(100); submit('gap', second, false, target.name, true);
    promptEvents.get('oc:prompt-send-cancelled')({detail: {attemptId:'gap-attempt'}});
  }
  let resolveRead, reading;
  if (scenario === 'stale-read') {
    after = null;  // An in-flight read without a held cursor.
    source.read = () => new Promise(resolve => { resolveRead = resolve; });
    reading = loadPage('newer');
  }
  advance(['quick', 'first-stamp'].includes(scenario) ? 400 : 165000);
  const early = ['record-first', 'three-early', 'cancel-before-ack', 'broadcast-at-ack'].includes(scenario);
  const accept = submit('b', followup, true, scenario === 'other-target' ? 'AnotherFixture' : target.name, early);
  if (scenario === 'repeat') { advance(100); submit('third', followup.replace(file, other), true); }
  if (scenario === 'ambiguous') {
    advance(100); submit('c', first, false);
    advance(100); submit('d', followup, true);
  }
  if (scenario === 'duplicate-last') {
    advance(100); submit('c', second, false);
    advance(100); submit('d', second, false);
  }
  if (scenario === 'pane-changed') target.terminalPaneId = '%6';
  const waiting = ids();
  advance(scenario === 'quick' ? 300 : 28000);
  const record = {...entry, ts: new Date(Date.now()).toISOString()};
  if (scenario === 'first-stamp') record.ts = new Date(start + 50).toISOString();
  if (scenario === 'reopen-old') record.ts = new Date(start + 10).toISOString();
  if (scenario === 'duplicate-last') record.text += '\n' + second;
  if (scenario === 'other-image') record.text = text.replace(file, other);
  if (scenario === 'partial') record.text = 'Extra words\n' + text;
  if (scenario === 'reversed') record.text = followup + '\n' + first;
  if (scenario === 'truncated') record.truncated = true;
  if (scenario === 'no-image') record.text = record.input_display_text;
  if (['no-preview', 'no-image', 'image-only'].includes(scenario)) {
    delete record.input_images; delete record.input_display_text; delete record.references;
  }
  const reply = {...nativeEvent(300, 'Fixture response.', Date.now() - start), step_index: 5, role: 'assistant'};
  const delivered = page(scenario === 'unrecorded' ? [reply] : [record, reply], 400);
  if (['codex', 'claude', 'dsh', 'hermes'].includes(scenario)) delivered.provider = scenario;
  source.read = async () => delivered;
  if (reading) {
    resolveRead(delivered);
    await reading;
  } else if (scenario.startsWith('reopen')) {
    events.clear(); timeline.children.slice().forEach(row => row.remove());
    after = before = null; generation++;
    await loadPage('initial');
  } else await loadPage(scenario === 'older' ? 'older' : 'newer');
  if (early) {
    assert.deepEqual(ids(), three ? ['a', 'middle', 'b-attempt'] : ['a', 'b-attempt']);
    if (scenario === 'cancel-before-ack') {
      promptEvents.get('oc:prompt-send-cancelled')({detail: {attemptId: 'b-attempt'}});
      advance(100); submit('retry', followup, true);
    } else accept();
  }
  advance(61000);
  await loadPage('newer');
  const expected = three || ['quick', 'queued', 'no-queue', 'no-preview', 'first-stamp', 'record-first', 'reopen', 'image-only'].includes(scenario) ? [] :
    scenario === 'repeat' ? ['third'] : scenario === 'cancel-before-ack' ? ['a', 'retry'] :
    scenario === 'broadcast-at-ack' ? ['a', 'b'] : waiting;
  assert.deepEqual(ids(), expected, JSON.stringify(Array.from(pendingEl.children,
    row => [row.dataset.submissionId, row.querySelector('.conversation-submission-state').textContent])));
  assert.equal(timeline.children.filter(row => row.textContent === reply.text).length, 1);
})();
""")


def test_record_updated_under_same_id_confirms_new_send_with_older_timestamp():
    run_reader("""
advance(55);
send('first', 'This is the first message', 20);
record('E1', 'This is the first message', 50);
assert.equal(pendingEl.children.length, 0);
let recorded = {id: 'E1', text: 'This is the first message'};
events.set('E1', recorded);
retainedBytes = byteSize(recorded);
timeline.append(draw(recorded));
advance(60);
send('second', 'This is the follow-up', 100);
assert(submissions[0].known.has('E1'));
advance(80);
record('E1', 'This is the first message\\nThis is the follow-up', 50);
assert.equal(pendingEl.children.length, 0);
assert.equal(timeline.children.length, 1);
assert.equal(timeline.firstElementChild.textContent, 'This is the first message\\nThis is the follow-up');
""")


@pytest.mark.parametrize("history", ["unmatched-first", "already-visible", "unchanged", "expired", "not-a-suffix", "newer-record", "old-read"])
def test_old_or_unproven_same_id_revision_does_not_confirm_send(history):
    run_reader(f"const history = {history!r};" + """
const first = 'This is the first message', second = 'This is the follow-up';
advance(55);
if (history !== 'unmatched-first') send('first', first, 20);
record('E1', history === 'unchanged' ? first + '\\n' + second : first, 50);
if (history === 'unchanged') {
  assert.equal(pendingEl.children.length, 1);
  pendingEl.firstElementChild.querySelector('.conversation-submission-dismiss').click();
}
if (history === 'already-visible') record('E1', first + '\\n' + second, 50);
if (history === 'newer-record') record('E2', 'A newer conversation turn', 60);
const delay = history === 'expired' ? 6050 : 100;
advance(delay);
send('second', second, delay);
if (history === 'old-read') submissions[0].nextRead = 2;
advance(80);
const revision = history === 'not-a-suffix' ? first + '\\nMaybe ' + second : first + '\\n' + second;
record('E1', revision, 50);
record('E1', revision, 50, {}, 2);
assert.equal(pendingEl.children.length, 1);
assert.equal(pendingEl.firstElementChild.dataset.submissionId, 'second');
""")


def test_invalid_antigravity_cursor_reads_latest_page_and_matches_revised_record(tmp_path):
    from test_conversation_antigravity import SID, history, line, page, step

    path = tmp_path.resolve() / "antigravity-cli/brain" / SID / ".system_generated/logs/transcript.jsonl"
    path.parent.mkdir(parents=True)
    first, second = "This is the first message", "This is the follow-up"
    stamp = "2023-11-14T22:13:20.050Z"
    row = dict(name="FixtureAgent", program="antigravity-cli", history_binding="bound",
               history_session_id=SID, history_receipt_ts=stamp, transcript_path=str(path))

    def write_record(text):
        path.write_bytes(line(step(
            0, "USER_INPUT", "USER_EXPLICIT", f"<USER_REQUEST>\n{text}\n</USER_REQUEST>"
        ) | {"created_at": stamp}))

    write_record(first)
    original = page(row)
    write_record(first + "\n" + second)
    with pytest.raises(history.HistoryUnavailable, match="invalid_cursor"):
        page(row, after=original["after"])
    revised = page(row)
    event, = revised["events"]
    assert (event["id"], event["ts"], event["text"]) == (
        original["events"][0]["id"], stamp, first + "\n" + second,
    )
    payload = json.dumps(dict(original=original, revised=revised, second=second))
    run_reader("const fixture = " + payload + ";" + '''
(async () => {
  advance(55);
  const initial = fixture.original.events[0];
  send('first', initial.text, 20);
  record(initial.id, initial.text, 50, {step_index: initial.step_index});
  advance(60);
  send('second', fixture.second, 100);
  advance(80);
  const calls = [], signal = {aborted: false};
  source.read = async (name, options) => {
    calls.push([name, options]);
    if (options.after) throw Object.assign(new Error('invalid cursor'), {code: 'invalid_cursor'});
    return fixture.revised;
  };
  after = fixture.original.after;
  const {page, sequence} = await readConversationPage('Fixture', {after, wait: 25, reader: 'fixture', signal}, 'newer', generation);
  assert.equal(calls.length, 2);
  assert.equal(calls[0][1].after, fixture.original.after);
  assert.equal(calls[1][1].after, undefined);
  assert.equal(calls[1][1].wait, undefined);
  assert.equal(calls[1][1].signal, signal);
  assert.equal(invalidCursor, fixture.original.after);
  assert.equal(after, null);
  reconcileSubmissions(page.events, 'newer', sequence);
  assert.equal(pendingEl.children.length, 0);
})();
''')


def test_invalid_cursor_fallback_is_one_attempt_and_does_not_retry_stale_binding():
    run_reader("""
(async () => {
  const calls = [], signal = {aborted: false};
  const malformed = Object.assign(new Error('invalid cursor'), {code: 'invalid_cursor'});
  source.read = async (name, options) => { calls.push(options); throw malformed; };
  after = 'bad';
  await assert.rejects(readConversationPage('Fixture', {after, signal}, 'newer', generation), {code: 'invalid_cursor'});
  assert.equal(calls.length, 2);
  assert.equal(after, null);
  calls.length = 0;
  await assert.rejects(readConversationPage('Fixture', {after: 'stale', signal}, 'newer', generation - 1), {code: 'invalid_cursor'});
  assert.equal(calls.length, 1);
  calls.length = 0;
  providerLabel = 'Claude';
  await assert.rejects(readConversationPage('Fixture', {after: 'bad', signal}, 'newer', generation), {code: 'invalid_cursor'});
  assert.equal(calls.length, 1);
})();
""")


@pytest.mark.parametrize("timing", ["valid", "outside-window", "read-before-send"])
def test_first_coalesced_record_may_keep_only_the_first_send_timestamp(timing):
    run_reader(f"const timing = {timing!r};" + """
const first = 'This is the first message', second = 'This is the follow-up';
send('first', first, 20);
send('second', second, timing === 'outside-window' ? 5250 : 100);
if (timing === 'read-before-send') submissions[1].nextRead = 2;
record('E1', first + '\\n' + second, 50);
assert.equal(pendingEl.children.length, timing === 'valid' ? 0 : 2);
""")


@pytest.mark.parametrize("same_page", [False, True])
def test_competing_user_record_with_same_timestamp_invalidates_append_proof(same_page):
    run_reader(f"const samePage = {str(same_page).lower()};" + """
const first = 'This is the first message', second = 'This is the follow-up';
advance(55);
send('first', first, 20);
record('E1', first, 50);
const ts = new Date(start + 50).toISOString();
if (!samePage) record('E2', 'A different conversation turn', 50);
advance(60);
send('second', second, 100);
advance(80);
const revised = {id: 'E1', text: first + '\\n' + second, role: 'user', kind: 'text', ts};
const other = {id: 'E2', text: 'A different conversation turn', role: 'user', kind: 'text', ts};
reconcileSubmissions(samePage ? [revised, other] : [revised], 'newer', 1);
assert.equal(pendingEl.children.length, 1);
assert.equal(pendingEl.firstElementChild.dataset.submissionId, 'second');
""")


@pytest.mark.parametrize("outcome", ["accepted", "cancelled", "read-before-send", "competing-record"])
def test_append_observed_before_ack_is_reserved_for_the_same_send_attempt(outcome):
    run_reader(f"const outcome = {outcome!r};" + """
const first = 'This is the first message', second = 'This is the follow-up';
advance(55);
send('first', first, 20);
record('E1', first, 50);
advance(60);
const held = {id: 'attempt', attemptId: 'attempt', at: start + 100, raw: second,
  preview: second, name: 'Fixture', matchable: true, sending: true,
  nextRead: outcome === 'read-before-send' ? 2 : 1, known: new Set(observed), uncertain: new Set()};
sending.set('attempt', held);
const ts = new Date(start + 50).toISOString();
events.set('E1', {id: 'E1', role: 'user', kind: 'text', text: first, ts});
advance(80);
record('E1', first + '\\n' + second, 50);
assert.equal(submissions.length, 0);
if (outcome === 'competing-record') record('E2', 'A different conversation turn', 50);
sending.delete('attempt');
send('second', second, 100);
const target = outcome === 'cancelled' ? 'other-attempt' : 'attempt';
submissions[0].attemptId = target;
submissions[0].nextRead = held.nextRead;
const history = typeof receiptHistory === 'function' ? receiptHistory(target) : [...events.values()];
reconcileSubmissions(history, 'newer', 2);
assert.equal(pendingEl.children.length, outcome === 'accepted' ? 0 : 1);
""")


@pytest.mark.parametrize("recorded", ["the send itself", "something else"])
def test_record_before_ack_is_matched_beside_an_older_unrecorded_send(recorded):
    run_reader(f"const same = {str(recorded == 'the send itself').lower()};" + """
const second = 'This is the follow-up';
const attempt = {name: 'Fixture', attemptId: 'attempt', text: second};
advance(20);
send('first', 'This is the first message', 20);
advance(100);
// Both notices carry the time SEND was pressed, as the composer sends them.
const at = Date.now();
promptEvents.get('oc:prompt-sending')({detail: {...attempt, startedAt: at}});
advance(50);
const text = same ? second : 'A different conversation turn';
events.set('E1', userEvent('E1', text, 150));
// As on the page: a new record is drawn and takes the sending row's place before it is matched.
timeline.append(draw(events.get('E1')));
landEarlyRecords([events.get('E1')], new Map());
record('E1', text, 150);
promptEvents.get('oc:prompt-submitted')({detail: {...attempt, id: 'second', submittedAt: at, broadcastCount: 1}});
assert.deepEqual(Array.from(pendingEl.children, row => row.dataset.submissionId), same ? ['first'] : ['first', 'second']);
""")


def test_invalid_cursor_recovery_cannot_switch_native_recording():
    run_reader("""
(async () => {
  const signal = {aborted: false};
  after = 'a'.repeat(24) + ':110:0:0';
  const wrongRecording = {after: 'b'.repeat(24) + ':120:0:0', events: []};
  source.read = async (name, options) => {
    if (options.after) throw Object.assign(new Error('invalid cursor'), {code: 'invalid_cursor'});
    return wrongRecording;
  };
  await assert.rejects(readConversationPage('Fixture', {after, signal}, 'newer', generation), {code: 'history_changed'});
  await assert.rejects(readConversationPage('Fixture', {signal}, 'initial', generation), {code: 'history_changed'});
})();
""")


def test_cursor_recovery_preserves_loaded_older_rows_and_pagination():
    run_reader(LOAD_FIXTURE + r"""
(async () => {
  const oldest = nativeEvent(80, 'Earlier conversation', -2000);
  const original = nativeEvent(240, first, 50);
  const revised = {...original, text: combined};
  const added = {...nativeEvent(510, 'A new assistant reply', 200), role: 'assistant'};
  source.read = async (_, options) => options.before ? page([oldest], 240) : page([original], 410, true);
  await loadPage('initial');
  await loadPage('older');
  const earlierRow = timeline.firstElementChild;
  assert.equal(earlierRow.dataset.eventId, oldest.id);
  assert.equal(before, oldest.cursor_before);
  assert.equal(hasOlder, false);

  source.read = async (_, options) => {
    if (options.after) throw invalid;
    return page([revised, added], 630, true);
  };
  await loadPage('newer');
  assert.deepEqual([...events.keys()], [oldest.id, revised.id, added.id]);
  assert.deepEqual([...timeline.children].map(row => row.textContent), [oldest.text, combined, added.text]);
  assert.equal(timeline.firstElementChild, earlierRow);
  assert.equal(events.get(revised.id).text, combined);
  assert.equal(before, oldest.cursor_before);
  assert.equal(hasOlder, false);
  assert.equal(after, cursor('630:0:0'));
})();
""")


@pytest.mark.parametrize("send_before_recovery", [True, False])
def test_cursor_recovery_confirms_append_only_if_read_started_after_send(send_before_recovery):
    run_reader(LOAD_FIXTURE + f"const sendBeforeRecovery = {str(send_before_recovery).lower()};" + r"""
(async () => {
  advance(55);
  send('first', first, 20);
  const original = nativeEvent(0, first, 50);
  source.read = async () => page([original], 170);
  await loadPage('initial');
  assert.equal(pendingEl.children.length, 0);
  let rejectCursor, resolveLatest, latestStarted;
  const readingLatest = new Promise(resolve => { latestStarted = resolve; });
  const revised = {...original, text: combined};
  source.read = async (_, options) => {
    if (options.after) return new Promise((_, reject) => { rejectCursor = reject; });
    return new Promise(resolve => { resolveLatest = resolve; latestStarted(); });
  };
  const polling = loadPage('newer');
  assert.equal(typeof rejectCursor, 'function');
  if (!sendBeforeRecovery) {
    rejectCursor(invalid);
    await readingLatest;
  }
  advance(60);
  send('second', second, 100);
  assert.equal(pendingEl.children.length, 1);
  if (sendBeforeRecovery) {
    rejectCursor(invalid);
    await readingLatest;
  }
  resolveLatest(page([revised], 240));
  await polling;
  assert.equal(pendingEl.children.length, sendBeforeRecovery ? 0 : 1);
  assert.equal(timeline.firstElementChild.textContent, combined);
})();
""")


@pytest.mark.parametrize("first_seen", ["single", "combined"])
def test_second_precision_records_reconcile_both_antigravity_sends(first_seen):
    run_reader(LOAD_FIXTURE + f"const firstSeen = {first_seen!r};" + r"""
(async () => {
  source.read = async () => page([], 0);
  await loadPage('initial');
  advance(55);
  send('first', first, 20);
  const original = nativeEvent(0, first, 0);
  original.ts = original.ts.replace('.000Z', 'Z');
  if (firstSeen === 'single') {
    source.read = async () => page([original], 170);
    await loadPage('newer');
    assert.equal(pendingEl.children.length, 0);
  }
  advance(60);
  send('second', second, 100);
  source.read = async (_, options) => {
    if (firstSeen === 'single' && options.after) throw invalid;
    return page([{...original, text: combined}], 240);
  };
  await loadPage('newer');
  assert.equal(pendingEl.children.length, 0);
  assert.equal(timeline.children.length, 1);
  assert.equal(timeline.firstElementChild.textContent, combined);
})();
""")


@pytest.fixture
def native_jsonl(tmp_path):
    from test_conversation_antigravity import SID, line, page, step

    path = tmp_path.resolve() / "antigravity-cli/brain" / SID / ".system_generated/logs/transcript.jsonl"
    path.parent.mkdir(parents=True)
    stamp = "2023-11-14T22:13:20Z"
    row = dict(name="FixtureAgent", program="antigravity-cli", history_binding="bound",
               history_session_id=SID, history_receipt_ts=stamp, transcript_path=str(path))

    def write(*messages, running=(), assistant=()):
        records = []
        for index, text in enumerate(messages):
            if index in assistant:
                record = step(index, "PLANNER_RESPONSE", "MODEL", text)
            else:
                record = step(index, "USER_INPUT", "USER_EXPLICIT", f"<USER_REQUEST>\n{text}\n</USER_REQUEST>")
            record["created_at"] = stamp
            if index in running:
                record["status"] = "RUNNING"
            records.append(line(record))
        path.write_bytes(b"".join(records))

    def read(**options):
        return page(row, **options)

    return write, read


@pytest.mark.parametrize("latest_limit", [1, 2])
def test_recovery_replaces_shifted_jsonl_rows_without_consuming_a_repeated_send(native_jsonl, latest_limit):
    from conversation_history import HistoryUnavailable

    write, read = native_jsonl
    earlier, rewritten, repeated = "Earlier loaded prompt", "Rewritten prompt", "Repeated prompt"
    write(earlier, rewritten, repeated)
    before = read(limit=2)
    older = read(before=before["before"])
    write(earlier, rewritten + "\nA longer appended line", repeated)
    with pytest.raises(HistoryUnavailable, match="invalid_cursor"):
        read(after=before["after"])
    recovered = read(limit=latest_limit)
    assert recovered["events"][-1]["id"] != before["events"][-1]["id"]
    recovered_older = read(before=recovered["before"])
    write(earlier, rewritten + "\nA longer appended line", repeated, repeated)
    latest = read(after=recovered["after"])
    fixture = json.dumps(dict(before=before, older=older, recovered=recovered, latest=latest,
                              repeated=repeated, recoveredOlder=recovered_older))
    run_reader("const fixture = " + fixture + ";" + r"""
(async () => {
  source.read = async (_, options) => options.before ? fixture.older : fixture.before;
  await loadPage('initial');
  await loadPage('older');
  advance(115);
  send('repeat', fixture.repeated, 100);
  source.read = async (_, options) => {
    if (options.after) throw Object.assign(new Error('invalid cursor'), {code: 'invalid_cursor'});
    return fixture.recovered;
  };
  await loadPage('newer');
  const expected = fixture.recovered.events.map(event => event.id);
  assert.deepEqual(
    {recordIds: [...events.keys()], rowIds: [...timeline.children].map(row => row.dataset.eventId),
      pending: pendingEl.firstElementChild?.dataset.submissionId},
    {recordIds: expected, rowIds: expected, pending: 'repeat'},
  );
  assert.equal(before, fixture.recovered.before);
  assert.equal(hasOlder, true);
  assert.equal(pendingEl.firstElementChild.dataset.state, 'awaiting');
  source.read = async (_, options) => {
    assert.equal(options.before, fixture.recovered.before);
    return fixture.recoveredOlder;
  };
  await loadPage('older');
  assert.deepEqual([...events.keys()], [...fixture.recoveredOlder.events.map(event => event.id), ...expected]);
  assert.equal(hasOlder, false);
  assert.equal(pendingEl.firstElementChild.dataset.state, 'awaiting');
  source.read = async () => fixture.latest;
  await loadPage('newer');
  assert.equal(pendingEl.children.length, 0);
})();
""")


@pytest.mark.parametrize(
    ("previously_visible", "repeated_text", "before_ack"),
    [(True, False, False), (False, False, False), (False, True, False), (False, True, True)],
)
def test_recovery_earlier_jsonl_user_row_only_competes_when_first_seen(
    native_jsonl, previously_visible, repeated_text, before_ack,
):
    from conversation_history import HistoryUnavailable

    write, read = native_jsonl
    first, second = "First send in this test", "Follow-up to the first send"
    earlier = second if repeated_text else "Earlier user input"
    running = () if previously_visible else (0,)
    write(earlier, running=running)
    initial = read()
    write(earlier, first, running=running)
    before = read(after=initial["after"])
    write(earlier, first + "\n" + second)
    with pytest.raises(HistoryUnavailable, match="invalid_cursor"):
        read(after=before["after"])
    recovered = read()
    assert initial["events"] == (recovered["events"][:1] if previously_visible else [])
    assert recovered["events"][1]["step_index"] == before["events"][0]["step_index"]
    assert recovered["events"][0]["ts"] == recovered["events"][1]["ts"]
    fixture = json.dumps(dict(initial=initial, before=before, recovered=recovered, first=first, second=second,
                              previouslyVisible=previously_visible, beforeAck=before_ack))
    run_reader("const fixture = " + fixture + ";" + r"""
(async () => {
  source.read = async () => fixture.initial;
  await loadPage('initial');
  advance(55);
  send('first', fixture.first, 20);
  source.read = async () => fixture.before;
  await loadPage('newer');
  assert.equal(pendingEl.children.length, 0);
  advance(60);
  const attempt = {id: 'attempt', attemptId: 'attempt', at: start + 100, name: 'Fixture',
    raw: fixture.second, preview: fixture.second, matchable: true, sending: true,
    nextRead: readSequence + 1, known: new Set(observed)};
  if (fixture.beforeAck) sending.set(attempt.id, attempt);
  else send('second', fixture.second, 100);
  source.read = async (_, options) => {
    if (options.after) throw Object.assign(new Error('invalid cursor'), {code: 'invalid_cursor'});
    return fixture.recovered;
  };
  await loadPage('newer');
  if (fixture.beforeAck) {
    sending.delete(attempt.id);
    send('second', fixture.second, 100);
    Object.assign(submissions[0], {attemptId: attempt.id, nextRead: attempt.nextRead, known: attempt.known});
    reconcileSubmissions(receiptHistory(attempt.id), 'newer', readSequence, observedIds);
  }
  assert.equal(pendingEl.children.length, fixture.previouslyVisible ? 0 : 1);
  if (!fixture.previouslyVisible) assert.equal(pendingEl.firstElementChild.dataset.submissionId, 'second');
  assert.equal(timeline.children.length, 2);
  assert.equal(timeline.children[1].textContent, fixture.first + '\n' + fixture.second);
})();
""")


def test_recovery_without_overlap_replaces_latest_page_and_can_load_gap(native_jsonl):
    from conversation_history import HistoryUnavailable

    write, read = native_jsonl
    first = "Initial prompt"
    revised = first + "\nAppended content"
    write(first)
    initial = read()
    write(revised, *(f"Later response {index}" for index in range(1, 106)), assistant=range(1, 106))
    with pytest.raises(HistoryUnavailable, match="invalid_cursor"):
        read(after=initial["after"])
    recovered = read()
    assert len(recovered["events"]) == 80
    assert recovered["events"][0]["step_index"] == 26
    older = read(before=recovered["before"])
    fixture = json.dumps(dict(initial=initial, recovered=recovered, older=older, revised=revised))
    run_reader("const fixture = " + fixture + ";" + r"""
(async () => {
  source.read = async () => fixture.initial;
  await loadPage('initial');
  source.read = async (_, options) => {
    if (options.after) throw Object.assign(new Error('invalid cursor'), {code: 'invalid_cursor'});
    if (options.before) {
      assert.equal(options.before, fixture.recovered.before);
      return fixture.older;
    }
    return fixture.recovered;
  };
  await loadPage('newer');
  assert.equal(events.size, 80);
  assert.equal(timeline.children.length, 80);
  assert.equal(hasOlder, true);
  assert.equal(earlier.hidden, false);
  await loadPage('older');
  assert.deepEqual([...events.values()].map(event => event.step_index), Array.from({length: 106}, (_, i) => i));
  assert.equal(timeline.firstElementChild.textContent, fixture.revised);
  assert.equal(hasOlder, false);
})();
""")


def test_valid_delta_with_shifted_step_resynchronizes_without_duplicating_row(native_jsonl):
    write, read = native_jsonl
    first, answer = "Original prompt", "Previously displayed answer"
    write(first, answer, assistant=(1,))
    initial = read()
    # Grow the first JSONL line by exactly the size of the answer's line.
    # The previous end cursor then lands on the new start of that answer.
    end = int(initial["after"].split(":")[1])
    answer_start = int(initial["events"][1]["cursor_before"].split(":")[1])
    revised = first + "x" * (end - answer_start)
    write(revised, answer, assistant=(1,))
    delta = read(after=initial["after"])
    shifted, = delta["events"]
    assert shifted["cursor_before"] == initial["after"]
    assert shifted["step_index"] == initial["events"][1]["step_index"]
    assert shifted["id"] != initial["events"][1]["id"]
    latest = read()
    fixture = json.dumps(dict(initial=initial, delta=delta, latest=latest, revised=revised, answer=answer))
    run_reader("const fixture = " + fixture + ";" + r"""
(async () => {
  source.read = async (_, options) => options.after ? fixture.delta : fixture.initial;
  await loadPage('initial');
  source.read = async (_, options) => options.after ? fixture.delta : fixture.latest;
  await loadPage('newer');
  assert.deepEqual([...events.keys()], fixture.latest.events.map(event => event.id));
  assert.deepEqual([...timeline.children].map(row => row.textContent), [fixture.revised, fixture.answer]);
  assert.equal(after, fixture.latest.after);
})();
""")


def test_shifted_overlapping_recovery_uses_new_cursor_to_load_earlier(native_jsonl):
    from conversation_history import HistoryUnavailable

    write, read = native_jsonl
    first = "Initial prompt"
    replies = [f"Response {index}" for index in range(1, 109)]
    assistant = range(1, 109)
    write(first, *replies[:105], assistant=assistant)
    initial = read()
    assert [event["step_index"] for event in initial["events"]] == list(range(26, 106))
    write(first, *replies, assistant=assistant)
    added = read(after=initial["after"])
    assert [event["step_index"] for event in added["events"]] == [106, 107, 108]

    revised = first + "\nAppended content"
    write(revised, *replies, assistant=assistant)
    with pytest.raises(HistoryUnavailable, match="invalid_cursor"):
        read(after=added["after"])
    with pytest.raises(HistoryUnavailable, match="invalid_cursor"):
        read(before=initial["before"])
    recovered = read()
    assert [event["step_index"] for event in recovered["events"]] == list(range(29, 109))
    assert recovered["events"][0]["id"] != initial["events"][3]["id"]
    earlier = read(before=recovered["before"])
    assert [event["step_index"] for event in earlier["events"]] == list(range(29))
    assert earlier["events"][0]["text"] == revised

    fixture = json.dumps(dict(initial=initial, added=added, recovered=recovered, earlier=earlier, revised=revised))
    run_reader("const fixture = " + fixture + ";" + r"""
(async () => {
  source.read = async () => fixture.initial;
  await loadPage('initial');
  source.read = async (_, options) => {
    assert.equal(options.after, fixture.initial.after);
    return fixture.added;
  };
  await loadPage('newer');
  assert.deepEqual([...events.values()].map(event => event.step_index),
                   Array.from({length: 83}, (_, i) => i + 26));

  source.read = async (_, options) => {
    if (options.after === fixture.added.after || options.before === fixture.initial.before) {
      throw Object.assign(new Error('invalid cursor'), {code: 'invalid_cursor'});
    }
    if (options.before) {
      assert.equal(options.before, fixture.recovered.before);
      return fixture.earlier;
    }
    return fixture.recovered;
  };
  await loadPage('newer');
  const recoveredIds = [...events.keys()];
  assert.equal(earlier.hidden, false);
  await loadPage('older');
  assert.deepEqual(recoveredIds, fixture.recovered.events.map(event => event.id));
  assert.deepEqual([...events.values()].map(event => event.step_index), Array.from({length: 109}, (_, i) => i));
  assert.equal(timeline.children.length, 109);
  assert.equal(timeline.firstElementChild.textContent, fixture.revised);
  assert.equal(before, fixture.earlier.before);
  assert.equal(after, fixture.recovered.after);
  assert.equal(hasOlder, false);
})();
""")


def test_claude_atomic_rewrite_resynchronizes_dom_in_place_and_clears_on_session_switch(tmp_path):
    import conversation_history as history

    path = tmp_path / "claude.jsonl"
    sid = "fixture-claude-session"
    row = dict(name="Fixture", program="claude-code", history_binding="bound",
               transcript_path=str(path), history_session_id=sid,
               history_receipt_ts="2026-11-04T07:00:00Z")

    def claude_msg(role, text, ts):
        return (json.dumps(dict(type=role, sessionId=sid, timestamp=ts,
                                message=dict(role=role, content=text))) + "\n").encode()

    path.write_bytes(
        claude_msg("user", "Initial prompt", "2026-11-04T07:00:00.100Z")
        + claude_msg("assistant", "Initial reply", "2026-11-04T07:00:01.200Z")
    )
    with history.open_reader(row) as reader:
        initial = reader.read_page()

    # Atomic rewrite to a new inode with a prepended metadata line shifting all byte offsets.
    tmp_file = tmp_path / "claude.jsonl.tmp"
    tmp_file.write_bytes(
        (json.dumps(dict(type="ai-title", sessionId=sid, title="Longer header line for offset shift")) + "\n").encode()
        + claude_msg("user", "Initial prompt", "2026-11-04T07:00:00.100Z")
        + claude_msg("assistant", "Initial reply", "2026-11-04T07:00:01.200Z")
        + claude_msg("assistant", "After rewrite", "2026-11-04T07:00:02.300Z")
    )
    tmp_file.replace(path)

    with pytest.raises(history.HistoryUnavailable, match="history_changed"):
        with history.open_reader(row) as reader:
            reader.read_page(after=initial["after"])
    with history.open_reader(row) as reader:
        resynced = reader.read_page()
    assert resynced["binding_id"] == initial["binding_id"]
    assert resynced["events"][0]["id"] != initial["events"][0]["id"]

    # Subsequent incremental poll with the new cursor.
    with path.open("ab") as stream:
        stream.write(claude_msg("assistant", "Incremental after resync", "2026-11-04T07:00:03.400Z"))
    with history.open_reader(row) as reader:
        delta = reader.read_page(after=resynced["after"])

    fixture = json.dumps(dict(initial=initial, resynced=resynced, delta=delta))
    run_reader("const fixture = " + fixture + ";" + r"""
(async () => {
  providerLabel = 'Claude';
  let cleared = 0;
  clear = () => { cleared++; events.clear(); timeline.children.length = 0; before = after = invalidCursor = null; last.bindingId = null; };
  cancelEarlier = () => {};
  source.read = async () => ({...fixture.initial, provider: 'claude'});
  await loadPage('initial');
  const firstRow = timeline.children[0], secondRow = timeline.children[1];
  assert.equal(timeline.children.length, 2);

  // Atomic rewrite: after cursor gets 409 history_changed, resyncs cursorlessly, reuses existing DOM rows.
  source.read = async (_, options) => {
    if (options.after === fixture.initial.after) {
      throw Object.assign(new Error('changed'), {code: 'history_changed'});
    }
    if (options.after === fixture.resynced.after) {
      return {...fixture.delta, provider: 'claude'};
    }
    return {...fixture.resynced, provider: 'claude'};
  };
  await loadPage('newer');
  assert.equal(cleared, 0);
  assert.equal(timeline.children.length, 3);
  assert.equal(timeline.children[0], firstRow);
  assert.equal(timeline.children[1], secondRow);
  assert.equal(firstRow.dataset.eventId, fixture.resynced.events[0].id);
  assert.equal(secondRow.dataset.eventId, fixture.resynced.events[1].id);
  assert.equal(timeline.children[2].textContent, 'After rewrite');
  assert.equal(newCount, 0);
  assert.equal(after, fixture.resynced.after);

  // Incremental poll using new cursor works normally.
  await loadPage('newer');
  assert.equal(timeline.children.length, 4);
  assert.equal(timeline.children[3].textContent, 'Incremental after resync');

  // Control: real session switch (different binding_id) MUST clear old rows.
  source.read = async (_, options) => {
    if (options.after) throw Object.assign(new Error('changed'), {code: 'history_changed'});
    return {
      mode: 'cursor', provider: 'claude', binding_id: 'f'.repeat(24),
      events: [{id: '0:0:0', kind: 'text', role: 'user', text: 'Foreign session', ts: '2026-11-04T08:00:00Z'}],
      before: 'b'.repeat(24) + ':0:0:0', after: 'b'.repeat(24) + ':50:0:0', has_older: false,
    };
  };
  const ok = await load('newer');
  assert.equal(ok, undefined);
  assert.equal(cleared, 1);
  assert.equal(timeline.children.length, 0);

  // Control: missing binding_id MUST clear old rows fail-closed even when events look identical.
  source.read = async (_, options) => {
    if (options.after) throw Object.assign(new Error('changed'), {code: 'history_changed'});
    return {
      mode: 'cursor', provider: 'claude',
      events: [{id: '10:0:0', kind: 'text', role: 'user', text: 'Loaded prompt', ts: '2026-11-04T07:00:00Z'}],
      before: 'c'.repeat(24) + ':10:0:0', after: 'c'.repeat(24) + ':40:0:0', has_older: false,
    };
  };
  await loadPage('initial');
  assert.equal(last.bindingId, null);
  source.read = async (_, options) => {
    if (options.after) throw Object.assign(new Error('changed'), {code: 'history_changed'});
    return {
      mode: 'cursor', provider: 'claude',
      events: [{id: '10:0:0', kind: 'text', role: 'user', text: 'Loaded prompt', ts: '2026-11-04T07:00:00Z'}],
      before: 'd'.repeat(24) + ':10:0:0', after: 'd'.repeat(24) + ':40:0:0', has_older: false,
    };
  };
  await load('newer');
  assert.equal(cleared, 2);
  assert.equal(timeline.children.length, 0);
})();
""")


def test_claude_atomic_rewrite_equal_stride_migrates_in_one_hop():
    run_reader(r"""
(async () => {
  providerLabel = 'Claude';
  const bindingId = 'e'.repeat(24);
  let cleared = 0, restoredAnchor = null;
  clear = () => { cleared++; events.clear(); timeline.children.length = 0; before = after = invalidCursor = null; last.bindingId = null; };
  cancelEarlier = () => {};
  nearBottom = () => false;
  anchor = () => ({id: JSON.stringify(['event', '200:0:0']), top: 12});
  restoreAnchor = saved => { restoredAnchor = saved; };

  const initialEvents = [
    {id: '100:0:0', kind: 'text', role: 'user', text: 'User one', ts: '2026-11-04T07:00:00Z'},
    {id: '200:0:0', kind: 'text', role: 'assistant', text: 'Assistant one', ts: '2026-11-04T07:00:01Z'},
    {id: '300:0:0', kind: 'text', role: 'user', text: 'User two', ts: '2026-11-04T07:00:02Z'},
  ];
  source.read = async () => ({
    mode: 'cursor', provider: 'claude', binding_id: bindingId, events: initialEvents,
    before: 'a'.repeat(24) + ':100:0:0', after: 'a'.repeat(24) + ':400:0:0', has_older: false,
  });
  await loadPage('initial');
  const row1 = timeline.children[0], row2 = timeline.children[1], row3 = timeline.children[2];
  matchedSubmissions.add('300:0:0');
  broadcasted.set('200:0:0', {id: '200:0:0'});
  tablePositions.set(JSON.stringify(['200:0:0', 0]), {scrollLeft: 3});

  // Rewrite shifts +100 per event (100->200, 200->300, 300->400) AND puts an unrelated new event at 100:0:0.
  const rewrittenEvents = [
    {id: '100:0:0', kind: 'text', role: 'user', text: 'Brand new prepended prompt', ts: '2026-11-04T07:00:00Z'},
    {id: '200:0:0', kind: 'text', role: 'user', text: 'User one', ts: '2026-11-04T07:00:00Z'},
    {id: '300:0:0', kind: 'text', role: 'assistant', text: 'Assistant one', ts: '2026-11-04T07:00:01Z'},
    {id: '400:0:0', kind: 'text', role: 'user', text: 'User two', ts: '2026-11-04T07:00:02Z'},
  ];
  source.read = async (_, options) => {
    if (options.after) throw Object.assign(new Error('changed'), {code: 'history_changed'});
    return {
      mode: 'cursor', provider: 'claude', binding_id: bindingId, events: rewrittenEvents,
      before: 'b'.repeat(24) + ':100:0:0', after: 'b'.repeat(24) + ':500:0:0', has_older: false,
    };
  };
  await loadPage('newer');

  assert.equal(cleared, 0);
  assert.equal(timeline.children[1], row1);
  assert.equal(timeline.children[2], row2);
  assert.equal(timeline.children[3], row3);
  assert.equal(restoredAnchor.id, JSON.stringify(['event', '300:0:0']));
  assert.equal(tablePositions.has(JSON.stringify(['200:0:0', 0])), false);
  assert.equal(tablePositions.has(JSON.stringify(['400:0:0', 0])), false);
  assert.equal(tablePositions.get(JSON.stringify(['300:0:0', 0])).scrollLeft, 3);
  assert.equal(matchedSubmissions.has('400:0:0'), true);
  assert.equal(matchedSubmissions.has('300:0:0'), false);
  assert.equal(broadcasted.has('300:0:0'), true);
  assert.equal(broadcasted.has('200:0:0'), false);
  assert.equal(broadcasted.has('400:0:0'), false);
  assert.equal(newCount, 1);
})();
""")


def test_claude_atomic_rewrite_scrolled_up_above_tail_recovers_anchor_via_read_to_position():
    run_reader(r"""
(async () => {
  providerLabel = 'Claude';
  const bindingId = 'f'.repeat(24);
  let cleared = 0, olderCalls = 0;
  clear = () => { cleared++; events.clear(); timeline.children.length = 0; before = after = invalidCursor = null; last.bindingId = null; };
  cancelEarlier = () => {};

  const olderInitial = [
    {id: '100:0:0', kind: 'text', role: 'user', text: 'Scrolled anchor prompt', ts: '2026-11-04T07:00:00Z'},
    {id: '200:0:0', kind: 'text', role: 'assistant', text: 'Scrolled anchor reply', ts: '2026-11-04T07:00:01Z'},
  ];
  const tailInitial = [
    {id: '500:0:0', kind: 'text', role: 'user', text: 'Tail prompt', ts: '2026-11-04T07:05:00Z'},
    {id: '600:0:0', kind: 'text', role: 'assistant', text: 'Tail reply', ts: '2026-11-04T07:05:01Z'},
  ];
  source.read = async (_, options) => {
    if (options.before === 'a'.repeat(24) + ':500:0:0') {
      return {
        mode: 'cursor', provider: 'claude', binding_id: bindingId, events: olderInitial,
        before: 'a'.repeat(24) + ':100:0:0', after: 'a'.repeat(24) + ':300:0:0', has_older: false,
      };
    }
    return {
      mode: 'cursor', provider: 'claude', binding_id: bindingId, events: tailInitial,
      before: 'a'.repeat(24) + ':500:0:0', after: 'a'.repeat(24) + ':700:0:0', has_older: true,
    };
  };
  await loadPage('initial');
  await loadPage('older');
  assert.equal(timeline.children.length, 4);
  const keptOlderRow = timeline.children[0];

  // Scroll above the tail window and trigger atomic rewrite where tail read alone lacks the reading anchor.
  nearBottom = () => false;
  readingPosition = () => ({
    eventId: '100:0:0', ts: '2026-11-04T07:00:00Z', role: 'user', kind: 'text',
    textHash: readingTextHash('Scrolled anchor prompt'),
  });
  const olderRewritten = [
    {id: '140:0:0', kind: 'text', role: 'user', text: 'Scrolled anchor prompt', ts: '2026-11-04T07:00:00Z'},
    {id: '240:0:0', kind: 'text', role: 'assistant', text: 'Scrolled anchor reply', ts: '2026-11-04T07:00:01Z'},
  ];
  const tailRewritten = [
    {id: '540:0:0', kind: 'text', role: 'user', text: 'Tail prompt', ts: '2026-11-04T07:05:00Z'},
    {id: '640:0:0', kind: 'text', role: 'assistant', text: 'Tail reply', ts: '2026-11-04T07:05:01Z'},
  ];
  source.read = async (_, options) => {
    if (options.after) throw Object.assign(new Error('changed'), {code: 'history_changed'});
    if (options.before === 'b'.repeat(24) + ':540:0:0') {
      olderCalls++;
      return {
        mode: 'cursor', provider: 'claude', binding_id: bindingId, events: olderRewritten,
        before: 'b'.repeat(24) + ':140:0:0', after: 'b'.repeat(24) + ':340:0:0', has_older: false,
      };
    }
    return {
      mode: 'cursor', provider: 'claude', binding_id: bindingId, events: tailRewritten,
      before: 'b'.repeat(24) + ':540:0:0', after: 'b'.repeat(24) + ':740:0:0', has_older: true,
    };
  };
  await loadPage('newer');
  assert.equal(cleared, 0);
  assert.equal(olderCalls, 1);
  assert.equal(timeline.children.length, 4);
  assert.equal(timeline.children[0], keptOlderRow);
  assert.equal(keptOlderRow.dataset.eventId, '140:0:0');
  assert.equal(before, 'b'.repeat(24) + ':140:0:0');
  assert.equal(after, 'b'.repeat(24) + ':740:0:0');
  assert.equal(hasOlder, false);

  // Control: if an older page fetched during readToPosition switches binding_id, fail closed and clear().
  source.read = async (_, options) => {
    if (options.after) throw Object.assign(new Error('changed'), {code: 'history_changed'});
    if (options.before) {
      return {
        mode: 'cursor', provider: 'claude', binding_id: '0'.repeat(24), events: olderRewritten,
        before: 'c'.repeat(24) + ':140:0:0', after: 'c'.repeat(24) + ':340:0:0', has_older: false,
      };
    }
    return {
      mode: 'cursor', provider: 'claude', binding_id: bindingId, events: tailRewritten,
      before: 'c'.repeat(24) + ':540:0:0', after: 'c'.repeat(24) + ':740:0:0', has_older: true,
    };
  };
  await load('newer');
  assert.equal(cleared, 1);
  assert.equal(timeline.children.length, 0);
})();
""")
