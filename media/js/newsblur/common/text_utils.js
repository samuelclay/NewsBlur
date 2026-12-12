// text_utils.js: text the reader's views draw as text. A site's stored name can carry HTML character references
// (the fetcher strips a feed's tags and leaves "&amp;"), so a view decodes the name once and then draws it as text:
// "Tom &amp; Jerry" shows "Tom & Jerry", "&amp;amp;" shows "&amp;", "&lt;b&gt;" shows "<b>", and a tag typed into a
// name shows as the tag's own characters. Kept free of the page so node/tests/site_names.test.js can drive it.
(function (root, factory) {
    var api = factory();

    root.NEWSBLUR = root.NEWSBLUR || {};
    root.NEWSBLUR.text_utils = api;

    if (typeof module !== 'undefined' && module.exports) {
        module.exports = api;
    }
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
    // text_utils.js: the named references decoded without a page (node), the ones site names carry most. A page
    // decodes every reference the browser knows.
    var NAMED = {
        amp: '&', lt: '<', gt: '>', quot: '"', apos: '\'', nbsp: ' ',
        ndash: '–', mdash: '—', lsquo: '‘', rsquo: '’', ldquo: '“', rdquo: '”',
        hellip: '…', middot: '·', bull: '•', laquo: '«', raquo: '»',
        copy: '©', reg: '®', trade: '™'
    };

    var decoder = null;

    // text_utils.js: a textarea parses what is put in it as text with references, never as tags, so nothing in
    // the name becomes an element. It belongs to a document of its own with no window, where nothing is fetched
    // or run either way.
    function page_decoder() {
        if (decoder === null) {
            decoder = false;
            if (typeof document !== 'undefined' && document.implementation && document.implementation.createHTMLDocument) {
                decoder = document.implementation.createHTMLDocument('').createElement('textarea');
            }
        }
        return decoder;
    }

    // text_utils.js: a numeric reference to no character, or to half of a surrogate pair, reads as the
    // replacement character, as a browser reads it.
    function character(code) {
        if (!(code > 0 && code <= 0x10ffff) || (code >= 0xd800 && code <= 0xdfff)) return '�';
        return String.fromCodePoint(code);
    }

    function decode_without_page(text) {
        return text.replace(/&(#[xX][0-9a-fA-F]+|#[0-9]+|[A-Za-z][A-Za-z0-9]*);/g, function (reference, name) {
            if (name.charAt(0) == '#') {
                var hex = name.charAt(1) == 'x' || name.charAt(1) == 'X';
                return character(parseInt(name.slice(hex ? 2 : 1), hex ? 16 : 10));
            }
            return Object.prototype.hasOwnProperty.call(NAMED, name) ? NAMED[name] : reference;
        });
    }

    // text_utils.js: decodes a stored name's character references once. The result is text, to be drawn as text
    // (<%- %> in a template, or jQuery's text()).
    function decode_entities(text) {
        if (text === null || text === undefined) return '';
        text = String(text);
        if (text.indexOf('&') == -1) return text;
        var textarea = page_decoder();
        if (!textarea) return decode_without_page(text);
        textarea.innerHTML = text;
        return textarea.textContent;
    }

    return {
        decode_entities: decode_entities
    };
});
