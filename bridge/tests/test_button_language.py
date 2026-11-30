"""The shared button/icon language and the two Reader rows that use it.

The icon bundle is generated from pinned packages; these checks keep every
logical name in all three families, and keep the Reader region on the shared
component instead of drifting back to one-off boxes and text glyphs.
"""
import json
import re
from pathlib import Path

import pytest

BRIDGE = Path(__file__).resolve().parents[1]
ICONS = (BRIDGE / 'icons.js').read_text()
COCKPIT = (BRIDGE / 'cockpit.html').read_text()
BUTTON_CSS = (BRIDGE / 'button_language.css').read_text()


def logical_names():
    match = re.search(r'var NAMES=(\[[^\]]*\])', ICONS)
    assert match, 'icons.js must declare its logical names'
    return json.loads(match.group(1))


def symbols():
    return dict(re.findall(r'<symbol id="([^"]+)" viewBox="([^"]+)">', ICONS))


def test_icon_bundle_has_every_viewbox_and_every_family():
    found = symbols()
    assert len(found) == len(re.findall(r'<symbol ', ICONS)), 'every symbol needs an id and a viewBox'
    assert len(found) == len(set(found)), 'symbol ids must be unique'
    for name, viewbox in found.items():
        assert name.startswith(('ico-a-', 'ico-b-', 'ico-c-')), name
        assert viewbox in ('0 0 24 24', '0 0 256 256'), (name, viewbox)
    for name in logical_names():
        assert f'ico-a-{name}' in found
        assert f'ico-b-{name}' in found
        assert f'ico-b-{name}-duotone' in found
        assert f'ico-c-{name}' in found
        assert f'ico-c-{name}-regular' in found


def test_custom_orrery_glyphs_have_both_families():
    assert {'planetarium', 'network', 'timeline'} <= set(logical_names())
    found = symbols()
    for name in ('planetarium', 'network', 'timeline'):
        assert found[f'ico-a-{name}'] == '0 0 24 24'
        assert found[f'ico-b-{name}'] == '0 0 256 256'


def reader_region():
    start = COCKPIT.index('<span class="oc-tray oc-tray--m" id="readerHeaderTray"')
    end = COCKPIT.index('</span>', start)
    return COCKPIT[start:end + len('</span>')]


def buttons(markup):
    result = []
    for match in re.finditer(r'<button\b([^>]*)>(.*?)</button>', markup, re.S):
        attrs, inner = match.groups()
        result.append((dict(re.findall(r'([a-z-]+)="([^"]*)"', attrs)), inner))
    return result


def test_reader_header_is_the_shared_component_without_text_glyphs():
    region = reader_region()
    assert 'data-tray-select="independent"' in region
    assert 'data-tray-select="single"' not in region
    rows = buttons(region)
    assert {attrs.get('id') for attrs, _ in rows} == {'conversationToggle', 'panePopout', 'paneReturn'}
    found = set(symbols())
    for attrs, inner in rows:
        classes = set(attrs.get('class', '').split())
        assert {'oc-btn', 'oc-btn--standard', 'oc-btn--m'} <= classes, attrs
        assert attrs.get('title') and attrs.get('aria-label'), attrs
        assert not re.sub(r'<[^>]+>', '', inner).strip(), 'icon-only keys must not carry text'
        assert not re.search(r'[−+×↗]', attrs.get('title', '') + attrs.get('aria-label', ''))
        hrefs = re.findall(r'<use\b[^>]*href="#([^"]+)"', inner)
        assert len(hrefs) == 5, (attrs.get('id'), hrefs)
        assert set(hrefs) <= found
        assert {h.split('-')[1] for h in hrefs} == {'a', 'b', 'c'}


def test_latest_is_the_same_component_as_the_other_reader_keys():
    view = (BRIDGE / 'conversation_view.js').read_text()
    assert 'oc-btn oc-btn--standard oc-btn--m conversation-latest' in view
    assert "root.OrreryIcons?.markup('latest')" in view
    # The old pane-control box must not come back on this key.
    assert 'cockpit-control pane-icon conversation-latest' not in view
    assert '\n.conversation-bottom .conversation-latest{background' not in (BRIDGE / 'conversation_view.css').read_text()


def test_preview_actions_use_the_bundle_and_a_tray():
    preview = (BRIDGE / 'conversation_preview.js').read_text()
    assert "const ICON_NAMES={reply:'reply',back:'back',source:'code',fullscreen:'fullscreen',reveal:'folder',close:'close'}" in preview
    assert "oc-btn oc-btn--standard oc-btn--m conversation-preview-icon" in preview
    assert "const actions=create('div','oc-tray oc-tray--m')" in preview
    assert "root.OrreryButtonLanguage?.mountTray?.(actions)" in preview
    # No component button keeps the old hand-drawn 16px glyph sizing.
    view_css = (BRIDGE / 'conversation_view.css').read_text()
    assert '.conversation-preview-head .conversation-preview-icon{flex:none;width:30px' not in view_css


def test_three_styles_and_reduced_motion_are_css_only():
    for style in 'abc':
        assert f':root[data-button-style="{style}"]' in BUTTON_CSS
    assert '@media (prefers-reduced-motion: reduce)' in BUTTON_CSS
    assert 'transition:none!important' in BUTTON_CSS
    assert 'aria-pressed="true"' in BUTTON_CSS
    assert '--oc-r-s:999px' in BUTTON_CSS  # C is the full-circle family
    assert 'stroke-width:1.65' in BUTTON_CSS  # A is the Lucide outline family
    # The sliding marker is opt-in for single-choice trays, not every tray.
    assert '.oc-tray[data-tray-select="single"] > .oc-tray__marker' in BUTTON_CSS
    # A keeps its quiet tray flat in light mode, and its selected key washed.
    assert ':root[data-color-theme="light"][data-button-style="a"] .oc-btn--standard' not in BUTTON_CSS
    assert ':root[data-button-style="a"] .oc-tray > .oc-btn[aria-pressed="true"]' in BUTTON_CSS


def test_settings_offer_three_styles_and_default_to_b():
    match = re.search(r'<select[^>]*id="buttonStylePreference"[^>]*>(.*?)</select>', COCKPIT, re.S)
    assert match
    options = re.findall(r'<option value="([abc])"([^>]*)>([^<]+)</option>', match.group(1))
    assert [value for value, _, _ in options] == ['a', 'b', 'c']
    assert 'selected' in options[1][1]
    assert [text.strip() for _, _, text in options] == [
        'Quiet Precision (A)', 'Tactile Instrument (B)', 'Soft Editorial (C)']
    assert 'id="buttonStyleStatus"' in COCKPIT
    assert '·' not in match.group(1)
    assert '·' not in re.search(r'<span class="settings-help" id="buttonStyleStatus">([^<]*)</span>', COCKPIT).group(1)
    # A page with no stored choice is B before any script runs.
    assert '<html lang="en" data-button-style="b">' in COCKPIT


def test_style_choice_is_saved_through_the_existing_preferences():
    script = (BRIDGE / 'button_language.js').read_text()
    assert "STORAGE_KEY='oc-button-style'" in script
    assert 'localStorage.setItem(STORAGE_KEY,style)' in script
    assert "if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',bindControl" in script
    assert 'button-' in (BRIDGE / 'prefs_sync.js').read_text()
    assert 'button-' in (BRIDGE / 'orrery_backend.py').read_text()


def test_reader_fold_rows_and_prompt_stop_keep_their_sizes():
    view = (BRIDGE / 'conversation_view.js').read_text()
    css = (BRIDGE / 'conversation_view.css').read_text()
    assert "conversation-tool-arrow" in view and "chevron-right" in view
    assert ".conversation-tool-arrow .oc-icon{display:block;width:12px;height:12px}" in css
    cockpit = (BRIDGE / 'cockpit.html').read_text()
    assert '.prompt-send-icon{display:grid' in cockpit
    assert '.prompt-send-icon .oc-icon{display:block;width:17px;height:17px}' in cockpit


def test_fold_count_and_reboot_label_survive_the_component_pass():
    cockpit = (BRIDGE / 'cockpit.html').read_text()
    assert 'class="roster-fold-count"' in cockpit
    assert "setText(button.querySelector('.roster-fold-count')" in cockpit
    assert 'id="rosterBulkRebootLabel"' in cockpit
    script = (BRIDGE / 'button_language.js').read_text()
    assert 'button.childElementCount' in script
    assert 'insertBefore(template.content,button.firstChild)' in script


def test_unmigrated_operations_are_components_and_mail_filter_stays_colored():
    cockpit = (BRIDGE / 'cockpit.html').read_text()
    for element_id in ('sendGuardFix', 'sendGuardRaw', 'sendGuardCancel',
                       'promptUnconfirmedAgain', 'promptUnconfirmedDismiss',
                       'claimToggle', 'ghosttyAction'):
        match = re.search(r'<button[^>]*id="' + element_id + r'"[^>]*>', cockpit)
        assert match and 'oc-btn' in match.group(0), element_id
    assert '.mail-head .oc-btn[data-filtered]' in (BRIDGE / 'mail_view.css').read_text()
    assert 'conversation-submission-more' in (BRIDGE / 'conversation_view.js').read_text()


def test_center_pane_header_uses_the_common_pane_inset():
    cockpit = (BRIDGE / 'cockpit.html').read_text()
    conversation = (BRIDGE / 'conversation_view.css').read_text()
    assert '.scr-head{display:flex;align-items:center;gap:8px;height:40px;padding:5px var(--oc-pane-pad)' in cockpit
    assert '.screen.conversation-full .scr-head' not in conversation


def test_mini_graph_has_one_four_key_tray_and_an_expand_icon():
    view = (BRIDGE / 'orrery_view.js').read_text()
    icons = (BRIDGE / 'icons.js').read_text()
    assert 'class="mini-graph-tools oc-tray oc-tray--s"' in view
    assert 'mini-graph-zoom-button' in view
    assert 'data-icon="settings"' in view and 'data-icon="expand"' in view
    assert 'addExpandAffordance(miniExpand' not in view
    assert '"collapse"' in icons
    assert 'ico-b-collapse' in icons


def test_mini_graph_tools_share_the_right_pane_inset():
    css = (BRIDGE / 'orrery_view.css').read_text()
    assert '.mini-graph .mini-graph-tools{position:absolute;top:0;right:var(--oc-pane-pad)' in css
    assert '.mini-graph.is-expanded{position:absolute;top:var(--head-h)' in css
    assert '.mini-graph.is-expanded .mini-graph-tools{top:var(--oc-pane-pad);right:var(--oc-pane-pad)}' in css


def test_auto_keys_centre_their_label():
    assert '.oc-btn--auto{display:inline-flex;align-items:center;justify-content:center;' in BUTTON_CSS


def test_expanded_mini_graph_is_in_pane_and_jump_closes_it():
    view = (BRIDGE / 'orrery_view.js').read_text()
    css = (BRIDGE / 'orrery_view.css').read_text()
    assert 'document.body.append(miniViewport)' not in view
    assert 'mini-graph-backdrop' not in view and 'mini-graph-backdrop' not in css
    assert 'if(miniExpanded)setMiniExpanded(false,{focus:false});\n  OC.jumpToAgent' in view
    assert '.mini-graph.is-expanded{position:absolute;top:var(--head-h)' in css
    assert '.mail:has(.mini-graph.is-expanded) #mail{display:none}' in css
