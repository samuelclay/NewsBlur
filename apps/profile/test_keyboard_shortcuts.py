"""Tests for keyboard shortcut preference validation and account persistence."""

import json as python_json

from django.contrib.auth.models import User
from django.test import TestCase

from apps.profile.keyboard_shortcuts import (
    normalize_key_spec,
    normalize_keyboard_shortcuts,
    normalize_preset,
)
from utils import json_functions as json


class Test_KeyboardShortcutsPreferences(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="shortcuts_tester",
            email="shortcuts@newsblur.com",
            password="password",
        )
        self.user.profile.is_premium = True
        self.user.profile.preferences = json.encode({"hide_read_feeds": True, "theme": "sepia"})
        self.user.profile.save()
        self.client.force_login(self.user)

    def _stored_preferences(self):
        self.user.profile.refresh_from_db()
        return json.decode(self.user.profile.preferences)

    def test_save_preset_and_custom_bindings_round_trips_and_normalizes(self):
        payload = {
            "next_story": ["j", "ArrowDown", "down"],
            "open_saved_stories": ["g  s"],
            "open_story_view": ["Shift+Ctrl+Return"],
            "toggle_sidebar": [],
            "open_keyboard_shortcuts": ["shift+?"],
            "intelligence_up": ["+"],
            "custom_plus_chord": ["ctrl++"],
        }
        response = self.client.post(
            "/profile/set_preference",
            {
                "keyboard_shortcut_preset": "Google_Reader",
                "keyboard_shortcuts": python_json.dumps(payload),
            },
        )
        self.assertEqual(response.status_code, 200)
        body = python_json.loads(response.content)
        self.assertEqual(body["code"], 1)

        prefs = self._stored_preferences()
        self.assertEqual(prefs["keyboard_shortcut_preset"], "google_reader")
        self.assertEqual(
            prefs["keyboard_shortcuts"],
            {
                "next_story": ["j", "down"],
                "open_saved_stories": ["g s"],
                "open_story_view": ["ctrl+shift+enter"],
                "toggle_sidebar": [],
                "open_keyboard_shortcuts": ["?"],
                "intelligence_up": ["+"],
                "custom_plus_chord": ["ctrl++"],
            },
        )
        # Unrelated preferences remain intact.
        self.assertTrue(prefs["hide_read_feeds"])
        self.assertEqual(prefs["theme"], "sepia")

        # get_preference returns the structured dict directly.
        get_resp = self.client.post("/profile/get_preference", {"preference": "keyboard_shortcuts"})
        self.assertEqual(get_resp.status_code, 200)
        get_body = python_json.loads(get_resp.content)
        self.assertEqual(get_body["payload"]["open_saved_stories"], ["g s"])

    def test_rejects_unknown_preset_without_modifying_existing_preferences(self):
        response = self.client.post(
            "/profile/set_preference",
            {
                "keyboard_shortcut_preset": "emacs_unknown",
                "hide_read_feeds": "false",
            },
        )
        self.assertEqual(response.status_code, 200)
        body = python_json.loads(response.content)
        self.assertEqual(body["code"], -1)

        prefs = self._stored_preferences()
        self.assertNotIn("keyboard_shortcut_preset", prefs)
        self.assertTrue(prefs["hide_read_feeds"])

    def test_rejects_malformed_or_unsafe_keyboard_shortcuts_payloads(self):
        bad_payloads = [
            "not valid json",
            python_json.dumps(["a", "b"]),
            python_json.dumps({"next_story": "j"}),
            python_json.dumps({"BAD-ACTION!": ["j"]}),
            python_json.dumps({"next_story": ["g a b"]}),
            python_json.dumps({"next_story": ["shift"]}),
            python_json.dumps({"next_story": ["ctrl+boguskey"]}),
            python_json.dumps({"next_story": ["a", "b", "c", "d", "e", "f", "g"]}),
        ]
        for raw in bad_payloads:
            response = self.client.post(
                "/profile/set_preference",
                {"keyboard_shortcuts": raw, "theme": "dark"},
            )
            self.assertEqual(response.status_code, 200)
            body = python_json.loads(response.content)
            self.assertEqual(body["code"], -1, f"Expected rejection for payload: {raw}")

        prefs = self._stored_preferences()
        self.assertNotIn("keyboard_shortcuts", prefs)
        self.assertEqual(prefs["theme"], "sepia")

    def test_non_premium_user_cannot_save_keyboard_shortcuts_or_preset(self):
        self.user.profile.is_premium = False
        self.user.profile.save(update_fields=["is_premium"])

        for payload in (
            {"keyboard_shortcut_preset": "google_reader", "hide_read_feeds": "false"},
            {"keyboard_shortcuts": python_json.dumps({"toggle_save": ["f"]}), "theme": "dark"},
            {"keyboard_horizontalarrows": "site", "theme": "dark"},
            {"arrow_scroll_spacing": "200", "theme": "dark"},
        ):
            response = self.client.post("/profile/set_preference", payload)
            self.assertEqual(response.status_code, 200)
            body = python_json.loads(response.content)
            self.assertEqual(body["code"], -1)

        # Space bar action remains available to free accounts.
        space_response = self.client.post("/profile/set_preference", {"space_bar_action": "scroll_only"})
        self.assertEqual(python_json.loads(space_response.content)["code"], 1)

        prefs = self._stored_preferences()
        self.assertNotIn("keyboard_shortcut_preset", prefs)
        self.assertNotIn("keyboard_shortcuts", prefs)
        self.assertNotIn("keyboard_horizontalarrows", prefs)
        self.assertNotIn("arrow_scroll_spacing", prefs)
        self.assertEqual(prefs["space_bar_action"], "scroll_only")
        self.assertTrue(prefs["hide_read_feeds"])
        self.assertEqual(prefs["theme"], "sepia")

    def test_empty_string_resets_overrides_to_empty_dict(self):
        self.client.post(
            "/profile/set_preference",
            {"keyboard_shortcuts": python_json.dumps({"next_story": ["j"]})},
        )
        response = self.client.post(
            "/profile/set_preference",
            {"keyboard_shortcuts": "{}"},
        )
        self.assertEqual(python_json.loads(response.content)["code"], 1)
        self.assertEqual(self._stored_preferences()["keyboard_shortcuts"], {})

    def test_normalizer_handles_modifier_aliases_and_function_keys(self):
        self.assertEqual(normalize_key_spec("Command+Option+K"), "alt+meta+k")
        self.assertEqual(normalize_key_spec("Control+F12"), "ctrl+f12")
        self.assertEqual(normalize_key_spec("Escape"), "esc")
        self.assertEqual(normalize_key_spec("Spacebar"), "space")
        self.assertEqual(normalize_key_spec("shift+/"), "?")
        self.assertEqual(normalize_key_spec("shift+="), "+")
        self.assertEqual(normalize_preset("VIM"), "vim")
        self.assertIsNone(normalize_preset(123))
        self.assertEqual(normalize_keyboard_shortcuts(""), {})
