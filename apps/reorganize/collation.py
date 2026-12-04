"""Sorting text the way a browser's Intl.Collator sorts it.

The Reorganize with AI review orders sites, folders and suggestions as
Intl.Collator(locale, {sensitivity: "base", numeric: true}) does, which is ICU's root collation: case
and accents don't count, a run of digits counts as its number, and spaces come first, then
punctuation and symbols in ICU's own order, then numbers, then letters. apps/reorganize/review.py
sorts with collation_key(), and the web and the apps list things in the order it sends.
"""

import unicodedata

# ICU's root order for the spaces, punctuation and symbols site and folder names are likely to hold,
# as Intl.Collator sorts them: each string is a group of characters that sort as equals, and the
# groups run from first to last. Read out of node with Intl.Collator; any character not listed here
# that is punctuation or a symbol sorts after the symbols here and before the currency signs, and an
# unlisted currency sign after the listed ones, by code point.
# fmt: off
PUNCTUATION_ORDER = [
    "\u0020\u00a0\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u202f\u3000", "\u203e",
    "_", "\u2017", "-", "\u2010\u2011", "\u2012", "\u2013", "\u2014", "\u2015", "\u2053", "\u301c", ",",
    "\u3001", ";", "\u204f", ":", "!", "\u203c", "\u2049", "\u00a1", "?", "\u2048", "\u2047", "\u00bf",
    "\u203d", ".\u2024", "\u2025", "\u2026", "\u3002", "\u00b7", "\u2055", "\u2056", "\u2058", "\u2059",
    "\u205a", "\u205b", "\u205c", "\u205d", "\u205e", "'\u2018\u2019\u201a\u201b", "\u2039", "\u203a",
    "\"\u201c\u201d\u201e\u201f\u301d\u301e\u301f", "\u00ab", "\u00bb", "(", ")", "[", "]", "{", "}",
    "\u2045", "\u2046", "\u3008", "\u3009", "\u300a", "\u300b", "\u300c", "\u300d", "\u300e", "\u300f",
    "\u3010", "\u3011", "\u3014", "\u3015", "\u3016", "\u3017", "\u3018", "\u3019", "\u301a", "\u301b",
    "\u2016", "\u00a7", "\u00b6", "\u204b", "@", "*", "\u204e", "\u2051", "/", "\\", "&", "\u204a", "#",
    "%", "\u2030", "\u2031", "\u2020", "\u2021", "\u2022", "\u2023", "\u2027", "\u2043", "\u204c", "\u204d",
    "\u2032", "\u2033", "\u2034", "\u2057", "\u2035", "\u2036", "\u2037", "\u3003", "\u2038", "\u203b",
    "\u203f", "\u2054", "\u2040", "\u2050", "\u2041", "\u2042", "`", "\u00b4", "^", "\u00af", "\u00a8",
    "\u00b8", "\u00b0", "\u00a9", "\u00ae", "\u2190", "\u2192", "\u2191", "\u2193", "\u2194", "\u2195",
    "\u2196", "\u2197", "\u2198", "\u2199", "+", "\u00b1", "\u00f7", "\u00d7", "<", "=", ">", "\u00ac", "|",
    "\u00a6", "~", "\u2052", "\u2044", "\u2600", "\u2601", "\u2602", "\u2603", "\u2604", "\u2605", "\u2606",
    "\u2660", "\u2661", "\u2662", "\u2663", "\u2664", "\u2665", "\u2666", "\u2667", "\u2713", "\u2714",
    "\u2715", "\u2716", "\u2717", "\u3004", "\u00a4", "\u00a2", "$", "\u00a3", "\u00a5", "\u20a0", "\u20a1",
    "\u20a2", "\u20a3", "\u20a4", "\u20a5", "\u20a6", "\u20a9", "\u20aa", "\u20ab", "\u20ac", "\u20ad",
    "\u20ae", "\u20af", "\u20b0", "\u20b1", "\u20b2", "\u20b3", "\u20b4", "\u20b5", "\u20b6", "\u20b7",
    "\u20b8", "\u20b9", "\u20ba", "\u20bb", "\u20bc", "\u20bd", "\u20be", "\u20bf", "\u20c0",
]
# fmt: on

PUNCTUATION_RANK = {char: rank for rank, group in enumerate(PUNCTUATION_ORDER) for char in group}

# ICU puts symbols it has no place for here among the rest (emoji, say) after the other symbols and
# before the currency signs, which come last.
OTHER_SYMBOL_RANK = PUNCTUATION_RANK["\u00a4"] - 0.5

# Latin letters Unicode doesn't decompose that ICU sorts as a plain letter or two, once casefolded.
LETTER_EXPANSIONS = {
    "\u00e6": "ae",
    "\u00f0": "d",
    "\u00f8": "o",
    "\u0111": "d",
    "\u0127": "h",
    "\u0142": "l",
    "\u0153": "oe",
}

SPACE, PUNCTUATION, NUMBER, LETTER = range(4)


def collation_key(text):
    """A sort key that orders text as the web's Intl.Collator does (see this module's docstring).
    A character the punctuation table knows keeps its own place; any other is decomposed, so an
    accented letter sorts with its plain letter and a full-width one with its ASCII twin."""
    key = []
    digits = ""
    for raw_char in unicodedata.normalize("NFC", text or ""):
        parts = _CHARACTER_PARTS.get(raw_char)
        if parts is None:
            parts = _CHARACTER_PARTS[raw_char] = tuple(_character_parts(raw_char))
        for part in parts:
            if part.__class__ is str:
                digits += part
                continue
            if digits:
                key.append((NUMBER, int(digits), ""))
                digits = ""
            key.append(part)
    if digits:
        key.append((NUMBER, int(digits), ""))
    return tuple(key)


# What each character seen so far adds to a key (_character_parts()), since titles repeat a small
# alphabet and a review sorts hundreds of them.
_CHARACTER_PARTS = {}


def _character_parts(raw_char):
    """What one character adds to a key: a digit as itself, which collation_key() reads with the
    digits around it as one number, and anything else as its key elements."""
    if unicodedata.category(raw_char) == "No":
        # A fraction, superscript or circled number sorts after every plain number, by its digits.
        yield (NUMBER, float("inf"), unicodedata.normalize("NFKD", raw_char))
        return
    chars = raw_char if raw_char in PUNCTUATION_RANK else unicodedata.normalize("NFKD", raw_char)
    for char in chars:
        if unicodedata.combining(char):
            continue
        if char.isdecimal():
            yield char
        elif char in PUNCTUATION_RANK:
            yield (PUNCTUATION, PUNCTUATION_RANK[char], "")
        elif char.isspace():
            yield (SPACE, 0, "")
        elif unicodedata.category(char) == "Sc":
            yield (PUNCTUATION, len(PUNCTUATION_ORDER), char)
        elif unicodedata.category(char)[0] in "PSZ":
            yield (PUNCTUATION, OTHER_SYMBOL_RANK, char)
        else:
            # Letter by letter, so "ß" sorts as "ss" between "sr" and "st".
            for letter in char.casefold():
                for plain in LETTER_EXPANSIONS.get(letter, letter):
                    yield (LETTER, 0, plain)
