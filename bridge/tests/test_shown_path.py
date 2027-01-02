"""A path Claude Code shortened with "…" still opens (2026-10-01 seminar).

In a narrow pane Claude Code prints
``Write(~/.agentstack/addons/digest-paper/runs/The-fin-to-lim…/note.md)``
for runs/The-fin-to-limb-transition-…-20261001T224253/draft/note.md: one "…"
stands for any run of characters, across folders too. Clicked as printed, the
cockpit answered "FINDER FAILED · no such path" (recording 1:38:24, the
cockpit under WSL in a Windows browser — a narrow pane, not WSL, made the
path short). The backend now reads the "…" against the disk, both when the
link is probed and when it is opened, and the app's literal "no such path"
falls through to it.

Run from bridge/: ``python -m pytest tests/test_shown_path.py``.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from wcwidth import wcswidth

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import orrery_backend as ob  # noqa: E402
from control_server import CommandResult, PaneInfo  # noqa: E402

RUN = "The-fin-to-limb-transition-as-the-re-org-bcaa45bc-20261001T224253"


@pytest.fixture
def runs(tmp_path):
    note = tmp_path / "runs" / RUN / "draft" / "note.md"
    note.parent.mkdir(parents=True)
    note.write_text("x")
    return tmp_path / "runs"


def test_the_recorded_path_resolves_across_folders(runs):
    shown = f"{runs}/The-fin-to-lim…/note.md"
    assert ob.resolve_shown_path(shown) == runs / RUN / "draft" / "note.md"


def test_an_ellipsis_inside_a_name_resolves(runs):
    shown = f"{runs}/The-fin…224253/draft"
    assert ob.resolve_shown_path(shown) == runs / RUN / "draft"


def test_a_tilde_path_with_an_ellipsis_resolves(runs, monkeypatch):
    monkeypatch.setenv("HOME", str(runs.parent))
    assert ob.resolve_shown_path("~/runs/The-fin-to-lim…/note.md") == (
        runs / RUN / "draft" / "note.md"
    )


def test_several_matches_resolve_to_nothing(runs):
    """Review of #10 (P2-1): the newest of several is not what the person
    pointed at. They are listed instead (see the endpoint tests)."""
    other = runs / "The-fin-to-limb-old" / "draft" / "note.md"
    other.parent.mkdir(parents=True)
    other.write_text("x")
    shown = f"{runs}/The-fin-to-lim…/note.md"
    assert ob.resolve_shown_path(shown) is None
    assert ob.shown_path_matches(shown) == [other, runs / RUN / "draft" / "note.md"]


def test_a_real_name_with_an_ellipsis_is_taken_as_it_is(runs):
    real = runs / "task…" / "note.md"
    real.parent.mkdir()
    real.write_text("x")
    newer = runs / "task-new" / "note.md"
    newer.parent.mkdir()
    newer.write_text("x")
    assert ob.shown_path_matches(f"{runs}/task…/note.md") == [real]


@pytest.mark.parametrize("kind", ["dir", "file", "bundle"])
def test_a_symlink_is_never_a_match(runs, tmp_path, kind):
    """Review of #10 (P2-2): the search stays under the folder before the "…"."""
    outside = tmp_path / "outside"
    target = {"dir": outside / "draft", "file": outside / "draft" / "note.md",
              "bundle": outside / "Report.app"}[kind]
    (outside / "draft").mkdir(parents=True)
    (outside / "draft" / "note.md").write_text("x")
    (outside / "Report.app").mkdir()
    task = runs / "task-new"
    task.mkdir()
    name = {"dir": "draft", "file": "note.md", "bundle": "Report.app"}[kind]
    (task / name).symlink_to(target)
    assert ob.shown_path_matches(f"{runs}/task…/{name}") == []
    (runs / "task-link").symlink_to(task)
    assert ob.shown_path_matches(f"{runs}/task-l…/{name}") == []


@pytest.mark.parametrize("shown", [
    "{runs}/Nothing-like-it…/note.md",       # no folder starts so
    "{runs}/The-fin-to-lim…/other.md",       # nothing ends so
    "{runs}/The…fin…/note.md",               # two ellipses: not a shortening
    "{runs}/The-fin-to-lim…",                # nothing after the ellipsis
])
def test_what_does_not_resolve(runs, shown):
    assert ob.resolve_shown_path(shown.format(runs=runs)) is None


def test_a_plain_path_is_unchanged(runs, tmp_path):
    assert ob.resolve_shown_path(str(runs)) == runs
    assert ob.resolve_shown_path(str(tmp_path / "missing")) is None


def test_the_walk_is_bounded_in_depth(runs):
    deep = runs / "The-fin-deep"
    for level in range(10):
        deep = deep / f"d{level}"
    deep.mkdir(parents=True)
    (deep / "far.md").write_text("x")
    assert ob.shown_path_matches(f"{runs}/The-fin-deep…/far.md") == []


def test_the_budget_counts_the_top_folder(tmp_path, monkeypatch):
    """Review of #10 (P2-3): 5,001 matching entries at the top were all read."""
    monkeypatch.setattr(ob, "ELLIPSIS_MAX_ENTRIES", 50)
    for i in range(51):
        (tmp_path / f"run-{i}.md").write_text("x")
    assert ob.shown_path_matches(f"{tmp_path}/run-….md") is None
    assert ob.resolve_shown_path(f"{tmp_path}/run-….md") is None


def test_the_budget_counts_one_wide_folder_below(tmp_path, monkeypatch):
    monkeypatch.setattr(ob, "ELLIPSIS_MAX_ENTRIES", 50)
    wide = tmp_path / "run" / "draft"
    wide.mkdir(parents=True)
    for i in range(60):
        (wide / f"f{i}").write_text("x")
    (wide / "note.md").write_text("x")
    assert ob.shown_path_matches(f"{tmp_path}/ru…/note.md") is None


def test_a_search_within_budget_still_resolves(tmp_path, monkeypatch):
    monkeypatch.setattr(ob, "ELLIPSIS_MAX_ENTRIES", 50)
    (tmp_path / "run" / "draft").mkdir(parents=True)
    (tmp_path / "run" / "draft" / "note.md").write_text("x")
    assert ob.resolve_shown_path(f"{tmp_path}/ru…/note.md") == tmp_path / "run" / "draft" / "note.md"


def test_the_budget_is_shared_by_every_prefix_a_probe_tries(tmp_path, monkeypatch):
    monkeypatch.setattr(ob, "ELLIPSIS_MAX_ENTRIES", 30)
    for i in range(20):
        (tmp_path / f"a{i}").mkdir()
    looked: list[int] = []
    real = ob.shown_path_matches

    def counting(text, budget=None):
        result = real(text, budget)
        looked.append(budget.left if budget else -1)
        return result

    monkeypatch.setattr(ob, "shown_path_matches", counting)
    # Four prefixes, each a 20-entry search: one budget of 30 runs out.
    text = f"{tmp_path}/a…/x one two three"
    assert ob.probe_shown_path(text) is None
    assert looked[-1] == 0


# --- the probe that turns the printed text into a link ------------------------


@pytest.mark.parametrize("after", [")", ") and more", " — next", "\"", ""])
def test_the_probe_links_the_whole_shortened_path(runs, after):
    shown = f"{runs}/The-fin-to-lim…/note.md"
    assert ob.longest_existing_path_prefix(shown + after) == shown


def test_the_probe_still_stops_at_prose(runs):
    path = runs / RUN / "draft" / "note.md"
    assert ob.longest_existing_path_prefix(f"{path} はうまくいった") == str(path)


def test_the_probe_binds_the_link_to_the_path_it_resolved(runs):
    """Review of #10 (P2-1): the click opens what the link was made for."""
    shown = f"{runs}/The-fin-to-lim…/note.md"
    response = asyncio.run(ob.path_probe(_Request({"text": shown + ")"})))
    body = json.loads(response.body)
    assert body == {"ok": True, "path": shown, "length": len(shown),
                    "resolved": str(runs / RUN / "draft" / "note.md")}


def test_an_ambiguous_probe_links_without_resolving(runs):
    other = runs / "The-fin-to-limb-old" / "draft" / "note.md"
    other.parent.mkdir(parents=True)
    other.write_text("x")
    body = json.loads(asyncio.run(ob.path_probe(_Request({"text": f"{runs}/The-fin-to-lim…/note.md"}))).body)
    assert body["ok"] is True and "resolved" not in body


def test_the_cockpit_opens_the_probed_path():
    html = (Path(__file__).resolve().parents[1] / "cockpit.html").read_text(encoding="utf-8")
    assert "revealLocalPath(found?.resolved||found?.path||p,{literal:Boolean(found?.resolved)})" in html
    assert "activate:(event)=>{event.preventDefault();revealLocalPath(open,{literal});}" in html


# --- the endpoint -------------------------------------------------------------


class _Request:
    def __init__(self, payload, app=None):
        self._payload = payload
        self.app = app

    async def json(self):
        return self._payload


@pytest.fixture
def pane_probe(tmp_path):
    manager = ob.SessionBridgeManager("tmux", history_dir=tmp_path)
    panes = {p: PaneInfo(p, "@1", "$1", "0", str(i), 80, 24, i == 0, "shell", "sh")
             for i, p in enumerate(("%1", "%2"))}
    workspaces = {p: tmp_path / p[1:] for p in panes}
    for folder in workspaces.values():
        (folder / "docs").mkdir(parents=True)
        (folder / "docs" / "note.md").touch()

    async def command(args, **_):
        pane = args[3]
        assert args == ["display-message", "-p", "-t", pane,
                        "#{session_id}\t#{window_id}\t#{pane_id}\t#{pane_current_path}"]
        return CommandResult(True, [f"$1\t@1\t{pane}\t{workspaces[pane]}"])

    bridge = SimpleNamespace(panes=panes, config=SimpleNamespace(session="Fixture", tmux_bin="tmux"),
                             _closed=False, send_command=command)
    manager.states["Fixture"] = ob.SessionState(bridge)

    def probe(text, pane="%1", session="Fixture"):
        return asyncio.run(ob.path_probe(_Request(dict(text=text, paneId=pane, session=session),
                                                  {ob.BRIDGE_MANAGER_KEY: manager})))

    return probe, bridge, workspaces, manager


def test_relative_probe_uses_the_selected_pane_and_its_current_directory(pane_probe):
    probe, _, cwd, _ = pane_probe
    for selected in ("%1", "%2"):
        body = json.loads(probe("docs/note.md", selected).body)
        assert body == dict(ok=True, path="docs/note.md", length=12,
                            resolved=str(cwd[selected] / "docs/note.md"))
    cwd["%1"] = cwd["%2"]
    assert json.loads(probe("docs/note.md").body)["resolved"] == str(cwd["%2"] / "docs/note.md")


@pytest.mark.parametrize("shown,name", [("docs/note.md:12", "docs/note.md"),
                                        ("./docs/note.md:12:3", "docs/note.md"),
                                        ("../2/docs/note.md", "../2/docs/note.md"),
                                        ("docs/記録 (1).md", "docs/記録 (1).md"),
                                        ("docs/record:12:3", "docs/record:12:3"),
                                        ("docs/record!", "docs/record!")])
def test_relative_probe_prefers_literal_names_and_keeps_the_display_suffix(pane_probe, shown, name):
    probe, _, cwd, _ = pane_probe
    (cwd["%1"] / "docs/record").touch()
    (cwd["%1"] / name).touch()
    body = json.loads(probe(shown).body)
    assert body["path"] == shown and body["resolved"] == str(cwd["%1"] / name)


def test_relative_probe_refuses_unknown_moved_and_replaced_panes(pane_probe):
    probe, bridge, cwd, manager = pane_probe
    assert probe("docs/note.md", session="Elsewhere").status == 404
    assert probe("docs/note.md", pane="%999").status == 404

    async def moved(*_, **__):
        return CommandResult(True, [f"$2\t@1\t%1\t{cwd['%1']}"])

    bridge.send_command = moved
    assert probe("docs/note.md").status == 404

    async def replaced(*_, **__):
        manager.states["Fixture"] = ob.SessionState(bridge)
        return CommandResult(True, [f"$1\t@1\t%1\t{cwd['%1']}"])

    bridge.send_command = replaced
    assert probe("docs/note.md").status == 404


def test_relative_probe_does_not_guess_missing_or_shortened_paths(pane_probe, monkeypatch):
    probe, _, cwd, _ = pane_probe
    path = cwd["%1"] / "docs/note.md"
    resolved = json.loads(probe("docs/note.md").body)["resolved"]
    path.rename(path.with_name("note-long.md"))
    path.with_name("note-other.md").touch()
    assert probe("docs/note.md").status == probe("docs/note-….md").status == 404
    monkeypatch.setattr(ob, "reveal_in_finder", lambda path: pytest.fail(f"opened {path}"))
    response = asyncio.run(ob.reveal_path(_Request({"path": resolved, "literal": True})))
    assert response.status == 404


def test_reveal_opens_the_resolved_path(runs, monkeypatch):
    seen = []
    monkeypatch.setattr(ob, "reveal_in_finder", lambda path: seen.append(path) or "file")
    shown = f"{runs}/The-fin-to-lim…/note.md"
    body = json.loads(asyncio.run(ob.reveal_path(_Request({"path": shown}))).body)
    assert body == {"ok": True, "kind": "file", "path": str(runs / RUN / "draft" / "note.md")}
    assert seen == [runs / RUN / "draft" / "note.md"]


def test_reveal_lists_several_matches_and_opens_none(runs, monkeypatch):
    other = runs / "The-fin-to-limb-old" / "draft" / "note.md"
    other.parent.mkdir(parents=True)
    other.write_text("x")
    monkeypatch.setattr(ob, "reveal_in_finder", lambda path: pytest.fail("opened"))
    response = asyncio.run(ob.reveal_path(_Request({"path": f"{runs}/The-fin-to-lim…/note.md"})))
    body = json.loads(response.body)
    assert response.status == 409
    assert body["error"] == "2 paths match; not opened"
    assert body["candidates"] == [str(other), str(runs / RUN / "draft" / "note.md")]


def test_reveal_refuses_a_search_that_ran_out(tmp_path, monkeypatch):
    monkeypatch.setattr(ob, "ELLIPSIS_MAX_ENTRIES", 5)
    for i in range(10):
        (tmp_path / f"run-{i}.md").write_text("x")
    monkeypatch.setattr(ob, "reveal_in_finder", lambda path: pytest.fail("opened"))
    response = asyncio.run(ob.reveal_path(_Request({"path": f"{tmp_path}/run-….md"})))
    assert response.status == 422


def test_a_probed_path_is_opened_as_it_is_or_not_at_all(tmp_path, monkeypatch):
    """Review of #10 (R2-P2-2): the probe resolved task…/note.md to a real
    task…-one/note.md; that file goes, task-long-one/note.md appears. The
    click must not read the resolved path's own "…" as a shortening."""
    (tmp_path / "task…-one").mkdir()
    (tmp_path / "task…-one" / "note.md").write_text("x")
    probe = json.loads(asyncio.run(ob.path_probe(_Request({"text": f"{tmp_path}/task…/note.md"}))).body)
    resolved = probe["resolved"]
    assert resolved == f"{tmp_path}/task…-one/note.md"
    (tmp_path / "task…-one" / "note.md").unlink()
    (tmp_path / "task-long-one").mkdir()
    (tmp_path / "task-long-one" / "note.md").write_text("x")
    monkeypatch.setattr(ob, "reveal_in_finder", lambda path: pytest.fail(f"opened {path}"))
    response = asyncio.run(ob.reveal_path(_Request({"path": resolved, "literal": True})))
    assert response.status == 404


def test_a_probed_path_that_is_still_there_opens(runs, monkeypatch):
    seen = []
    monkeypatch.setattr(ob, "reveal_in_finder", lambda path: seen.append(path) or "file")
    real = runs / RUN / "draft" / "note.md"
    body = json.loads(asyncio.run(ob.reveal_path(_Request({"path": str(real), "literal": True}))).body)
    assert body["ok"] is True and seen == [real]


NODE = shutil.which("node")


def _pane_link_script(*, probe=False):
    html = (Path(__file__).resolve().parents[1] / "cockpit.html").read_text(encoding="utf-8")
    start = html.index("  // Local paths in pane output:")
    provider = html[start : html.index("\n  term.open(host);", start)]
    end = html.index("/* The file manager's name" if probe else "const probeCache")
    return html[html.index("function relativePathEnd") : end] + provider


def _links_for(row: str, probe: dict | None, *, ranges=False, trace=False, wrap=(False, False)):
    """Run the cockpit's own link provider on one pane row, with the probe
    answering ``probe``; return each link's text and what a click sends."""
    script = f"""
const sent=[],requests=[],session='Fixture',meta={{paneId:'%1'}};
function revealLocalPath(path,opts={{}}){{sent.push({{path,literal:Boolean(opts.literal)}});}}
async function probeLocalPath(text,pane=null){{requests.push({{text,pane}});return {json.dumps(probe)};}}
const row={json.dumps(row)},cells=[];
for(const ch of row){{cells.push(ch);if(/[\u3040-\u9fff]/.test(ch))cells.push('');}}
const line={{isWrapped:{json.dumps(wrap[0])},translateToString:()=>row,
  getCell(col,cell){{Object.assign(cell,{{getChars:()=>cells[col],getWidth:()=>cells[col+1]===''?2:1}});return cell;}}}};
const term={{providers:[],buffer:{{active:{{getLine:y=>y===0?line:{{isWrapped:{json.dumps(wrap[1])}}},getNullCell:()=>({{}})}}}},
  registerLinkProvider(p){{this.providers.push(p);}}}};
{_pane_link_script()}
Promise.all(term.providers.map(provider=>new Promise(resolve=>provider.provideLinks(1,resolve)))).then(async replies=>{{
  const links=replies.flatMap(value=>value||[]);
  for(const link of links)await link.activate({{preventDefault(){{}}}});
  const result=links.map((l,i)=>({{text:l.text,...sent[i],...({json.dumps(ranges or trace)}?{{range:l.range}}:{{}})}}));
  console.log(JSON.stringify({json.dumps(trace)}?{{links:result,requests}}:result));
}});
"""
    done = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=20)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


@pytest.mark.skipif(NODE is None, reason="no node")
def test_absolute_link_is_ready_for_first_click_before_its_full_path_resolves():
    script = """
const path='/mnt/c/Users/Profile/dir with space';
const term={providers:[],buffer:{active:{getLine:()=>({translateToString:()=>path})}},
  registerLinkProvider(provider){this.providers.push(provider);}};
const actions=[];
let finishProbe;
function probeLocalPath(text){
  actions.push(['probe',text]);
  return new Promise(resolve=>{finishProbe=()=>resolve({path:text,resolved:text});});
}
function revealLocalPath(path,{literal}){actions.push(['reveal',path,literal]);}
""" + _pane_link_script() + """
let firstLink;
term.providers[0].provideLinks(1,links=>{firstLink=links?.[0];});
if(!firstLink||actions.length!==1)throw Error('Link was not ready while the probe was pending');
const clicked=firstLink.activate({preventDefault(){}});
finishProbe();
clicked.then(()=>console.log(JSON.stringify(actions)));
"""
    done = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=20, check=True)
    path = "/mnt/c/Users/Profile/dir with space"
    assert json.loads(done.stdout) == [["probe", path], ["reveal", path, True]]


@pytest.mark.skipif(NODE is None, reason="no node")
@pytest.mark.parametrize("opener,closer", [("(", ")"), ("<", ">"), ('"', '"')])
def test_relative_link_ranges_use_cells_and_exclude_wrappers(opener, closer):
    shown, resolved = "Lab Notes/記録 (1).md:12:3", "/fixture/Lab Notes/記録 (1).md"
    result = _links_for(f"配線 {opener}{shown}{closer}", {"path": shown, "resolved": resolved}, trace=True)
    assert result == {"links": [{"text": shown, "path": resolved, "literal": True,
                                "range": {"start": {"x": 7, "y": 1}, "end": {"x": 32, "y": 1}}}],
                      "requests": [{"text": shown, "pane": {"session": "Fixture", "paneId": "%1"}}]}


@pytest.mark.skipif(NODE is None, reason="no node")
def test_relative_links_skip_url_parts_missing_and_incomplete_candidates():
    row = "https://example.com/a?ref=docs/note.md docs/missing.md /compact"
    result = _links_for(row, None, trace=True)
    assert result == {"links": [], "requests": [{"text": "docs/missing.md /compact",
                                                 "pane": {"session": "Fixture", "paneId": "%1"}}]}
    prefix = {"path": "docs/note.md", "resolved": "/fixture/docs/note.md"}
    assert _links_for("<docs/note.md extra>", prefix) == []
    assert _links_for("docs/note.md", prefix, wrap=(False, True)) == []
    assert _links_for("docs/note.md", prefix, wrap=(True, False)) == []


@pytest.mark.skipif(NODE is None, reason="no node")
def test_new_relative_links_use_the_current_directory_in_the_same_pane(pane_probe):
    _, _, workspaces, _ = pane_probe
    script = f"const workspaces={json.dumps([str(workspaces[p]) for p in ('%1', '%2')])};\n" + """
const fs=require('node:fs'),path=require('node:path');
const performance={now:()=>0},requests=[],opened=[],session='Fixture',meta={paneId:'%1'};
const rows=['Before (docs/note.md) (docs/note.md)','After (docs/note.md)'];
const term={providers:[],buffer:{active:{getLine(i){return rows[i]&&{translateToString:()=>rows[i]};}}},
  registerLinkProvider(provider){this.providers.push(provider);}};
let cwd=workspaces[0];
function revealLocalPath(path,{literal}){opened.push({path,literal});}
async function fetch(url,options){
  const payload=JSON.parse(options.body);
  requests.push(payload);
  const resolved=path.join(cwd,payload.text),ok=fs.existsSync(resolved);
  return {ok,json:async()=>({ok,path:payload.text,resolved})};
}
""" + _pane_link_script(probe=True) + """
(async()=>{
  const linksAt=async y=>(await Promise.all(term.providers.map(provider=>
    new Promise(resolve=>provider.provideLinks(y,resolve))))).flatMap(value=>value||[]);
  const before=await linksAt(1);
  cwd=workspaces[1];
  const after=await linksAt(2);
  for(const link of [...before,...after])await link.activate({preventDefault(){}});
  console.log(JSON.stringify({opened,requests}));
})();
"""
    done = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=20, check=True)
    assert json.loads(done.stdout) == {
        "opened": [dict(path=str(workspaces[p] / "docs/note.md"), literal=True)
                   for p in ("%1", "%1", "%2")],
        "requests": [dict(text="docs/note.md", session="Fixture", paneId="%1")] * 2,
    }


@pytest.mark.skipif(NODE is None, reason="no node")
@pytest.mark.parametrize('template', ['<{path}>', '[file](<{path}>)', 'file (<{path}>)'])
@pytest.mark.parametrize('path', ['/fixture/report.md', '~/A B/画像(1).png'])
def test_angle_wrapped_pane_path_range_and_activation(template, path):
    row = template.format(path=path)
    resolved = '/fixture/resolved.png'
    (link,) = _links_for(row, {'path': path, 'resolved': resolved}, ranges=True)
    start = row.index(path)
    assert link['text'] == row[start:start+len(path)] == path
    start_column = wcswidth(row[:start])
    assert link['range'] == {'start': {'x': start_column+1, 'y': 1},
                             'end': {'x': start_column+wcswidth(path), 'y': 1}}
    # ASCII paths need no probe; paths with spaces/Unicode open the probe result.
    probed = ' ' in path
    assert link['path'] == (resolved if probed else path)
    assert link['literal'] is probed


@pytest.mark.skipif(NODE is None, reason="no node")
def test_a_probed_path_spelled_like_the_text_is_still_sent_literally(tmp_path):
    """Review of #10 (R3): a real task…/note.md resolves to itself; the click
    must still open exactly it, not re-read its "…" once it has gone."""
    real = f"{tmp_path}/task…/note.md"
    (link,) = _links_for(f"● Write({real})", {"path": real, "resolved": real})
    assert link == {"text": real, "path": real, "literal": True}


@pytest.mark.skipif(NODE is None, reason="no node")
def test_a_shortened_link_sends_its_resolved_path_literally(tmp_path):
    shown, real = f"{tmp_path}/ta…/note.md", f"{tmp_path}/task-x/note.md"
    (link,) = _links_for(f"● Write({shown})", {"path": shown, "resolved": real})
    assert link == {"text": shown, "path": real, "literal": True}


@pytest.mark.skipif(NODE is None, reason="no node")
def test_an_ambiguous_link_is_sent_as_printed(tmp_path):
    shown = f"{tmp_path}/ta…/note.md"
    (link,) = _links_for(f"● Write({shown})", {"path": shown, "resolved": None})
    assert link == {"text": shown, "path": shown, "literal": False}


def test_the_backend_receives_literal_from_the_cockpit():
    html = (Path(__file__).resolve().parents[1] / "cockpit.html").read_text(encoding="utf-8")
    assert "JSON.stringify(literal?{path,literal:true}:{path})" in html


def test_reveal_still_refuses_what_does_not_resolve(runs, monkeypatch):
    monkeypatch.setattr(ob, "reveal_in_finder", lambda path: pytest.fail("opened"))
    response = asyncio.run(ob.reveal_path(_Request({"path": f"{runs}/Nothing…/x.md"})))
    assert response.status == 404


def test_the_app_rejection_of_a_missing_path_falls_through_to_the_backend():
    html = (Path(__file__).resolve().parents[1] / "cockpit.html").read_text(encoding="utf-8")
    start = html.index("async function revealLocalPath(path,")
    body = html[start : html.index("async function openActivePaneInGhostty", start)]
    final = re.search(r"if\(/([^/]+)/\.test\(detail\)\)\{", body).group(1)
    assert "no such path" not in final
    assert "must be absolute" in final


def _wrapped_links(rows: list[tuple[str, bool]], *, cols: int, cwd: Path, pad_empty_right: set[int] | None = None):
    """Run the cockpit's link providers on multi-row pane output backed by the
    real ``probe_shown_path`` helper over a local ephemeral HTTP server,
    mimicking xterm's provider precedence."""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    import threading

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))))
            text = body["text"]
            res = ob.probe_shown_path(text, cwd=cwd if body.get("pane") else None)
            out = None if not res else {
                "path": res[0],
                "resolved": str(res[1][0]) if len(res[1]) == 1 else None,
            }
            encoded = json.dumps(out).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

        def log_message(self, *_args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    try:
        script = f"""
const rows = {json.dumps(rows)};
const cols = {cols};
const padEmpty = new Set({json.dumps(sorted(pad_empty_right or set()))});
const session = 'Fixture', meta = {{paneId: '%1'}};
function makeLine(row, wrapped, rowIdx) {{
  const cells = [];
  for (const ch of row) {{
    if (/[^\\x00-\\x7f]/.test(ch)) cells.push([ch, 2], ['', 0]);
    else cells.push([ch, 1]);
  }}
  const full = padEmpty.has(rowIdx);
  if (full) {{
    while (cells.length < cols) cells.push(['', 1]);
  }}
  const rawFull = cells.filter(([, w]) => w !== 0).map(([c]) => c || ' ').join('');
  return {{
    isWrapped: wrapped,
    length: cells.length,
    translateToString: (trim) => trim ? row.replace(/ +$/, '') : rawFull,
    getCell(col, cell) {{
      if (col < 0 || col >= cells.length) return undefined;
      const [chars, width] = cells[col];
      Object.assign(cell, {{ getChars: () => chars, getWidth: () => width }});
      return cell;
    }},
  }};
}}
const lineObjs = rows.map(([t, w], idx) => makeLine(t, w, idx));
const term = {{
  cols,
  providers: [],
  buffer: {{ active: {{ length: lineObjs.length, getLine: i => lineObjs[i], getNullCell: () => ({{}}) }} }},
  registerLinkProvider(p) {{ this.providers.push(p); }},
}};
const opened = [];
const probeCache = new Map();
function revealLocalPath(path, opts={{}}) {{ opened.push({{path, literal: Boolean(opts.literal)}}); }}
async function probeLocalPath(text, pane=null, cache=probeCache) {{
  const key = (pane ? 'R:' : 'A:') + text;
  if (cache.has(key)) return cache.get(key);
  const promise = fetch('http://127.0.0.1:{port}/probe', {{
    method: 'POST',
    headers: {{'Content-Type': 'application/json'}},
    body: JSON.stringify({{text, pane: Boolean(pane)}}),
  }}).then(r => r.json());
  cache.set(key, promise);
  return promise;
}}
{_pane_link_script()}
(async () => {{
  const perRow = {{}};
  for (let y = 1; y <= rows.length; y++) {{
    const replies = await Promise.all(term.providers.map(p => new Promise(r => p.provideLinks(y, r))));
    const used = new Set();
    const kept = [];
    for (const list of replies) {{
      for (const link of (list || [])) {{
        const s = link.range.start.y < y ? 1 : link.range.start.x;
        const e = link.range.end.y > y ? cols : link.range.end.x;
        let overlap = false;
        for (let c = s; c <= e; c++) if (used.has(c)) {{ overlap = true; break; }}
        if (overlap) continue;
        for (let c = s; c <= e; c++) used.add(c);
        kept.push(link);
      }}
    }}
    const rowRes = [];
    for (const link of kept) {{
      opened.length = 0;
      await link.activate({{preventDefault(){{}}}});
      rowRes.push({{text: link.text, range: link.range, path: opened[0]?.path, literal: opened[0]?.literal}});
    }}
    perRow[y] = rowRes;
  }}
  console.log(JSON.stringify(perRow));
}})();
"""
        done = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=20, check=True)
        return {int(k): v for k, v in json.loads(done.stdout).items()}
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.skipif(NODE is None, reason="no node")
def test_soft_wrapped_paths_open_from_every_row_including_narrow_47_cols_and_cjk(tmp_path):
    ascii_file = tmp_path / "very-long-directory-name" / "sub-directory" / "report-2026.md"
    ascii_file.parent.mkdir(parents=True)
    ascii_file.write_text("x")
    rel_file = tmp_path / "bridge" / "tests" / "very_long_sub" / "test_wrapped_case.py"
    rel_file.parent.mkdir(parents=True)
    rel_file.write_text("x")
    jp_file = tmp_path / "My Projects" / "日本語フォルダ" / "記録 (1).md"
    jp_file.parent.mkdir(parents=True)
    jp_file.write_text("x")

    # 3-row soft-wrap (47-col phone width)
    p = str(ascii_file)
    res3 = _wrapped_links([(p[:25], False), (p[25:50], True), (p[50:], True)], cols=47, cwd=tmp_path)
    for row in (1, 2, 3):
        assert len(res3[row]) == 1
        assert res3[row][0]["path"] == p
        assert res3[row][0]["range"] == {"start": {"x": 1, "y": 1}, "end": {"x": len(p[50:]), "y": 3}}

    # Soft-wrapped relative path (47 cols)
    rel = "bridge/tests/very_long_sub/test_wrapped_case.py"
    res_rel = _wrapped_links([(rel[:28], False), (rel[28:], True)], cols=47, cwd=tmp_path)
    for row in (1, 2):
        assert len(res_rel[row]) == 1
        assert res_rel[row][0]["path"] == str(rel_file)
        assert res_rel[row][0]["literal"] is True
        assert res_rel[row][0]["range"] == {"start": {"x": 1, "y": 1}, "end": {"x": len(rel[28:]), "y": 2}}

    # Soft-wrapped path with spaces + Japanese + trailing prose (47 cols)
    jp = str(jp_file)
    mid = jp.index("日本語") + 2
    res_jp = _wrapped_links([(jp[:mid], False), (jp[mid:] + " はうまくいった", True)], cols=47, cwd=tmp_path)
    # Row 1 covers both the pre-space prefix and the post-space continuation; every link opens the full file.
    assert [link["path"] for link in res_jp[1]] == [jp, jp]
    assert len(res_jp[2]) == 1 and res_jp[2][0]["path"] == jp and res_jp[2][0]["literal"] is True
    assert res_jp[2][0]["range"]["start"] == {"x": 1, "y": 1}
    assert res_jp[2][0]["range"]["end"] == {"x": wcswidth(jp[mid:]), "y": 2}

    # Soft-wrapped quoted path with spaces
    quoted = f'"{jp}"'
    res_q = _wrapped_links([(quoted[:mid + 1], False), (quoted[mid + 1:], True)], cols=47, cwd=tmp_path)
    for row in (1, 2):
        assert len(res_q[row]) == 1 and res_q[row][0]["path"] == jp


@pytest.mark.skipif(NODE is None, reason="no node")
def test_soft_wrap_preserves_real_space_at_wrap_edge_and_strips_cjk_padding(tmp_path):
    # Space lands right at the last column before soft-wrap (47-col boundary).
    spaced = tmp_path / "My Projects" / "report.md"
    spaced.parent.mkdir(parents=True)
    spaced.write_text("x")
    sp_str = str(spaced)
    sp = sp_str.index(" ")
    row1, row2 = sp_str[:sp + 1], sp_str[sp + 1:]
    res_sp = _wrapped_links([(row1, False), (row2, True)], cols=len(row1), cwd=tmp_path)
    assert [l["path"] for l in res_sp[1]] == [sp_str, sp_str]
    assert len(res_sp[2]) == 1 and res_sp[2][0]["path"] == sp_str and res_sp[2][0]["literal"] is True

    # Empty cell at the right edge (wide CJK char wrap padding) is stripped so no bogus space is inserted.
    cjk = tmp_path / "notes" / "日本語レポート.md"
    cjk.parent.mkdir(parents=True)
    cjk.write_text("x")
    cjk_str = str(cjk)
    cut = cjk_str.index("日本語")
    res_pad = _wrapped_links([(cjk_str[:cut], False), (cjk_str[cut:], True)],
                             cols=len(cjk_str[:cut]) + 1, cwd=tmp_path, pad_empty_right={0})
    for row in (1, 2):
        assert len(res_pad[row]) == 1 and res_pad[row][0]["path"] == cjk_str


@pytest.mark.skipif(NODE is None, reason="no node")
def test_hard_breaks_are_not_joined_and_wrapped_urls_are_untouched(tmp_path):
    (tmp_path / "a").write_text("a")
    (tmp_path / "ab").write_text("ab")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_a.py").write_text("a")
    (tmp_path / "one.md").write_text("1")
    (tmp_path / "two.md").write_text("2")

    # Hard newline never joins /a with "  b is broken" into /ab.
    res_a = _wrapped_links([(f"Modified {tmp_path}/a", False), ("  b is broken", False)], cols=80, cwd=tmp_path)
    assert len(res_a[1]) == 1 and res_a[1][0]["path"] == str(tmp_path / "a")
    assert res_a[2] == []

    # Narrow 47-col directory header + indented child filename never opens the child when clicking the directory.
    dir_line = f"{tmp_path}/tests/"
    res_dir = _wrapped_links([(dir_line, False), ("  test_a.py", False)], cols=47, cwd=tmp_path)
    assert len(res_dir[1]) == 1 and res_dir[1][0]["path"] == dir_line
    assert res_dir[2] == []

    # Two separate paths stay separate.
    res_list = _wrapped_links([(f"  {tmp_path}/one.md", False), (f"  {tmp_path}/two.md", False)], cols=80, cwd=tmp_path)
    assert [l["path"] for l in res_list[1]] == [str(tmp_path / "one.md")]
    assert [l["path"] for l in res_list[2]] == [str(tmp_path / "two.md")]

    # Soft-wrapped URL is left to WebLinksAddon; path providers emit nothing on either row.
    res_url = _wrapped_links([("https://example.com/very/long/path/to/", False), ("sub/page.html", True)], cols=47, cwd=tmp_path)
    assert res_url == {1: [], 2: []}
