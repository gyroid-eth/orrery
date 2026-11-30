"""Settings -> Protected folders as drawn: protected_folders.js under node with
a small fake DOM and a fake /telemetry/protected-roots.

- no command: the fields are disabled and the reason is the one the panel uses
  for a missing agentstack-protected-roots;
- invalid ledger: the fields are disabled and the command's own message is
  shown verbatim;
- active ledger: every folder is a row with its own remove key, Check reports
  the effective reservation key, Add clears the field and says what changed.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import orrery_backend as ob  # noqa: E402

NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="node is not installed")

DOM = r"""
class Node{
  constructor(tag){this.tagName=tag;this.children=[];this._text='';this.className='';this.dataset={};
    this.hidden=false;this.disabled=false;this.value='';this.listeners={};this.attributes={};}
  append(...xs){for(const x of xs)this.children.push(typeof x==='string'
    ?Object.assign(new Node('#text'),{_text:x}):x);}
  replaceChildren(){this.children=[];}
  set textContent(v){this._text=String(v);this.children=[];}
  get textContent(){return this._text+this.children.map(c=>c.textContent).join(' ');}
  addEventListener(t,f){this.listeners[t]=f;}
  setAttribute(k,v){this.attributes[k]=String(v);this[k]=String(v);}
  click(){if(this.listeners.click&&!this.disabled)this.listeners.click({});}
  press(key){if(this.listeners.keydown)this.listeners.keydown({key,preventDefault(){}});}
  all(){return [this,...this.children.flatMap(c=>c.all())];}
}
const byId={};
for(const id of ['protectedFoldersList','protectedFoldersState','protectedFoldersNote',
  'protectedFoldersPath','protectedFoldersAdd','protectedFoldersCheck','protectedFoldersRefresh',
  'protectedFoldersResult','settingsPopover'])byId[id]=new Node('div');
byId.settingsPopover.listeners={};
global.document={getElementById:id=>byId[id]||null,createElement:t=>new Node(t)};
global.window=global;
"""

RUN = r"""
const CALLS=[];
global.fetch=async(url,init)=>{
  init=init||{};const method=init.method||'GET';
  const body=init.body?JSON.parse(init.body):null;
  CALLS.push([method,url,body]);
  const answer=ROUTE(method,url,body);
  return {json:async()=>JSON.parse(JSON.stringify(answer))};
};
const tick=()=>new Promise(r=>setTimeout(r,5));
(async()=>{
  require(MODULE);
  await tick();
  console.log(JSON.stringify(await __EXPR__));
})().catch(error=>{console.error(error);process.exit(1);});
"""


def run(tmp_path: Path, route: str, expr: str):
    script = DOM + "const MODULE=" + json.dumps(str(ROOT / "protected_folders.js")) + ";\n" \
        + "const ROUTE=" + route + ";\n" + RUN.replace("__EXPR__", expr)
    completed = subprocess.run([str(NODE), "-e", script], text=True, capture_output=True, timeout=20)
    assert completed.returncode == 0, completed.stderr
    return json.loads(completed.stdout)


def test_no_command_disables_the_fields_and_says_why(tmp_path):
    route = ("()=>({ok:true,available:false,editable:false,state:'unavailable',"
             "reason:'telemetry_missing',roots:[]})")
    out = run(tmp_path, route, """(async()=>{
      byId.settingsPopover.listeners.toggle({newState:'open'});await tick();
      return {
      state:byId.protectedFoldersState.textContent,
      note:byId.protectedFoldersNote.textContent,
      disabled:[byId.protectedFoldersPath.disabled,byId.protectedFoldersAdd.disabled,
                byId.protectedFoldersCheck.disabled],
      calls:CALLS.length,
      keys:byId.protectedFoldersList.children.map(c=>c.textContent)};
    })()""")
    assert out["state"] == "State: unavailable"
    assert out["note"] == "agentstack-protected-roots was not found, so folders cannot be changed here."
    assert out["disabled"] == [True, True, True]
    assert out["calls"] == 1 and out["keys"] == []


def test_an_invalid_ledger_shows_the_command_words_and_disables_editing(tmp_path):
    message = "The ledger is invalid or migration is in progress."
    route = ("()=>({ok:true,available:true,editable:false,state:'invalid',"
             "reason:'PROTECTED_ROOTS_STATE_INVALID',message:" + json.dumps(message) + ",roots:[]})")
    out = run(tmp_path, route, """(async()=>{
      byId.settingsPopover.listeners.toggle({newState:'open'});await tick();
      return {
      state:byId.protectedFoldersState.textContent,
      note:byId.protectedFoldersNote.textContent,
      disabled:[byId.protectedFoldersPath.disabled,byId.protectedFoldersAdd.disabled,
                byId.protectedFoldersCheck.disabled],
      empty:byId.protectedFoldersList.children.map(c=>c.textContent)};
    })()""")
    assert out["state"] == "State: invalid"
    assert out["note"] == message
    assert out["disabled"] == [True, True, True]
    assert out["empty"] == []


def test_each_folder_removes_itself_checks_and_adds(tmp_path):
    route = r"""
      (method,url,body)=>{
        if(method==='GET')return {ok:true,available:true,editable:true,state:'active',
          roots:[{path:'/work/a',shared_id:null},{path:'/work/b',shared_id:null}]};
        if(url.endsWith('/check'))return {ok:true,available:true,editable:true,state:'active',
          roots:[{path:'/work/a',shared_id:null}],match:'/work/a',
          reservation_key:'/work/a/note.md'};
        if(url.endsWith('/add'))return {ok:true,available:true,editable:true,state:'active',
          roots:[{path:'/work/a',shared_id:null},{path:'/work/b',shared_id:null},
                 {path:'/work/c',shared_id:null}],
          changed:true,normalized_path:'/work/c',input_path:'/work/c',warnings:[]};
        return {ok:true,available:true,editable:true,state:'active',
          roots:[{path:'/work/b',shared_id:null}],changed:true,
          normalized_path:'/work/a',input_path:'/work/a',warnings:[]};
      }"""
    out = run(tmp_path, route, """(async()=>{
      byId.settingsPopover.listeners.toggle({newState:'open'});await tick();
      const rows=()=>byId.protectedFoldersList.children;
      const before={rows:rows().length,paths:rows().map(r=>r.children[0].textContent),
        removeIcon:rows()[0].children[1].dataset.icon,
        removeTitle:rows()[0].children[1].title};
      rows()[0].children[1].click();await tick();
      const removed={rows:rows().length,result:byId.protectedFoldersResult.textContent,
        call:CALLS[CALLS.length-1]};
      byId.protectedFoldersPath.value='/work/a/note.md';
      byId.protectedFoldersCheck.click();await tick();
      const checked={result:byId.protectedFoldersResult.textContent,
        call:CALLS[CALLS.length-1]};
      byId.protectedFoldersPath.value='/work/c';
      byId.protectedFoldersPath.press('Enter');await tick();
      const added={result:byId.protectedFoldersResult.textContent,
        input:byId.protectedFoldersPath.value,call:CALLS[CALLS.length-1],
        rows:rows().length};
      return {before,removed,checked,added};
    })()""")
    assert out["before"] == {
        "rows": 2, "paths": ["/work/a", "/work/b"],
        "removeIcon": "minus", "removeTitle": "Stop protecting /work/a",
    }
    assert out["removed"]["rows"] == 1
    assert out["removed"]["result"] == "Removed."
    assert out["removed"]["call"] == ["POST", "/telemetry/protected-roots/remove", {"path": "/work/a"}]
    assert out["checked"]["result"] == "Already inside /work/a. Reservation key: /work/a/note.md"
    assert out["checked"]["call"] == ["POST", "/telemetry/protected-roots/check",
                                      {"path": "/work/a/note.md"}]
    assert out["added"]["result"] == "Added /work/c."
    assert out["added"]["input"] == "" and out["added"]["rows"] == 3
    assert out["added"]["call"] == ["POST", "/telemetry/protected-roots/add", {"path": "/work/c"}]


def test_an_error_keeps_the_list_and_shows_the_command_message(tmp_path):
    route = r"""
      (method,url,body)=>method==='GET'
        ?{ok:true,available:true,editable:true,state:'active',
          roots:[{path:'/work/a',shared_id:null}]}
        :{ok:false,error:'NOT_A_DIRECTORY',message:'The normalized path is not an existing directory.'}"""
    out = run(tmp_path, route, """(async()=>{
      byId.settingsPopover.listeners.toggle({newState:'open'});await tick();
      byId.protectedFoldersPath.value='/work/missing';
      byId.protectedFoldersAdd.click();await tick();
      return {result:byId.protectedFoldersResult.textContent,
        rows:byId.protectedFoldersList.children.length,
        editable:!byId.protectedFoldersPath.disabled};
    })()""")
    assert out == {
        "result": "The normalized path is not an existing directory.",
        "rows": 1,
        "editable": True,
    }


def test_the_panel_is_served_and_wired_into_the_sheet():
    html = (ROOT / "cockpit.html").read_text(encoding="utf-8")
    assert '<script src="protected_folders.js"></script>' in html
    assert '<section data-settings-block="protected-folders"' in html
    assert ob.PUBLIC_FILES["/protected_folders.js"] == "protected_folders.js"
