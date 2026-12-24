"""The Reader keeps what was said on the earlier provider when the new one sends its whole window again (Hermes)."""
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_conversation_submissions import cockpit, prepare  # noqa: F401,E402

HARNESS = """window.S={newest:1};
  window.line=(id,text,n)=>({id,kind:'text',role:n%2?'assistant':'user',text,ts:new Date(1790000000000+n*1000).toISOString()});
  window.now=()=>({agent:'x',provider:'hermes',mode:'snapshot',before:'past.1.',after:'h'+S.newest,has_older:true,has_newer:false,
    events:Array.from({length:S.newest},(_,i)=>line('7:'+i,'new provider '+i,100+i))});
  OrreryConversationSource.Source.prototype.read=function(name,options){
    if(options.before)return Promise.resolve({agent:name,provider:'hermes',mode:'cursor',before:null,after:'h1',has_older:false,has_newer:false,
      events:[line('past.1.0','old provider 0',0),line('past.1.1','old provider 1',1)]});
    return Promise.resolve(now());
  };0"""


def test_earlier_provider_rows_stay_when_a_snapshot_is_repeated(cockpit):  # noqa: F811
    js, wait, _ = prepare(cockpit, "hermes")
    texts = 'Array.from(reader.querySelectorAll(".conversation-event")).map(row=>row.innerText.match(/(old|new) provider \\d/)?.[0])'
    js("const f0=window.fetch;window.fetch=(u,...a)=>String(u).startsWith('/telemetry/agents')?new Promise(()=>{}):f0(u,...a);0")
    js('conversationView.close();' + HARNESS + ';conversationView.open();0')
    wait('reader.querySelectorAll(".conversation-event").length===1&&!reader.querySelector(".conversation-older").hidden')
    js("reader.querySelector('.conversation-older').click();0")
    wait('reader.querySelectorAll(".conversation-event").length===3')
    js('S.newest=2;conversationView.refresh();0')
    wait('reader.innerText.includes("new provider 1")')
    assert js(texts) == ['old provider 0', 'old provider 1', 'new provider 0', 'new provider 1']
