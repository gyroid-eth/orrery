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
def test_folder_checkout_launch(tour_browser):
    _, evaluate = tour_browser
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
        find('.tree-row').click();
        const join=spawnDirUse.textContent;
        spawnDirUse.click();
        const payload=spawnPayloadFromForm();
        return {join,calls,dir:payload.dir,checkout:payload.checkout};
      }finally{window.fetch=original;}
    })()""")
    assert result == dict(join='Join', calls=1, dir='/project',
                          checkout=dict(mode='use', owners=['FixtureAgent:one'], branch='feature',
                                        repo='b'*32, sha='a'*40))
