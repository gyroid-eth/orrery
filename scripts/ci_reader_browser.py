"""Run the required browser tests from bridge/ and verify their JUnit evidence."""

from collections import Counter
from pathlib import Path
import subprocess
import sys
from xml.etree import ElementTree


TEST_IDS = (
    "tests/test_spawn_model_first.py::test_browser_icon_selects_modes_without_adding_a_layout_control[chrome]",
    "tests/test_spawn_model_first.py::test_browser_icon_selects_modes_without_adding_a_layout_control[brave]",
    "tests/test_spawn_model_first.py::test_browser_icon_selects_modes_without_adding_a_layout_control[edge]",
    "tests/test_spawn_model_first.py::test_browser_icon_selects_modes_without_adding_a_layout_control[empty]",
    "tests/test_reader_restore_bottom.py::test_bottom_wins_over_a_restore_scheduled_just_before_it",
    "tests/test_reader_restore_bottom.py::test_partial_move_during_the_same_window_is_reported",
    "tests/test_reader_restore_bottom.py::test_partial_move_after_old_wheel_survives_rescheduled_restore",
    "tests/test_reader_terminal_fit.py::test_close_full_reader_preserves_terminal_scroll_after_live_output[follow-new-outer-scroll-after-close]",
    "tests/test_reader_terminal_fit.py::test_close_full_reader_preserves_terminal_scroll_after_live_output[follow-new-snapshot-after-close]",
    "tests/test_reader_terminal_fit.py::test_close_full_reader_preserves_terminal_scroll_after_live_output[follow-snapshot-pending-at-close]",
    "tests/test_prompt_composer.py::test_an_unconfirmed_send_is_marked_and_cannot_go_out_twice",
    "tests/test_prompt_composer.py::test_a_refused_send_keeps_the_plain_draft_without_a_mark",
    "tests/test_prompt_composer.py::test_a_recipient_pin_survives_the_draft_and_refuses_a_reused_name",
    "tests/test_prompt_composer.py::test_session_and_account_commands_require_confirmation",
    "tests/test_reader_approval_browser.py::test_numbered_choice_dialog_opens_with_buttons_and_answers",
    "tests/test_reader_approval_browser.py::test_stale_reader_command_cannot_confirm_the_replacement[codex]",
    "tests/test_reader_approval_focus.py::test_a_redraw_keeps_the_picked_choice[after-click-without-focus]",
    "tests/test_roster_bulk_reboot.py::test_cancel_and_disabled_permissions_send_no_actions",
    "tests/test_roster_bulk_reboot.py::test_permission_restart_checks_current_conversation_before_exit",
    "tests/test_roster_bulk_reboot.py::test_permission_restarts_only_after_the_same_conversation_is_stopped",
    "tests/test_reader_pane_ownership.py::test_reader_does_not_fallback_to_another_agent[terminal-less]",
    "tests/test_reader_pane_ownership.py::test_reader_does_not_fallback_to_another_agent[pending-stage]",
    "tests/test_conversation_load_earlier_batch.py::test_a_conversation_switched_mid_click_reads_no_further_and_shows_nothing_old",
    "tests/test_reader_mail_card.py::test_preview_with_message_id_fetches_the_full_body_once",
    "tests/test_reader_mail_card.py::test_mismatched_mail_body_stays_a_preview",
    "tests/test_peer_mail_view.py::test_browser_real_local_mail_isolation_and_cross_tab_filter_menu_cleanup",
    "tests/test_conversation_reply_motion.py::test_older_pages_reconnect_and_reader_visibility_do_not_replay_replies",
    "tests/test_planetarium_network.py::test_an_unanswered_dashboard_says_so_and_the_next_open_retries",
    "tests/test_planetarium_network.py::test_focus_and_planetarium_expand_the_same_graph[telemetry-Planetarium-window.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}))]",
    "tests/test_planetarium_network.py::test_closing_pauses_and_reopening_resumes_the_same_document[dashboard_page]",
    "tests/test_mail_feed_avatar.py::test_old_mail_preferences_migrate_once_across_reloads",
    "tests/test_settings_rail.py::test_alt_arrow_reorders_saves_focuses_and_survives_a_reload",
    "tests/test_spawn_machine.py::test_machine_choice_uses_the_remote_catalog_and_opens_the_agent",
    "tests/test_spawn_draft.py::test_two_launches_can_be_pending_and_recover_their_own_drafts",
    "tests/test_split_reattach.py::test_old_output_new_reset_then_closed_cannot_remove_a_different_incarnation[old-True]",
    "tests/test_conversation_held_poll_hidden.py::test_becoming_hidden_ends_a_held_poll",
    "tests/test_conversation_reference_receipt.py::test_quoted_send_matches_a_record_whose_reference_carries_the_turn_time[antigravity-cursor]",
    "tests/test_conversation_reference_receipt.py::test_a_truncated_quote_reply_cannot_choose_between_two_pending_sends",
    "tests/test_mail_delivery_path_browser.py::test_direct_mail_uses_the_drawn_path_instead_of_the_parent_links",
    "tests/test_mail_delivery_path_browser.py::test_mail_follows_the_same_lineage_curve_in_both_surfaces[False]",
    "tests/test_mail_delivery_path_browser.py::test_mail_follows_the_same_lineage_curve_in_both_surfaces[True]",
    "tests/test_mail_delivery_path_browser.py::test_mail_without_a_drawn_path_still_shows_the_arrival[False]",
    "tests/test_mail_delivery_path_browser.py::test_mail_without_a_drawn_path_still_shows_the_arrival[True]",
    "tests/test_mail_delivery_path_browser.py::test_network_comet_tracks_a_clipped_and_offset_path_after_zoom",
)


def verify_report(path: Path) -> None:
    expected = Counter(
        (filename.removesuffix(".py").replace("/", "."), name)
        for filename, name in (node_id.split("::", 1) for node_id in TEST_IDS)
    )
    cases = list(ElementTree.parse(path).iter("testcase"))
    recorded = Counter((case.get("classname", ""), case.get("name", "")) for case in cases)
    if recorded != expected:
        raise ValueError(
            f"Required browser test IDs differ: missing {list((expected - recorded).elements())!r}, "
            f"unexpected {list((recorded - expected).elements())!r}"
        )
    for case in cases:
        for outcome in ("skipped", "failure", "error"):
            if case.find(outcome) is not None:
                raise ValueError(f"{case.attrib['classname']}::{case.attrib['name']} reported {outcome}")


if __name__ == "__main__":
    report = Path(sys.argv[1])
    result = subprocess.run([
        sys.executable, "-m", "pytest", "-q", "-rs", f"--junitxml={report}",
        *TEST_IDS,
    ], check=False)
    if result.returncode:
        raise SystemExit(result.returncode)
    try:
        verify_report(report)
    except (OSError, ValueError, ElementTree.ParseError) as error:
        raise SystemExit(f"Required browser report rejected: {error}") from error
