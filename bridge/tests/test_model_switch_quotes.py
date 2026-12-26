"""Quotes with comments go with the message that changes the model. Notes on a file wait for later."""
import json

import pytest

from test_conversation_submissions import cockpit  # noqa: F401
from test_model_switch_browser import SETUP, page, prepare  # noqa: F401

QUOTE = """readerReply.add({agent:activeSession(),kind:'text',eventId:'old',role:'user',ts:'',text:'The cache grows.',
  comment:%s,isCurrent:()=>true})"""
NOTE = """readerReply.add({agent:activeSession(),kind:'document',path:'/fixture/paper.md',heading:'Methods',text:'A narrow quote',
  comment:'Clarify the argument',documentToken:'fixture-document-token',isCurrent:()=>true},undefined,{append:true})"""


@pytest.mark.parametrize("comment,typed", [("Per file?", ""), ("Per file?", "Next step"), ("", "Next step")])
def test_quotes_and_comments_go_with_the_switch(page, comment, typed):  # noqa: F811
    js, wait = page
    js("pick()")
    wait("said().startsWith('Next gpt-6.2-sol Last 32')")
    assert js(QUOTE % json.dumps(comment))
    js("type(%s);sendPrompt({fromSendButton:true});0" % json.dumps(typed))
    wait("S.length===2")
    message = js("S[1].message")
    assert "> The cache grows." in message
    assert message.count("Comment on quote 1:\nPer file?") == bool(comment)
    assert message.endswith(typed or "Per file?")
    assert js("promptInput.value===''&&!readerReply.hasReference")
    # A switch that fails gives all of it back, as text.
    js("finish({ok:false,error:'It is back on its earlier conversation'})")
    wait("said()==='It is back on its earlier conversation'")
    assert js("promptInput.value") == message


def test_notes_on_a_file_stay_until_after_the_switch(page):  # noqa: F811
    js, wait = page
    js("pick()")
    wait("said().startsWith('Next gpt-6.2-sol Last 32')")
    assert js(NOTE)
    js("type('Next step');sendPrompt({fromSendButton:true});0")
    assert js("toastEl.textContent") == "Document notes cannot go with a model switch. Send them after it."
    assert js("S.length===1&&promptInput.value==='Next step'&&readerReply.document.quotes.length===1")


@pytest.mark.parametrize("stage", ["reply not over", "switching"])
@pytest.mark.parametrize("what,said", [("Document notes", NOTE), ("Files", "promptFiles.addPaths(['/fixture/notes.txt'])")],
                         ids=["notes", "files"])
def test_notes_or_files_alone_do_not_go_to_the_model_being_left(page, stage, what, said):  # noqa: F811
    js, wait = page
    js("window.SENT=[];sendPreparedPrompt=async targets=>{SENT.push(targets.length);return []};act('%s');pick()"
       % ("work" if stage == "reply not over" else "wait"))
    wait("said().startsWith('Next gpt-6.2-sol')")
    if stage == "switching":
        js("type('First');sendPrompt({fromSendButton:true});0")
        wait("said().startsWith('Switching to gpt-6.2-sol')")
    js(said + ";0")
    js("sendPrompt({fromSendButton:true});0")
    assert js("toastEl.textContent") == what + " cannot go with a model switch. Send them after it."
    assert js("[SENT.length,promptBusy,Boolean(readerReply.document?.quotes.length||promptFiles.entries.length)]") == [0, False, True]


@pytest.mark.parametrize("switch", [True, False], ids=["with a switch", "plain send"])
def test_notes_on_a_file_never_go_to_another_agent(cockpit, switch):  # noqa: F811
    js, wait, _ = prepare(cockpit, "claude", split=True)
    js(SETUP)
    js("window.SENT=[];sendPreparedPrompt=async targets=>{SENT.push(targets.map(item=>item.name));return []}")
    assert js("activeSession()") == "ReviewFixture" and js(NOTE)
    js("focusSession('OtherFixture');act('wait')")
    if switch:
        js("pick()")
        wait("S.length===1&&said().startsWith('Next gpt-6.2-sol')")
    for typed in ("", "Next step"):
        js("toastEl.textContent='';type(%s);sendPrompt({fromSendButton:true});0" % json.dumps(typed))
        assert js("toastEl.textContent") == ("Document notes cannot go with a model switch. Send them after it." if switch else
            "Reference belongs to ReviewFixture — select its original conversation or remove the reference.")
        assert js("[S.length,SENT.length,promptInput.value,readerReply.document.quotes.length]") == [int(switch), 0, typed, 1]
    # Choosing the other agent by name does not take them along either.
    if not switch:
        js("promptRecipients.set([{name:'OtherFixture'}]);sendPrompt({fromSendButton:true});0")
        assert js("toastEl.textContent") == "Send the document quote to ReviewFixture or remove the reference."
        assert js("SENT.length") == 0
        js("promptRecipients.set([])")
    # Back with the agent that showed the file, the same notes still go.
    js("focusSession('ReviewFixture');act('wait');sendPrompt({fromSendButton:true});0")
    wait("SENT.length===1")
    assert js("SENT[0]") == ["ReviewFixture"]
