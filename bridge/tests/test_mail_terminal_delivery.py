"""Whether a Mail's notice appeared in the recipient's terminal, read from Telemetry and shown under the names."""
import pytest

from test_conversation_review_regressions import cockpit

# `states` stands for Telemetry's record; null is a Telemetry without it, which answers 404.
SETUP = """(()=>{window.states={};window.asked=[];const route=fetch;
  window.fetch=(input,options)=>{const url=new URL(input,location);
    if(url.pathname!=='/api/mail/terminal-delivery')return route(input,options);
    const ids=url.searchParams.get('ids').split(',');asked.push(ids);
    const answer=states?Response.json({ok:true,deliveries:Object.fromEntries(ids.map(id=>[id,states[id]||{}]))})
      :new Response('{}',{status:404});
    return window.late?new Promise(send=>{late=()=>send(answer);}):Promise.resolve(answer);};
  window.record=(state,...names)=>Object.fromEntries(names.map(name=>[name,{state,ts_unix:1766500010}]));
  window.arrive=(id,recipients,more={})=>document.dispatchEvent(new CustomEvent('oc:mail',{detail:{messages:[{id,ts:1766500000+id,
    sender:'FixtureSender',recipients:recipients.map(name=>({name,kind:'to'})),subject:'Mail '+id,excerpt:'Text '+id,body_md:'Text '+id,...more}]}}));
  window.tick=()=>document.dispatchEvent(new Event('oc:agents'));
  window.row=id=>[...document.querySelectorAll('.mail-assignment')].find(row=>row.querySelector('.mail-subject').textContent==='Mail '+id);
  window.word=node=>node.querySelector('.mail-terminal')?.textContent??'';
  // What the mouse shows when it rests on the word.
  window.hint=node=>{const word=node.querySelector('.mail-terminal');word.scrollIntoView({block:'center'});
    const {left,top,height}=word.getBoundingClientRect();
    return document.elementFromPoint(left+9,top+height/2)?.closest('[title]')?.title;};
  window.drawer=document.querySelector('.maildrawer');
  window.openMail=id=>row(id).querySelector('button.mail-row-open').click();})()"""


@pytest.fixture
def mail(cockpit):
    js, wait, *_ = cockpit
    js(SETUP)
    return js, wait


def test_the_list_says_only_that_a_terminal_was_missing(mail):
    js, wait = mail
    js("""states={1:record('no_session','FixtureGone'),2:record('shown','FixtureHere'),3:record('unconfirmed','FixtureBusy'),
                  5:{...record('shown','FixtureHere'),...record('no_session','FixtureGone')},
                  6:{...record('shown','FixtureHere'),...record('unconfirmed','FixtureBusy')}};
          arrive(1,['FixtureGone']);arrive(2,['FixtureHere']);arrive(3,['FixtureBusy']);arrive(4,['FixtureUnknown']);
          arrive(5,['FixtureHere','FixtureGone']);arrive(6,['FixtureHere','FixtureBusy'])""")
    wait("word(row(1))==='Not delivered'")
    assert js("[2,3,4,6].map(id=>word(row(id)))") == ["", "", "", ""]
    wait("!document.querySelector('.mailcards').getAnimations({subtree:true}).length")  # the rows have stopped moving
    # Its own line keeps the names readable in a narrow column.
    assert js("row(1).querySelector('.mail-terminal').getBoundingClientRect().top>=row(1).querySelector('.mail-requester').getBoundingClientRect().bottom-1")
    # Mail 5 is one row for both recipients. The mouse finds there who had no terminal.
    missing = "FixtureGone had no open terminal, so the notice did not appear."
    assert js("[word(row(5)),hint(row(5))]") == ["Not delivered", "Open request. Awaiting a reply. " + missing]
    # Opened, a Mail says so when it is known for every recipient; the unknown ones stay silent.
    for number, expected in ((2, "Shown in terminal"), (3, ""), (4, ""), (6, ""), (5, "Not delivered"), (1, "Not delivered")):
        js(f"openMail({number})")
        wait(f"drawer.querySelector('h2')?.textContent==='Mail {number}'")
        assert js("word(drawer)") == expected
    wait(f"hint(drawer)==={missing!r}")
    colour = "getComputedStyle(drawer.querySelector('.mail-terminal')).color"
    red = js(colour)
    js("openMail(2)")
    wait("word(drawer)==='Shown in terminal'")
    assert js(colour) != red and js(colour) == js("getComputedStyle(drawer.querySelector('.drawer-route time')).color")
    assert "does not mean the Mail was read" in js("drawer.querySelector('.mail-terminal').title")


def test_a_later_record_changes_the_word_without_drawing_the_open_text_again(mail):
    js, wait = mail
    js("arrive(1,['FixtureLate'])")
    wait("asked.length===1&&Boolean(row(1))")
    js("openMail(1)")
    wait("drawer.querySelector('.mail-md')?.textContent.includes('Text 1')")
    js("window.kept=drawer.querySelector('.mail-md');asked=[];states={1:record('unconfirmed','FixtureLate')};tick()")
    assert js("asked.length") == 0  # too early
    # No other Mail comes: one roster tick ten seconds later asks once more, and later ticks ask nothing.
    js("window.clock=Date.now;Date.now=()=>clock()+10000;tick();tick()")
    wait("asked.length===1")
    assert js("word(row(1))+word(drawer)") == ""
    js("states={1:record('shown','FixtureLate')};arrive(2,['FixtureLate'])")
    wait("word(drawer)==='Shown in terminal'")
    assert js("word(row(1))") == "" and js("kept===drawer.querySelector('.mail-md')")
    # What is known does not change any more, so only the other Mail is asked about.
    js("asked=[];arrive(3,['FixtureLate'])")
    wait("asked.length===1")
    assert js("asked[0]") == ["2", "3"]
    # A hidden screen asks nothing and catches up when it is shown again.
    js("Object.defineProperty(document,'hidden',{value:true,configurable:true});asked=[];arrive(4,['FixtureLate']);"
       "Date.now=()=>clock()+20000;tick()")
    assert js("asked.length") == 0
    js("delete document.hidden;tick()")
    wait("asked.length===1&&asked[0].includes('4')")


def test_a_reply_ends_the_warning_only_for_the_recipient_who_wrote_it(mail):
    js, wait = mail
    js("""states={1:{...record('no_session','FixtureGone'),...record('shown','FixtureHere')}};
          arrive(1,['FixtureGone','FixtureHere'],{thread_id:'t'})""")
    wait("word(row(1))==='Not delivered'")
    js("openMail(1)")
    wait("word(drawer)==='Not delivered'")
    js("arrive(3,['FixtureSender'],{sender:'FixtureHere',thread_id:'t'})")
    wait("row(1).textContent.includes('Text 3')")
    assert js("[word(row(1)),word(drawer)]") == ["Not delivered", "Not delivered"]
    # The Mail is still open when the other reply comes, and that one was written earlier.
    js("arrive(2,['FixtureSender'],{sender:'FixtureGone',thread_id:'t'})")
    wait("row(1).textContent.includes('Text 2')")
    assert js("[word(row(1)),word(drawer)]") == ["", ""]
    # In the view with a row for each recipient, a Mail opened from the row that still waits does not say it again.
    js("states[4]=record('no_session','FixtureGone');arrive(4,['FixtureGone','FixtureQuiet'],{thread_id:'u'})")
    wait("word(row(4))==='Not delivered'")
    js("arrive(5,['FixtureSender'],{sender:'FixtureGone',thread_id:'u'});localStorage.setItem('oc-mail-view','recipient');"
       "document.dispatchEvent(new CustomEvent('oc:prefs-changed',{detail:{keys:['oc-mail-view']}}))")
    js("[...document.querySelectorAll('.mail-assignee')].find(group=>group.textContent.includes('FixtureQuiet')).querySelector('.mail-row-open').click()")
    wait("drawer.querySelector('h2')?.textContent==='Mail 4'")
    assert js("word(drawer)") == ""


def test_only_a_later_answer_in_the_thread_ends_the_warning(mail):
    js, wait = mail
    # A reply to a Mail without a thread takes the number of that Mail as its thread.
    js("""states={3:record('no_session','FixtureGone'),6:record('no_session','FixtureLate')};
          arrive(1,['FixtureGone']);arrive(2,['FixtureSender'],{sender:'FixtureGone',thread_id:'1'});arrive(3,['FixtureGone'],{thread_id:'1'});
          arrive(4,['FixtureOther'],{sender:'FixtureGone',thread_id:'1'});
          arrive(6,['FixtureLate']);arrive(7,['FixtureSender'],{sender:'FixtureLate'})""")
    wait("word(row(3))==='Not delivered'&&word(row(6))==='Not delivered'")
    assert js("Boolean(row(6).querySelector('[title^=\"Possible reply\"]'))")  # a guess
    js("arrive(5,['FixtureSender'],{sender:'FixtureGone',thread_id:'1'})")
    wait("word(row(3))===''")
    assert js("word(row(6))") == "Not delivered"


def test_an_older_empty_answer_does_not_take_back_what_is_known(mail):
    js, wait = mail
    js("late=true;arrive(1,['FixtureGone'])")  # asked before the watcher wrote anything
    wait("asked.length===1&&Boolean(row(1))")
    js("window.first=late;late=null;states={1:record('no_session','FixtureGone')};openMail(1)")
    wait("word(drawer)==='Not delivered'")
    js("first();setTimeout(()=>{window.settled=true;},50)")
    wait("window.settled")
    assert js("[word(row(1)),word(drawer)]") == ["Not delivered", "Not delivered"]


def test_an_older_telemetry_shows_nothing_and_a_long_list_stays_one_short_request(mail):
    js, wait = mail
    js("""states=null;document.dispatchEvent(new CustomEvent('oc:mail',{detail:{messages:Array.from({length:600},(_,i)=>600-i).map(id=>
          ({id,ts:1766500000+id,sender:'FixtureSender',recipients:['FixtureGone'],subject:'Mail '+id,body_md:'Text'}))}}))""")
    wait("asked.length===1&&Boolean(row(600))")
    assert js("[asked[0].length,asked[0][0],asked[0].at(-1)]") == [500, "101", "600"]  # the newest
    js("openMail(600)")
    wait("asked.length===2&&drawer.querySelector('h2')?.textContent==='Mail 600'")
    assert js("asked[1]") == ["600"] and js("document.querySelectorAll('.mail-terminal').length") == 0
