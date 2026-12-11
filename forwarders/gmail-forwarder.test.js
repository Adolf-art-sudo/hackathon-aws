// Run: node --test forwarders/     (no dependencies)
// Tests the forwarder's security gate with made-up headers (nayapay.com is the trusted domain).
const test = require('node:test');
const assert = require('node:assert');
const { checkTrust, htmlToText, buildText, parseCutoff, buildQuery, isAfterCutoff, SEARCH_QUERY_BASE } = require('./gmail-forwarder.gs');

const GOOD_AR = 'mx.google.com;\r\n       dkim=pass header.i=@nayapay.com header.s=sel1 header.b=AbCdEf;\r\n' +
  '       spf=pass (google.com: domain of service@nayapay.com designates 1.2.3.4 as permitted sender) smtp.mailfrom=service@nayapay.com;\r\n' +
  '       dmarc=pass (p=REJECT sp=REJECT dis=NONE) header.from=nayapay.com';

function mail({ ar = GOOD_AR, from = 'NayaPay <service@nayapay.com>', extra = '', body = 'Hi' } = {}) {
  const arHeaders = [].concat(ar).filter(Boolean).map((v) => 'Authentication-Results: ' + v).join('\r\n');
  return 'Delivered-To: owner@example.test\r\n' + arHeaders + '\r\nFrom: ' + from + '\r\nSubject: You got Rs. 1 from ALI KHAN\r\n' +
    extra + '\r\n\r\n' + body;
}

test('genuine NayaPay e-mail is trusted', () => {
  const v = checkTrust(mail());
  assert.strictEqual(v.ok, true, v.reason);
});

test('SPOOFED: dmarc=fail is rejected', () => {
  const v = checkTrust(mail({ ar: GOOD_AR.replace('dmarc=pass', 'dmarc=fail') }));
  assert.strictEqual(v.ok, false);
  assert.match(v.reason, /DMARC/);
});

test('dkim=fail or dkim=none is rejected', () => {
  assert.strictEqual(checkTrust(mail({ ar: GOOD_AR.replace('dkim=pass', 'dkim=fail') })).ok, false);
  assert.strictEqual(checkTrust(mail({ ar: GOOD_AR.replace('dkim=pass', 'dkim=none') })).ok, false);
});

test('DKIM signed by another domain is rejected', () => {
  assert.strictEqual(checkTrust(mail({ ar: GOOD_AR.replace('header.i=@nayapay.com', 'header.i=@evil.test') })).ok, false);
});

test('look-alike domains are rejected (no substring matching)', () => {
  for (const d of ['@nayapay.com.evil.test', '@evilnayapay.com', '@mail.nayapay.com']) {
    assert.strictEqual(checkTrust(mail({ ar: GOOD_AR.replace('header.i=@nayapay.com', 'header.i=' + d) })).ok, false, d);
  }
  assert.strictEqual(checkTrust(mail({ ar: GOOD_AR.replace('header.from=nayapay.com', 'header.from=nayapay.com.evil.test') })).ok, false);
});

test('DMARC pass for a different header.from is rejected', () => {
  assert.strictEqual(checkTrust(mail({ ar: GOOD_AR.replace('header.from=nayapay.com', 'header.from=evil.test') })).ok, false);
});

test('pass-looking text inside a (comment) does not count', () => {
  const sneaky = 'mx.google.com; dkim=fail (dkim=pass header.i=@nayapay.com) header.i=@evil.test; ' +
    'dmarc=fail (dmarc=pass header.from=nayapay.com) header.from=evil.test';
  assert.strictEqual(checkTrust(mail({ ar: sneaky })).ok, false);
});

test('attacker-injected Authentication-Results BELOW Gmail\'s failing one is ignored', () => {
  const real = GOOD_AR.replace('dmarc=pass', 'dmarc=fail');
  const v = checkTrust(mail({ ar: [real, GOOD_AR] }));  // topmost (Gmail's) says fail
  assert.strictEqual(v.ok, false);
});

test('Authentication-Results from a server other than Gmail is rejected', () => {
  assert.strictEqual(checkTrust(mail({ ar: GOOD_AR.replace('mx.google.com', 'mail.evil.test') })).ok, false);
});

test('missing Authentication-Results is rejected', () => {
  assert.strictEqual(checkTrust(mail({ ar: null })).ok, false);
});

test('spoofed From (other address or display-name trick) is rejected even if headers pass', () => {
  assert.strictEqual(checkTrust(mail({ from: 'NayaPay <service@nayapay.com.evil.test>' })).ok, false);
  assert.strictEqual(checkTrust(mail({ from: 'service@nayapay.com <attacker@evil.test>' })).ok, false);
  assert.strictEqual(checkTrust(mail({ from: 'Other <support@nayapay.com>' })).ok, false);
});

test('two From headers are rejected', () => {
  assert.strictEqual(checkTrust(mail({ extra: 'From: attacker@evil.test' })).ok, false);
});

test('headers in the body are not treated as headers', () => {
  const raw = mail({ ar: GOOD_AR.replace('dmarc=pass', 'dmarc=fail'),
    body: 'Authentication-Results: mx.google.com; dmarc=pass header.from=nayapay.com; dkim=pass header.i=@nayapay.com' });
  assert.strictEqual(checkTrust(raw).ok, false);
});

test('HTML is converted to readable text', () => {
  const t = htmlToText('<style>p{}</style><p>Cha-Ching!&nbsp;<b>ALI&nbsp;KHAN</b></p><table><tr><td>Amount Received</td><td>Rs.&nbsp;1</td></tr></table>');
  assert.match(t, /Cha-Ching! ALI KHAN/);
  assert.match(t, /Amount Received Rs\. 1/);
  assert.doesNotMatch(t, /<|p\{\}/);
});

test('request text = subject + plain + html text; capped', () => {
  const t = buildText('You got Rs. 1 from ALI KHAN', ' 1 ALI KHAN ', '<p>Transaction ID <b>0a00aa0aa0aaa0000aa00a00</b></p>');
  assert.strictEqual(t.split('\n')[0], 'You got Rs. 1 from ALI KHAN');
  assert.match(t, /Transaction ID 0a00aa0aa0aaa0000aa00a00/);
  assert.ok(buildText('s', 'x'.repeat(40000), '').length <= 15000);
});

test('search query = required filter + not yet handled + only after START_AFTER', () => {
  const q = buildQuery(1765470000);
  assert.match(q, /from:service@nayapay\.com subject:"You got Rs\."/);
  assert.match(q, /-label:PaisaPakka\/sent/);
  assert.match(q, /-label:PaisaPakka\/rejected/);
  assert.match(q, / after:1765470000$/);
  assert.ok(q.startsWith(SEARCH_QUERY_BASE));
});

test('no cutoff = no search (old e-mails can never be forwarded by accident)', () => {
  assert.throws(() => buildQuery(null), /START_AFTER/);
  assert.throws(() => buildQuery(0), /START_AFTER/);
});

test('START_AFTER must be epoch SECONDS', () => {
  assert.strictEqual(parseCutoff('1765470000'), 1765470000);
  assert.strictEqual(parseCutoff(' 1765470000 '), 1765470000);
  for (const bad of [null, undefined, '', 'abc', '-5', '1765470000000' /* milliseconds */, '17654.7', '0']) {
    assert.strictEqual(parseCutoff(bad), null, String(bad));
  }
});

test('messages older than the cutoff are skipped, newer ones kept (per-message check)', () => {
  const cutoff = 1765470000;
  assert.strictEqual(isAfterCutoff((cutoff - 1) * 1000, cutoff), false);
  assert.strictEqual(isAfterCutoff(cutoff * 1000, cutoff), true);
  assert.strictEqual(isAfterCutoff((cutoff + 60) * 1000, cutoff), true);
});
