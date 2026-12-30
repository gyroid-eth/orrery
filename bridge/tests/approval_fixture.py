"""Isolated synthetic TUI; control and input are never sent to a real agent."""
import json
import os
from pathlib import Path
import shlex
import shutil
import signal
import subprocess
import tempfile
import time

import pytest

TUI = r'''
const fs=require('fs');
const file=process.argv[2], log=file+'.keys';
let value,selected=1;
function draw(){
  value=JSON.parse(fs.readFileSync(file,'utf8'));selected=value.selected||1;
  if(value.consent){
    let index=0;
    const screen=value.text.replace(/^ (?:❯ |  )(No, exit|Yes, I accept|Yes, I trust this folder)$/mg,
      (_,label)=>(++index===selected?' ❯ ':'   ')+label);
    process.stdout.write('\x1b[2J\x1b[H'+screen);
    return;
  }
  let text=value.text.replace(/^[›❯] /mg,'  ');
  text=text.replace(new RegExp('^  '+selected+'\\.','m'),'› '+selected+'.');
  process.stdout.write('\x1b[2J\x1b[H'+text);
}
process.stdin.setRawMode(true);process.stdin.resume();draw();
process.on('SIGUSR2',draw);
process.on('SIGWINCH',draw);
process.stdin.on('data',data=>{
  fs.appendFileSync(log,JSON.stringify([...data])+'\n');
  const text=data.toString();
  for(let i=0;i<text.length;){
    let match=/^\x1b(?:\[|O)([AB])/.exec(text.slice(i));
    if(match){
      selected+=match[1]==='B'?1:-1;i+=match[0].length;
      if(value.consent){value.selected=selected;fs.writeFileSync(file,JSON.stringify(value));draw();}
      continue;
    }
    const c=text[i++];
    if(c==='\r'||c==='y'||c==='p'||c==='\x1b'){
      // Readers use the appearance of .result as the completion signal.
      const result=file+'.result', tmp=result+'.tmp';
      fs.writeFileSync(tmp,JSON.stringify({selected,key:c}));
      fs.renameSync(tmp,result);
      if(value.consent){
        if(selected===1)process.exit(0);
        if(value.next){
          fs.writeFileSync(file,JSON.stringify({text:value.next,consent:true}));draw();
        }else process.stdout.write('\x1b[2J\x1b[HStarting original task');
        continue;
      }
      if(!value.stay)process.stdout.write('\x1b[2J\x1b[HResponse received\r\nWaiting.');
    }
  }
});
'''


class FakePane:
    def __init__(self,directory,text):
        self.folder=Path(directory);self.screen=self.folder/'screen.json'
        self.screen.write_text(json.dumps(dict(text=text)))
        script=self.folder/'tui.js';script.write_text(TUI)
        tmux=shutil.which('tmux');node=shutil.which('node')
        if not tmux or not node:pytest.skip('tmux and node are required')
        self.prefix=[tmux,'-S',str(self.folder/'socket')]
        self.wrapper=self.folder/'tmux'
        self.wrapper.write_text('#!/bin/sh\nexec '+shlex.join(self.prefix)+' "$@"\n');self.wrapper.chmod(0o700)
        subprocess.run([*self.prefix,'-f','/dev/null','new-session','-d','-s','ApprovalFixture',
                        '-x','180','-y','40','-e','CLAUDECODE=1',node,str(script),str(self.screen)],check=True)
        subprocess.run([*self.prefix,'set-window-option','-t','=ApprovalFixture:0','window-size','manual'],check=True)
        meta=subprocess.check_output([*self.prefix,'display-message','-p','#{pane_id}\t#{pane_pid}'],text=True).strip().split('\t')
        self.pane,self.pid=meta[0],int(meta[1])
        self.keys=Path(str(self.screen)+'.keys');self.result=Path(str(self.screen)+'.result')
        deadline=time.monotonic()+5
        while time.monotonic()<deadline:
            if 'Allow' in self.capture() or 'Read outside' in self.capture() or 'Would you' in self.capture():break
            time.sleep(.03)
    async def harness(self, pane):
        if pane != self.pane:return None
        frame=json.loads(self.screen.read_text())
        if frame.get('consent'):return 'claude'
        text=frame['text']
        if '⚠ ❯' in text and any(hint in text for hint in (
                '↑/↓ to select, Enter to confirm', '↑/↓ で選択、Enter で確定')):
            return 'hermes'
        if 'Run this command?' in text or 'Antigravity CLI' in text:
            return 'agy'
        return 'claude' if ('Read outside the working directories' in text or 'Let Claude' in text or 'Bash command' in text or 'Hook PreToolUse:Bash' in text) else 'codex'
    def capture(self):
        return subprocess.check_output([*self.prefix,'capture-pane','-p','-J','-t',self.pane],text=True)
    def consent(self, text, following=None):
        self.screen.write_text(json.dumps(dict(text=text,consent=True,next=following)))
        os.kill(self.pid,signal.SIGUSR2)
    def change(self,text,selected=1,stay=False):
        self.screen.write_text(json.dumps(dict(text=text,selected=selected,stay=stay)))
        os.kill(self.pid,signal.SIGUSR2)
    def close(self):
        subprocess.run([*self.prefix,'kill-server'],capture_output=True)


@pytest.fixture
def fake_pane(tmp_path,monkeypatch):
    # A private socket and HOME, with no inherited managed runtime binding.
    for key in list(os.environ):
        if key.startswith(('AGENTSTACK_','MCP_AGENT_')) or key in ('TMUX','TMUX_PANE','AGENT_NAME','PARENT_AGENT','CHILD_REGISTRATION_TOKEN'):
            monkeypatch.delenv(key,raising=False)
    home=tmp_path/'home';home.mkdir();monkeypatch.setenv('HOME',str(home));monkeypatch.setenv('AGENTSTACK_HOME',str(home))
    from test_reader_approval import MCP
    with tempfile.TemporaryDirectory(prefix='ra-',dir='/private/tmp' if Path('/private/tmp').is_dir() else None) as directory:
        fixture=FakePane(directory,MCP)
        try:yield fixture
        finally:fixture.close()
