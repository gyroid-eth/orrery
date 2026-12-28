"""Copy the writer's words from confirmed Reader rows. All clipboard writes stay in the fixture."""
import json

import pytest

from test_conversation_reply_copy import REPLY, event, open_reader
from test_conversation_review_regressions import cockpit, open_agents_fixture  # noqa: F401

FIRST = 'Reference: CopperFixture · assistant\nRecorded message: line1\n> First source\n\n'
SECOND = 'Reference: CopperFixture · assistant\nRecorded message: line2\n> Next source\n\n'
DOC = 'Reference: CopperFixture · document | File: "book.md" | Quote: "A \\u007c B"'
NOTE = 'Note 1: File: "book.md" | Quote: "page"'
NOTES = ('Overall: "最後" | ' + NOTE + ' | Instruction: "先に"'
         ' | Note 2: File: "b.md" | Quote: "a" | Attachments: "proof.txt"'
         ' | Note 3: File: "c.md" | Quote: "b" | Instruction: "二つ\\n続き"'
         ' | Note 4: File: "d.md" | Quote: "c" | Instruction: "三つ"')
COMMENTS = '先に\n\n二つ\n続き\n\n三つ\n\n最後'
PLAIN = '  **前**  \n\n- 一つ\n- 二つ  \n'
PASTED = 'Text\nReference: CopperFixture · document | File: "a.md" | Quote: "q" | Reply: kept'
FILE = './.orrery-input-files/' + 'b' * 32 + '.txt'
IMAGE = './.orrery-input-images/' + 'c' * 32 + '.png'
THERE = '/home/fixture/My Work/.orrery-input-'
ATTACHED = FIRST + f'Comment on quote 1:\nWhy?\nAttachments: "proof.txt ({FILE})"\n\nMessage:\nDone'
ATTACHMENT_ONLY = ATTACHED.replace('Why?\n', '')
PHOTO = dict(input_images=True, input_display_text='See this')
TAG = ' [Voice 0123abcd · Reply briefly in spoken language.]'
BUTTON = "button[aria-label='Copy my message']"


def sent(key, text, **fields):
    fields.setdefault('truncated', False)
    return event(key, text, role='user', **fields)


def reader(cockpit, records):
    js, wait = open_reader(cockpit, records)
    js(f'window.mine=id=>row(id).querySelector({json.dumps(BUTTON)})')
    return js, wait


def copy_each(cockpit, pairs):
    js, _ = reader(cockpit, [record for record, _ in pairs])
    for record, expected in pairs:
        js(f"copied.length=0;mine({json.dumps(record['id'])})?.click()")
        assert js('copied') == [expected], record['id']


def test_words_and_single_references_from_both_composers(cockpit):
    phone = ('Reference: CopperFixture · assistant | Recorded message: line1'
             ' | Quote: "He said \\"A | Reply: B\\"" | Reply: \nFirst | Reply: kept\nLast')
    copy_each(cockpit, [
        (sent('plain', PLAIN), PLAIN),
        (sent('single', FIRST + '**Yes**\nNext line'), '**Yes**\nNext line'),
        (sent('phone', phone), '\nFirst | Reply: kept\nLast'),
        (sent('pasted', FIRST + PASTED), PASTED),
        (sent('pastedblock', FIRST + SECOND + 'Kept as typed'), SECOND + 'Kept as typed'),
        (sent('passage', DOC + ' | Around: "Context" | Reply: Try again'), 'Try again'),
        (sent('shortquote', DOC + ' (shortened) | Reply: Keep all'), 'Keep all'),
    ])


def test_comments_in_display_order_then_the_message(cockpit):
    many = (FIRST + 'Comment on quote 1:\nFirst\nline\n\n' + SECOND +
            'Comment on quote 2:\n**Second**\n\nMessage:\nFinish\nlater')
    inline = ('Document notes: "CopperFixture" | File: "a.md" | Note 1: Quote: "Page"'
              ' | Instruction: "Check." | Reply: Done | Reply: kept')
    block = 'Document notes\nFile: "book.md"\n\nNote 1:\nQuote: "One"\nInstruction: "Keep\\nthis"\n\nReply: "After"\n'
    copy_each(cockpit, [
        (sent('many', many), 'First\nline\n\n**Second**\n\nFinish\nlater'),
        (sent('onlycomment', FIRST + 'Comment on quote 1:\nWhy?'), 'Why?'),
        (sent('attachedcomment', ATTACHED + '\n\n' + FILE, input_display_text=ATTACHED), 'Why?\n\nDone'),
        (sent('attachedonly', ATTACHMENT_ONLY + '\n\n' + FILE, input_display_text=ATTACHMENT_ONLY), 'Done'),
        (sent('pinned', NOTES), COMMENTS),
        (sent('inline', inline), 'Check.\n\nDone | Reply: kept'),
        (sent('joined', inline.partition(' | Reply')[0] + '\nNext line'), 'Check.\n\nNext line'),
        (sent('block', block), 'Keep\nthis\n\nAfter'),
    ])


def test_copy_only_the_writers_ink_comments(cockpit):
    intro = ('Read the handwritten marks and numbered comments. List the edits by number before revising. '
             'Highlights may be for emphasis only. Ask about unclear marks.')
    note = ('Note 1: File: "sketch.png" | Heading: "Ink · 1" | Quote: "Annotated page 1 · '
            + 'a'*32 + '.png" | Instruction: ')
    ink = note + json.dumps(intro)
    words = '#1 Make it wider.\n#2 Keep this.'
    pdf = 'Overall: "Check both pages." | ' + note.replace('sketch.png', 'brief.pdf') + json.dumps(intro+'\n'+words)
    similar = intro + ' Please.'
    js, _ = reader(cockpit, [sent('ink', ink), sent('pdf', pdf), sent('similar', note + json.dumps(similar))])
    assert js("!mine('ink')")
    js("mine('pdf').click();mine('similar').click()")
    assert js('copied') == [words+'\n\nCheck both pages.', similar]
    assert js("row('pdf').querySelector('.sent-notes details div').textContent") == pdf


def test_sticker_voice_and_confirmed_attachments(cockpit):
    copy_each(cockpit, [
        (sent('sticker', '[Sticker] Do this?\n\n**Yes**\nPlease'), '**Yes**\nPlease'),
        (sent('voice', FIRST + 'Say it' + TAG), 'Say it'),
        (sent('photo', f"See this [image: '{IMAGE}']", **PHOTO), 'See this'),
        (sent('prefix', '[Image #1] [Image #2] Caption', input_image_marker='prefix', input_image_count=2), 'Caption'),
        (sent('suffix', 'Look\n[image attachment]', input_image_marker='suffix', input_image_count=1), 'Look'),
        (sent('keep', 'A literal\n[image attachment]\n[image attachment]',
              input_image_marker='suffix', input_image_count=1), 'A literal\n[image attachment]'),
    ])


def test_no_partial_or_generated_words_and_no_pending_copy(cockpit):
    broken = NOTE + ' | Instruction: "missing'
    records = [
        sent('empty', '  \n'), sent('cut', FIRST + 'Start', truncated=True),
        sent('corrupt', 'Reference: CopperFixture · assistant | Recorded message: line1 | Quote: "\\q" | Reply: Text'),
        sent('badnote', broken),
        sent('brokencomment', FIRST + 'Comment on quote 1:\nFirst\nAttachments: "missing'),
        sent('filesonly', FILE, input_display_text=''),
        sent('unresolved', 'Look\n\n' + FILE),
        sent('partial', 'Look\n\n' + FILE + '\n' + IMAGE, input_images=True, input_display_text='Look\n\n' + FILE),
        sent('noteonly', NOTE + ' | Attachments: "proof.txt"'),
        sent('bundled', f"Document notes: [file: '{FILE}']"),
        sent('legacy', 'Read the attached document review notes and follow each instruction in order: ' + FILE),
        sent('question', '[Sticker] Question?'), sent('command', '<bash-input>echo ready</bash-input>'),
        sent('automatic', 'You are CopperFixture. The parent agent is JadeFixture. '
                          'The child name CopperFixture is already reserved, so do not register under another name.'),
        sent('automaticja', 'あなたは CopperFixture（親: JadeFixture）。この起動は --embed-task mode です。'),
        sent('unknown', 'Unconfirmed', truncated=None),
        sent('queued', 'A pending receipt', queued_notice={'prefix': 'A pending receipt'}),
        sent('missing', '[Image #1] Caption', input_image_marker='prefix', input_image_count=2),
        sent('image', '[attachment]', input_image_marker='single', input_image_count=1),
        sent('wrongfile', ATTACHED + '\n\n' + IMAGE, input_display_text=ATTACHED),
        event('progress', 'Working', variant='update'), event('tool', 'Read', kind='tool'),
        event('mail', 'Card', kind='mail', mail=[dict(direction='received', sender='CopperFixture',
              subject='Card', coverage='complete', body='Body')]),
        event('agent', REPLY),
    ]
    js, wait = reader(cockpit, records)
    js("""document.dispatchEvent(new CustomEvent('oc:prompt-sending',{detail:{
          name:'Example',attemptId:'waiting',text:'Awaiting confirmation',startedAt:Date.now()}}))""")
    wait("!!document.querySelector('.conversation-pending .conversation-submission')")
    assert js(f'document.querySelectorAll({json.dumps(BUTTON)}).length') == 0
    assert js("row('badnote').querySelector('.conversation-text').textContent") == broken
    js("key('agent').click()")
    assert js('copied') == [REPLY]


def test_files_sent_to_another_computer_offer_no_copy(cockpit):
    # That computer's Reader gets the full path, and Claude's has an @ in front and a space behind.
    paths = [THERE + 'images/' + 'c' * 32 + '.png', THERE + 'files/' + 'b' * 32 + '.csv']
    heads = dict(plain='', sticker='[Sticker] Which?\n\n', quote=FIRST, passage=DOC + ' | Reply: ',
                 comment=FIRST + 'Comment on quote 1:\nWhy?\n\nMessage:\n')
    records = [sent('-'.join((name, words or 'only', 'at' if mark else 'bare')),
                    head + (words and words + '\n\n') + '\n'.join(mark + path for path in paths) + end)
               for name, head in heads.items() for words in ('', 'Mine') for mark, end in (('', ''), ('@', ' '))]
    js, _ = reader(cockpit, [sent('words', 'Mine'), *records])
    assert js(f'[...document.querySelectorAll({json.dumps(BUTTON)})].map(b=>b.closest("[data-event-id]").dataset.eventId)') == ['words']


def test_two_sends_in_one_antigravity_record(cockpit):
    # Messages queued during a turn are recorded as one text, a newline apart.
    following = dict(quote=FIRST + 'Next', phone='Reference: CopperFixture · assistant | Recorded message: line1'
                     ' | Quote: "Theirs" | Reply: Next', passage=DOC + ' | Reply: Next', sticker='[Sticker] Which?\n\nNext',
                     notes='Document notes: "CopperFixture" | File: "a.md" | Note 1: Quote: "Page" | Reply: Next',
                     block='Document notes\nFile: "a.md"\n\nNote 1:\nQuote: "Page"\n\nReply: "Next"\n',
                     overall='Overall: "Next" | ' + NOTE, pins=NOTE + ' | Instruction: "Next"',
                     sent=SENT + '\n\nNext', addressed=ADDRESSED + '\n\nNext')
    before = dict(quote=FIRST + 'Mine', comment=FIRST + 'Comment on quote 1:\nMine',
                  message=COMMENT + 'Mine', sticker='[Sticker] Now?\n\nMine')
    joined = [sent('plain-' + second, 'Mine\n' + tail) for second, tail in following.items()]
    joined += [sent(first + '-' + second, head + '\n' + following[second])
               for first, head in before.items() for second in ('quote', 'sticker', 'sent')]
    kept = [(sent('both', 'Mine\nAnd mine'), 'Mine\nAnd mine'), (sent('after', FIRST + 'Mine\nAnd mine'), 'Mine\nAnd mine')]
    # An earlier conversation does not say which provider it was held on.
    earlier = [sent('past.k.joined', 'Mine\n' + FIRST + 'Next'), sent('past.k.one', 'Mine')]
    js, wait = reader(cockpit, [*earlier, *joined, *(record for record, _ in kept)])
    shown = f'[...document.querySelectorAll({json.dumps(BUTTON)})].map(b=>b.closest("[data-event-id]").dataset.eventId)'
    assert 'past.k.joined' not in js(shown) and 'plain-quote' in js(shown)
    js("conversationView.close();copyPage.provider='antigravity';conversationView.open()")
    wait(f"!!row('both')&&!mine('plain-quote')")
    assert js(shown) == ['past.k.one', 'both', 'after']
    for record, words in kept:
        js(f"copied.length=0;mine({json.dumps(record['id'])}).click()")
        assert js('copied') == [words]


def test_original_and_the_folded_comments_keep_separate_copies(cockpit):
    js, wait = reader(cockpit, [sent('notes', NOTES)])
    assert js("row('notes').querySelector('.sent-extra').hidden") is True
    js("row('notes').querySelector('summary').click();row('notes').querySelector('details button').click()")
    assert js('copied') == [NOTES]
    js("mine('notes')?.click()")
    assert js('copied') == [NOTES, COMMENTS]
    js("row('notes').querySelector('.sent-notes button[aria-expanded]').click()")
    wait("!row('notes').querySelector('.sent-extra').hidden")
    js("mine('notes').click()")
    assert js('copied') == [NOTES, COMMENTS, COMMENTS]
    assert js("row('notes').querySelector('details').open") is True


def test_focus_copy_denial_selection_and_the_quote_target(cockpit):
    header = FIRST.replace('CopperFixture', 'Example').replace('line1', 'source')
    js, wait = reader(cockpit, [event('source', 'First source'), sent('answer', header + PLAIN)])
    js("mine('answer')?.focus();mine('answer')?.click()")
    assert js('copied') == [PLAIN]
    assert js("document.activeElement===mine('answer')") is True
    wait("row('answer').querySelector('[role=status]')?.textContent==='Copied'")
    js("copyFails=true;mine('answer').click()")
    wait("row('answer').querySelector('[role=status]')?.textContent==='Copy unavailable'")
    assert js('copied') == [PLAIN]
    selected = js("""(()=>{const s=getSelection();s.selectAllChildren(row('answer'));
        const text=s.toString();s.removeAllRanges();return text})()""")
    assert '**前**' in selected and 'copy' not in selected.lower()
    assert js("row('answer').querySelector('.conversation-reference-quote').textContent") == 'First source'
    js("row('answer').querySelector('.conversation-reference-link').click()")
    wait("row('source').classList.contains('conversation-reference-target')")
    assert js("!packets.some(p=>p.type==='submit-prompt')") is True


def test_switching_conversations_with_the_same_row_id(cockpit):
    js, wait = open_agents_fixture(cockpit, {'CopperFixture': 'codex', 'JadeFixture': 'codex'})
    js("""window.copied=[];
        Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:async t=>copied.push(t)}});
        OrreryConversationSource.Source.prototype.read=async name=>({
          mode:'cursor',after:'fixture:1',events:[{id:'same',role:'user',kind:'text',truncated:false,
          ts:'2026-01-01T10:42:00Z',text:'For '+name}]});
        window.currentMessage=()=>document.querySelector('.conversation-panel:not([hidden]) [data-event-id=same]')""")
    for i, name in enumerate(('CopperFixture', 'JadeFixture'), 1):
        js(f"openFixtureAgent('{name}');finishAgentAttach('{name}',{i});conversationView.open()")
        wait(f"currentMessage()?.querySelector('.conversation-text')?.textContent==='For {name}'")
        js(f'currentMessage().querySelector({json.dumps(BUTTON)})?.click()')
    assert js('copied') == ['For CopperFixture', 'For JadeFixture']


@pytest.mark.parametrize('width,touch', [(1440, False), (390, True)])
def test_copy_stays_clear_of_the_text_and_consecutive_sticker_toggles(cockpit, width, touch):
    client = cockpit[2]
    client.call('Emulation.setDeviceMetricsOverride', width=width, height=844, deviceScaleFactor=1, mobile=touch)
    client.call('Emulation.setTouchEmulationEnabled', enabled=touch)
    js, _ = reader(cockpit, [sent('short', 'OK'), sent('one', '[Sticker] Next?\n\nYes'),
                            sent('two', '[Sticker] Now?\n\nWait'), event('after', 'Following reply')])
    js("mine('one')?.focus();mine('one')?.click()")
    assert js('copied') == ['Yes']
    assert js("""['short','one','two'].every(id=>{
        const article=row(id),button=mine(id);
        article.dispatchEvent(new PointerEvent('pointerover',{bubbles:true}));
        const box=button.getBoundingClientRect(),next=article.nextElementSibling.getBoundingClientRect();
        const toggle=article.querySelector('.conversation-sticker-toggle');
        const clear=toggle?toggle.getBoundingClientRect().right<=box.left&&toggle.getAttribute('aria-expanded')==='false':
          article.querySelector('.conversation-text').getBoundingClientRect().bottom<=box.top;
        return clear&&box.bottom<=next.top+.5&&box.left>=0&&box.right<=innerWidth+.5&&box.height>=24;
      })""") is True


@pytest.mark.parametrize('cockpit', ['reply-demo'], indirect=True)
def test_voice_keeps_the_displayed_redaction(cockpit):
    js, wait = reader(cockpit, [sent('voice', 'Ask Fixture Person' + TAG)])
    shown = "row('voice').querySelector('.conversation-text').textContent"
    wait(f"OrreryDemo.on&&!{shown}.includes('Fixture Person')")
    js("mine('voice')?.click()")
    assert js('copied') == [js(shown)]


SENT = 'Also sent to JadeFixture, AmberFixture. You can contact each other via ORRERY Mail.'
ADDRESSED = 'Also addressed to JadeFixture@desk. You can contact each other via ORRERY Mail.'
DRAFT = '\n\n  **Keep**\nNext line  '
COMMENT = FIRST + 'Comment on quote 1:\nWhy?\n\nMessage:\n'
CONTINUED = COMMENT + 'Still my comment\n\n' + SECOND
THIRD = SECOND.replace('line2', 'line3')
PARTIAL = 'Reference: CopperFixture · assistant\nRecorded message: line2\n\nNo quote follows'
PASTED_NOTICE = 'An example follows.\n\n' + SENT + '\n\nExample text'
PASTED_QUOTE = 'I pasted this:\n\n' + SECOND + 'Quoted example'
ORDINARY = 'Also sent to the library.\n\nA copy is on the desk.'


@pytest.mark.parametrize('text,expected', [
    pytest.param(SENT + DRAFT, None, id='sent'),
    pytest.param(ADDRESSED + DRAFT, None, id='addressed'),
    pytest.param(FIRST + SENT + DRAFT, None, id='quotedSent'),
    pytest.param(FIRST + ADDRESSED + DRAFT, None, id='quotedAddressed'),
    pytest.param(COMMENT + SENT + DRAFT, None, id='commentAndSent'),
    pytest.param(COMMENT + SENT, None, id='commentOnlySent'),
    pytest.param(DOC + ' | Reply: ' + ADDRESSED + DRAFT, None, id='passageAddressed'),
    pytest.param(DOC + ' | Around: "Context" | Reply: ' + ADDRESSED + DRAFT, None, id='aroundAddressed'),
    pytest.param(CONTINUED + 'Comment on quote 2:\nLater\n\nMessage:\nFinish', None, id='ambiguous'),
    pytest.param(CONTINUED.rstrip(), None, id='ambiguousBare'),
    pytest.param(CONTINUED + 'Message:\nFinish', None, id='ambiguousNoNote'),
    pytest.param(COMMENT + 'Still my comment\n\nMessage:\nFinish', None, id='ambiguousMessage'),
    pytest.param(FIRST + 'Comment on quote 1:\nStill my comment\n\n' + THIRD + 'Message:\nPasted\n\n' +
                 SECOND + 'Message:\nFinish', None, id='ambiguousPasted'),
    pytest.param(FIRST + SECOND + 'Comment on quote 2:\nStill my comment\n\n' + THIRD + 'Pasted', None, id='ambiguousSecond'),
    pytest.param('Still my comment on <system-reminder> tags', None, id='tagged'),
    pytest.param(FIRST + PASTED_NOTICE, PASTED_NOTICE, id='pastedLead'),
    pytest.param(COMMENT + PASTED_QUOTE, 'Why?\n\n' + PASTED_QUOTE, id='pastedBlock'),
    pytest.param(FIRST + 'Comment on quote 1:\nWhy?\n\n' + PARTIAL, 'Why?\n\n' + PARTIAL, id='pastedPartial'),
    pytest.param(ORDINARY, ORDINARY, id='ordinaryLead'),
])
def test_copy_recipient_and_comment_boundaries(cockpit, text, expected):
    js, _ = reader(cockpit, [sent('writer', text), event('other', REPLY)])
    if expected is None:
        visible = 'Still my comment' if 'Still my comment' in text else 'via ORRERY Mail.'
        assert visible in js("row('writer').textContent")
    js("mine('writer')?.click()")
    assert js('copied') == ([] if expected is None else [expected])
    assert js("!!mine('writer')") is (expected is not None)
    assert js('copyPage.events[0].text') == text
    js("copied.length=0;key('other').click()")
    assert js('copied') == [REPLY]
    assert js("!packets.some(p=>p.type==='submit-prompt')") is True
