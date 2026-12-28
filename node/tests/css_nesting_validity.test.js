// css_nesting_validity.test.js: guards against nesting a `body` selector inside an ancestor
// `body` rule (or `html` inside `html`), which LightningCSS lowers into redundant/malformed
// `body... :is(body ...)` selectors that break older CSS engines and bloat compiled stylesheets.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');

const css_root = path.resolve(__dirname, '..', '..', 'media', 'css');

function list_css_files(dir) {
    let files = [];
    for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
        const full_path = path.join(dir, entry.name);
        if (entry.isDirectory()) {
            files = files.concat(list_css_files(full_path));
        } else if (entry.name.endsWith('.css')) {
            files.push(full_path);
        }
    }
    return files.sort();
}

function find_nested_root_selectors(file_path) {
    const src = fs.readFileSync(file_path, 'utf8');
    const stack = [];
    const violations = [];
    let buf = '';
    let line = 1;
    let buf_line = 1;

    for (let i = 0; i < src.length; i += 1) {
        const ch = src[i];
        if (ch === '\n') {
            line += 1;
            buf += ch;
            continue;
        }
        if (ch === '/' && src[i + 1] === '*') {
            i += 2;
            while (i < src.length && !(src[i] === '*' && src[i + 1] === '/')) {
                if (src[i] === '\n') line += 1;
                i += 1;
            }
            i += 1;
            continue;
        }
        if (ch === '"' || ch === "'") {
            const quote = ch;
            buf += ch;
            i += 1;
            while (i < src.length && src[i] !== quote) {
                if (src[i] === '\\') {
                    buf += src[i] + (src[i + 1] || '');
                    i += 2;
                    continue;
                }
                if (src[i] === '\n') line += 1;
                buf += src[i];
                i += 1;
            }
            if (i < src.length) buf += src[i];
            continue;
        }
        if (ch === '{') {
            const selector = buf.trim();
            const is_at_rule = selector.startsWith('@');
            const has_body = !is_at_rule && /(^|[\s,>+~(:])body(?=$|[\s.,#:\[>+~)])/.test(selector);
            const has_html = !is_at_rule && /(^|[\s,>+~(:])html(?=$|[\s.,#:\[>+~)])/.test(selector);
            const ancestor_body = stack.find((entry) => entry.has_body);
            const ancestor_html = stack.find((entry) => entry.has_html);

            if (has_body && ancestor_body) {
                violations.push({
                    type: 'body-in-body',
                    file: path.relative(css_root, file_path),
                    line: buf_line,
                    ancestor_line: ancestor_body.line,
                    selector: selector.replace(/\s+/g, ' ').slice(0, 120),
                });
            }
            if (has_html && ancestor_html) {
                violations.push({
                    type: 'html-in-html',
                    file: path.relative(css_root, file_path),
                    line: buf_line,
                    ancestor_line: ancestor_html.line,
                    selector: selector.replace(/\s+/g, ' ').slice(0, 120),
                });
            }

            stack.push({ has_body, has_html, line: buf_line });
            buf = '';
            buf_line = line;
            continue;
        }
        if (ch === '}') {
            stack.pop();
            buf = '';
            buf_line = line;
            continue;
        }
        if (ch === ';') {
            buf = '';
            buf_line = line;
            continue;
        }
        if (buf.trim() === '' && !/\s/.test(ch)) {
            buf_line = line;
        }
        buf += ch;
    }

    return violations;
}

test('no CSS stylesheet nests body inside body or html inside html', () => {
    const violations = [];
    for (const file_path of list_css_files(css_root)) {
        violations.push(...find_nested_root_selectors(file_path));
    }
    assert.equal(
        violations.length,
        0,
        `Found ${violations.length} nested body/html selectors:\n` +
            violations
                .slice(0, 20)
                .map((v) => `  ${v.file}:${v.line} (${v.type}, inside line ${v.ancestor_line}): ${v.selector}`)
                .join('\n')
    );
});
