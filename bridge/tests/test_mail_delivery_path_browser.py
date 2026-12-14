"""Compare Mail's comet head to the visible path in an isolated Cockpit."""

import json

import pytest

from test_mini_orrery_selection import mini_browser, tour_browser


FLIGHT_HELPERS = """
const queuedFrames = [];
const queuedMail = [];
const requestFrame = window.requestAnimationFrame;
window.requestAnimationFrame = callback => {
  if (callback.name === 'drainComets') {
    queuedMail.push(callback);
    return 0;
  }
  if (callback.name !== 'animateFlight') return requestFrame(callback);
  queuedFrames.push(callback);
  return 0;
};
const frame = now => queuedFrames.splice(0).forEach(callback => callback(now));
const fire = (sender, recipient, beforeFlight) => {
  document.dispatchEvent(new CustomEvent('oc:mail', {detail: {messages: [
    {sender, recipient, ts: Date.now(), subject: 'Fixture delivery'},
  ]}}));
  beforeFlight?.();
  queuedMail.splice(0).forEach(callback => callback());
  frame(10000);
};
const paintRoster = agents => {
  currentAgents = agents;
  document.dispatchEvent(new CustomEvent('oc:agents', {detail: {agents}}));
};
const agent = (name, parent) => ({
  name, category: 'agent', running: true, act_state: 'work',
  parent_state: parent ? 'child' : 'top', parent_agent: parent,
});
const centers = (svg, path, fraction) => {
  const head = svg.querySelector('.orrery-comet');
  if (!head || !path) throw new Error('The comet head and the displayed path are required');
  const point = path.getPointAtLength(path.getTotalLength() * fraction);
  const want = new DOMPoint(point.x, point.y).matrixTransform(path.getScreenCTM());
  const got = new DOMPoint().matrixTransform(head.getScreenCTM());
  return Math.hypot(want.x - got.x, want.y - got.y);
};
"""


@pytest.mark.parametrize("remove_marker", [False, True])
def test_mini_lineage_comet_tracks_the_parent_curve_without_mail_lines(mini_browser, remove_marker):
    client, evaluate = mini_browser
    client.call("Emulation.setEmulatedMedia", features=[
        {"name": "prefers-reduced-motion", "value": "no-preference"}])
    result = evaluate("""(() => {
      HELPERS
      OC.lineageParent.clear();
      paintRoster([agent('Pilot'), agent('Helper', 'Pilot'), agent('Watcher', 'Pilot')]);
      const svg = document.querySelector('#orrery');
      const path = () => svg.querySelector('.lineage-edge[data-child="Helper"]');
      fire('Pilot', 'Helper', () => {
        if (REMOVE_MARKER) svg.removeAttribute('data-lineage');
      });
      frame(10425);
      const quarter = centers(svg, path(), .0625);
      frame(10850);
      return {quarter, half: centers(svg, path(), .5),
        mailLines: svg.querySelectorAll('.orrery-mail-edge-core').length,
        expanded: OrreryRail.planetariumOpen()};
    })()""".replace("HELPERS", FLIGHT_HELPERS).replace("REMOVE_MARKER", json.dumps(remove_marker)))
    assert result["quarter"] == pytest.approx(0, abs=0.75)
    assert result["half"] == pytest.approx(0, abs=0.75)
    assert result["mailLines"] == 0
    assert not result["expanded"]


@pytest.mark.parametrize("reverse", [False, True])
def test_mail_follows_the_same_lineage_curve_in_both_surfaces(mini_browser, reverse):
    _assert_mail_follows_lineage_path(mini_browser, reverse, "curved", "C")


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("shape,command", [("orthogonal", "L"), ("rounded", "Q")])
def test_mail_follows_custom_lineage_shape_in_both_surfaces(mini_browser, reverse, shape, command):
    _assert_mail_follows_lineage_path(mini_browser, reverse, shape, command)


def _assert_mail_follows_lineage_path(mini_browser, reverse, shape, command):
    client, evaluate = mini_browser
    client.call("Emulation.setEmulatedMedia", features=[
        {"name": "prefers-reduced-motion", "value": "no-preference"}])
    result = evaluate("""(() => {
      HELPERS
      OC.lineageParent.clear();
      const shape=document.getElementById('miniLineageShape');
      shape.value=SHAPE;
      shape.dispatchEvent(new Event('change',{bubbles:true}));
      const parent = agent('Pilot'), child = agent('Helper', 'Pilot');
      paintRoster([parent, child, agent('Watcher', 'Pilot')]);
      OrreryRail.openPlanetarium();
      const toggle = document.querySelector('.lineage-mail-toggle');
      if (toggle.getAttribute('aria-pressed') !== 'true') toggle.click();
      const surfaces = [document.querySelector('#orrery'), document.querySelector('.planetarium-svg')];
      const line = svg => svg.querySelector('.lineage-edge[data-child="Helper"]');
      const before = surfaces.map(svg => line(svg).getAttribute('d'));
      fire(REVERSE ? 'Helper' : 'Pilot', REVERSE ? 'Pilot' : 'Helper');
      frame(10425);
      const quarter = surfaces.map(svg => centers(svg, line(svg), REVERSE ? .9375 : .0625));
      paintRoster([parent, child, agent('Ahead', 'Pilot'), agent('Before', 'Pilot'), agent('Watcher', 'Pilot')]);
      const after = surfaces.map(svg => line(svg).getAttribute('d'));
      frame(10850);
      const mail = surfaces[1].querySelector('.lineage-mail-layer .orrery-mail-edge-core');
      const hit = mail.parentElement.querySelector('.orrery-mail-edge-hit');
      return {
        moved: before.map((path, index) => path !== after[index]),
        paths: after, quarter, half: surfaces.map(svg => centers(svg, line(svg), .5)),
        mailPaths: [mail.getAttribute('d'), hit.getAttribute('d')],
        mailHalf: centers(surfaces[1], mail, .5),
        flights: surfaces.map(svg => svg.querySelectorAll('.orrery-comet-flight').length),
      };
    })()""".replace("HELPERS", FLIGHT_HELPERS).replace("REVERSE", json.dumps(reverse)).replace("SHAPE", json.dumps(shape)))
    assert result["moved"] == [True, True]
    assert all(command in path for path in result["paths"])
    assert result["flights"] == [1, 1]
    assert result["quarter"] == pytest.approx([0, 0], abs=0.75)
    assert result["half"] == pytest.approx([0, 0], abs=0.75)
    assert result["mailPaths"] == [result["paths"][1]] * 2
    assert result["mailHalf"] == pytest.approx(0, abs=0.75)


def test_direct_mail_uses_the_drawn_path_instead_of_the_parent_links(mini_browser):
    client, evaluate = mini_browser
    client.call("Emulation.setEmulatedMedia", features=[
        {"name": "prefers-reduced-motion", "value": "no-preference"}])
    result = evaluate("""(() => {
      HELPERS
      OC.lineageParent.clear();
      paintRoster([agent('Pilot'), agent('Helper', 'Pilot'), agent('Watcher', 'Pilot')]);
      OrreryRail.openPlanetarium();
      const toggle = document.querySelector('.lineage-mail-toggle');
      if (toggle.getAttribute('aria-pressed') !== 'true') toggle.click();
      fire('Helper', 'Watcher');
      const svg = document.querySelector('.planetarium-svg');
      const paths = [...svg.querySelectorAll('.lineage-mail-layer .orrery-mail-edge-core')];
      const edge = paths.find(path => path.dataset.a === 'Helper' && path.dataset.b === 'Watcher');
      frame(10425);
      return {
        directPairs: paths.map(path => [path.dataset.a, path.dataset.b]),
        parentCount: svg.querySelectorAll('.lineage-edge').length,
        curve: edge.getAttribute('d'),
        offset: centers(svg, edge, .0625),
      };
    })()""".replace("HELPERS", FLIGHT_HELPERS))
    assert result["directPairs"] == [["Helper", "Watcher"]]
    assert result["parentCount"] == 2
    assert "Q" in result["curve"]
    assert result["offset"] == pytest.approx(0, abs=0.75)


def test_network_comet_tracks_a_clipped_and_offset_path_after_zoom(mini_browser):
    client, evaluate = mini_browser
    client.call("Emulation.setEmulatedMedia", features=[
        {"name": "prefers-reduced-motion", "value": "no-preference"}])
    result = evaluate("""(() => {
      HELPERS
      OC.lineageParent.clear();
      setMiniViewMode('hierarchy');
      paintRoster([agent('AlphaRoot'), agent('Middle', 'AlphaRoot'), agent('ZuluLeaf', 'Middle')]);
      fire('AlphaRoot', 'ZuluLeaf');
      const svg = document.querySelector('#orrery');
      const edge = svg.querySelector('.orrery-comm-edge[data-a="AlphaRoot"][data-b="ZuluLeaf"]');
      const before = svg.getScreenCTM().a;
      OrreryRail.zoomMiniIn();
      const after = svg.getScreenCTM().a;
      frame(10425);
      const error = centers(svg, edge, .0625);
      const fragments = edge.getAttribute('d').split('M ').length - 1;
      const root = svg.querySelector('[data-agent="AlphaRoot"] .orrery-hit');
      const offset = edge.getPointAtLength(0).x - root.cx.baseVal.value;
      edge.setAttribute('d', '');
      frame(10850);
      const continued = svg.querySelectorAll('.orrery-comet-flight').length;
      frame(11700);
      return {error, fragments, offset, zoomed: after > before,
        continued, received: Boolean(document.querySelector('[data-arrival-for="ZuluLeaf"]')),
        flights: svg.querySelectorAll('.orrery-comet-flight').length};
    })()""".replace("HELPERS", FLIGHT_HELPERS))
    assert result["fragments"] == 2
    assert abs(result["offset"]) == pytest.approx(8, abs=0.01)
    assert result["zoomed"]
    assert result["error"] == pytest.approx(0, abs=0.75)
    assert result["continued"] == 1
    assert result["received"]
    assert result["flights"] == 0


@pytest.mark.parametrize("reduced", [False, True])
def test_mail_without_a_drawn_path_still_shows_the_arrival(mini_browser, reduced):
    client, evaluate = mini_browser
    client.call("Emulation.setEmulatedMedia", features=[{
        "name": "prefers-reduced-motion", "value": "reduce" if reduced else "no-preference"}])
    result = evaluate("""(() => {
      HELPERS
      OC.lineageParent.clear();
      paintRoster([agent('Pilot'), agent('Helper', 'Pilot'), agent('Watcher', 'Pilot')]);
      const svg = document.querySelector('#orrery');
      fire(SENDER, 'Watcher');
      const flight = () => svg.querySelector('.orrery-comet-flight');
      frame(10425);
      const first = flight()?.getAttribute('transform');
      frame(10850);
      const moved = Boolean(first && flight() && first !== flight().getAttribute('transform'));
      const arrival = () => document.querySelector('[data-arrival-for="Watcher"]')?.textContent || null;
      const earlySubject = arrival();
      frame(11700);
      return {
        moved, earlySubject,
        wires: svg.querySelectorAll('.lineage-mail-layer path').length,
        subject: arrival(),
      };
    })()""".replace("HELPERS", FLIGHT_HELPERS)
        .replace("SENDER", json.dumps("Pilot" if reduced else "Helper")))
    assert result == {"moved": not reduced, "wires": 0, "subject": "Fixture delivery",
                      "earlySubject": "Fixture delivery" if reduced else None}
