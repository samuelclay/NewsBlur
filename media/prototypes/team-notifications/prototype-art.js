// prototype-art.js: drawings for the option cards of a team notification rule (the folder settings' Notifications
// group), in the style of media/js/newsblur/reader/reader_preferences_art.js: 120 by 76, its shape classes (ap page,
// as panel, al faint line, ak text, ab strong text, aa accent, ag positive, ao notice, ar negative), colored by the
// --nb-art-* variables in css/reader/reader.css. Each entry is written to move into that file's art object as it is.
// Anything not drawn here falls back to NEWSBLUR.PreferencesArt, loaded from the reader itself.

NEWSBLUR.NotifyArt = (function () {

    var R = function (x, y, w, h, c, r) {
        return '<rect x="' + x + '" y="' + y + '" width="' + w + '" height="' + h + '" rx="' + (r == null ? 2 : r) + '" class="' + c + '"/>';
    };
    var B = function (x, y, w, c, h) { return R(x, y, w, h || 4, c || 'ak', (h || 4) / 2); };
    var C = function (x, y, r, c) { return '<circle cx="' + x + '" cy="' + y + '" r="' + r + '" class="' + c + '"/>'; };
    var P = function (d, c) { return '<path d="' + d + '" class="' + c + '"/>'; };
    var page = function () { return R(0, 0, 120, 76, 'ap', 0); };

    // prototype-art.js: a bell centered on x, its top at y: a dome flaring to a lip, and the clapper under it.
    var bell = function (x, y, c, s) {
        s = s || 1;
        var p = function (dx, dy) { return (x + dx * s) + ' ' + (y + dy * s); };
        return P('M' + p(-5, 9) + 'C' + p(-5, 3) + ' ' + p(-4.4, 0) + ' ' + p(0, 0) + 'C' + p(4.4, 0) + ' ' + p(5, 3) + ' ' + p(5, 9) +
            'L' + p(6.6, 11) + 'L' + p(-6.6, 11) + 'Z', c) + C(x, y + 12.6 * s, 1.7 * s, c);
    };
    // A small lock: a body and a shackle.
    var lock = function (x, y, c) {
        return R(x - 5, y, 10, 8, c, 2) + '<path d="M' + (x - 3) + ' ' + y + 'v-2.4a3 3 0 0 1 6 0v2.4" class="astrokeonly"/>';
    };
    // One story row: a dot (Focus green, or plain), a title, and the bell it rings at the end of the row.
    var story = function (y, dot, title_w, rings) {
        return C(12, y + 2, 2.4, dot) + B(19, y, title_w, rings ? 'ab' : 'al') + B(19, y + 7, title_w * 0.7, 'al', 3) +
            (rings ? bell(106, y - 3.5, 'aa', 0.68) : C(106, y + 2.6, 1.6, 'al'));
    };
    var head = function (x, y, c, s) {
        s = s || 1;
        return C(x, y, 4.2 * s, c) + P('M' + (x - 7 * s) + ' ' + (y + 12 * s) + 'a' + (7 * s) + ' ' + (6.4 * s) + ' 0 0 1 ' + (14 * s) + ' 0z', c);
    };

    var art = {

        // Off: the stories still come in, and nothing rings.
        'notify-off': function () {
            return page() + story(10, 'al', 56) + story(28, 'al', 64) + story(46, 'al', 50) +
                C(96, 50, 14, 'ap') + bell(96, 39, 'ak', 1.2) + P('M85 38l22 24', 'astrokewide');
        },

        // Every new story: each one rings.
        'notify-every': function () {
            return page() + story(8, 'ak', 56, true) + story(24, 'ak', 66, true) + story(40, 'ak', 48, true) + story(56, 'ak', 60, true);
        },

        // Only Focus stories: the green ones ring, the rest come in quietly.
        'notify-focus': function () {
            return page() + story(8, 'ag', 56, true) + story(24, 'al', 66) + story(40, 'ag', 48, true) + story(56, 'al', 60);
        },

        // Same as the folder it's in: the outer folder's rule, carried down.
        'notify-same': function () {
            return page() + R(8, 7, 26, 4, 'ak', 1) + R(8, 9, 40, 16, 'as', 3) + bell(28, 11, 'aa', 0.75) +
                P('M18 27v14h10', 'aline') + R(30, 34, 82, 34, 'as', 4) + B(38, 42, 40, 'ab') + B(38, 52, 52, 'al', 3) + bell(100, 38, 'aa', 0.75);
        },

        // Assigned teammates: the ones looking after the folder, each with the check Coverage gives an assignment.
        // The heads sit where reader_preferences_art.js team_row puts them, so the three cards line up.
        'who-assigned': function () {
            var out = [page()];
            _.each([16, 38, 60, 82, 104], function (x, i) {
                var on = i == 1 || i == 3;
                out.push(head(x, 25, on ? 'aa' : 'al', 1.15));
                if (on) out.push(C(x + 8, 22, 4.6, 'ap') + C(x + 8, 22, 3.8, 'ag') + P('M' + (x + 6.2) + ' 22l1.3 1.4l2.4-2.7', 'astroke'));
            });
            return out.join('');
        },

        // Optional: each teammate can turn it off with their own switch.
        'rule-optional': function () {
            var out = [page()];
            _.each([[24, true], [60, false], [96, true]], function (spot) {
                out.push(head(spot[0], 14, 'ak'));
                out.push(R(spot[0] - 11, 42, 22, 12, spot[1] ? 'ag' : 'al', 6));
                out.push(C(spot[1] ? spot[0] + 5 : spot[0] - 5, 48, 4.4, 'aw'));
            });
            return out.join('');
        },

        // Required: everyone gets it, and the switch is locked.
        'rule-required': function () {
            var out = [page()];
            _.each([24, 60, 96], function (x) {
                out.push(head(x, 14, 'ak'));
                out.push(R(x - 11, 42, 22, 12, 'ag', 6));
                out.push(C(x + 5, 48, 4.4, 'aw'));
            });
            return out.join('') + C(104, 62, 9, 'ap') + lock(104, 60, 'ab');
        }
    };

    return {
        draw: function (name) {
            if (!art[name]) return NEWSBLUR.PreferencesArt.draw(name);
            return '<svg class="NB-pref-art-svg" viewBox="0 0 120 76" preserveAspectRatio="xMidYMid slice" aria-hidden="true" focusable="false">' + art[name]() + '</svg>';
        }
    };

})();
