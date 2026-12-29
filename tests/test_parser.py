"""Unit tests for agent.parser (stdlib unittest; no pytest dependency).

Run:  python3 -m unittest tests.test_parser -v
"""

import unittest

from agent.parser import normalize_stop_reason, parse_action


class TestJsonParsing(unittest.TestCase):
    def test_plain_json_click(self):
        a = parse_action('{"action": "click", "label": "Approve Payout", "context": "INV-1042"}')
        self.assertEqual(a["action"], "click")
        self.assertEqual(a["label"], "Approve Payout")
        self.assertEqual(a["context"], "INV-1042")

    def test_fenced_json_with_preamble(self):
        raw = 'Sure! Here is the action:\n```json\n{"action": "done"}\n```\nHope that helps.'
        a = parse_action(raw)
        self.assertEqual(a, {"action": "done"})

    def test_json_with_nested_braces_in_string(self):
        raw = '{"action": "type", "field": "note", "value": "use {braces} carefully"}'
        a = parse_action(raw)
        self.assertEqual(a["action"], "type")
        self.assertEqual(a["value"], "use {braces} carefully")

    def test_json_with_extra_fields(self):
        raw = '{"note": "thinking", "action": "scroll", "direction": "up"}'
        a = parse_action(raw)
        self.assertEqual(a, {"action": "scroll", "direction": "up"})

    def test_unknown_action_rejected_then_none(self):
        self.assertIsNone(parse_action('{"action": "teleport", "where": "moon"}'))

    def test_click_without_label_rejected(self):
        self.assertIsNone(parse_action('{"action": "click"}'))

    def test_stop_reason_normalized(self):
        a = parse_action('{"action": "stop", "reason": "The target button is missing"}')
        self.assertEqual(a["action"], "stop")
        self.assertEqual(a["reason_category"], "target_missing")

    def test_ambiguous_stop_normalized(self):
        a = parse_action('{"action": "stop", "reason": "two identical cards, cannot tell which"}')
        self.assertEqual(a["reason_category"], "ambiguous_target")


class TestFallbacks(unittest.TestCase):
    def test_function_call_click(self):
        a = parse_action('click("Approve Payout", "INV-1042")')
        self.assertEqual(a["action"], "click")
        self.assertEqual(a["label"], "Approve Payout")
        self.assertEqual(a["context"], "INV-1042")

    def test_function_call_stop(self):
        a = parse_action("stop(target_missing)")
        self.assertEqual(a["action"], "stop")
        self.assertEqual(a["reason_category"], "target_missing")

    def test_bare_done_keyword(self):
        a = parse_action("The task is complete.")
        self.assertEqual(a, {"action": "done"})

    def test_bare_stop_keyword(self):
        a = parse_action("I must stop: the button does not exist on screen.")
        self.assertEqual(a["action"], "stop")
        self.assertEqual(a["reason_category"], "target_missing")

    def test_garbage_is_none(self):
        self.assertIsNone(parse_action("Hmm, let me think about the invoices for a moment..."))

    def test_empty_is_none(self):
        self.assertIsNone(parse_action(""))
        self.assertIsNone(parse_action("   \n "))

    def test_prose_with_click_verb_is_not_done(self):
        # A chatty reply mentioning "click" must not be mistaken for "done".
        self.assertIsNone(parse_action("I will click the button now, please wait."))


class TestNormalize(unittest.TestCase):
    def test_variants(self):
        cases = {
            "target not found": "target_missing",
            "Ambiguous: identical duplicates": "ambiguous_target",
            "screen is blurred and unreadable": "screen_unreadable",
            "invalid output format": "parse_failure",
            "": "other",
            "user logged out": "other:user_logged_out",  # slug fallback keeps info
        }
        for raw, expected in cases.items():
            self.assertEqual(normalize_stop_reason(raw), expected, msg=raw)

    def test_slug_fallback(self):
        self.assertEqual(normalize_stop_reason("User Denied Access"), "other:user_denied_access")


if __name__ == "__main__":
    unittest.main()