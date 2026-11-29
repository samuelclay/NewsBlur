"""Hide Text filters: remove trained boilerplate from story bodies (forum #13982).

Premium Archive users train patterns in the trainer's Hide Text section
(media/js/newsblur/reader/reader_classifier.js), stored as MClassifierHiddenText in
apps/analyzer/models.py. The story stays in the list with its score; only the matching
text leaves story_content and original_text. Stories that lost text carry
has_hidden_text, and the clients' "Show hidden text" link refetches the story with
show_hidden_text, which wraps the same text in <del class="NB-hidden-text"> instead,
styled like a story change.

A pattern matches within one line of the story: a paragraph or other block, or the
text between two <br>s. Plain patterns are case-insensitive text where * stands for
any run of text in that line; regex patterns are Premium Pro only.
"""

import html as html_lib

import regex
from bs4 import BeautifulSoup, NavigableString, Tag

from apps.analyzer.models import MClassifierHiddenText, ScopedClassifiers, load_folder_feed_ids
from utils import log as logging

# Per pattern, per story. Wildcard patterns finish in microseconds; this only stops
# a runaway Pro regex from holding a story request.
PATTERN_TIMEOUT_SECONDS = 0.05

PATTERN_FLAGS = regex.IGNORECASE | regex.DOTALL

BLOCK_TAGS = {
    "address",
    "article",
    "aside",
    "blockquote",
    "caption",
    "dd",
    "details",
    "div",
    "dl",
    "dt",
    "figcaption",
    "figure",
    "footer",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "header",
    "li",
    "main",
    "nav",
    "ol",
    "p",
    "pre",
    "section",
    "summary",
    "table",
    "td",
    "th",
    "tr",
    "ul",
}
LINE_BREAK_TAGS = {"br", "hr"}
SKIPPED_TAGS = {"script", "style", "template", "noscript"}
MEDIA_TAGS = {"audio", "canvas", "embed", "iframe", "img", "object", "picture", "svg", "video"}
# Emptied table cells stay so the table keeps its shape.
KEPT_WHEN_EMPTY_TAGS = {"table", "tbody", "td", "tfoot", "th", "thead", "tr"}

TAG_PATTERN = regex.compile(r"<[^>]*>")


def compile_hidden_text_pattern(pattern, is_regex):
    """Compile a trained pattern, or return None when it can't be used.

    A plain pattern needs some text besides its wildcards: "*" alone would empty
    every paragraph it touched.
    """
    if not pattern:
        return None
    if is_regex:
        try:
            return regex.compile(pattern, PATTERN_FLAGS)
        except regex.error:
            return None

    parts = pattern.split("*")
    if not any(part.strip() for part in parts):
        return None
    pieces = []
    for index, part in enumerate(parts):
        words = part.split()
        if words:
            pieces.append(r"\s+".join(regex.escape(word) for word in words))
        if index < len(parts) - 1:
            # A leading or trailing * reaches the line's edge; one between words takes
            # the least text that lets the rest of the pattern match.
            is_edge = index == 0 and not words or index == len(parts) - 2 and not parts[-1].split()
            pieces.append(r"\s*.*\s*" if is_edge else r"\s*.*?\s*")
    return regex.compile("".join(pieces), PATTERN_FLAGS)


def remove_hidden_text(html, patterns, show_hidden_text=False):
    """Remove every match of patterns from html. Returns (html, removed_anything).

    show_hidden_text keeps the text, wrapped in <del class="NB-hidden-text">, for the
    clients' "Show hidden text" view. html comes back unchanged when nothing matches.
    """
    patterns = [p for p in patterns if p is not None]
    if not html or not patterns:
        return html, False

    # Cheap check before parsing: a line's text is a contiguous run of the tag-stripped
    # story, so a pattern that misses the whole story misses every line. Anchored
    # regexes can match a line but not the whole story, so they skip this check.
    plain_text = html_lib.unescape(TAG_PATTERN.sub("", html))
    candidates = []
    for pattern in patterns:
        if "^" in pattern.pattern or "$" in pattern.pattern:
            candidates.append(pattern)
            continue
        try:
            if pattern.search(plain_text, timeout=PATTERN_TIMEOUT_SECONDS):
                candidates.append(pattern)
        except TimeoutError:
            logging.info(" ---> Hide Text pattern timed out: %s" % pattern.pattern[:80])
    if not candidates:
        return html, False

    soup = BeautifulSoup(html, "html.parser")
    removals = _find_removals(soup, candidates)
    if not removals:
        return html, False

    emptied_parents = []
    for node, ranges in removals:
        parent = node.parent
        if show_hidden_text:
            _mark_ranges(soup, node, ranges)
        elif _cut_ranges(node, ranges):
            emptied_parents.append(parent)
    for parent in emptied_parents:
        _remove_if_empty(parent)
    return str(soup), True


def _text_lines(soup):
    """Group the story's text nodes into lines, in document order."""
    lines = []
    current = []
    current_block = None
    pending_break = False
    for node in soup.descendants:
        if isinstance(node, Tag):
            if node.name in LINE_BREAK_TAGS:
                pending_break = True
            continue
        # Comments, CDATA and doctype nodes are NavigableString subclasses.
        if type(node) is not NavigableString:
            continue
        if any(parent.name in SKIPPED_TAGS for parent in node.parents):
            continue
        block = next((parent for parent in node.parents if parent.name in BLOCK_TAGS), None)
        if current and (pending_break or block is not current_block):
            lines.append(current)
            current = []
        current.append(node)
        current_block = block
        pending_break = False
    if current:
        lines.append(current)
    return lines


def _find_removals(soup, patterns):
    """List (text node, ranges) pairs: the (start, end) ranges of each node's text that match.

    A list, not a dict: text nodes hash and compare by their text, so two identical
    paragraphs would collapse into one key.
    """
    removals = []
    for nodes in _text_lines(soup):
        line_text = "".join(str(node) for node in nodes)
        if not line_text.strip():
            continue
        spans = []
        for pattern in patterns:
            try:
                for match in pattern.finditer(line_text, timeout=PATTERN_TIMEOUT_SECONDS):
                    if match.end() > match.start():
                        spans.append((match.start(), match.end()))
            except TimeoutError:
                logging.info(" ---> Hide Text pattern timed out: %s" % pattern.pattern[:80])
                return []
        if not spans:
            continue

        offset = 0
        for node in nodes:
            node_start, node_end = offset, offset + len(node)
            offset = node_end
            ranges = [
                (max(start, node_start) - node_start, min(end, node_end) - node_start)
                for start, end in _merge_spans(spans)
                if start < node_end and end > node_start
            ]
            if ranges:
                removals.append((node, ranges))
    return removals


def _merge_spans(spans):
    merged = []
    for start, end in sorted(spans):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def _cut_ranges(node, ranges):
    """Drop ranges from a text node. Returns True when the node is now gone."""
    text = str(node)
    kept = []
    position = 0
    for start, end in ranges:
        kept.append(text[position:start])
        position = end
    kept.append(text[position:])
    remaining = "".join(kept)
    if remaining.strip():
        node.replace_with(NavigableString(remaining))
        return False
    node.extract()
    return True


def _mark_ranges(soup, node, ranges):
    """Wrap ranges of a text node in <del class="NB-hidden-text">."""
    text = str(node)
    pieces = []
    position = 0
    for start, end in ranges:
        if start > position:
            pieces.append(NavigableString(text[position:start]))
        marked = soup.new_tag("del", attrs={"class": "NB-hidden-text"})
        marked.string = text[start:end]
        pieces.append(marked)
        position = end
    if position < len(text):
        pieces.append(NavigableString(text[position:]))
    for piece in pieces:
        node.insert_before(piece)
    node.extract()


def _remove_if_empty(element):
    """Remove an element left with no text or media, then check its parent the same way."""
    while (
        isinstance(element, Tag)
        and not element.decomposed
        and element.parent is not None
        and element.name not in KEPT_WHEN_EMPTY_TAGS
        and element.name not in MEDIA_TAGS
        and not element.get_text().strip()
        and not element.find(list(MEDIA_TAGS))
    ):
        parent = element.parent
        element.decompose()
        element = parent


class HiddenTextFilters:
    """One user's Hide Text patterns, loaded once per request and applied per story feed.

    hidden_text.py: Built by for_user() in the story views (apps/reader/views.py,
    apps/social/views.py, apps/rss_feeds/views.py). classifiers is passed on to
    get_classifiers_for_user so the trainer payload doesn't query them again.
    """

    def __init__(self, classifiers=(), folder_feed_ids=None, allow_regex=False):
        self.classifiers = list(classifiers)
        usable = [c for c in self.classifiers if allow_regex or not c.is_regex]
        self._by_feed = ScopedClassifiers(usable, folder_feed_ids)
        self._all_by_feed = ScopedClassifiers(self.classifiers, folder_feed_ids)
        self._compiled = {}

    @classmethod
    def for_user(cls, user):
        if not user or not user.is_authenticated or not user.profile.is_archive:
            return cls()
        classifiers = list(MClassifierHiddenText.objects(user_id=user.pk))
        folder_feed_ids = None
        if any(c.scope == "folder" for c in classifiers):
            folder_feed_ids = load_folder_feed_ids(user.pk)
        return cls(classifiers, folder_feed_ids, allow_regex=user.profile.is_pro)

    def __bool__(self):
        return bool(self._by_feed)

    def classifiers_for_feed(self, feed_id):
        """Every pattern that applies to feed_id, regex included, for the trainer payload."""
        return list(self._all_by_feed.for_feed(feed_id))

    def patterns_for_feed(self, feed_id):
        patterns = []
        for classifier in self._by_feed.for_feed(feed_id):
            key = (classifier.text, classifier.is_regex)
            if key not in self._compiled:
                self._compiled[key] = compile_hidden_text_pattern(classifier.text, classifier.is_regex)
            patterns.append(self._compiled[key])
        return patterns

    def apply_to_html(self, html, feed_id, show_hidden_text=False):
        """Returns (html, removed_anything) for one story body from feed_id."""
        if not self:
            return html, False
        return remove_hidden_text(html, self.patterns_for_feed(feed_id), show_hidden_text=show_hidden_text)

    def apply_to_stories(self, stories, show_hidden_text=False):
        """Clean each formatted story's story_content in place, flagging has_hidden_text."""
        if not self:
            return stories
        for story in stories:
            content, removed = self.apply_to_html(
                story.get("story_content"), story.get("story_feed_id"), show_hidden_text=show_hidden_text
            )
            if removed:
                story["story_content"] = content
                story["has_hidden_text"] = True
        return stories
