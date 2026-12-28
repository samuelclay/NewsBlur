"""Validation and normalization for user-customized keyboard shortcuts.

apps/profile/keyboard_shortcuts.py validates the `keyboard_shortcut_preset` and
`keyboard_shortcuts` preferences stored in `Profile.preferences` so malformed
clients or hand-edited JSON imports cannot corrupt a user's preference blob.
"""

import json as python_json
import re

VALID_PRESETS = (
    "newsblur",
    "google_reader",
    "feedly",
    "inoreader",
    "vim",
)

DEFAULT_PRESET = "newsblur"

MAX_ACTIONS = 150
MAX_BINDINGS_PER_ACTION = 6
MAX_SEQUENCE_STEPS = 2
MAX_ACTION_ID_LENGTH = 64
MAX_PAYLOAD_BYTES = 32768

MODIFIER_ORDER = ("ctrl", "alt", "shift", "meta")
MODIFIER_ALIASES = {
    "control": "ctrl",
    "ctl": "ctrl",
    "option": "alt",
    "opt": "alt",
    "cmd": "meta",
    "command": "meta",
    "super": "meta",
    "win": "meta",
}

KEY_ALIASES = {
    "return": "enter",
    "escape": "esc",
    " ": "space",
    "spacebar": "space",
    "arrowdown": "down",
    "arrowup": "up",
    "arrowleft": "left",
    "arrowright": "right",
    "delete": "del",
    "pgup": "pageup",
    "pgdn": "pagedown",
    "plus": "+",
    "minus": "-",
    "question": "?",
}

VALID_NAMED_KEYS = frozenset(
    {
        "enter",
        "esc",
        "space",
        "tab",
        "backspace",
        "del",
        "insert",
        "up",
        "down",
        "left",
        "right",
        "home",
        "end",
        "pageup",
        "pagedown",
        "f1",
        "f2",
        "f3",
        "f4",
        "f5",
        "f6",
        "f7",
        "f8",
        "f9",
        "f10",
        "f11",
        "f12",
    }
)

# Shifted symbols produced by Shift alone carry their shifted character directly
# so shortcuts like `?` and `+` work across international keyboard layouts.
SHIFTED_SYMBOLS = frozenset('?!@#$%^&*()_+{}|:"<>~')
SHIFT_UNSHIFTED_MAP = {
    "/": "?",
    "=": "+",
}

ACTION_ID_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")


def normalize_preset(value):
    """Return canonical preset id or None if unsupported."""
    if not isinstance(value, str):
        return None
    cleaned = value.strip().lower()
    if cleaned in VALID_PRESETS:
        return cleaned
    return None


def _split_stroke_tokens(raw_stroke):
    """Split a stroke like 'ctrl+shift+a' or 'ctrl++' into modifier + key tokens."""
    if not isinstance(raw_stroke, str):
        raise ValueError("Key stroke must be a string")
    stroke = raw_stroke.strip()
    if not stroke:
        raise ValueError("Key stroke cannot be empty")
    if stroke == "+":
        return ["+"]

    # Handle trailing '+' as the key itself, e.g. 'ctrl++' -> ['ctrl', '+'].
    tokens = []
    current = []
    i = 0
    length = len(stroke)
    while i < length:
        ch = stroke[i]
        if ch == "+":
            if current:
                tokens.append("".join(current))
                current = []
            elif i == length - 1 or (i + 1 < length and stroke[i + 1] == "+"):
                # '+' immediately after another '+' or at the end represents the '+' key.
                tokens.append("+")
            else:
                raise ValueError("Invalid key stroke syntax: %r" % raw_stroke)
        else:
            current.append(ch)
        i += 1
    if current:
        tokens.append("".join(current))
    if not tokens:
        raise ValueError("Key stroke cannot be empty")
    return tokens


def normalize_key_stroke(raw_stroke):
    """Normalize a single keystroke (e.g. 'Shift+Ctrl+Return' -> 'ctrl+shift+enter')."""
    tokens = _split_stroke_tokens(raw_stroke)
    modifiers = set()
    key = None

    for idx, token in enumerate(tokens):
        is_last = idx == len(tokens) - 1
        lowered = token.lower()
        canonical_mod = MODIFIER_ALIASES.get(lowered, lowered)

        if not is_last:
            if canonical_mod not in MODIFIER_ORDER:
                raise ValueError("Unknown modifier %r in %r" % (token, raw_stroke))
            modifiers.add(canonical_mod)
            continue

        if canonical_mod in MODIFIER_ORDER:
            raise ValueError("Modifier-only shortcut is not allowed: %r" % raw_stroke)

        key = KEY_ALIASES.get(lowered, lowered)

    if not key:
        raise ValueError("Missing key in %r" % raw_stroke)

    if len(key) == 1:
        codepoint = ord(key)
        if codepoint < 0x21 or codepoint > 0x7E:
            raise ValueError("Unsupported key character %r" % key)
        if "shift" in modifiers and key in SHIFT_UNSHIFTED_MAP:
            key = SHIFT_UNSHIFTED_MAP[key]
            modifiers.discard("shift")
        elif key in SHIFTED_SYMBOLS and "shift" in modifiers:
            modifiers.discard("shift")
    elif key not in VALID_NAMED_KEYS:
        raise ValueError("Unsupported key name %r" % key)

    ordered_mods = [m for m in MODIFIER_ORDER if m in modifiers]
    return "+".join(ordered_mods + [key])


def normalize_key_spec(raw_spec):
    """Normalize a single-key or two-key sequence spec (e.g. 'g  s' -> 'g s')."""
    if not isinstance(raw_spec, str):
        raise ValueError("Key spec must be a string")
    collapsed = raw_spec.strip()
    if not collapsed:
        raise ValueError("Key spec cannot be empty")

    # Preserve literal 'space' name; split chord steps on whitespace.
    raw_steps = collapsed.split()
    if len(raw_steps) > MAX_SEQUENCE_STEPS:
        raise ValueError("Shortcuts may contain at most %d keys in sequence" % MAX_SEQUENCE_STEPS)

    normalized_steps = [normalize_key_stroke(step) for step in raw_steps]
    return " ".join(normalized_steps)


def normalize_keyboard_shortcuts(raw_value):
    """Parse and validate a keyboard_shortcuts overrides dict or JSON string.

    Returns a clean dict mapping action_id -> deduplicated list of canonical key specs.
    Raises ValueError on malformed JSON or invalid structure.
    """
    if raw_value is None or raw_value == "":
        return {}

    if isinstance(raw_value, str):
        if len(raw_value.encode("utf-8")) > MAX_PAYLOAD_BYTES:
            raise ValueError("Keyboard shortcuts payload is too large")
        try:
            parsed = python_json.loads(raw_value)
        except (TypeError, ValueError) as exc:
            raise ValueError("Invalid keyboard shortcuts JSON") from exc
    elif isinstance(raw_value, dict):
        parsed = raw_value
    else:
        raise ValueError("Keyboard shortcuts must be a JSON object")

    if not isinstance(parsed, dict):
        raise ValueError("Keyboard shortcuts must be a JSON object")

    if len(parsed) > MAX_ACTIONS:
        raise ValueError("Too many customized actions")

    normalized = {}
    for action_id, bindings in parsed.items():
        if not isinstance(action_id, str) or len(action_id) > MAX_ACTION_ID_LENGTH:
            raise ValueError("Invalid action identifier")
        if not ACTION_ID_RE.match(action_id):
            raise ValueError("Invalid action identifier: %r" % action_id)
        if not isinstance(bindings, list):
            raise ValueError("Bindings for %r must be a list" % action_id)
        if len(bindings) > MAX_BINDINGS_PER_ACTION:
            raise ValueError("Too many bindings for %r" % action_id)

        seen = set()
        clean_bindings = []
        for raw_spec in bindings:
            canonical = normalize_key_spec(raw_spec)
            if canonical not in seen:
                seen.add(canonical)
                clean_bindings.append(canonical)
        normalized[action_id] = clean_bindings

    return normalized
