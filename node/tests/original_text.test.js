const assert = require('node:assert/strict');
const test = require('node:test');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const { EventEmitter } = require('node:events');
const { Readable } = require('node:stream');

function text_service({ key = 'test-only', addresses = {}, pages = [] } = {}) {
    const requests = [];
    const parsed = [];
    const lookups = [];
    const transport = {
        get(url, options, callback) {
            requests.push({ url: url.href, options });
            const page = pages.shift();
            assert.ok(page, 'unexpected HTTP request');
            const response = Readable.from([Buffer.from(page.body || '')]);
            response.statusCode = page.location ? 302 : 200;
            response.headers = { 'content-type': page.type || 'text/html', location: page.location };
            callback(response);
            return new EventEmitter();
        },
    };
    const context = {
        exports: {}, URL, Buffer, AbortSignal, TextDecoder,
        process: { env: { NODE_ENV: 'docker', MERCURY_PARSER_API_KEY: key } },
        require(name) {
            if (name === './log.js') return { debug() {} };
            if (name === 'node:http' || name === 'node:https') return transport;
            if (name === 'node:dns/promises') return {
                async lookup(host) {
                    lookups.push(host);
                    return (addresses[host] || []).map(address => ({
                        address, family: address.includes(':') ? 6 : 4,
                    }));
                },
            };
            if (name === '@jocmp/mercury-parser') return {
                async parse(url, options) {
                    parsed.push({ url, options });
                    return { content: 'Extracted article' };
                },
            };
            if (name === 'node:net') return require(name);
            throw new Error('Unexpected dependency ' + name);
        }
    };
    vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../original_text.js'), 'utf8'), context);
    let handler;
    context.exports.original_text({ get(route, callback) { handler = callback; } });
    async function read(query, api_key = 'test-only') {
        let body;
        const res = { setHeader() {}, end(value) { body = value; } };
        await handler({ query, header(name) { if (name === 'x-api-key') return api_key; } }, res);
        return body;
    }
    return { read, parsed, requests, lookups };
}

test('the text service does not let a caller send the parser to a local destination', async () => {
    const { read, parsed, requests } = text_service({
        addresses: { localhost: ['127.0.0.1'], 'mixed.example': ['93.184.216.34', '10.1.2.3'] },
    });
    for (const url of [
        'http://localhost/article', 'https://mixed.example/', 'http://[::1]/', 'http://[::ffff:127.0.0.1]/',
        'file:///article', 'http://169.254.169.254/', 'http://2130706433/', 'https://name@93.184.216.34/',
    ]) {
        assert.ok(JSON.parse(await read({ url })).error);
    }
    assert.deepEqual(parsed, []);
    assert.deepEqual(requests, []);
});

test('a redirect must pass the same address checks before a second connection', async () => {
    const { read, requests, parsed } = text_service({
        addresses: { 'news.example': ['93.184.216.34'], 'next.example': ['fd00::1'] },
        pages: [{ location: 'https://next.example/story' }],
    });
    assert.ok(JSON.parse(await read({ url: 'https://news.example/' })).error);
    assert.equal(requests.length, 1);
    assert.deepEqual(parsed, []);
});

test('pin each connection to the checked addresses and parse only the downloaded HTML', async () => {
    const html = '<article>Story</article>';
    const { read, requests, parsed, lookups } = text_service({
        addresses: { 'news.example': ['93.184.216.34'], 'www.example': ['2606:4700:4700::1111'] },
        pages: [{ location: '//www.example/story?a=1&b=2' }, { body: html }],
    });
    const result = JSON.parse(await read({ url: 'https://news.example/start' }));
    assert.equal(result.content, 'Extracted article');
    assert.equal(requests.length, 2);
    for (const [index, expected] of ['93.184.216.34', '2606:4700:4700::1111'].entries()) {
        const { options, url } = requests[index];
        const lookup = all => new Promise((resolve, reject) => {
            options.lookup(new URL(url).hostname, { all }, (error, value) => error ? reject(error) : resolve(value));
        });
        assert.equal(await lookup(false), expected);
        assert.deepEqual((await lookup(true)).map(entry => entry.address), [expected]);
        assert.ok(!JSON.stringify(options.headers).includes('test-only'));
    }
    assert.deepEqual(lookups, ['news.example', 'www.example']);
    assert.equal(parsed.length, 1);
    assert.equal(parsed[0].url, 'https://www.example/story?a=1&b=2');
    assert.equal(parsed[0].options.html, html);
    assert.equal(parsed[0].options.fetchAllPages, false);
});

test('read article text as UTF-8 when a publisher sends an unknown charset', async () => {
    const html = '<article>Über den Wolken</article>';
    const { read, parsed } = text_service({
        addresses: { 'news.example': ['93.184.216.34'] },
        pages: [{ body: html, type: 'text/html; charset=none' }],
    });
    const result = JSON.parse(await read({ url: 'https://news.example/story' }));
    assert.equal(result.content, 'Extracted article');
    assert.equal(parsed[0].options.html, html);
});

test('use the HTML charset when no encoding was sent in HTTP headers', async () => {
    const html = '<meta charset="windows-1252"><article>Café</article>';
    const { read, parsed } = text_service({
        addresses: { 'news.example': ['93.184.216.34'] },
        pages: [{ body: Buffer.from(html, 'latin1') }],
    });
    await read({ url: 'https://news.example/story' });
    assert.equal(parsed[0].options.html, html);
});

test('preserve UTF-8 with a conflicting meta after a BOM or an ASCII declaration of UTF-16', async () => {
    const bom = Buffer.from([0xef, 0xbb, 0xbf]);
    const first = '<meta charset="iso-8859-1"><article>Café</article>';
    const second = '<meta charset="utf-16"><article>Résumé</article>';
    const { read, parsed } = text_service({
        addresses: { 'news.example': ['93.184.216.34'] },
        pages: [{ body: Buffer.concat([bom, Buffer.from(first)]) }, { body: second }],
    });
    await read({ url: 'https://news.example/first' });
    await read({ url: 'https://news.example/second' });
    assert.deepEqual(parsed.map(page => page.options.html), [first, second]);
});

test('empty responses cannot make Mercury fall back to its own downloader', async () => {
    const { read, parsed, requests } = text_service({
        addresses: { 'news.example': ['93.184.216.34'] },
        pages: [{ body: '' }],
    });
    assert.ok(JSON.parse(await read({ url: 'https://news.example/' })).error);
    assert.equal(requests.length, 1);
    assert.deepEqual(parsed, []);
});

test('health checks stay available while only the exact configured header can fetch', async () => {
    const query = { url: 'https://news.example/', apikey: 'test-only' };
    for (const [key, header] of [['', 'test-only'], ['test-only', ''], ['test-only', 'test-only-extra']]) {
        const { read, requests, parsed, lookups } = text_service({ key });
        assert.equal(await read({ test: '1' }, ''), 'OK');
        assert.ok(JSON.parse(await read(query, header)).error);
        assert.deepEqual(lookups, []);
        assert.deepEqual(requests, []);
        assert.deepEqual(parsed, []);
    }
});
