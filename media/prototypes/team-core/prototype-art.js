// prototype-art.js: drawings for the option cards in a team folder's settings (read modes, who gets it), in the style of
// media/js/newsblur/reader/reader_preferences_art.js (120 by 76, the same shape classes, colored by the
// --nb-art-* variables in css/reader/reader.css). Written so each entry can be moved into that file's art
// object as it is. Anything not drawn here falls back to NEWSBLUR.PreferencesArt.

NEWSBLUR.TeamArt = (function () {

    var R = function (x, y, w, h, c, r) {
        return '<rect x="' + x + '" y="' + y + '" width="' + w + '" height="' + h + '" rx="' + (r == null ? 2 : r) + '" class="' + c + '"/>';
    };
    var B = function (x, y, w, c, h) { return R(x, y, w, h || 4, c || 'ak', (h || 4) / 2); };
    var C = function (x, y, r, c) { return '<circle cx="' + x + '" cy="' + y + '" r="' + r + '" class="' + c + '"/>'; };
    var P = function (d, c) { return '<path d="' + d + '" class="' + c + '"/>'; };
    var page = function () { return R(0, 0, 120, 76, 'ap', 0); };

    // A small head and shoulders centered on x, the head at y.
    var head = function (x, y, c, s) {
        s = s || 1;
        return C(x, y, 4.2 * s, c) + P('M' + (x - 7 * s) + ' ' + (y + 12 * s) + 'a' + (7 * s) + ' ' + (6.4 * s) + ' 0 0 1 ' + (14 * s) + ' 0z', c);
    };
    // A face in a row of faces, cut out of the page so overlapping faces stay apart.
    var face = function (x, y, c) { return C(x, y, 5, 'ap') + C(x, y, 4, c); };
    var tick = function (x, y) { return C(x, y, 3.6, 'ag') + P('M' + (x - 1.7) + ' ' + y + 'l1.2 1.3l2.3-2.6', 'astroke'); };

    // One story row in a narrow column: a dot and a title, strong when unread.
    var story = function (x, y, w, unread) {
        return C(x + 3, y + 2, 2, unread ? 'aa' : 'al') + B(x + 8, y, w - 8, unread ? 'ab' : 'al');
    };
    // A teammate's own column: their head over their own unread stories.
    var column = function (x, w, c, pattern, top) {
        top = top || 30;
        var out = [R(x, 4, w, 68, 'as', 4), head(x + w / 2, 13, c)];
        _.each(pattern, function (unread, i) { out.push(story(x + 5, top + i * 11, w - 10, unread)); });
        return out.join('');
    };

    var art = {

        // Personal: three teammates, each with their own unread stories.
        'team-read-personal': function () {
            return page() + column(5, 34, 'aa', [1, 0, 1]) + column(43, 34, 'ag', [0, 0, 1]) + column(81, 34, 'ao', [1, 1, 0]);
        },

        // Read receipts: one list of stories, each with the faces of the teammates who read it.
        'team-read-receipts': function () {
            var out = [page()];
            var readers = [['aa', 'ag', 'ao'], ['ag'], ['aa', 'ag', 'ao', 'ar'], []];
            _.each(readers, function (faces, i) {
                var y = 7 + i * 17;
                out.push(B(10, y + 1, 52, 'ab'));
                out.push(B(10, y + 8, 38, 'al', 3));
                _.each(faces, function (c, j) { out.push(face(106 - j * 8, y + 5, c)); });
            });
            return out.join('');
        },

        // Shared: three teammates over a single list, read once for all of them.
        'team-read-shared': function () {
            return page() + head(34, 10, 'aa') + head(60, 10, 'ag') + head(86, 10, 'ao') +
                R(12, 29, 96, 42, 'as', 4) +
                tick(22, 38) + B(30, 36, 62, 'al') +
                tick(22, 50) + B(30, 48, 48, 'al') +
                C(22, 62, 2.2, 'aa') + B(30, 60, 56, 'ab');
        },

        // Who gets the folder: the whole team, or some of it.
        'team-gets-everyone': function () {
            return page() + _.map([16, 38, 60, 82, 104], function (x) { return head(x, 25, 'aa', 1.15); }).join('') +
                R(8, 52, 104, 4, 'aa', 2);
        },
        'team-gets-chosen': function () {
            return page() + _.map([16, 38, 60, 82, 104], function (x, i) {
                var chosen = i == 0 || i == 2;
                return head(x, 25, chosen ? 'aa' : 'al', 1.15) + (chosen ? R(x - 9, 52, 18, 4, 'aa', 2) : '');
            }).join('');
        }

    };

    return {
        draw: function (name) {
            if (!art[name]) return NEWSBLUR.PreferencesArt.draw(name);
            return '<svg class="NB-pref-art-svg" viewBox="0 0 120 76" preserveAspectRatio="xMidYMid slice" aria-hidden="true" focusable="false">' + art[name]() + '</svg>';
        }
    };

})();
