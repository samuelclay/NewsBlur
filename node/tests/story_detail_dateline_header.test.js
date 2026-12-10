// story_detail_dateline_header.test.js: verifies Dateline story detail header keeps its byline
// flush with the headline in Center/Right story positions (no auto-margin indent on short feeds),
// keeps leaf + headline + byline aligned as one unit with the story body, and zeroes
// a.NB-feed-story-title margin-top inside flex/grid headers (Dateline, Byline) so the unread/focus
// dot (.NB-feed-story-sentiment) stays vertically centered on line 1 of the headline.
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const assert = require('node:assert/strict');

const root = path.resolve(__dirname, '..', '..');

function strip_comments(css) {
    return css.replace(/\/\*[\s\S]*?\*\//g, '');
}

function parse_css_rules(css) {
    const clean = strip_comments(css);
    const rules = [];
    let order = 0;

    function expand_selector(parent, child) {
        const parents = parent ? parent.split(',').map((s) => s.trim()) : [''];
        const children = child.split(',').map((s) => s.trim());
        const out = [];
        for (const p of parents) {
            for (const c of children) {
                if (!p) out.push(c);
                else if (c.includes('&')) out.push(c.replace(/&/g, p));
                else out.push(p + ' ' + c);
            }
        }
        return out.join(', ');
    }

    function parse_decls(text) {
        const out = [];
        for (const chunk of text.split(';')) {
            const idx = chunk.indexOf(':');
            if (idx === -1) continue;
            const prop = chunk.slice(0, idx).trim().toLowerCase();
            let val = chunk.slice(idx + 1).trim();
            if (!prop || !val) continue;
            const important = /!important\s*$/i.test(val);
            val = val.replace(/\s*!important\s*$/i, '').trim();
            out.push({ prop, val, important });
        }
        return out;
    }

    function walk(src, parent_sel, at_rules) {
        let i = 0;
        let decl_buf = '';
        while (i < src.length) {
            if (src[i] === '{') {
                const semi = decl_buf.lastIndexOf(';');
                if (semi !== -1 && parent_sel) {
                    const before = decl_buf.slice(0, semi + 1).trim();
                    if (before) {
                        rules.push({
                            selector: parent_sel,
                            declarations: parse_decls(before),
                            at_rules: at_rules.slice(),
                            order: order++,
                        });
                    }
                    decl_buf = decl_buf.slice(semi + 1);
                }
                const header = decl_buf.trim();
                decl_buf = '';
                let depth = 1;
                let j = i + 1;
                while (j < src.length && depth > 0) {
                    if (src[j] === '{') depth++;
                    else if (src[j] === '}') depth--;
                    j++;
                }
                const body = src.slice(i + 1, j - 1);
                if (header.startsWith('@')) {
                    walk(body, parent_sel, at_rules.concat(header));
                } else {
                    walk(body, expand_selector(parent_sel, header), at_rules);
                }
                i = j;
                continue;
            }
            decl_buf += src[i];
            i++;
        }
        if (parent_sel && decl_buf.trim()) {
            const decls = parse_decls(decl_buf);
            if (decls.length) {
                rules.push({
                    selector: parent_sel,
                    declarations: decls,
                    at_rules: at_rules.slice(),
                    order: order++,
                });
            }
        }
    }

    walk(clean, '', []);
    return rules;
}

function compare_spec(a, b) {
    for (let i = 0; i < 3; i++) {
        if (a[i] !== b[i]) return a[i] - b[i];
    }
    return 0;
}

function selector_specificity(sel) {
    let s = sel.trim();
    let max_spec = [0, 0, 0];
    const pseudo_re = /:(?:is|not|has)\(([^()]*)\)/g;
    let m;
    while ((m = pseudo_re.exec(s)) !== null) {
        let best = [0, 0, 0];
        for (const branch of m[1].split(',')) {
            const sp = selector_specificity(branch);
            if (compare_spec(sp, best) > 0) best = sp;
        }
        max_spec[0] += best[0];
        max_spec[1] += best[1];
        max_spec[2] += best[2];
        s = s.slice(0, m.index) + ' ' + s.slice(m.index + m[0].length);
        pseudo_re.lastIndex = 0;
    }
    s = s.replace(/:where\([^()]*\)/g, ' ');
    const pseudo_els = s.match(/::[a-zA-Z-]+/g) || [];
    max_spec[2] += pseudo_els.length;
    s = s.replace(/::[a-zA-Z-]+/g, ' ');

    const ids = s.match(/#[a-zA-Z0-9_-]+/g) || [];
    const classes = s.match(/\.[a-zA-Z0-9_-]+|\[[^\]]+\]|:[a-zA-Z-]+/g) || [];
    const stripped = s
        .replace(/#[a-zA-Z0-9_-]+/g, ' ')
        .replace(/\.[a-zA-Z0-9_-]+/g, ' ')
        .replace(/\[[^\]]+\]/g, ' ')
        .replace(/:[a-zA-Z-]+/g, ' ')
        .replace(/[>+~*]/g, ' ');
    const elements = stripped.trim() ? stripped.trim().split(/\s+/).filter((t) => /^[a-zA-Z]/.test(t)) : [];

    max_spec[0] += ids.length;
    max_spec[1] += classes.length;
    max_spec[2] += elements.length;
    return max_spec;
}

function expand_is_branches(selector) {
    const m = selector.match(/:is\(([^()]*)\)/);
    if (!m) return [selector];
    const results = [];
    for (const branch of m[1].split(',')) {
        const replaced = selector.slice(0, m.index) + branch.trim() + selector.slice(m.index + m[0].length);
        results.push(...expand_is_branches(replaced));
    }
    return results;
}

function compound_matches(compound, node) {
    const cleaned = compound.trim();
    if (!cleaned || cleaned === '*') return true;
    if (/^[\d%]|[:[#]/.test(cleaned)) return false;
    const tag_match = cleaned.match(/^([a-zA-Z][a-zA-Z0-9-]*)/);
    if (tag_match && tag_match[1].toLowerCase() !== node.tag) return false;
    const classes = cleaned.match(/\.[a-zA-Z0-9_-]+/g) || [];
    for (const cls of classes) {
        if (!node.classes.includes(cls.slice(1))) return false;
    }
    return true;
}

function selector_matches_chain(selector, chain) {
    const tokens = selector
        .replace(/\s*>\s*/g, ' > ')
        .trim()
        .split(/\s+/);
    if (!tokens.length) return false;

    function match_at(tok_idx, node_idx) {
        if (tok_idx < 0) return true;
        if (node_idx < 0) return false;
        const tok = tokens[tok_idx];
        if (tok === '>') return match_at(tok_idx - 1, node_idx);
        if (!compound_matches(tok, chain[node_idx])) return false;
        if (tok_idx === 0) return true;
        if (tokens[tok_idx - 1] === '>') return match_at(tok_idx - 2, node_idx - 1);
        for (let next = node_idx - 1; next >= 0; next--) {
            if (match_at(tok_idx - 1, next)) return true;
        }
        return false;
    }

    return match_at(tokens.length - 1, chain.length - 1);
}

function expand_shorthand_margins(prop, val) {
    if (prop === 'margin-top') return { 'margin-top': val };
    if (prop === 'margin-left' || prop === 'margin-inline-start') return { 'margin-left': val };
    if (prop === 'margin-right' || prop === 'margin-inline-end') return { 'margin-right': val };
    if (prop === 'margin') {
        const parts = val.split(/\s+/);
        if (parts.length === 1) return { 'margin-top': parts[0], 'margin-left': parts[0], 'margin-right': parts[0] };
        if (parts.length === 2) return { 'margin-top': parts[0], 'margin-left': parts[1], 'margin-right': parts[1] };
        if (parts.length === 3) return { 'margin-top': parts[0], 'margin-left': parts[1], 'margin-right': parts[1] };
        if (parts.length >= 4) return { 'margin-top': parts[0], 'margin-left': parts[3], 'margin-right': parts[1] };
    }
    return { [prop]: val };
}

function compute_styles(all_rules, chain) {
    const winners = {};
    for (const rule of all_rules) {
        if (rule.at_rules.length > 0) continue;
        for (const raw_sel of rule.selector.split(',')) {
            const branches = expand_is_branches(raw_sel.trim());
            for (const branch of branches) {
                if (!selector_matches_chain(branch, chain)) continue;
                const spec = selector_specificity(raw_sel.trim());
                for (const d of rule.declarations) {
                    const expanded = expand_shorthand_margins(d.prop, d.val);
                    for (const [k, v] of Object.entries(expanded)) {
                        const prev = winners[k];
                        const cur = { val: v, important: d.important, spec, order: rule.order };
                        if (!prev) {
                            winners[k] = cur;
                        } else if (cur.important !== prev.important) {
                            if (cur.important) winners[k] = cur;
                        } else {
                            const cmp = compare_spec(cur.spec, prev.spec);
                            if (cmp > 0 || (cmp === 0 && cur.order >= prev.order)) {
                                winners[k] = cur;
                            }
                        }
                    }
                }
            }
        }
    }
    const out = {};
    for (const [k, v] of Object.entries(winners)) out[k] = v.val;
    return out;
}

function load_story_detail_rules() {
    const files = [
        'media/css/reader/reader.css',
        'media/css/reader/story_detail/_base.css',
        'media/css/reader/story_detail/header.css',
        'media/css/reader/story_detail/headers.css',
    ];
    let combined = [];
    let offset = 0;
    for (const file of files) {
        const css = fs.readFileSync(path.join(root, file), 'utf8');
        for (const r of parse_css_rules(css)) {
            r.order += offset;
            combined.push(r);
        }
        offset += 100000;
    }
    return combined;
}

function header_chain(header_class, position_class, extra_nodes) {
    return [
        { tag: 'body', classes: [header_class, position_class] },
        { tag: 'div', classes: ['NB-feed-story'] },
        { tag: 'div', classes: ['NB-feed-story-header'] },
        { tag: 'div', classes: ['NB-feed-story-header-info'] },
        ...extra_nodes,
    ];
}

test('Dateline header keeps byline and title flush-left inside a single story-position aligned unit', () => {
    const rules = load_story_detail_rules();

    for (const pos of ['NB-pref-story-position-center', 'NB-pref-story-position-right']) {
        const title = compute_styles(
            rules,
            header_chain('NB-sd-header-dateline', pos, [{ tag: 'div', classes: ['NB-feed-story-title-container'] }])
        );
        const dateline = compute_styles(
            rules,
            header_chain('NB-sd-header-dateline', pos, [{ tag: 'div', classes: ['NB-feed-story-date-line'] }])
        );
        const header_info = compute_styles(rules, header_chain('NB-sd-header-dateline', pos, []));

        assert.equal(
            dateline['margin-left'],
            '0',
            `${pos}: Dateline byline must clear reader.css auto left margin so short feeds stay flush with headline`
        );
        assert.equal(dateline['margin-right'], '0', `${pos}: Dateline byline margin-right must be 0`);
        assert.equal(title['margin-left'], '0', `${pos}: Dateline title must stay flush against calendar leaf`);
        assert.equal(title['margin-right'], '0', `${pos}: Dateline title margin-right must be 0`);
        assert.equal(header_info['max-width'], '700px', `${pos}: Dateline header-info must match 700px story body`);
        assert.equal(header_info['margin-left'], 'auto', `${pos}: Dateline header-info must align as one unit`);
    }
});

test('Flex/grid headers (Dateline, Byline) zero a.NB-feed-story-title margin-top so unread dot centers on line 1', () => {
    const rules = load_story_detail_rules();

    for (const header_class of ['NB-sd-header-dateline', 'NB-sd-header-byline']) {
        const title_link = compute_styles(
            rules,
            header_chain(header_class, 'NB-pref-story-position-center', [
                { tag: 'div', classes: ['NB-feed-story-title-container'] },
                { tag: 'a', classes: ['NB-feed-story-title'] },
            ])
        );
        assert.equal(
            title_link['margin-top'],
            '0',
            `${header_class}: a.NB-feed-story-title margin-top must be 0 inside flex/grid title container so .NB-feed-story-sentiment aligns with line 1`
        );
    }
});
