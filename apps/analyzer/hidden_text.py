"""Hide Text filters: remove trained boilerplate from story bodies.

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
import time
from collections import namedtuple

import regex
from bs4 import BeautifulSoup, NavigableString, Tag
from sentry_sdk import capture_message

from apps.analyzer.models import MClassifierHiddenText, ScopedClassifiers, load_folder_feed_ids
from utils import log as logging

# A story's plain patterns share this much matching time, and its regexes get the same again
# separately, so a runaway regex can never use up the time a plain footer pattern needs.
# Parsing the story doesn't count. Wildcard patterns finish in microseconds; the budget stops
# a runaway regex, or a long story, from holding a request.
STORY_TIME_BUDGET_SECONDS = 0.1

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

# remove_hidden_text's precheck text: comments and SKIPPED_TAGS elements go first, with what's in
# them, then every tag (quoted attribute values can hold a ">").
COMMENT_PATTERN = regex.compile(r"<!--.*?-->", regex.DOTALL)
SKIPPED_ELEMENT_PATTERN = regex.compile(
    r"<(%s)\b[^>]*>.*?</\1\s*>" % "|".join(sorted(SKIPPED_TAGS)), regex.IGNORECASE | regex.DOTALL
)
TAG_PATTERN = regex.compile(r"""<(?:[^>"']|"[^"]*"|'[^']*')*>""")
# A regex that looks at what surrounds its match (anchors, word boundaries, lookarounds) can match
# a line but not the same text in the whole story, so it gets no precheck. Conservative: "[^x]"
# also counts.
CONTEXT_SENSITIVE_REGEX = regex.compile(r"\^|\$|\\[AZzbBGmM]|\(\?<?[=!]|\(\?<")

# A compiled pattern, whether the reader wrote it as a regex, and the pattern remove_hidden_text
# may run over the whole story before parsing it (None when that check can't be trusted).
HiddenTextPattern = namedtuple("HiddenTextPattern", ["regex", "is_regex", "precheck"])


def compile_hidden_text_pattern(pattern, is_regex):
    """Compile a trained pattern, or return None when it can't be used.

    A plain pattern needs some text besides its wildcards: "*" alone would empty
    every paragraph it touched.
    """
    if not pattern:
        return None
    if is_regex:
        try:
            compiled = regex.compile(pattern, PATTERN_FLAGS)
        except regex.error:
            return None
        precheck = None if CONTEXT_SENSITIVE_REGEX.search(pattern) else compiled
        return HiddenTextPattern(compiled, True, precheck)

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
    compiled = regex.compile("".join(pieces), PATTERN_FLAGS)
    return HiddenTextPattern(compiled, False, compiled)


def remove_hidden_text(html, patterns, show_hidden_text=False, timed_out=None):
    """Remove every match of patterns from html. Returns (html, removed_anything).

    show_hidden_text keeps the text, wrapped in <del class="NB-hidden-text">, for the
    clients' "Show hidden text" view. html comes back unchanged when nothing matches.
    timed_out is a set shared by one request's stories (HiddenTextFilters): a pattern that runs
    out of its own time on one story goes into it and sits out every later story.
    """
    patterns = [p for p in patterns if p is not None and not (timed_out and p in timed_out)]
    if not html or not patterns:
        return html, False
    budgets = {
        False: _MatchingBudget(STORY_TIME_BUDGET_SECONDS),
        True: _MatchingBudget(STORY_TIME_BUDGET_SECONDS),
    }
    spent = {}

    # Cheap check before parsing, so most stories never get parsed. Each line's text (_text_lines)
    # is an unbroken run of the story's text with every tag stripped, and a pattern that doesn't
    # look past its own match (every plain pattern, and regexes without anchors or lookarounds,
    # see compile_hidden_text_pattern) matches that run wherever it sits. So a pattern that
    # misses this text misses every line. The stripping is regex based, not a parser, so rare
    # malformed markup (a "<style>" inside an attribute value) can still hide a match from it.
    story_text = _story_text(html)
    candidates = []
    for pattern in patterns:
        if pattern.precheck is None or story_text is None:
            candidates.append(pattern)
            continue
        try:
            if _run_pattern(
                pattern, budgets, spent, lambda timeout: pattern.precheck.search(story_text, timeout=timeout)
            ):
                candidates.append(pattern)
        except TimeoutError:
            _ran_out_of_time(pattern, spent, timed_out)
    if not candidates:
        return html, False

    # This only filters what a story shows, so a story the parser can't read loads unchanged
    # instead of failing the whole story list, Listen or the Text view. Sentry still hears of it.
    try:
        soup = BeautifulSoup(html, "html.parser")
    except Exception as e:
        _report_unreadable_story(e)
        return html, False

    removals = _find_removals(soup, candidates, budgets, spent, timed_out)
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
    # BeautifulSoup 4.9.3 writes a story back out recursively, once per nesting level, so a
    # story with hundreds of unclosed tags can run out of stack here.
    try:
        return str(soup), True
    except RecursionError as e:
        _report_unreadable_story(e)
        return html, False


def _story_text(html):
    """The precheck text: html without comments, SKIPPED_TAGS elements and tags, entities decoded.

    None when the three strips together run past STORY_TIME_BUDGET_SECONDS (unclosed "<!--" or
    "<" openers make the regexes rescan the rest of the story from each one), and then every
    pattern goes on to parsing, which reads those openers in one pass.
    """
    budget = _MatchingBudget(STORY_TIME_BUDGET_SECONDS)
    text = html
    try:
        for pattern in (COMMENT_PATTERN, SKIPPED_ELEMENT_PATTERN, TAG_PATTERN):
            text = budget.run(lambda timeout: pattern.sub("", text, timeout=timeout))
    except TimeoutError:
        return None
    return html_lib.unescape(text)


def _report_unreadable_story(error):
    # Only the exception's type: capture_exception would send the frame's locals, which hold the
    # story and the reader's patterns.
    logging.info(" ---> Hide Text couldn't read a story, showing it unchanged: %s" % type(error).__name__)
    capture_message("Hide Text couldn't read a story: %s" % type(error).__name__, level="warning")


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


class _MatchingBudget:
    """The matching time one story has left. Only time inside a search counts, so parsing a
    long story can't leave its patterns nothing to run with."""

    def __init__(self, seconds):
        self.seconds_left = seconds

    def run(self, search):
        """Return search(timeout), timed against what's left. At zero, regex raises TimeoutError."""
        started = time.monotonic()
        try:
            return search(max(0.0, self.seconds_left))
        finally:
            self.seconds_left -= time.monotonic() - started


def _run_pattern(pattern, budgets, spent, search):
    """Run search on the budget for pattern's kind, adding the time to spent[pattern]."""
    budget = budgets[pattern.is_regex]
    seconds_left = budget.seconds_left
    try:
        return budget.run(search)
    finally:
        spent[pattern] = spent.get(pattern, 0.0) + seconds_left - budget.seconds_left


def _ran_out_of_time(pattern, spent, timed_out):
    """A pattern that spent at least half a story's time itself sits out the rest of the request.
    One that ran out on what an earlier pattern of its kind left over only misses this story."""
    # The pattern stays out of the log: it can quote a private feed's text.
    if timed_out is not None and spent.get(pattern, 0.0) >= STORY_TIME_BUDGET_SECONDS / 2:
        timed_out.add(pattern)
        logging.info(" ---> Hide Text pattern ran out of time, skipped for the rest of this request")
    else:
        logging.info(" ---> Hide Text pattern ran out of time, skipped for this story")


def _find_removals(soup, patterns, budgets, spent, timed_out=None):
    """List (text node, ranges) pairs: the (start, end) ranges of each node's text that match.

    A list, not a dict: text nodes hash and compare by their text, so two identical
    paragraphs would collapse into one key. budgets holds the plain patterns' and the
    regexes' time separately (STORY_TIME_BUDGET_SECONDS). A pattern that runs out of time is
    skipped for the rest of the story; what the others matched still counts.
    """
    lines = []
    for nodes in _text_lines(soup):
        line_text = "".join(str(node) for node in nodes)
        if line_text.strip():
            lines.append((nodes, line_text))
    spans_by_line = [[] for _ in lines]

    ordered = [p for p in patterns if not p.is_regex] + [p for p in patterns if p.is_regex]
    for pattern in ordered:
        for index, (_, line_text) in enumerate(lines):
            line_spans = spans_by_line[index]

            # finditer matches lazily and can time out partway through a line, so each match
            # is kept as soon as it's found.
            def collect_spans(timeout):
                for match in pattern.regex.finditer(line_text, timeout=timeout):
                    if match.end() > match.start():
                        line_spans.append((match.start(), match.end()))

            try:
                _run_pattern(pattern, budgets, spent, collect_spans)
            except TimeoutError:
                _ran_out_of_time(pattern, spent, timed_out)
                break

    removals = []
    for (nodes, _), spans in zip(lines, spans_by_line):
        if not spans:
            continue
        # Spans and text nodes both run left to right, so each node starts from the first
        # span that hasn't ended before it.
        merged = _merge_spans(spans)
        first = 0
        offset = 0
        for node in nodes:
            node_start, node_end = offset, offset + len(node)
            offset = node_end
            while first < len(merged) and merged[first][1] <= node_start:
                first += 1
            ranges = []
            index = first
            while index < len(merged) and merged[index][0] < node_end:
                start, end = merged[index]
                ranges.append((max(start, node_start) - node_start, min(end, node_end) - node_start))
                index += 1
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
        # Patterns that ran out of time on an earlier story in this request (remove_hidden_text).
        self._timed_out = set()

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
        return remove_hidden_text(
            html,
            self.patterns_for_feed(feed_id),
            show_hidden_text=show_hidden_text,
            timed_out=self._timed_out,
        )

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
