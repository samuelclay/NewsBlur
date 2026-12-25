const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

// login_email_from_sso.test.js: the script on the password form (templates/accounts/login.html) that takes the work
// email /sso hands back after "#email=" when no team signs in at its domain (apps/team/sso_find.py login_address).
const template = fs.readFileSync(path.join(__dirname, '../../templates/accounts/login.html'), 'utf8');
const script = template.match(/<script type="text\/javascript" id="NB-login-email-from-sso">([\s\S]*?)<\/script>/)[1];

function login_page(hash, typed) {
    const replaced = [];
    const submitted = [];
    const username = { value: typed || '', form: { submit: () => submitted.push(true) } };
    vm.runInNewContext(script, {
        window: {
            location: { hash, pathname: '/account/login', search: '?next=%2Ffolder%2Fnews' },
            history: { replaceState: (state, title, address) => replaced.push(address) },
        },
        document: { querySelector: selector => (selector === 'input[name="username"]' ? username : null) },
    });
    return { username, replaced, submitted };
}

test('the address handed back fills an empty username field and leaves the location bar', () => {
    const page = login_page('#email=o%22%3Cb%3Ereader%2Bx%2541%26%23%40harbor.example');
    assert.equal(page.username.value, 'o"<b>reader+x%41&#@harbor.example');
    assert.deepEqual(page.replaced, ['/account/login?next=%2Ffolder%2Fnews']);
    assert.deepEqual(page.submitted, []);
});

test('what the person already typed is kept', () => {
    const page = login_page('#email=reader%40harbor.example', 'maya');
    assert.equal(page.username.value, 'maya');
    assert.deepEqual(page.replaced, ['/account/login?next=%2Ffolder%2Fnews']);
});

test('an address that cannot be read fills nothing and still leaves the location bar', () => {
    const page = login_page('#email=%E0%A4%A');
    assert.equal(page.username.value, '');
    assert.deepEqual(page.replaced, ['/account/login?next=%2Ffolder%2Fnews']);
});

test('a page opened without an address changes nothing', () => {
    for (const hash of ['', '#top', '#email', '#emails=reader%40harbor.example']) {
        const page = login_page(hash);
        assert.equal(page.username.value, '');
        assert.deepEqual(page.replaced, []);
    }
});
