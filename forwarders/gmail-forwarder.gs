/**
 * Paisa Pakka - Gmail forwarder for NayaPay "You got Rs. X" payment e-mails.
 *
 * Runs in Google Apps Script (script.google.com) under the owner's Google account, every minute.
 * It forwards an e-mail to the Paisa Pakka ingest endpoint ONLY if Gmail's own Authentication-Results
 * header proves it really came from nayapay.com (DMARC pass + DKIM pass for @nayapay.com). Anything
 * else is labelled PaisaPakka/rejected, logged, and never sent: spoofed e-mails cannot create payments.
 *
 * Secrets are NOT in this file. Put them in Project Settings > Script properties:
 *   INGEST_URL    e.g. https://<api-id>.execute-api.<region>.amazonaws.com/sms/ingest
 *   INGEST_TOKEN  the ingest token (see docs/GMAIL_FORWARDER.md)
 * Set automatically by setup() (do not type it):
 *   START_AFTER   epoch seconds. Only e-mails received AFTER this moment are ever looked at, so old payment
 *                 e-mails (real payers' names) are never forwarded. run() refuses to work without it.
 * Setup guide: docs/GMAIL_FORWARDER.md
 */

// ---- Settings (safe to commit: no secrets, no personal addresses) -------------------------------
var SENDER = 'service@nayapay.com';
var TRUSTED_DOMAIN = 'nayapay.com';
var SUBJECT_PHRASE = 'You got Rs.';
var LABEL_SENT = 'PaisaPakka/sent';
var LABEL_REJECTED = 'PaisaPakka/rejected';
var MAX_THREADS_PER_RUN = 20;
var MAX_TEXT_CHARS = 15000;
// Only Gmail's own header is trusted: it is the topmost Authentication-Results and starts with this id.
var TRUSTED_AUTHSERV_ID = 'mx.google.com';

var SEARCH_QUERY_BASE = 'from:' + SENDER + ' subject:"' + SUBJECT_PHRASE + '" -label:' + LABEL_SENT +
  ' -label:' + LABEL_REJECTED;

// ---- Pure functions (no Gmail calls; unit-tested with Node: forwarders/gmail-forwarder.test.js) ---

/** START_AFTER property -> epoch seconds (integer), or null if missing/invalid (e.g. milliseconds by mistake). */
function parseCutoff(value) {
  if (value === null || value === undefined || !/^\d{9,10}$/.test(String(value).trim())) return null;
  return parseInt(String(value).trim(), 10);
}

/** Gmail search: the base filter plus `after:<epoch seconds>` (Gmail accepts epoch seconds). */
function buildQuery(startAfter) {
  if (!startAfter) throw new Error('START_AFTER is not set. Run setup() once.');
  return SEARCH_QUERY_BASE + ' after:' + startAfter;
}

/** Second line of defence: Gmail's `after:` works per thread, so also check each message's own date. */
function isAfterCutoff(dateMs, startAfter) {
  return dateMs / 1000 >= startAfter;
}

/** Split a raw RFC 822 message into unfolded header [name, value] pairs, in order (top first). */
function parseHeaders(raw) {
  var end = raw.search(/\r?\n\r?\n/);
  var block = end === -1 ? raw : raw.substring(0, end);
  var unfolded = block.replace(/\r?\n[ \t]+/g, ' ');
  var headers = [];
  unfolded.split(/\r?\n/).forEach(function (line) {
    var i = line.indexOf(':');
    if (i > 0) headers.push([line.substring(0, i).trim().toLowerCase(), line.substring(i + 1).trim()]);
  });
  return headers;
}

/** Remove (comments) so text inside parentheses can never be mistaken for a result. */
function stripComments(value) {
  var prev;
  do { prev = value; value = value.replace(/\([^()]*\)/g, ' '); } while (value !== prev);
  return value;
}

/** True if `value` has `prop=@domain` / `prop=domain` exactly (no longer domain, no subdomain). */
function hasProp(clause, prop, expected) {
  var m = new RegExp('(?:^|\\s)' + prop.replace(/\./g, '\\.') + '=(\\S+)', 'i').exec(clause);
  return !!m && m[1].replace(/;$/, '').toLowerCase() === expected.toLowerCase();
}

/**
 * Decide whether a raw message is genuinely from NayaPay.
 * Returns {ok: boolean, reason: string}. The reason never contains message content.
 */
function checkTrust(raw) {
  var headers = parseHeaders(raw || '');
  var froms = headers.filter(function (h) { return h[0] === 'from'; });
  if (froms.length !== 1) return { ok: false, reason: 'expected exactly one From header, found ' + froms.length };
  var addr = /<([^<>]+)>/.exec(froms[0][1]);
  var fromAddress = (addr ? addr[1] : froms[0][1]).trim().toLowerCase();
  if (fromAddress !== SENDER) return { ok: false, reason: 'From address is not ' + SENDER };

  var results = headers.filter(function (h) { return h[0] === 'authentication-results'; });
  if (!results.length) return { ok: false, reason: 'no Authentication-Results header' };
  var top = results[0][1];  // Gmail prepends its own header; a sender cannot put one above it
  if (top.toLowerCase().indexOf(TRUSTED_AUTHSERV_ID + ';') !== 0) {
    return { ok: false, reason: 'topmost Authentication-Results is not from ' + TRUSTED_AUTHSERV_ID };
  }
  var clauses = stripComments(top).split(';').slice(1).map(function (c) { return c.trim(); });
  var dmarcOk = clauses.some(function (c) {
    return /^dmarc=pass(\s|$)/i.test(c) && hasProp(c, 'header.from', TRUSTED_DOMAIN);
  });
  if (!dmarcOk) return { ok: false, reason: 'DMARC did not pass for header.from=' + TRUSTED_DOMAIN };
  var dkimOk = clauses.some(function (c) {
    return /^dkim=pass(\s|$)/i.test(c) && hasProp(c, 'header.i', '@' + TRUSTED_DOMAIN);
  });
  if (!dkimOk) return { ok: false, reason: 'DKIM did not pass for header.i=@' + TRUSTED_DOMAIN };
  return { ok: true, reason: 'dmarc=pass, dkim=pass for ' + TRUSTED_DOMAIN };
}

/** Very small HTML -> text converter (enough for payment e-mails). */
function htmlToText(html) {
  var t = (html || '')
    .replace(/<(style|script)[\s\S]*?<\/\1>/gi, ' ')
    .replace(/<br\s*\/?>|<\/(p|div|tr|li|h\d|table)>/gi, '\n')
    .replace(/<\/(td|th)>/gi, ' ')
    .replace(/<[^>]+>/g, ' ')
    .replace(/&nbsp;/gi, ' ').replace(/&amp;/gi, '&').replace(/&lt;/gi, '<').replace(/&gt;/gi, '>')
    .replace(/&quot;/gi, '"').replace(/&#39;|&apos;/gi, "'")
    .replace(/&#(\d+);/g, function (_, n) { return String.fromCharCode(Number(n)); })
    .replace(/&#x([0-9a-f]+);/gi, function (_, n) { return String.fromCharCode(parseInt(n, 16)); });
  return t.split('\n').map(function (l) { return l.replace(/[ \t]+/g, ' ').trim(); })
    .filter(Boolean).join('\n');
}

/** Body sent to the backend: subject + plain body + HTML converted to text. */
function buildText(subject, plain, html) {
  return (subject + '\n' + (plain || '') + '\n' + htmlToText(html)).substring(0, MAX_TEXT_CHARS);
}

// ---- Apps Script entry points -------------------------------------------------------------------

function labelFor(name) {
  return GmailApp.getUserLabelByName(name) || GmailApp.createLabel(name);
}

function config() {
  var p = PropertiesService.getScriptProperties();
  var url = p.getProperty('INGEST_URL'), token = p.getProperty('INGEST_TOKEN');
  if (!url || !token) throw new Error('Set INGEST_URL and INGEST_TOKEN in Project Settings > Script properties.');
  var startAfter = parseCutoff(p.getProperty('START_AFTER'));
  if (!startAfter) throw new Error('START_AFTER is missing or invalid. Run setup() once (it sets it to "now").');
  return { url: url, token: token, startAfter: startAfter };
}

function post(cfg, text) {
  var res = UrlFetchApp.fetch(cfg.url + '?token=' + encodeURIComponent(cfg.token), {
    method: 'post',
    contentType: 'application/json',
    payload: JSON.stringify({ from: SENDER, text: text, source: 'email' }),
    muteHttpExceptions: true
  });
  return res.getResponseCode();
}

/** Main job: called every minute by the trigger. */
function run() {
  var cfg = config();
  var sent = labelFor(LABEL_SENT), rejected = labelFor(LABEL_REJECTED);
  GmailApp.search(buildQuery(cfg.startAfter), 0, MAX_THREADS_PER_RUN).forEach(function (thread) {
    var forwarded = 0, failed = 0, bad = 0;
    thread.getMessages().forEach(function (msg) {
      if (!isAfterCutoff(msg.getDate().getTime(), cfg.startAfter)) return;  // older than START_AFTER: never touched
      var verdict = checkTrust(msg.getRawContent());
      if (!verdict.ok) {
        bad++;
        console.warn('REJECTED message ' + msg.getId() + ': ' + verdict.reason);
        return;
      }
      var code = post(cfg, buildText(msg.getSubject(), msg.getPlainBody(), msg.getBody()));
      if (code >= 200 && code < 300) forwarded++;
      else { failed++; console.error('Ingest returned HTTP ' + code + ' for message ' + msg.getId()); }
    });
    if (bad) thread.addLabel(rejected);
    if (!failed && forwarded) thread.addLabel(sent);  // a failed send stays unlabelled: retried next minute
  });
}

/** Safe check: shows what run() would do. Sends nothing, labels nothing. Check View > Logs. */
function dryRun() {
  var startAfter = parseCutoff(PropertiesService.getScriptProperties().getProperty('START_AFTER'));
  if (!startAfter) {
    console.log('START_AFTER is not set yet: run() would refuse to send anything. Run setup() first.');
    return;
  }
  GmailApp.search(buildQuery(startAfter), 0, MAX_THREADS_PER_RUN).forEach(function (thread) {
    thread.getMessages().forEach(function (msg) {
      if (!isAfterCutoff(msg.getDate().getTime(), startAfter)) return;
      var v = checkTrust(msg.getRawContent());
      console.log((v.ok ? 'WOULD SEND ' : 'WOULD REJECT ') + msg.getId() + ' - ' + v.reason);
    });
  });
  console.log('dry run finished (nothing was sent)');
}

/**
 * Run ONCE after pasting the script. Sets START_AFTER to "now" (only if it is not set yet, so running setup()
 * again never moves the cutoff forward and loses e-mails) and installs the 1-minute trigger.
 * Old payment e-mails are therefore never forwarded.
 */
function setup() {
  var props = PropertiesService.getScriptProperties();
  if (!parseCutoff(props.getProperty('START_AFTER'))) {
    props.setProperty('START_AFTER', String(Math.floor(Date.now() / 1000)));
    console.log('START_AFTER set to now: ' + new Date().toString());
  } else {
    console.log('START_AFTER already set (' + new Date(parseCutoff(props.getProperty('START_AFTER')) * 1000) + '), kept.');
  }
  installTrigger();
}

/** Only if you really want to move the cutoff to "now" (e.g. after a long pause). Old e-mails stay ignored. */
function resetCutoffToNow() {
  PropertiesService.getScriptProperties().setProperty('START_AFTER', String(Math.floor(Date.now() / 1000)));
  console.log('START_AFTER moved to now: ' + new Date().toString());
}

/** Installs the 1-minute trigger (and removes older copies of it). setup() calls this. */
function installTrigger() {
  ScriptApp.getProjectTriggers().forEach(function (t) {
    if (t.getHandlerFunction() === 'run') ScriptApp.deleteTrigger(t);
  });
  ScriptApp.newTrigger('run').timeBased().everyMinutes(1).create();
  console.log('Trigger installed: run() every minute.');
}

// Lets Node load the pure functions for tests; Apps Script has no `module`, so this is skipped there.
if (typeof module !== 'undefined') {
  module.exports = { checkTrust: checkTrust, htmlToText: htmlToText, buildText: buildText, parseHeaders: parseHeaders,
    parseCutoff: parseCutoff, buildQuery: buildQuery, isAfterCutoff: isAfterCutoff, SEARCH_QUERY_BASE: SEARCH_QUERY_BASE };
}
