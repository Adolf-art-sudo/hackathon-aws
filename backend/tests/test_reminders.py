"""Step 7: customer phone, reminder guardrails (enforced in code), draft -> approve -> WhatsApp link, 1/day limit,
audit trail, owner-only. Nothing here ever sends a message."""
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from threading import Barrier
from urllib.parse import parse_qs, unquote, urlparse

import pytest

from conftest import FakeStore, add_user, http
from paisa import ai, checks, checks_api, handler, owner_api, phone, reminders, reminders_api
from paisa.parser import PKT
from test_auth_release import DeletingS3, call, cid, put_check

NOW = datetime(2026, 12, 11, 20, 0, tzinfo=PKT)
WHEN = "11 Dec, 2:00 PM"


# ---- phone ------------------------------------------------------------------------------------
@pytest.mark.parametrize("raw", ["03001234567", "0300-1234567", "0300 1234567", "+92 300 1234567", "+923001234567",
                                 "923001234567", "00923001234567", "3001234567", " (0300) 123-4567 "])
def test_phone_normalised_to_92_format(raw):
    assert phone.normalise(raw) == "923001234567"


@pytest.mark.parametrize("raw", ["", None, "0300123456", "030012345678", "02112345678", "03501234567", "abcdefghijk",
                                 "+1 415 555 0100", "0300١٢٣٤٥٦٧", "92300123456", "0092 3001"])
def test_bad_phones_rejected(raw):
    assert phone.normalise(raw) is None


def test_phone_masked_for_display():
    assert phone.mask("923001234567") == "0300****567"
    assert phone.mask(None) is None and phone.mask("12345") is None


# ---- guardrails (code, not prompt) ------------------------------------------------------------
GOOD = "Assalam o Alaikum! Hamari dukaan se yaad dahani: 11 Dec ke Rs 2,500 abhi baaqi hain. Shukriya!"
ALLOWED = reminders.numbers_in(WHEN)


def ok(text, amount=2500):
    return reminders.check_draft(text, amount, ALLOWED)


def test_good_draft_passes():
    assert ok(GOOD) == (True, "ok")


@pytest.mark.parametrize("text", [
    "Aap ka Rs 2,500 baaqi hai, warna police ko bata denge",
    "Rs 2500 dein, warna FIR hogi",
    "Pay Rs 2,500 or we will go to court",
    "Rs 2,500 do, tum chor ho",
    "Rs 2,500 do, yeh dhoka hai",
    "This is fraud. Pay Rs 2,500",
    "Rs 2,500 ادا کریں ورنہ پولیس",
    "آپ چور ہیں، Rs 2,500 دیں",
    "Rs 2,500 or jail",
    "Legal action will follow for Rs 2,500",
])
def test_threats_legal_shaming_rejected_in_all_scripts(text):
    assert ok(text) == (False, "banned_word")


def test_urdu_word_kaise_is_not_mistaken_for_case():
    assert ok("آپ کیسے ہیں؟ Rs 2,500 ابھی باقی ہیں") == (True, "ok")  # "کیسے" contains "کیس" but is a different word


@pytest.mark.parametrize("text", ["Assalam o Alaikum, aap ka hisaab baaqi hai. Shukriya!",   # no amount
                                  "Rs 12,500 baaqi hain", "Rs 25000 baaqi hain", "Rs 250 baaqi hain",
                                  "Rs 2,5000 baaqi hain", ""])
def test_amount_must_be_exact(text):
    assert not ok(text)[0]


@pytest.mark.parametrize("text", ["Rs 2500 baaqi hain", "Rs 2,500 baaqi", "Rs. 2500.", "2,500 rupay baaqi hain",
                                  "Rs ٢٥٠٠ baaqi"])
def test_amount_formats_accepted(text):
    assert ok(text)[0], text


def test_unknown_numbers_links_and_length_rejected():
    assert ok("Rs 2,500 baaqi hain, 03001234567 par call karein") == (False, "unknown_number")
    assert ok("Rs 2,500 baaqi hain, 3 din mein dein") == (False, "unknown_number")
    assert ok("Rs 2,500 baaqi hain https://x.test/pay") == (False, "link_or_address")
    assert ok("Rs 2,500 " + "baaqi " * 80) == (False, "too_long")
    assert ok("11 Dec ko Rs 2,500 baaqi hain, 2:00 PM") == (True, "ok")  # date/time facts are allowed


@pytest.mark.parametrize("lang", reminders.LANGS)
@pytest.mark.parametrize("tone", reminders.TONES)
def test_builtin_templates_pass_their_own_guardrails(lang, tone):
    text = reminders.template(lang, tone, "hamari dukaan", 2500, WHEN)
    assert reminders.check_draft(text, 2500, ALLOWED, lang) == (True, "ok"), text


def test_ai_draft_must_be_in_the_requested_language():
    english = "Assalam o Alaikum, kindly remind me if you've already paid Rs 2,500 from 11 Dec. Thanks a lot!"
    assert reminders.check_draft(english, 2500, ALLOWED, "roman") == (False, "wrong_language")
    assert reminders.check_draft(english, 2500, ALLOWED, "english") == (True, "ok")
    assert reminders.check_draft(GOOD, 2500, ALLOWED, "urdu") == (False, "wrong_language")
    urdu = reminders.template("urdu", "polite", "hamari dukaan", 2500, WHEN)
    assert reminders.check_draft(urdu, 2500, ALLOWED, "urdu") == (True, "ok")
    assert reminders.check_draft(english, 2500, ALLOWED) == (True, "ok")  # owner edits are not language-checked


def test_prompt_carries_a_style_example_and_roles(monkeypatch):
    seen = {}

    class FakeClient:
        def converse(self, **kw):
            seen.update(kw)
            return {"output": {"message": {"content": [{"text": GOOD}]}}}
    monkeypatch.setattr(ai, "_bedrock", lambda: FakeClient())
    assert ai.draft_reminder("roman", "polite", "S", 2500, WHEN, ["wrong_language"]) == GOOD
    prompt = seen["messages"][0]["content"][0]["text"]
    assert "Rs 2,500" in prompt and "never ask the customer to remind you" in prompt
    assert "yaad dahani" in prompt and "wrong_language" in prompt  # template example + the rejection reason


def test_generate_regenerates_then_accepts():
    calls = []

    def ai_draft(lang, tone, shop, amount, when, rejected):
        calls.append(list(rejected))
        return ["Pay Rs 2,500 or police", "Please pay soon", GOOD][len(calls) - 1]
    text, source, attempts = reminders.generate(ai_draft, "roman", "polite", "S", 2500, WHEN)
    assert (text, source, attempts) == (GOOD, "ai", 3)
    assert calls == [[], ["banned_word"], ["banned_word", "amount_missing"]]  # reasons are fed back to the model


def test_generate_falls_back_to_safe_template_when_ai_keeps_failing_or_errors():
    bad = lambda *a: "Rs 2,500 warna court"
    text, source, _ = reminders.generate(bad, "roman", "firm", "hamari dukaan", 2500, WHEN)
    assert source == "template" and reminders.check_draft(text, 2500, ALLOWED)[0]

    def boom(*a):
        raise RuntimeError("bedrock down")
    assert reminders.generate(boom, "urdu", "polite", "hamari dukaan", 2500, WHEN)[1] == "template"


# ---- WhatsApp link ----------------------------------------------------------------------------
def test_wa_me_link_encodes_urdu_and_symbols():
    text = "السلام علیکم! Rs 2,500 باقی ہیں۔ شکریہ & نوٹ=1\nline2"
    link = reminders.whatsapp_link("923001234567", text)
    assert link.startswith("https://wa.me/923001234567?text=")
    assert " " not in link and "\n" not in link and "&" not in link.split("?text=")[1]
    assert unquote(link.split("?text=")[1]) == text  # round-trips exactly
    assert parse_qs(urlparse(link).query)["text"] == [text]
    assert "%D8%A7%D9%84%D8%B3" in link  # UTF-8 percent-encoding of Urdu
    assert reminders.whatsapp_link(None, "x") is None


# ---- API --------------------------------------------------------------------------------------
@pytest.fixture
def s(monkeypatch):
    store = FakeStore()
    for uid, pin in (("owner", "482915"), ("bilal", "1357")):
        add_user(store, uid, pin)
    monkeypatch.setattr(handler, "_store", store)
    monkeypatch.setattr(checks_api, "_s3", DeletingS3())
    monkeypatch.setenv("SCREENSHOTS_BUCKET", "b")
    monkeypatch.setattr(ai, "draft_reminder", lambda *a: GOOD)  # no Bedrock in unit tests
    monkeypatch.setattr(checks, "now_pkt", lambda: NOW)
    return store


def released(s, n=1, amount=2500, phone_no="923001234567"):
    c = put_check(s, cid(n), "NOT_FOUND", amount=amount, released=True, released_at="2026-12-11T14:00:00+05:00",
                  release_reason={"code": "rush", "text": None}, customer_phone=phone_no)
    if not phone_no:
        c.pop("customer_phone")
    return cid(n)


def draft(item, tone="polite", lang="roman", user="owner"):
    return call("POST", "/reminders/draft", {"item_id": item, "tone": tone, "lang": lang}, user=user)


def test_release_stores_normalised_phone_masked_everywhere(s):
    put_check(s, cid(1), "NOT_FOUND")
    code, body = call("POST", f"/checks/{cid(1)}/release", {"reason": "rush", "customer_phone": "0300-1234567"},
                      user="bilal")
    assert code == 200
    assert s.checks[cid(1)]["customer_phone"] == "923001234567"
    assert body["customer_phone"] == "0300****567" and "923001234567" not in json.dumps(body)
    audit = json.dumps([a for a in s.audit if a["event"] == "CHECK_RELEASED"])
    assert "0300****567" in audit and "923001234567" not in audit and "1234567" not in audit.replace("567", "")


def test_release_phone_is_optional_and_validated(s):
    put_check(s, cid(1), "NOT_FOUND")
    put_check(s, cid(2), "NOT_FOUND")
    assert call("POST", f"/checks/{cid(1)}/release", {"reason": "rush", "customer_phone": "12345"}, user="bilal")[0] == 400
    assert not s.checks[cid(1)]["released"]  # nothing happened
    assert call("POST", f"/checks/{cid(2)}/release", {"reason": "rush"}, user="bilal")[0] == 200
    assert "customer_phone" not in s.checks[cid(2)]


def test_draft_returns_safe_text_and_masked_phone(s):
    item = released(s)
    code, body = draft(item)
    assert code == 200 and body["text"] == GOOD and body["source"] == "ai"
    assert body["phone_masked"] == "0300****567" and body["has_phone"] and "923001234567" not in json.dumps(body)
    ev = [a for a in s.audit if a["event"] == "REMINDER_DRAFTED"][0]
    assert ev["details"]["tone"] == "polite" and ev["details"]["attempts"] == 1


def test_draft_with_unsafe_ai_output_is_replaced_by_template(s, monkeypatch):
    monkeypatch.setattr(ai, "draft_reminder", lambda *a: "Rs 2,500 do warna police")
    code, body = draft(released(s), tone="firm")
    assert code == 200 and body["source"] == "template"
    assert reminders.check_draft(body["text"], 2500, ALLOWED)[0]


def test_draft_rejects_bad_input_and_paid_or_unreleased_items(s):
    item = released(s)
    assert draft(item, tone="angry")[0] == 400 and draft(item, lang="french")[0] == 400
    assert draft("0" * 32)[0] == 404 and draft("not-an-id")[0] == 404
    put_check(s, cid(5), "NOT_FOUND")  # not released: nobody has been let go
    assert draft(cid(5)) [0] == 409
    put_check(s, cid(6), "PAKKA", released=True)  # money arrived meanwhile
    assert draft(cid(6)) == (409, {"error": "already paid"})


def test_approve_returns_whatsapp_link_and_logs_everything(s):
    item = released(s)
    rid = draft(item)[1]["reminder_id"]
    edited = GOOD.replace("Shukriya!", "Bohat shukriya!")
    code, body = call("POST", f"/reminders/{rid}/approve", {"text": edited})
    assert code == 200
    assert body["link"] == f"https://wa.me/923001234567?text={reminders.quote(edited, safe='')}"
    assert body["phone_masked"] == "0300****567"
    events = [a["event"] for a in s.audit if a["event"].startswith("REMINDER")]
    assert events == ["REMINDER_DRAFTED", "REMINDER_EDITED", "REMINDER_APPROVED"]
    edit = [a for a in s.audit if a["event"] == "REMINDER_EDITED"][0]["details"]
    assert edit["draft_text"] == GOOD and edit["final_text"] == edited
    assert call("POST", f"/reminders/{rid}/opened", {"via": "whatsapp"})[0] == 200
    assert s.audit[-1]["event"] == "REMINDER_LINK_OPENED" and s.audit[-1]["details"]["via"] == "whatsapp"


def test_unedited_approval_logs_no_edit_event(s):
    rid = draft(released(s))[1]["reminder_id"]
    call("POST", f"/reminders/{rid}/approve", {"text": GOOD})
    assert "REMINDER_EDITED" not in [a["event"] for a in s.audit]


def test_no_phone_gives_text_for_copy_not_a_link(s):
    rid = draft(released(s, phone_no=None))[1]["reminder_id"]
    code, body = call("POST", f"/reminders/{rid}/approve", {"text": GOOD})
    assert code == 200 and body["link"] is None and body["text"] == GOOD and body["phone_masked"] is None
    assert call("POST", f"/reminders/{rid}/opened", {"via": "copy"})[0] == 200
    assert s.audit[-1]["details"]["via"] == "copy"


def test_owner_edit_is_held_to_the_same_guardrails(s):
    rid = draft(released(s))[1]["reminder_id"]
    for text, why in [("Pay now or police will come. Rs 2,500", "banned_word"), ("Please pay soon, shukriya", "amount_missing"),
                      ("Rs 2,500 baaqi, call 03001234567", "unknown_number")]:
        assert call("POST", f"/reminders/{rid}/approve", {"text": text}) == (422, {"error": "guardrail", "reason": why})
    assert "REMINDER_APPROVED" not in [a["event"] for a in s.audit]
    assert call("POST", f"/reminders/{rid}/approve", {"text": GOOD})[0] == 200  # a clean text still works


def test_one_reminder_per_item_per_day(s):
    item = released(s)
    r1 = draft(item)[1]["reminder_id"]
    r2 = draft(item)[1]["reminder_id"]  # a second draft is allowed until one is approved
    assert call("POST", f"/reminders/{r1}/approve", {"text": GOOD})[0] == 200
    assert call("POST", f"/reminders/{r2}/approve", {"text": GOOD}) == (409, {"error": "already reminded today"})
    assert draft(item) == (409, {"error": "already reminded today"})
    assert call("POST", f"/reminders/{r1}/approve", {"text": GOOD}) == (409, {"error": "already approved"})


def test_limit_resets_next_business_day(s, monkeypatch):
    item = released(s)
    rid = draft(item)[1]["reminder_id"]
    call("POST", f"/reminders/{rid}/approve", {"text": GOOD})
    monkeypatch.setattr(checks, "now_pkt", lambda: datetime(2026, 12, 12, 20, 0, tzinfo=PKT))
    assert draft(item)[0] == 200


def test_simultaneous_approvals_exactly_one_wins(s):
    item = released(s)
    ids = [draft(item)[1]["reminder_id"] for _ in range(6)]
    gate = Barrier(6)

    def go(rid):
        gate.wait()
        return call("POST", f"/reminders/{rid}/approve", {"text": GOOD})[0]
    with ThreadPoolExecutor(6) as pool:
        codes = sorted(pool.map(go, ids))
    assert codes == [200, 409, 409, 409, 409, 409]
    assert sum(1 for a in s.audit if a["event"] == "REMINDER_APPROVED") == 1


def test_helper_gets_403_on_every_reminder_endpoint(s):
    rid = draft(released(s))[1]["reminder_id"]
    assert draft(cid(1), user="bilal")[0] == 403
    assert call("POST", f"/reminders/{rid}/approve", {"text": GOOD}, user="bilal")[0] == 403
    assert call("POST", f"/reminders/{rid}/opened", {}, user="bilal")[0] == 403
    for path in ("/reminders/draft", f"/reminders/{rid}/approve", f"/reminders/{rid}/opened"):
        assert call("POST", path, {}, user=None)[0] == 401


def test_opened_requires_an_approved_reminder(s):
    rid = draft(released(s))[1]["reminder_id"]
    assert call("POST", f"/reminders/{rid}/opened", {})[0] == 404  # still a draft
    assert call("POST", "/reminders/nope/opened", {})[0] == 404


def test_dashboard_shows_reminder_state_and_history(s):
    item = released(s)
    out = {}
    owner_api.dashboard({}, lambda c, b: out.update(b) or b, s, {"sub": "owner"}, NOW)
    line = next(i for i in out["chase"] if i["ref"]["check_id"] == item)
    assert line["reminder"] == {"reminded_today": False, "history": []}
    assert line["ref"]["phone_masked"] == "0300****567" and "923001234567" not in json.dumps(out)
    rid = draft(item, tone="firm", lang="english")[1]["reminder_id"]
    call("POST", f"/reminders/{rid}/approve", {"text": GOOD})
    owner_api.dashboard({}, lambda c, b: out.update(b) or b, s, {"sub": "owner"}, NOW)
    line = next(i for i in out["chase"] if i["ref"]["check_id"] == item)
    assert line["reminder"]["reminded_today"] is True
    assert [(h["day"], h["tone"], h["lang"]) for h in line["reminder"]["history"]] == [("2026-12-11", "firm", "english")]
