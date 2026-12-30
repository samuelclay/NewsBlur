Mercury = require('@jocmp/mercury-parser')
dns = require 'node:dns/promises'
http = require 'node:http'
https = require 'node:https'
net = require 'node:net'
log = require './log.js'

# original_text.coffee: match the public network boundary in utils/url_safety.py.
reserved = new net.BlockList()
for [network, prefix] in [
    ['0.0.0.0', 8], ['10.0.0.0', 8], ['100.64.0.0', 10], ['127.0.0.0', 8]
    ['169.254.0.0', 16], ['172.16.0.0', 12], ['192.0.0.0', 24], ['192.0.2.0', 24]
    ['192.88.99.0', 24], ['192.168.0.0', 16], ['198.18.0.0', 15], ['198.51.100.0', 24]
    ['203.0.113.0', 24], ['224.0.0.0', 3]
]
    reserved.addSubnet network, prefix
global_v6 = new net.BlockList()
global_v6.addSubnet '2000::', 3, 'ipv6'
for [network, prefix] in [['2001::', 23], ['2001:db8::', 32], ['2002::', 16], ['3fff::', 20]]
    reserved.addSubnet network, prefix, 'ipv6'

is_public = ({address, family}) ->
    return false unless net.isIP(address) == family
    return !reserved.check(address) if family == 4
    family == 6 and global_v6.check(address, 'ipv6') and !reserved.check(address, 'ipv6')

request_page = (url, signal) ->
    unless url.protocol in ['http:', 'https:'] and !url.username and !url.password
        throw new Error 'Invalid article URL'
    hostname = url.hostname.replace(/^\[|\]$/g, '')
    family = net.isIP hostname
    addresses = if family then [{address: hostname, family}] else await dns.lookup hostname, all: true
    unless addresses.length and addresses.every(is_public)
        throw new Error 'Expected a public destination'

    # Keep the host for TLS and the Host header but never resolve it twice. original_text.coffee
    options =
        agent: false
        signal: signal
        headers:
            'User-Agent': 'NewsBlur Text Fetcher'
            'Accept': 'text/html, application/xhtml+xml, text/plain'
        lookup: (host, opts, callback) ->
            return callback(null, addresses) if opts.all
            callback null, addresses[0].address, addresses[0].family

    transport = if url.protocol == 'https:' then https else http
    new Promise (resolve, reject) ->
        transport.get(url, options, resolve).once 'error', reject

article_charset = (content_type, body) ->
    return 'utf-8' if body[0] == 0xef and body[1] == 0xbb and body[2] == 0xbf
    return 'utf-16le' if body[0] == 0xff and body[1] == 0xfe
    return 'utf-16be' if body[0] == 0xfe and body[1] == 0xff

    parameter = /;\s*charset\s*=\s*["']?([\w.-]+)/i
    header = parameter.exec(content_type)?[1]
    return header if header or !/^(text\/html|application\/xhtml\+xml)\b/i.test(content_type)

    # original_text.coffee: HTML declares its encoding within the first 1024 bytes.
    html_start = body.toString('latin1', 0, 1024).replace(/<!--[\s\S]*?-->/g, '')
    for tag in html_start.match(/<meta\s+[^>]*>/gi) or []
        attrs = Object.create(null)
        for match from tag.matchAll(/\s+([\w-]+)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))/g)
            attrs[match[1].toLowerCase()] = match[2] ? match[3] ? match[4]
        charset = attrs.charset
        if !charset and attrs['http-equiv']?.toLowerCase() == 'content-type'
            charset = parameter.exec(attrs.content)?[1]
        continue unless charset
        # original_text.coffee: an ASCII meta tag cannot be part of a UTF-16 byte stream.
        return 'utf-8' if /^utf-16(?:le|be)?$/i.test(charset.trim())
        return charset
    undefined

parse_article = (input) ->
    throw new Error 'Invalid article URL' unless typeof input == 'string'
    url = new URL(input)
    signal = AbortSignal.timeout(9000)
    for hop in [0..5]
        response = await request_page(url, signal)
        {statusCode, headers} = response
        if statusCode in [301, 302, 303, 307, 308] and headers.location
            response.destroy()
            url = new URL(headers.location, url)
            continue
        content_type = headers['content-type'] or ''
        unless statusCode == 200 and /^(text\/|application\/xhtml\+xml\b)/i.test(content_type)
            response.destroy()
            throw new Error 'Expected article text'
        chunks = []
        size = 0
        for await chunk from response
            size += chunk.length
            throw new Error 'Article too large' if size > 5 * 1024 * 1024
            chunks.push chunk
        body = Buffer.concat(chunks)
        charset = article_charset(content_type, body)
        try
            decoder = new TextDecoder(charset)
        catch error
            throw error unless error.code == 'ERR_ENCODING_NOT_SUPPORTED'
            decoder = new TextDecoder('utf-8')
        html = decoder.decode(body)
        # Mercury would fetch again for empty HTML or a next-page link. original_text.coffee
        throw new Error 'Empty article' unless html.trim()
        return Mercury.parse(url.href, {html, fetchAllPages: false})
    throw new Error 'Too many redirects'

original_text = (app) =>
    app.get /^\/rss_feeds\/original_text_fetcher\/?$/, (req, res) =>
        res.setHeader 'Content-Type', 'application/json'
        return res.end "OK" if req.query.test

        api_key = process.env.MERCURY_PARSER_API_KEY
        unless api_key and req.header('x-api-key') == api_key
            return res.end JSON.stringify error: "Invalid API key."
        unless req.query.url
            return res.end JSON.stringify error: "Missing `url` query parameter."

        try
            result = await parse_article(req.query.url)
            res.end JSON.stringify result
        catch error
            log.debug "Failed to fetch original text"
            res.end JSON.stringify error: "Failed to fetch original text."

exports.original_text = original_text
