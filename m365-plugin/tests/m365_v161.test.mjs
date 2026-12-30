// 0.16.1: a plain reply, reply-all or forward note of several lines keeps its line breaks. Microsoft Graph drops them from
// `comment`, so such a note goes on top of the draft Outlook builds, as a note with a signature or a mark already did.
// Run: node --test tests/m365_v161.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import { ctxFor, call, json, TOK } from "./_helpers.mjs";

const NOTE = ["Hello,", "", "First line.", "Second line.", "", "Regards"];
const QUOTED = '<html><body><div id="quoted">On Monday Sara wrote: original text</div></body></html>';
const calls = (c, method, re) => c.fetch.calls.filter((x) => x.method === method && re.test(x.url));
const ctx = () => ctxFor([TOK,
  [/^POST .*\/me\/messages\/m1\/(createReply|createReplyAll|createForward)$/, () => json({ id: "d1" }, 201)],
  [/^GET .*\/me\/messages\/d1\?/, () => json({ body: { contentType: "html", content: QUOTED } })],
  [/^PATCH .*\/me\/messages\/d1$/, () => json({ id: "d1" })]]);
const KINDS = [
  ["reply", "email_create_reply_draft", {}, /\/createReply$/],
  ["reply-all", "email_create_reply_draft", { reply_all: true }, /\/createReplyAll$/],
  ["forward", "email_create_forward_draft", { to: ["sara@x.example"], cc: ["omar@x.example"] }, /\/createForward$/],
];
const make = async (tool, extra, comment) => {
  const c = ctx();
  const r = await call(c, tool, { message_id: "m1", comment, ...extra });
  return { c, r, patches: calls(c, "PATCH", /\/me\/messages\/d1$/) };
};

for (const [name, tool, extra, url] of KINDS) {
  test(`${name}: line breaks and blank lines are kept above the quoted conversation`, async () => {
    const { c, r, patches } = await make(tool, extra, NOTE.join("\n"));
    const created = calls(c, "POST", url)[0].json;
    assert.ok(!("comment" in created), JSON.stringify(created));
    assert.equal(patches.length, 1);
    const { contentType, content } = patches[0].json.body;
    assert.equal(contentType, "HTML");
    assert.match(content, /<p[^>]*>Hello,<\/p><p[^>]*>First line\.<br>Second line\.<\/p><p[^>]*>Regards<\/p>/);
    assert.ok(content.indexOf("Regards") < content.indexOf('<div id="quoted">'), "the quoted conversation follows the note");
    assert.ok(content.includes("original text"));
    assert.equal(r.formatted, false, "line breaks are not a formatting mark");
    if (name === "forward") {
      assert.deepEqual(created.toRecipients, [{ emailAddress: { address: "sara@x.example" } }]);
      assert.deepEqual(created.ccRecipients, [{ emailAddress: { address: "omar@x.example" } }]);
    }
  });

  test(`${name}: \\r\\n and \\r give the same body as \\n`, async () => {
    const want = (await make(tool, extra, NOTE.join("\n"))).patches[0].json;
    for (const eol of ["\r\n", "\r"]) assert.deepEqual((await make(tool, extra, NOTE.join(eol))).patches[0]?.json, want, JSON.stringify(eol));
  });

  test(`${name}: a one-line note is still sent as comment, with no PATCH`, async () => {
    const { c, r, patches } = await make(tool, extra, "Thanks.");
    assert.equal(calls(c, "POST", url)[0].json.comment, "Thanks.");
    assert.equal(patches.length, 0);
    assert.equal(r.formatted, false);
  });
}

test("HTML typed in a note of several lines stays visible as text", async () => {
  const { patches } = await make("email_create_reply_draft", {}, "Hi\n<b>x</b>");
  const { content } = patches[0].json.body;
  assert.ok(content.includes("Hi<br>&lt;b&gt;x&lt;/b&gt;"), content);
  assert.ok(!content.includes("<b>"));
});

test("a new email with line breaks and no mark is still a plain-text draft", async () => {
  let body;
  const c = ctxFor([TOK, [/^POST .*\/me\/messages$/, (q) => { body = JSON.parse(q.body).body; return json({ id: "n1" }, 201); }]]);
  await call(c, "email_create_draft", { to: ["m@x.example"], subject: "S", body: NOTE.join("\n") });
  assert.deepEqual(body, { contentType: "Text", content: NOTE.join("\n") });
});
