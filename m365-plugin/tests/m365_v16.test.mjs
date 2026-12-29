// 0.16.0: a web address written in a Teams message is a clickable link, to exactly the address shown. Nothing else
// the model writes can become a link, the formatting marks never change an address, and email drafts get no link.
// Run: node --test tests/m365_v16.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { ctxFor, call, json, TOK } from "./_helpers.mjs";
import { formatText } from "../server/signature.mjs";

const CHAT = "19:a@unq.v2";
const A = "https://example.com/a";
const link = (u) => { const e = u.replace(/&/g, "&amp;"); return `<a href="${e}">${e}</a>`; };
const calls = (c, method, re) => c.fetch.calls.filter((x) => x.method === method && re.test(x.url));
const ROUTES = [TOK,
  [/^GET .*\/me\?\$select=id/, () => json({ id: "me-1", displayName: "Me Myself" })],
  [/^GET .*\/chats\/[^/]+\/members/, () => json({ value: [
    { displayName: "Me Myself", email: "me@contoso.example", userId: "me-1" },
    { displayName: "Sara", email: "sara@contoso.example", userId: "u-2" }] })],
  [/^GET .*\/chats\/[^/?]+\?/, () => json({ topic: "Project", chatType: "group" })],
  [/^GET .*\/chats\/[^/]+\/messages\/q1$/, () => json({ id: "q1", from: { user: { id: "u-2", displayName: "Sara" } }, body: { contentType: "text", content: "Where?" } })],
  [/^GET .*\/chats\/[^/]+\/messages\/mine$/, () => json({ id: "mine", from: { user: { id: "me-1" } }, body: { contentType: "text", content: "old" } })],
  [/^PATCH .*\/chats\/[^/]+\/messages\/mine$/, () => new Response(null, { status: 204 })],
  [/^GET .*\/teams\/t1\?/, () => json({ displayName: "Engineering" })],
  [/^GET .*\/teams\/t1\/channels\/c1\?/, () => json({ displayName: "General", membershipType: "standard" })],
  [/^GET .*\/teams\/t1\/channels\/c1\/messages\/root1$/, () => json({ id: "root1", from: { user: { displayName: "Sara" } }, body: { contentType: "text", content: "Link?" } })],
  [/^POST .*\/messages(\/root1\/replies)?$/, () => json({ id: "m1" }, 201)],
];
const ctx = () => ctxFor(ROUTES, { M365_ATTACH_SCOPE: "anywhere", M365_MODULES: "teams,channels,files,people" });

/** Stage and commit one message; returns the preview and the body Graph received. */
async function send(args, method = "POST") {
  const c = ctx();
  const s = await call(c, "teams_stage", args);
  await call(c, "teams_commit", { stage_id: s.stage_id, digest: s.digest });
  const sent = calls(c, method, /\/messages|\/replies/).at(-1).json;
  return { preview: s.preview, body: sent.body, sent };
}
const chat = (text) => send({ chat_id: CHAT, text });

test("a message with only an address goes as HTML with the address linked", async () => {
  const { body, preview } = await chat("https://example.com/");
  assert.equal(body.contentType, "html");
  assert.ok(body.content.includes(link("https://example.com/")), body.content);
  assert.deepEqual(preview.links, ["https://example.com/"]);
  assert.equal(preview.formatted, undefined, "an address is not a formatting mark");
});

test("a message with no address and no mark still goes as plain text", async () => {
  const { body, preview } = await chat("On my way");
  assert.deepEqual(body, { contentType: "text", content: "On my way" });
  assert.equal(preview.links, undefined);
});

test("& is escaped once, in the target and in the shown text", async () => {
  const { body } = await chat("See https://example.com/docs/page?a=1&b=2 now");
  assert.ok(body.content.includes('See <a href="https://example.com/docs/page?a=1&amp;b=2">https://example.com/docs/page?a=1&amp;b=2</a> now'), body.content);
  assert.ok(!body.content.includes("&amp;amp;"));
});

test("the marks never change an address", async () => {
  const u = "https://example.com/__init__/*a*/~~b~~?c==d==";
  const { body } = await chat(u);
  assert.ok(body.content.includes(link(u)), body.content);
  assert.ok(!/<(u|i|s|b|span)\b/.test(body.content), body.content);
});

test("where an address ends: punctuation, brackets, Arabic punctuation", async () => {
  for (const [text, want] of [
    [`Read ${A}.`, `Read ${link(A)}.`],
    [`(${A}), then`, `(${link(A)}), then`],
    [`Is it ${A}?!`, `Is it ${link(A)}?!`],
    [`\u0647\u0646\u0627 ${A}\u061f`, `\u0647\u0646\u0627 ${link(A)}\u061f`],
    [`${A}\u060c ${A}/b\u061b`, `${link(A)}\u060c ${link(`${A}/b`)}\u061b`],
    ["https://example.com/a_(b)", link("https://example.com/a_(b)")],
    ["(see https://example.com/a_(b))", `(see ${link("https://example.com/a_(b)")})`],
  ]) {
    const { body } = await chat(text);
    assert.ok(body.content.includes(want), `${text} -> ${body.content}`);
  }
});

test("an address inside a mark or a list item is linked, without the mark", async () => {
  for (const [text, want] of [
    [`**See ${A}**`, `<b>See ${link(A)}</b>`],
    [`*go ${A}* now`, `<i>go ${link(A)}</i> now`],
    [`__${A}__`, `<u>${link(A)}</u>`],
    [`~~${A}~~`, `<s>${link(A)}</s>`],
    [`- ${A}`, `<li>${link(A)}</li>`],
    [`1. ${A}`, `<li>${link(A)}</li>`],
  ]) {
    const { body } = await chat(text);
    assert.ok(body.content.includes(want), `${text} -> ${body.content}`);
  }
  const hl = await chat(`==${A}==`);
  assert.match(hl.body.content, new RegExp(`<span style="background-color:#ffff00[^>]*>${link(A).replace(/[.*+?^${}()|[\]\\/]/g, "\\$&")}</span>`));
});

test("no hidden target: [text](address) links only the visible address", async () => {
  const { body, preview } = await chat(`[docs](${A})`);
  assert.ok(body.content.includes(`[docs](${link(A)})`), body.content);
  assert.equal((body.content.match(/<a /g) ?? []).length, 1);
  assert.deepEqual(preview.links, [A]);
});

test("HTML typed in the text stays inert", async () => {
  for (const text of ['<a href="https://evil">x</a>', "<a href='https://evil'>x</a>", "<a href=https://evil>x</a>", '<img src="https://evil/x.png">', 'x" onclick="https://evil']) {
    const { html, links } = formatText(text, { links: true });
    assert.ok(!/<a\b|<img\b/i.test(html), `${text} -> ${html}`);
    assert.deepEqual(links, []);
  }
  const { body } = await chat('**bold** <a href="https://evil">x</a>');
  assert.ok(!/<a\b/i.test(body.content), body.content);
  assert.ok(body.content.includes("&lt;a href=&quot;https://evil&quot;&gt;x&lt;/a&gt;"));
});

test("an address with an invisible or direction-changing character is never a link", () => {
  for (const ch of ["\u202e", "\u200b", "\u2066", "\u00ad", "\ufeff", "\u200f", "\u00a0", "\u200a", "\u2028", "\u3000"]) {
    const { html, links } = formatText(`https://exa${ch}mple.com/a`, { links: true });
    assert.ok(!html.includes("<a "), JSON.stringify(ch));
    assert.deepEqual(links, []);
  }
  for (const text of ["http://", "https://.", "see https:// later"]) assert.deepEqual(formatText(text, { links: true }).links, [], text);
});

test("text cannot imitate the stand-in used while the marks run", () => {
  const { html, links } = formatText(`\u00000\u0000 and ${A} and \u00001\u0000`, { links: true });
  assert.deepEqual(links, [A]);
  assert.equal((html.match(/<a /g) ?? []).length, 1);
  assert.ok(!html.includes("\u0000"));
});

test("linked together with a mention, a quote, a picture, a channel post and a thread reply", async () => {
  const text = `Details: ${A}`;
  const mention = await send({ chat_id: CHAT, text, mentions: ["sara@contoso.example"] });
  assert.ok(mention.body.content.includes('<at id="0">Sara</at>') && mention.body.content.includes(link(A)), mention.body.content);
  const quote = await send({ chat_id: CHAT, text, quote_message_id: "q1" });
  assert.ok(quote.body.content.startsWith('<attachment id="q1"></attachment>') && quote.body.content.includes(link(A)), quote.body.content);
  const d = mkdtempSync(join(tmpdir(), "m365-links-")); const png = join(d, "shot.png");
  writeFileSync(png, Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 1, 2, 3]));
  const file = await send({ chat_id: CHAT, text, attachments: [{ path: png }] });
  assert.ok(file.body.content.includes(link(A)) && file.body.content.includes("hostedContents/1"), file.body.content);
  const post = await send({ team_id: "t1", channel_id: "c1", text });
  assert.ok(post.body.content.includes(link(A)), post.body.content);
  assert.deepEqual(post.preview.links, [A]);
  const reply = await send({ team_id: "t1", channel_id: "c1", reply_to_message_id: "root1", text });
  assert.ok(reply.body.content.includes(link(A)), reply.body.content);
});

test("an edit links the address, and its preview lists links and formatting", async () => {
  const { body, preview } = await send({ chat_id: CHAT, edit_message_id: "mine", text: `Moved to **${A}**` }, "PATCH");
  assert.equal(body.contentType, "html");
  assert.ok(body.content.includes(`<b>${link(A)}</b>`), body.content);
  assert.deepEqual(preview.links, [A]);
  assert.equal(preview.formatted, true);
  const plain = await send({ chat_id: CHAT, edit_message_id: "mine", text: "Meeting at 4" }, "PATCH");
  assert.deepEqual(plain.body, { contentType: "text", content: "Meeting at 4" });
  assert.equal(plain.preview.links, undefined); assert.equal(plain.preview.formatted, undefined);
});

test("the preview lists each address once", async () => {
  const { preview } = await chat(`${A} and ${A} and https://example.org/b`);
  assert.deepEqual(preview.links, [A, "https://example.org/b"]);
});

test("email drafts get no link, and their addresses are no longer damaged by the marks", async () => {
  const state = {};
  const c = ctxFor([TOK, [/^POST .*\/me\/messages$/, ({ body }) => { state.body = JSON.parse(body).body; return json({ id: "n1" }, 201); }]]);
  const only = await call(c, "email_create_draft", { to: ["m@x.example"], subject: "S", body: "https://example.com/" });
  assert.equal(only.formatted, false);
  assert.deepEqual(state.body, { contentType: "Text", content: "https://example.com/" });
  const underscores = await call(c, "email_create_draft", { to: ["m@x.example"], subject: "S", body: "https://example.com/__init__/x" });
  assert.equal(underscores.formatted, false, "underscores inside an address are not an underline mark");
  assert.equal(state.body.contentType, "Text");
  const marked = await call(c, "email_create_draft", { to: ["m@x.example"], subject: "S", body: "See https://example.com/__init__/x?a=1&b=2 **today**" });
  assert.equal(marked.formatted, true);
  assert.equal(state.body.contentType, "HTML");
  assert.ok(state.body.content.includes("See https://example.com/__init__/x?a=1&amp;b=2 <b>today</b>"), state.body.content);
  assert.ok(!/<a\b|<u>/.test(state.body.content), state.body.content);
  assert.deepEqual(formatText("https://example.com/").links, [], "links are off unless asked for");
});
