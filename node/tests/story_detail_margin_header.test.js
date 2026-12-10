// story_detail_margin_header.test.js: verifies Margin story detail header CSS cascade against
// reader.css .NB-pref-story-position-* rules so metadata (feed title, date, author, tags) and the
// title stay aligned across a single vertical divider in Left, Center, Right, and Full width.
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const assert = require('node:assert/strict');

const root = path.resolve(__dirname, '..', '..');

function strip_comments(css) {
    return css.replace(/\/\*[\s\S]*?\*\//g, '');
}

// Parse top-level and nested CSS rules (including @container / @media blocks) into flat
// { selector, declarations, at_rules, order } records so we can evaluate real cascade winners.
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
                if (!p) {
                    out.push(c);
                } else if (c.includes('&')) {
                    out.push(c.replace(/&/g, p));
                } else {
                    out.push(p + ' ' + c);
                }
            }
        }
        return out.join(', ');
    }

    function walk(src, parent_sel, at_rules) {
        let i = 0;
        let decl_buf = '';
        while (i < src.length) {
            const ch = src[i];
            if (ch === '{') {
                // Header before '{' may have preceding declarations separated by ';'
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
                // Find matching '}'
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
                    const full_sel = expand_selector(parent_sel, header);
                    walk(body, full_sel, at_rules);
                }
                i = j;
                continue;
            }
            decl_buf += ch;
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

    walk(clean, '', []);
    return rules;
}

// Compute CSS specificity [ids, classes, elements] for a selector (expanding :is() to max branch).
function selector_specificity(sel) {
    let s = sel.trim();
    let max_spec = [0, 0, 0];

    // Replace :is(...) / :not(...) / :has(...) with their highest-specificity argument.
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

    // :where(...) contributes zero specificity
    s = s.replace(/:where\([^()]*\)/g, ' ');
    // Strip pseudo-elements (counted as elements)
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

function compare_spec(a, b) {
    for (let i = 0; i < 3; i++) {
        if (a[i] !== b[i]) return a[i] - b[i];
    }
    return 0;
}

// Match a simple ancestor chain of DOM elements [{ tag, classes }...] against a compound CSS selector.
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
        if (tok === '>') {
            return match_at(tok_idx - 1, node_idx) && true;
        }
        if (!compound_matches(tok, chain[node_idx])) return false;
        if (tok_idx === 0) return true;
        if (tokens[tok_idx - 1] === '>') {
            return match_at(tok_idx - 2, node_idx - 1);
        }
        for (let next = node_idx - 1; next >= 0; next--) {
            if (match_at(tok_idx - 1, next)) return true;
        }
        return false;
    }

    return match_at(tokens.length - 1, chain.length - 1);
}

function expand_shorthand_margins(prop, val) {
    if (prop === 'margin-left' || prop === 'margin-inline-start') return { 'margin-left': val };
    if (prop === 'margin-right' || prop === 'margin-inline-end') return { 'margin-right': val };
    if (prop === 'margin') {
        const parts = val.split(/\s+/);
        if (parts.length === 1) return { 'margin-left': parts[0], 'margin-right': parts[0] };
        if (parts.length === 2) return { 'margin-left': parts[1], 'margin-right': parts[1] };
        if (parts.length === 3) return { 'margin-left': parts[1], 'margin-right': parts[1] };
        if (parts.length >= 4) return { 'margin-left': parts[3], 'margin-right': parts[1] };
    }
    return { [prop]: val };
}

function compute_styles(all_rules, chain, allowed_at_fn) {
    const winners = {};
    for (const rule of all_rules) {
        if (rule.at_rules.some((at) => !allowed_at_fn(at))) continue;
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

function story_chain(position_class, leaf_classes) {
    return [
        { tag: 'body', classes: ['NB-sd-header-margin', 'NB-sd-msize-s', position_class] },
        { tag: 'div', classes: ['NB-feed-story'] },
        { tag: 'div', classes: ['NB-feed-story-header'] },
        { tag: 'div', classes: ['NB-feed-story-header-info'] },
        { tag: 'div', classes: leaf_classes },
    ];
}

const wide_container = (at) => at.startsWith('@container');

test('Margin header date-line and preface both clear story-position auto margins in Center and Right', () => {
    const rules = load_story_detail_rules();

    for (const pos of ['NB-pref-story-position-center', 'NB-pref-story-position-right']) {
        const preface = compute_styles(rules, story_chain(pos, ['NB-feed-story-preface']), wide_container);
        const dateline = compute_styles(rules, story_chain(pos, ['NB-feed-story-date-line']), wide_container);
        const title = compute_styles(rules, story_chain(pos, ['NB-feed-story-title-container']), wide_container);

        assert.equal(
            dateline['margin-left'],
            '0',
            `${pos}: date-line margin-left must be 0 (not auto from reader.css) so date/author align with feed title`
        );
        assert.equal(
            dateline['margin-right'],
            '0',
            `${pos}: date-line margin-right must be 0 (not auto from reader.css) so border does not split`
        );
        assert.equal(preface['margin-left'], '0', `${pos}: preface margin-left must be 0`);
        assert.equal(preface['margin-right'], '0', `${pos}: preface margin-right must be 0`);
        assert.equal(
            title['margin-left'],
            '0',
            `${pos}: title container must stay next to metadata divider, not float away via margin: 0 auto`
        );
        assert.equal(title['margin-right'], '0', `${pos}: title container margin-right must be 0`);
    }
});

test('Margin header uses a single divider and auto-fits the left metadata column with a max cap', () => {
    const rules = load_story_detail_rules();
    const header_info_chain = [
        { tag: 'body', classes: ['NB-sd-header-margin', 'NB-sd-msize-s', 'NB-pref-story-position-center'] },
        { tag: 'div', classes: ['NB-feed-story'] },
        { tag: 'div', classes: ['NB-feed-story-header'] },
        { tag: 'div', classes: ['NB-feed-story-header-info'] },
    ];
    const header_info = compute_styles(rules, header_info_chain, wide_container);
    const preface = compute_styles(
        rules,
        story_chain('NB-pref-story-position-center', ['NB-feed-story-preface']),
        wide_container
    );
    const dateline = compute_styles(
        rules,
        story_chain('NB-pref-story-position-center', ['NB-feed-story-date-line']),
        wide_container
    );
    const title = compute_styles(
        rules,
        story_chain('NB-pref-story-position-center', ['NB-feed-story-title-container']),
        wide_container
    );

    // Header unit aligns as one centered 700px block matching .NB-story-content-positioning-wrapper.
    assert.equal(header_info['margin-left'], 'auto', 'Margin header-info must center as one unit in Center position');
    assert.equal(header_info['margin-right'], 'auto', 'Margin header-info must center as one unit in Center position');
    assert.equal(header_info['max-width'], '700px', 'Margin header-info must match the 700px story body width');

    // Left column auto-fits its widest metadata item with a cap instead of a rigid fixed track.
    assert.match(
        header_info['grid-template-columns'] || '',
        /fit-content\(\d+px\)/,
        'Margin left metadata column should auto-fit up to a max cap (fit-content)'
    );

    // Single vertical divider on the title side so preface and zoomed date-line can never split the border.
    assert.ok(
        !preface['border-inline-end'] || preface['border-inline-end'] === 'none',
        'preface should not draw a separate split border'
    );
    assert.ok(
        !dateline['border-inline-end'] || dateline['border-inline-end'] === 'none',
        'date-line should not draw a separate split border'
    );
    assert.match(
        title['border-inline-start'] || '',
        /1px solid/,
        'title container should draw the single continuous vertical divider'
    );
});
