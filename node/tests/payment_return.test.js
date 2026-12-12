const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

// payment_return.test.js: the page a checkout, a plan switch or a new trial returns to
// (media/js/newsblur/payments/payment_return.js), which polls /profile/is_premium for the plan it was opened for.
function return_page(plan) {
    const requests = [];
    const delayed = [];
    const classes = new Set();
    const continue_link = { href: '/' };
    const found = {
        '.NB-payment-return-site': { each() {} },
        '.NB-payment-return-count': { html() {} },
        '.NB-payment-return-continue': { attr(name, value) { continue_link[name] = value; } },
    };
    const $el = {
        length: 1,
        data: key => (key == 'plan' ? plan : undefined),
        find: selector => found[selector],
        addClass: name => classes.add(name),
    };
    const context = {
        NEWSBLUR: {},
        document: {},
        window: { location: { href: '' } },
        _: {
            bind: (fn, self) => fn.bind(self),
            delay: fn => delayed.push(fn),
            contains: (list, value) => list.includes(value),
            each: (list, fn) => list.forEach(fn),
        },
        jQuery: Object.assign(() => ({ ready() {} }), {
            ajax: options => requests.push(options),
            getQueryString: () => null,
        }),
    };
    vm.runInNewContext(
        fs.readFileSync(path.join(__dirname, '../../media/js/newsblur/payments/payment_return.js'), 'utf8'),
        context
    );
    new context.NEWSBLUR.PaymentReturn($el);
    return {
        requests,
        classes,
        continue_link,
        location: context.window.location,
        // payment_return.test.js: the server's answer to the latest poll, then whatever the page waits to do next.
        answer(data) {
            requests[requests.length - 1].success(data);
            while (delayed.length) delayed.shift()();
        },
    };
}

const waiting = { code: 0, ready: false, plan_active: false };
const ready = { code: 0, ready: true, plan_active: true };
const gave_up = { code: -1, ready: false, plan_active: false };

test('a team purchase waits for the team, then opens the team dialog, and never waits for a plan of its own', () => {
    const page = return_page('team_enterprise');
    page.answer(waiting);
    assert.equal(page.location.href, '');
    page.answer(ready);
    assert.equal(page.location.href, '/?next=team');
    assert.ok(page.requests.length > 1);
    assert.ok(page.requests.every(request => request.url == '/profile/is_premium' && request.data.plan == 'team_enterprise'));
});

test('a team that never shows up still ends on the team dialog, not on the reader', () => {
    const page = return_page('team');
    page.answer(waiting);
    page.answer(gave_up);
    assert.ok(page.classes.has('NB-slow'));
    assert.equal(page.location.href, '');
    assert.equal(page.continue_link.href, '/?next=team');
    assert.ok(page.requests.every(request => request.data.plan == 'team'));
});

test('any other purchase still waits for its own plan and then opens the reader', () => {
    const page = return_page('archive');
    assert.equal(page.requests[0].data.plan, 'archive');
    page.answer(ready);
    assert.equal(page.location.href, '/');

    const slow = return_page('pro');
    slow.answer(gave_up);
    assert.equal(slow.continue_link.href, '/');
});
