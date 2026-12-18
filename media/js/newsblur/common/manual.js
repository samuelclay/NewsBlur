/* manual.js - Filters the sidebar of the public manual pages as you type in the header search
 * (templates/static/manual_base.xhtml, templates/static/_manual_sidebar.xhtml). */

$(document).ready(function () {
    var $input = $('.NB-manual-search-input');
    if (!$input.length) return;

    var $links = $('.NB-manual-side-link');
    var $groups = $('.NB-manual-side-group');

    function filter_links() {
        var query = $.trim($input.val()).toLowerCase();

        $links.each(function () {
            var $link = $(this);
            var matches = !query || $link.text().toLowerCase().indexOf(query) !== -1;
            $link.toggleClass('NB-manual-side-miss', !matches);
        });

        $groups.each(function () {
            var $group = $(this);
            var has_match = $group.find('.NB-manual-side-link').not('.NB-manual-side-miss').length > 0;
            $group.toggleClass('NB-manual-side-empty', !has_match);
            // manual.js: a collapsed group opens while it holds a match, so the match is visible.
            if (query && has_match && $group.is('details')) {
                $group.attr('open', 'open');
            }
        });
    }

    $input.on('input', filter_links);

    $input.on('keydown', function (e) {
        if (e.which !== 13) return;
        var $first = $links.not('.NB-manual-side-miss').first();
        if ($.trim($input.val()) && $first.length) {
            window.location.href = $first.attr('href');
        }
    });
});
