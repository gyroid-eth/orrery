"""Exercise the cockpit dispatch used by the native desktop Close menu."""

from pathlib import Path
import re
import shutil
import subprocess

import pytest


ROOT = Path(__file__).resolve().parents[2]


def cockpit_function(html, name):
    match = re.search(rf"^function {name}\([^\n]*\)\{{.*?^\}}", html, re.MULTILINE | re.DOTALL)
    assert match, name
    return match.group()


def test_desktop_close_uses_the_active_view_and_keeps_other_panes():
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is unavailable")
    html = (ROOT / "bridge/cockpit.html").read_text(encoding="utf-8")
    assert "window.orreryCloseActivePane=closeDesktopPane;" in html
    functions = "\n".join(cockpit_function(html, name) for name in (
        "closeDesktopPane", "closeSplitCellPane", "createPane", "updatePane", "handle",
    ))
    fixture = """
    const assert = require('node:assert/strict');
    let splitVisible = false, focusedSplitSession = null, activeRemoteSession = null, activeId = '%1';
    let splitSessions = [];
    const document = {activeElement:null};
    const groups = ['A', 'B'].map(name => [name, {}]);
    const sessionGroups = new Map(groups), panes = new Map([
      ['%1', {session:'A'}], ['%2', {session:'A'}], ['%3', {session:'B'}],
    ]);
    const manualDetached = new Set(), paneWindows = new Map(), remoteTabs = new Map();
    const effects = [];
    function panesInSession(session){return [...panes.values()].filter(p=>p.session===session);}
    function closePane(id){effects.push(['pane',id]);panes.delete(id);activeId=null;}
    function detachSession(session,remember){
      effects.push(['detach',session,remember]);
      for(const [id,p] of panes)if(p.session===session)panes.delete(id);
      splitSessions=splitSessions.filter(name=>name!==session);
      if(remember)manualDetached.add(session);
    }
    function replaceSplitSessions(next){splitSessions=next;}
    function paneIdForSession(session){return [...panes].find(([,p])=>p.session===session)?.[0];}
    function setActive(id,mode){activeId=id;effects.push(['focus',id,mode]);}
    function closeRemoteTab(session){effects.push(['remote',session]);return true;}
    function ensureSessionGroup(){throw new Error('would mount a visible pane');}
    function writePaneOutput(){effects.push(['output']);}
    """
    exercise = """
    assert.equal(closeDesktopPane(),true);
    assert.deepEqual([...panes.keys()],['%2','%3']);
    assert.deepEqual(effects,[['pane','%1']]);
    handle({type:'add',session:'A',pane:{paneId:'%1'}});
    handle({type:'update',session:'A',pane:{paneId:'%1'}});
    handle({type:'output',session:'A',paneId:'%1'});
    assert.deepEqual(effects,[['pane','%1']]);
    assert.deepEqual([...panes.keys()],['%2','%3']);
    assert.throws(()=>createPane('A',{paneId:'%4'}),/would mount a visible pane/);

    activeId='%2';
    assert.equal(closeDesktopPane(),true);
    assert.deepEqual(effects.at(-1),['detach','A',true]);
    assert.deepEqual([...panes.keys()],['%3']);
    handle({type:'add',session:'A',pane:{paneId:'%2'}});
    assert.deepEqual([...panes.keys()],['%3']);

    panes.set('%4',{session:'C'});
    splitVisible=true;focusedSplitSession='B';splitSessions=['B','C'];activeId='%3';
    assert.equal(closeDesktopPane(),true);
    assert.deepEqual(effects.slice(-2),[['detach','B',true],['focus','%4','single']]);
    assert.deepEqual([...panes.keys()],['%4']);
    assert.equal(splitVisible,false);
    handle({type:'add',session:'B',pane:{paneId:'%3'}});
    assert.deepEqual([...panes.keys()],['%4']);
    activeRemoteSession='peer::A';
    assert.equal(closeDesktopPane(),true);
    assert.deepEqual(effects.at(-1),['remote','peer::A']);
    activeRemoteSession=null;activeId=null;
    assert.equal(closeDesktopPane(),false);
    """
    result = subprocess.run([node, "-"], input=fixture + functions + exercise,
                            text=True, capture_output=True, timeout=10)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("has_background", [False, True])
def test_desktop_close_docks_the_focused_float_and_preserves_the_main_window(has_background):
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is unavailable")
    html = (ROOT / "bridge/cockpit.html").read_text(encoding="utf-8")
    functions = "\n".join(cockpit_function(html, name) for name in (
        "closeDesktopPane", "openPaneFloat", "takeSessionOut", "returnPaneSession",
    ))
    fixture = """
    const assert = require('node:assert/strict');
    const effects = [], paneWindows = new Map(), manualDetached = new Set();
    const availableSessions = new Set(['A']);
    const sessionGroups = new Map([['A',{}]]);
    const panes = new Map([['%1',{session:'A'}]]);
    if(process.argv[2]==='true')panes.set('%2',{session:'B'});
    let activeId = panes.has('%2')?'%2':null, paneWindowSelection = null;
    const splitVisible = false, activeRemoteSession = null;
    const innerWidth = 1000, innerHeight = 800;
    const window = {}, location = {href:'https://example.test/cockpit.html'};
    function element(tag){
      return {
        tag, dataset:{}, style:{}, children:[],
        setAttribute(){}, addEventListener(){},
        append(...children){
          this.children.push(...children);
          for(const child of children)child.parentElement=this;
        },
        remove(){effects.push(['remove',this.dataset.session]);},
        closest(selector){
          assert.equal(selector,'.pane-float');
          return this.className==='pane-float'?this:this.parentElement?.closest(selector);
        },
      };
    }
    const document = {createElement:element, body:{appendChild(){}}, activeElement:null};
    function occupiedSessions(){return new Set([...panes.values()].map(p=>p.session));}
    function detachSession(session,remember){
      effects.push(['detach',session]);
      for(const [id,pane] of panes)if(pane.session===session)panes.delete(id);
      if(remember)manualDetached.add(session);
    }
    function panesInSession(session){return [...panes.values()].filter(p=>p.session===session);}
    function clampFloatRect(rect){return rect;}
    function paneAvatar(){return element('img');}
    function paneWindowUrl(){return 'https://example.test/cockpit.html?solo=1&session=A';}
    function registerPaneWindow(session,entry){paneWindows.set(session,entry);}
    function raisePaneFloat(){}
    function discardPanePrompt(){}
    function refreshHeaderStats(){}
    function takeBackPaneDraft(){}
    function jumpToSessionTarget(session){effects.push(['dock',session]);}
    """
    exercise = """
    openPaneFloat('A');
    const background = [...panes.keys()];
    assert.deepEqual(effects,[['detach','A']]);
    document.activeElement=paneWindows.get('A').el.children.find(child=>child.tag==='iframe');
    assert.equal(closeDesktopPane(),true);
    assert.deepEqual(effects,[['detach','A'],['remove','A'],['dock','A']]);
    assert.deepEqual([...panes.keys()],background);
    assert.equal(paneWindows.has('A'),false);
    assert.equal(manualDetached.has('A'),false);
    """
    result = subprocess.run([node, "-", str(has_background).lower()],
                            input=fixture + functions + exercise,
                            text=True, capture_output=True, timeout=10)
    assert result.returncode == 0, result.stderr


def test_close_all_detaches_each_session_once_without_redocking_or_restarting():
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is unavailable")
    html = (ROOT / "bridge/cockpit.html").read_text(encoding="utf-8")
    assert "window.orreryCloseAllPanes=closeAllDesktopPanes;" in html
    assert "window.addEventListener('keydown',handleWslCloseAll,true);" in html
    functions = "\n".join(cockpit_function(html, name) for name in (
        "closeAllDesktopPanes", "handleWslCloseAll", "returnPaneSession", "detachSession",
        "forgetSession", "closeSessionPanes", "closeRemoteTab", "handle",
    ))
    script = """
    const assert = require('node:assert/strict');
    const effects=[], hostPlatform={host:'wsl'};
    const sessionGroups=new Map([['A',{}],['B',{}],['peer::A',{}]]);
    const attachedSessions=new Set(['A']), requestedSessions=new Set(['B']);
    const panes=new Map([['%1',{session:'A'}],['%2',{session:'A'}]]);
    const remoteTabs=new Map([['peer::A',{}]]), selectedPaneBySession=new Map();
    const permissionRestarts=new Map(),manualDetached=new Set(['C','D']);
    const paneWindows=new Map([
      ['C',{kind:'float',el:{remove(){effects.push('float')}}}],
      ['D',{kind:'window',win:{close(){effects.push('window')}}}],
    ]);
    let activeId='%1',activeRemoteSession=null,splitVisible=true,focusedSplitSession='A';
    let splitSessions=['A','peer::A'],pendingJump='B',pendingJumpReader=true;
    let paneWindowSelection=null,terminalLessAgent=null,pendingStageSession='B';
    function usesAltShortcuts(host){return host.host==='wsl';}
    function replaceSplitSessions(next){splitSessions=next;}
    function removeSplitSessionState(){assert.deepEqual(splitSessions,[]);}
    function stopRemoteTerminalPoll(){effects.push('remote');}
    function removeSessionGroup(key){sessionGroups.delete(key);}
    function closePane(id){panes.delete(id);}
    function releaseSessionClaim(){}
    function appInvoke(){return null;}
    function send(msg){effects.push(msg);}
    function discardPanePrompt(){}
    function refreshHeaderStats(){}
    function resetHead(){pendingStageSession=null;}
    function renderStage(){}
    const key={key:'W',altKey:true,shiftKey:true,preventDefault(){},stopPropagation(){}};
    for(const override of [{ctrlKey:true},{shiftKey:false},{repeat:true},{key:'K'},{isComposing:true}]){
      handleWslCloseAll({...key,...override});
    }
    hostPlatform.host='mac';handleWslCloseAll(key);
    assert.deepEqual(effects,[]);
    hostPlatform.host='wsl';handleWslCloseAll(key);
    closeAllDesktopPanes(); // empty cockpit
    for(const session of ['A','B','C','D']){
      assert(manualDetached.has(session));
      handle({type:'reset',session});
    }
    assert.deepEqual(effects,['float','window','remote',
      {type:'detach',session:'A'},{type:'detach',session:'B'}]);
    for(const map of [sessionGroups,panes,remoteTabs,paneWindows,attachedSessions,requestedSessions])
      assert.equal(map.size,0);
    assert.equal(splitVisible,false);
    assert.equal(pendingJump,null);
    """
    result = subprocess.run([node, "-"], input=functions + script,
                            text=True, capture_output=True, timeout=10)
    assert result.returncode == 0, result.stderr


def test_native_menu_routes_close_all_to_main_without_window_close_fallback():
    rust = (ROOT / "app/src-tauri/src/lib.rs").read_text(encoding="utf-8")
    assert '("Cmd+W", "Cmd+Shift+W")' in rust
    assert '("Alt+W", "Alt+Shift+W")' in rust
    assert '"Ctrl+W"' not in rust
    assert "builder.menu(desktop_menu).on_menu_event(handle_desktop_close)" in rust
    handler = rust.split("fn handle_desktop_close(", 1)[1].split("\n}", 1)[0]
    assert "webview_windows().into_values().find" in handler
    assert "w.is_focused().unwrap_or(false)" in handler
    assert '"Close All Panes"' in rust
    branch = handler.split("if close_all {", 1)[1].split('if window.label() != "main"', 1)[0]
    assert 'app.get_webview_window("main")' in branch
    assert branch.count('main.eval("window.orreryCloseAllPanes?.()")') == 1
    assert ".close()" not in branch and "return;" in branch
    assert 'window.orreryCloseActivePane?.() === true' in handler
    assert 'if result == "false"' in handler


def test_windows_menu_registers_only_the_two_close_accelerators():
    rust = (ROOT / "app/src-tauri/src/lib.rs").read_text(encoding="utf-8")
    menu = rust.split("fn desktop_menu(", 1)[1].split("\n}", 1)[0]
    windows = menu.rsplit("#[cfg(windows)]", 1)[1].split('#[cfg(target_os = "macos")]', 1)[0]
    assert 'Submenu::with_items(app, "File", true, &[&close, &close_all])' in windows
    assert "Menu::with_items(app, &[&file])" in windows
    assert menu.count("MenuItem::with_id(") == 2
    assert '#[cfg(target_os = "macos")]\n    {\n        let menu = Menu::default(app)?;' in menu
