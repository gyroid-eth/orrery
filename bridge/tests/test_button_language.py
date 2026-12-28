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
    # The floating key keeps the panel backdrop it has always had; this is a
    # legibility surface, not a second button style.
    assert ('\n.conversation-bottom .conversation-latest{background:var(--panel)}'
            in (BRIDGE / 'conversation_view.css').read_text())


def test_preview_actions_use_the_bundle_and_a_tray():
    preview = (BRIDGE / 'conversation_preview.js').read_text()
    assert "const ICON_NAMES={browser:'browser',network:'network',expand:'expand',reply:'reply',back:'back',source:'code',fullscreen:'fullscreen',reveal:'folder',close:'close',pin:'pin',edit:'edit'}" in preview
    assert "play.innerHTML=voice.speechIcon(value)" in preview
    assert "oc-btn oc-btn--standard oc-btn--m conversation-preview-icon" in preview
    assert "const actions=create('div','oc-tray oc-tray--m')" in preview
    assert 'mountTray' not in preview
    # No component button keeps the old hand-drawn 16px glyph sizing.
    view_css = (BRIDGE / 'conversation_view.css').read_text()
    assert '.conversation-preview-head .conversation-preview-icon{flex:none;width:30px' not in view_css


def test_the_one_shape_is_the_plain_css_and_needs_no_attribute():
    assert '[data-button-style' not in BUTTON_CSS
    assert 'data-button-style' not in COCKPIT
    assert '@media (prefers-reduced-motion: reduce)' in BUTTON_CSS
    assert 'transition:none!important' in BUTTON_CSS
    assert 'aria-pressed="true"' in BUTTON_CSS
    assert '--oc-r-m:8px' in BUTTON_CSS
    assert 'stroke-width:1.65' in BUTTON_CSS  # the Lucide outline family
    assert '--oc-r-s:999px' not in BUTTON_CSS
    # No sliding tray marker: independent keys paint their own selected look.
    assert '.oc-tray__marker' not in BUTTON_CSS
    assert '.oc-tray > .oc-btn[aria-pressed="true"]' in BUTTON_CSS


def test_settings_have_no_style_choice():
    # One shape ships, so there is nothing to choose and no status to show.
    assert 'buttonStylePreference' not in COCKPIT
    assert 'buttonStyleStatus' not in COCKPIT
    assert 'Button style' not in COCKPIT
    assert '<html lang="en">' in COCKPIT


def test_no_style_is_saved_or_synced():
    script = (BRIDGE / 'button_language.js').read_text()
    assert 'oc-button-style' not in script
    assert 'localStorage' not in script
    assert 'button-' not in (BRIDGE / 'prefs_sync.js').read_text()
    assert 'button-' not in (BRIDGE / 'orrery_backend.py').read_text()


def test_reader_fold_rows_and_prompt_stop_keep_their_sizes():
    view = (BRIDGE / 'conversation_view.js').read_text()
    css = (BRIDGE / 'conversation_view.css').read_text()
    assert "conversation-tool-arrow" in view and "chevron-right" in view
    assert ".conversation-tool-arrow .oc-icon{display:block;width:12px;height:12px}" in css
    cockpit = (BRIDGE / 'cockpit.html').read_text()
    assert '.prompt-send-icon{display:grid' in cockpit
    assert '.prompt-send-icon .oc-icon{display:block;width:17px;height:17px}' in cockpit


def test_prompt_send_options_use_a_circular_chevron_for_both_active_states():
    attrs, inner = next((attrs, inner) for attrs, inner in buttons(COCKPIT)
                        if attrs.get('id') == 'promptSendOptions')
    assert {'oc-btn', 'oc-btn--l'} <= set(attrs['class'].split())
    assert attrs['aria-label'] == 'Send options'
    assert attrs['aria-expanded'] == 'false'
    assert attrs['aria-controls'] == 'promptSendMenu'
    assert inner.strip() == '<span class="prompt-send-chevron" aria-hidden="true"></span>'

    def declarations(selector):
        return re.search(re.escape(selector) + r'\{([^}]*)\}', COCKPIT)[1]

    assert 'border-radius:50%' in declarations('#promptSendOptions')
    assert 'border-width:0 2px 2px 0' in declarations('.prompt-send-chevron')
    active = '#promptSendOptions:is([aria-expanded="true"],[data-current-turn])'
    assert 'border-color:var(--amber);color:var(--amber)' in declarations(active)
    assert 'rotate(-135deg)' in declarations(active + ' .prompt-send-chevron')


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
    assert 'conversation-submission-more' in (BRIDGE / 'conversation_view.js').read_text()


def test_center_pane_header_uses_the_common_pane_inset():
    cockpit = (BRIDGE / 'cockpit.html').read_text()
    conversation = (BRIDGE / 'conversation_view.css').read_text()
    assert '.scr-head{display:flex;align-items:center;gap:8px;height:40px;padding:5px var(--oc-pane-pad)' in cockpit
    assert '.screen.conversation-full .scr-head' not in conversation


def test_mini_graph_keys_live_in_the_goo_menu_not_a_tray():
    view = (BRIDGE / 'orrery_view.js').read_text()
    icons = (BRIDGE / 'icons.js').read_text()
    assert 'class="mini-graph-tools oc-tray oc-tray--s"' not in view
    assert 'miniGraphExpand' not in view
    assert 'mini-graph-zoom-button' not in view
    assert '"collapse"' in icons and 'ico-b-collapse' in icons
    assert 'window.OrreryRail={' in view
    assert 'toggleMiniExpand' in view and 'openMiniAppearance' in view


def test_goo_menu_owns_the_right_pane_inset_and_the_fan():
    css = (BRIDGE / 'goo_menu.css').read_text()
    assert '#gooWrap .goo-anchor' in css and 'width:34px;height:34px' in css
    assert '.col.mail:has(.goo-wrap.is-open)::after' in css
    assert '.mini-graph.is-expanded{position:absolute;top:var(--head-h)' in (BRIDGE / 'orrery_view.css').read_text()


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
