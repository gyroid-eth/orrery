"""Folder picker against a paired, isolated Telemetry asset."""
import os
from pathlib import Path

import pytest

from test_cockpit_tour import tour_browser  # noqa: F401


@pytest.fixture
def tree_assets():
    asset = Path(os.environ.get("ORRERY_TEST_TELEMETRY_ROOT", "")) / "dashboard/spawn_worktrees.js"
    if not asset.is_file():
        pytest.skip("paired Telemetry worktree picker required")
    return {}, None, {"/network/spawn_worktrees.js": ("text/javascript", asset.read_bytes())}


@pytest.mark.parametrize("tour_browser", ["tree_assets"], indirect=True)
@pytest.mark.parametrize("mode", ["use", "create"])
def test_folder_checkout_launch(tour_browser, mode):
    _, evaluate = tour_browser
    evaluate(f"window.createTree={str(mode == 'create').lower()}")
    result = evaluate("""(async()=>{
      const original=window.fetch, data={repo:'b'.repeat(32),source:'/project',base:'main',tip:'c'.repeat(40),
        now:1234567,create:true,choices:[{branch:'feature',title:'Build viewer',path:'/project',sha:'a'.repeat(40),
        people:[{name:'FixtureAgent',revision:'one',program:'codex'}]}]};
      let calls=0;
      window.fetch=async(url,opts)=> {
        if(url.startsWith('/api/spawn-worktrees')&&opts.headers['X-Orrery-Worktrees']==='1'){
          calls++;return Response.json(data);
        }
        if(url.startsWith('/telemetry/fs/dirs'))return Response.json({path:'/project',dirs:[]});
        return original(url,opts);
      };
      try{
        spawnOverlay.classList.add('on');spawnDirPath='/project';openSpawnDirPicker();
        const find=s=>spawnDirSheet.querySelector(s);
        for(let i=0;i<100&&!find('.launch-trees');i++)await new Promise(r=>setTimeout(r,20));
        find('.launch-trees button').click();
        if(window.createTree) [...spawnDirSheet.querySelectorAll('button')].find(b=>b.textContent.startsWith('New from')).click();
        else find('.tree-row').click();
        const join=spawnDirUse.textContent;
        spawnDirUse.click();
        const draft=readSpawnDraft();
        prepareSpawnForm(draft);
        const restored=spawnPayloadFromForm();
        if(!restored.checkout)throw Error('lost checkout after reopening');
        chooseSpawnMachine('peer');
        if(spawnLaunchTree)throw Error('local selection on peer');
        chooseSpawnMachine('');
        const payload=spawnPayloadFromForm();
        if(JSON.stringify(payload.checkout)!==JSON.stringify(restored.checkout))throw Error('lost checkout after peer');
        spawnCatalog={...spawnCatalog,worktree_picker:true};
        if(spawnTreeNeedsSelection())throw Error('valid selection blocked');
        spawnCatalog.worktree_picker=false;
        if(!spawnTreeNeedsSelection())throw Error('unsupported destination');
        spawnCatalog.worktree_picker=true;
        prepareSpawnForm(JSON.stringify({...JSON.parse(draft),dir:'/different'}));
        updateSpawnAvailability();
        if(!spawnTreeNeedsSelection()||!spawnSubmit.disabled||!spawnStatus.textContent.includes('Folder'))
          throw Error('invalid selection accepted');
        chooseSpawnDir('/different');
        if(spawnTreeNeedsSelection()||spawnPayloadFromForm().checkout)throw Error('explicit reset failed');
        return {join,calls,dir:payload.dir,checkout:payload.checkout};
      }finally{window.fetch=original;}
    })()""")
    if mode == "create":
        assert result == dict(join="Create worktree", calls=1, dir="/project",
                              checkout=dict(mode="create", owners=[], branch="main", repo="b"*32, sha="c"*40))
        return
    assert result == dict(join='Join', calls=1, dir='/project',
                          checkout=dict(mode='use', owners=['FixtureAgent:one'], branch='feature',
                                        repo='b'*32, sha='a'*40))
