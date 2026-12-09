// make_collation_tables.cjs writes apps/reorganize/collation_tables.json, the letter orders
// apps/reorganize/collation.py sorts with, read out of Intl.Collator(language, {sensitivity: "base",
// numeric: true}) for each interface language in localization/languages.json: the order the web's
// Reorganize with AI review sorted in before the server worked it out.
//
// For each language it records the letters of the scripts site titles are written in, grouped as the
// collator ranks them (letters in one group sort as equals), the letters that sort as two letters
// (ß as "ss", Arabic آ as two alefs), and the marks, spaces and punctuation it ignores (Thai ignores
// spaces and punctuation). Hangul is ranked by its jamo, which collation.py splits each syllable into
// as ICU does. Han is represented by one letter, which says where the script sorts; collation.py
// orders Han letters among themselves by code point.
//
// Run it with the node the web's order should match, from the repository root:
//     node utils/make_collation_tables.cjs
const fs = require('node:fs');
const path = require('node:path');

const ROOT = path.join(__dirname, '..');
const LANGUAGES = Object.keys(JSON.parse(fs.readFileSync(path.join(ROOT, 'localization/languages.json'), 'utf8')));
const OUTPUT = path.join(ROOT, 'apps/reorganize/collation_tables.json');

// The scripts site titles are written in for the interface languages, plus Greek, with the combining
// marks that write them, and the Hangul jamo.
const RANGES = [
    [0x0041, 0x005a], [0x0061, 0x007a], [0x00c0, 0x024f], [0x1e00, 0x1eff], [0x0300, 0x036f],
    [0x0370, 0x03ff], [0x0400, 0x04ff], [0x0591, 0x05c7], [0x05d0, 0x05ea], [0x0610, 0x061a],
    [0x0620, 0x065f], [0x0670, 0x06d3], [0x0900, 0x097f], [0x0e01, 0x0e4e], [0x1100, 0x11ff],
    [0x3041, 0x3096], [0x3099, 0x309c], [0x30a1, 0x30fa], [0x30fc, 0x30fc],
];
// Spaces, punctuation and symbols, checked only for whether the language ignores them.
const PUNCTUATION_RANGES = [
    [0x0020, 0x002f], [0x003a, 0x0040], [0x005b, 0x0060], [0x007b, 0x007e], [0x00a0, 0x00bf],
    [0x00d7, 0x00d7], [0x00f7, 0x00f7], [0x2000, 0x206f], [0x20a0, 0x20c0], [0x2190, 0x2199],
    [0x2600, 0x2667], [0x2713, 0x2717], [0x3000, 0x303f], [0xfeff, 0xfeff],
];
// collation.py places every Han letter where this one sorts.
const HAN_ANCHOR = '\u4e00';

function range_letters([first, last]) {
    const found = [];
    for (let code = first; code <= last; code++) {
        const char = String.fromCodePoint(code);
        if (/[\p{L}\p{M}]/u.test(char)) found.push(char);
    }
    return found;
}

function letters() {
    return RANGES.flatMap(range_letters).concat([HAN_ANCHOR]);
}

function punctuation() {
    const found = [];
    for (const [first, last] of PUNCTUATION_RANGES) {
        for (let code = first; code <= last; code++) found.push(String.fromCodePoint(code));
    }
    return found;
}

function pairs(chars) {
    return chars.flatMap(a => chars.map(b => a + b));
}

// The two letters a letter can sort as: "ss" for ß or "ae" for æ among the Latin letters, and any two
// letters of its own range in a script small enough to try them all, such as Arabic آ as two alefs.
// Letters the order ignores are left out, or every letter would equal itself and an ignored mark.
const LATIN_PAIRS = pairs([...'abcdefghijklmnopqrstuvwxyz']);
const LARGEST_RANGE_TRIED = 100;
function candidate_pairs(char, ignorable) {
    const code = char.codePointAt(0);
    if ((code >= 0x00c0 && code <= 0x024f) || (code >= 0x1e00 && code <= 0x1eff)) return LATIN_PAIRS;
    const range = RANGES.find(([first, last]) => code >= first && code <= last);
    if (!range || code < 0x0590) return [];
    const own = range_letters(range).filter(other => !ignorable.has(other));
    return own.length <= LARGEST_RANGE_TRIED ? pairs(own) : [];
}

function table(language) {
    const collator = new Intl.Collator(language, { sensitivity: 'base', numeric: true });
    const ignorable = new Set(letters().concat(punctuation()).filter(char => collator.compare(char, '') === 0));
    const expansions = {}, ranked = [];
    for (const char of letters()) {
        if (ignorable.has(char)) continue;
        const pair = candidate_pairs(char, ignorable).find(candidate => collator.compare(char, candidate) === 0);
        if (pair) expansions[char] = pair;
        else ranked.push(char);
    }
    ranked.sort((a, b) => collator.compare(a, b) || a.codePointAt(0) - b.codePointAt(0));
    const groups = [];
    for (const char of ranked) {
        const last = groups[groups.length - 1];
        if (last && collator.compare(last[0], char) === 0) last.push(char);
        else groups.push([char]);
    }
    return { groups: groups.map(group => group.join('')), expansions, ignorable: [...ignorable].join('') };
}

// Languages whose orders are the same share one table.
const tables = [], languages = {};
for (const language of LANGUAGES) {
    const made = JSON.stringify(table(language));
    let index = tables.indexOf(made);
    if (index === -1) index = tables.push(made) - 1;
    languages[language] = index;
}
const output = {
    generated_by: 'utils/make_collation_tables.cjs with node ' + process.version,
    han_anchor: HAN_ANCHOR,
    languages,
    tables: tables.map(made => JSON.parse(made)),
};
fs.writeFileSync(OUTPUT, JSON.stringify(output, null, 1) + '\n');
console.log(`${LANGUAGES.length} languages, ${tables.length} tables, ${fs.statSync(OUTPUT).size} bytes`);
