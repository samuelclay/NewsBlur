const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

// Render Folder Settings from reader_feed_exception.js and collect the addresses offered to the reader.
function folder_settings(globals) {
    const addresses = [];
    const context = {
        NEWSBLUR: { Modal: function () {}, Globals: globals },
        _: { extend: Object.assign, escape: text => text },
        gettext: text => text,
        interpolate: (text, values) => text.replace(/%\((\w+)\)s/g, (_, key) => values[key]),
        $: {
            make(tag, attrs, children) {
                if (tag === 'input' && typeof attrs.value === 'string' && attrs.value.startsWith('/rss/')) {
                    addresses.push(attrs.value);
                }
                return children || attrs;
            },
        },
    };
    vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../../media/js/newsblur/reader/reader_feed_exception.js'), 'utf8'), context);
    const dialog = Object.create(context.NEWSBLUR.ReaderFeedException.prototype);
    dialog.folder = { rss_url: filter => '/rss/' + filter };
    dialog.make_modal();
    return addresses;
}

test('folder RSS addresses are only offered when the folder feed can return stories', () => {
    assert.deepEqual(folder_settings({ is_premium: true, is_archive: false }), []);
    assert.deepEqual(folder_settings({ is_premium: false, is_archive: false }), []);
    assert.deepEqual(folder_settings({ is_premium: true, is_archive: true }), ['/rss/unread', '/rss/focus']);
});
