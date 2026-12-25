// storyHighlights.js: marks saved highlights in the story WebView and forwards taps on existing
// highlights to ReadingItemFragment.kt through the origin-scoped NewsBlurHighlights bridge.
(function () {
  if (window.NB_HIGHLIGHTS_BOOT) return;
  window.NB_HIGHLIGHTS_BOOT = true;

  var HIGHLIGHT_CLASS = 'NB-starred-story-selection-highlight';
  var IGNORE_PUNCTUATION = ['.', ',', '!', '?', ':', ';', '—', '–', '·', ')', '(', ']', '[', '}', '{', '"', "'"];

  function apply(list) {
    try {
      var arr = (list || []).filter(Boolean);
      if (!arr.length) return;
      var ctx = document.querySelector('.NB-story') || document.body;
      var mk = new Mark(ctx);
      for (var i = 0; i < arr.length; i++) {
        (function (phrase) {
          mk.mark(phrase, {
            className: HIGHLIGHT_CLASS,
            separateWordSearch: false,
            accuracy: 'exactly',
            diacritics: true,
            acrossElements: true,
            ignoreJoiners: true,
            ignorePunctuation: IGNORE_PUNCTUATION,
            each: function (el) {
              // Preserve the exact saved highlight string even when mark.js splits across inline tags.
              el.setAttribute('data-nb-highlight', phrase);
            },
          });
        })(arr[i]);
      }
    } catch (e) {}
  }

  function unmarkThenApply(list) {
    var ctx = document.querySelector('.NB-story') || document.body;
    var mk = new Mark(ctx);
    mk.unmark({
      className: HIGHLIGHT_CLASS,
      done: function () { apply(list); }
    });
  }

  document.addEventListener('click', function (event) {
    if (!window.NewsBlurHighlights) return;
    var selection = window.getSelection && window.getSelection();
    if (selection && !selection.isCollapsed) return;
    var target = event.target && event.target.closest
      ? event.target.closest('.' + HIGHLIGHT_CLASS + ', .NB-highlight')
      : null;
    if (!target) return;
    var text = target.getAttribute('data-nb-highlight') || target.textContent || '';
    text = text.trim();
    if (!text) return;
    event.preventDefault();
    event.stopPropagation();
    var load = document.querySelector('meta[name="newsblur-image-generation"]');
    window.NewsBlurHighlights.postMessage(JSON.stringify({
      type: 'highlight_tap',
      generation: load ? load.content : '',
      text: text,
    }));
  }, false);

  // Expose for runtime updates
  window.NB_applyHighlights = unmarkThenApply;

  // Optional initial run if NB_HIGHLIGHTS is preset
  function ready() {
    if (Array.isArray(window.NB_HIGHLIGHTS)) apply(window.NB_HIGHLIGHTS);
  }
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', ready, { once: true });
  } else {
    ready();
  }
})();
