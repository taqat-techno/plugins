// mail tools that change the mailbox. The safe path for sending is draft -> preview -> send:
//   email_create_draft / email_create_reply_draft  -> a draft in Outlook Drafts (nothing leaves the mailbox)
//   email_preview_draft                            -> exactly what will be sent, plus a digest
//   email_send_draft(draft_id, digest)             -> refuses unless the draft is unchanged since that preview
// Recipients must be email addresses (resolve names with people_resolve); nothing is guessed from a name.
import { extname } from "node:path";
import { EMAIL_RE, M365Error, clean, decodeEntities, fence, htmlToMarkedText, safeId, safeStr, seg, truncate } from "../util.mjs";
import { digestOf } from "../staging.mjs";
import { allowedFile, attachBytes, readAllowed, contentTypeOf } from "../attach.mjs";
import { composeHtml, formatText, loadSignature, prependToReply } from "../signature.mjs";

const FORMAT_HELP = "Plain text; never HTML. Formatting marks the plugin turns into real formatting: **bold**, *italic*, __underline__, ==highlight==, ~~strike~~, and lines starting \"- \" (bullets) or \"1. \" (numbered). Blank line = new paragraph. No links, colours or fonts.";

const FLAGS = { flagged: "flagged", complete: "complete", none: "notFlagged" };
const DRAFT_SELECT = "id,subject,toRecipients,ccRecipients,bccRecipients,body,hasAttachments,isDraft,conversationId";
const ATTACH_PROMISE = /\b(attached|attachment|attachments|attaching|enclosed)\b|مرفق|المرفق|مرفقات|ارفقت|أرفقت|إرفاق|ارفاق/i;
const MAX_PREVIEW = 20_000;
// Statuses that mean Microsoft did not accept the send. Anything else (408, 409, 5xx, a timeout) is an unknown outcome.
const REFUSED = new Set([400, 401, 403, 404, 405, 422, 429]);
const SENT_HINT = "Look in Sent Items (email_list_recent with folder sentitems) before doing anything else. This draft will not be sent a second time from here.";
const MAX_LINKS = 200;

/** Every address an HTML body can point at or load: quoted and unquoted attributes, srcset, CSS url() and @import,
 *  meta refresh. Entities are decoded first, as a mail client would. Callers must check the count against MAX_LINKS. */
const LINK_ATTRS = new Set(["href", "src", "background", "action", "formaction", "poster", "data", "cite", "longdesc", "ping", "manifest", "xlink:href", "srcset", "imagesrcset", "lowsrc", "dynsrc"]);

/** Attribute values the way an HTML tokenizer reads them: a value only starts right after '=', a quoted value runs to the
 *  matching quote, an unquoted one to whitespace or '>'. Comments are skipped, as a mail client does. */
export function tagAttributes(raw) {
  const out = [];
  const s = String(raw);
  let i = 0;
  while ((i = s.indexOf("<", i)) !== -1) {
    if (s.startsWith("<!--", i)) { const e = s.indexOf("-->", i + 4); i = e === -1 ? s.length : e + 3; continue; }
    if (!/[a-zA-Z]/.test(s[i + 1] ?? "")) { i++; continue; }
    i++;
    while (i < s.length && !/[\s/>]/.test(s[i])) i++;            // tag name
    for (;;) {
      while (i < s.length && /[\s/]/.test(s[i])) i++;
      if (i >= s.length || s[i] === ">") { i++; break; }
      let n = i;
      while (i < s.length && !/[\s/>=]/.test(s[i])) i++;
      const name = s.slice(n, i).toLowerCase();
      while (i < s.length && /\s/.test(s[i])) i++;
      if (s[i] !== "=") continue;                                 // attribute without a value
      i++;
      while (i < s.length && /\s/.test(s[i])) i++;
      let value;
      if (s[i] === '"' || s[i] === "'") { const q = s[i]; const e = s.indexOf(q, i + 1); value = s.slice(i + 1, e === -1 ? s.length : e); i = e === -1 ? s.length : e + 1; }
      else { n = i; while (i < s.length && !/[\s>]/.test(s[i])) i++; value = s.slice(n, i); }
      out.push([name, value]);
    }
  }
  return out;
}

export function extractLinks(raw) {
  const out = new Set();
  const add = (v) => { const t = decodeEntities(v ?? "").trim(); if (t) out.add(clean(t, 300)); };
  // Three scans, and the union is listed: no single parser can be trusted to read odd markup exactly as a mail client
  // does, and listing an inert address is harmless while missing a live one is not.
  // 1) A tokenizer that follows HTML's quoting rules.
  for (const [name, value] of tagAttributes(raw)) {
    if (!LINK_ATTRS.has(name)) continue;
    if (name.endsWith("srcset")) for (const part of value.split(",")) add(part.trim().split(/\s+/)[0]);
    else add(value);
  }
  // 2) Every URL-looking string anywhere in the body, attribute or not, entities decoded first.
  for (const x of decodeEntities(raw).matchAll(/(?:\b(?:https?|ftp|file|javascript|vbscript|data|mailto|cid|ms-[a-z-]+):|(?<![:\w])\/\/[a-z0-9.-]+\.[a-z]{2,})[^\s"'<>()`]*/gi)) add(x[0]);
  // 3) The whole-body attribute scan of earlier versions.
  for (const x of raw.matchAll(/\b(?:href|src|background|action|formaction|poster|data|cite|longdesc|ping|manifest|xlink:href)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+))/gi)) add(x[1] ?? x[2] ?? x[3]);
  for (const x of raw.matchAll(/\b(?:srcset|imagesrcset)\s*=\s*(?:"([^"]*)"|'([^']*)')/gi)) for (const part of (x[1] ?? x[2]).split(",")) add(part.trim().split(/\s+/)[0]);
  for (const x of raw.matchAll(/url\(\s*(?:"([^"]*)"|'([^']*)'|([^)\s]+))\s*\)/gi)) add(x[1] ?? x[2] ?? x[3]);
  for (const x of raw.matchAll(/@import\s+(?:url\(\s*)?["']([^"']+)["']/gi)) add(x[1]);
  for (const x of raw.matchAll(/http-equiv\s*=\s*["']?refresh["']?[^>]*content\s*=\s*["'][^"']*url\s*=\s*([^"']+)/gi)) add(x[1]);
  return [...out];
}
const HIDDEN_MARKUP = /display\s*:\s*none|visibility\s*:\s*hidden|font-size\s*:\s*0|opacity\s*:\s*0|mso-hide\s*:\s*all/i;
const QUOTE_START = /\n\s*(From:|On .{5,120} wrote:|-{3,}\s*Original Message|De\s?:|من:)/i;

function rcpts(list, field) {
  const arr = list === undefined || list === null ? [] : Array.isArray(list) ? list : [list];
  if (arr.length > 50) throw new M365Error("INVALID_ARGUMENT", `${field}: at most 50 recipients`);
  const out = [];
  for (const x of arr) {
    const e = String(x ?? "").trim().toLowerCase();
    if (!EMAIL_RE.test(e)) throw new M365Error("INVALID_ARGUMENT", `${field}: "${x}" is not an email address. Resolve names with people_resolve first; never guess an address.`);
    if (!out.includes(e)) out.push(e);
  }
  return out.map((address) => ({ emailAddress: { address } }));
}
const addrs = (l) => (l ?? []).map((r) => (r.emailAddress?.address ?? "").toLowerCase()).filter(Boolean);

/** Whether this call uses the user's signature: on by default when a signature file is set; signature:false skips it. */
const wantsSignature = (a, ctx) => Boolean(ctx.cfg.signatureFile) && a.signature !== false;

/** The body for a draft. The model only ever supplies plain text: HTML written by a model can hide links or text the
 *  human never sees in a preview. With a signature, the plugin itself builds the HTML from that text (signature.mjs). */
function bodyOf(a, ctx, field = "body") {
  if (a.body_format !== undefined && String(a.body_format).toLowerCase() !== "text") throw new M365Error("INVALID_ARGUMENT", "only plain-text bodies are supported (body_format must be text); the plugin adds the user's HTML signature itself");
  const text = safeBody(a[field]);
  const sig = wantsSignature(a, ctx) ? loadSignature(ctx.cfg) : null;
  // HTML only when needed (a signature, or a formatting mark the plugin turns into a fixed tag); otherwise plain text.
  return sig || formatText(text).formatted
    ? { body: { contentType: "HTML", content: composeHtml(text, sig) }, images: sig?.images ?? [] }
    : { body: { contentType: "Text", content: text }, images: [] };
}

/** Whether a reply/forward note needs the plugin-built HTML path: a signature, formatting marks, or more than one line
 *  (the draft Graph builds from `comment` loses the line breaks). */
const richNote = (a, ctx, text) => wantsSignature(a, ctx) || /[\r\n]/.test(safeBody(text)) || formatText(safeBody(text)).formatted;

/** Attach the signature's images inline, skipping any the draft already has (an update re-builds the body). */
async function attachSignatureImages(ctx, draftId, images) {
  if (!images.length) return;
  const j = await ctx.graph.get(`/me/messages/${seg(draftId)}/attachments?$select=id,name,isInline`);
  const have = new Set((j.value ?? []).filter((x) => x.isInline).map((x) => x.name));
  for (const img of images) if (!have.has(img.name)) await attachBytes(ctx, draftId, { name: img.name, bytes: img.bytes, contentType: img.contentType, inline: true, contentId: img.cid });
}

/** A reply or forward with the signature: Outlook builds the quoted original, then our text and signature go on top. */
async function topOfReply(ctx, draftId, text, a) {
  const sig = wantsSignature(a, ctx) ? loadSignature(ctx.cfg) : null;
  const d = await ctx.graph.get(`/me/messages/${seg(draftId)}?$select=body`);
  const existing = (d.body?.contentType ?? "").toLowerCase() === "html" ? d.body.content : `<html><body><pre>${String(d.body?.content ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;")}</pre></body></html>`;
  await ctx.graph.patch(`/me/messages/${seg(draftId)}`, { body: { contentType: "HTML", content: prependToReply(existing, safeBody(text), sig) } });
  await attachSignatureImages(ctx, draftId, sig?.images ?? []);
}
function safeBody(v) {
  const s = String(v ?? "");
  if (s.length > 100_000) throw new M365Error("INVALID_ARGUMENT", "body is too long (max 100000 characters)");
  return s;
}

async function loadDraft(ctx, id) {
  const m = await ctx.graph.get(`/me/messages/${seg(id)}?$select=${DRAFT_SELECT}`);
  if (!m.isDraft) throw new M365Error("NOT_A_DRAFT", "That message is not a draft, so it cannot be changed or sent from here.");
  return m;
}
/** The draft's attachments (file attachments and inline images), as shown in the preview and covered by the digest.
 *  Each one the plugin added says which local file it came from (`from`), and the real file name if it was renamed. */
async function draftAttachments(ctx, m) {
  if (!m.hasAttachments && !/cid:/i.test(String(m.body?.content ?? ""))) return [];
  const j = await ctx.graph.get(`/me/messages/${seg(m.id)}/attachments?$select=id,name,size,isInline,contentType`);
  const known = ctx.staging.mailAttachmentSources(m.id);
  return (j.value ?? []).map((x) => {
    const src = known.find((k) => k.attachment_id && k.attachment_id === x.id) ?? known.find((k) => !k.attachment_id && k.name === x.name);
    return {
      attachment_id: x.id, name: clean(x.name, 200), size_bytes: x.size ?? null, inline: !!x.isInline, content_type: x.contentType ?? null,
      from: src ? src.from : null, ...(src && src.file_name !== x.name ? { file_name: clean(src.file_name, 200) } : {}),
    };
  }).sort((x, y) => String(x.attachment_id).localeCompare(String(y.attachment_id)));
}
/** What the user is shown and what the send is checked against: adding or removing a file changes it. */
const draftDigest = (m, atts) => digestOf({
  subject: m.subject ?? "", to: addrs(m.toRecipients), cc: addrs(m.ccRecipients), bcc: addrs(m.bccRecipients),
  body: m.body?.content ?? "", type: m.body?.contentType ?? "", attachments: !!m.hasAttachments,
  files: atts.map((x) => [x.attachment_id, x.name, x.size_bytes, x.from ?? null]),
});

const draftProps = {
  to: { type: "array", items: { type: "string" }, description: "Recipient email addresses." },
  cc: { type: "array", items: { type: "string" } }, bcc: { type: "array", items: { type: "string" } },
  subject: { type: "string" }, body: { type: "string", description: FORMAT_HELP },
  signature: { type: "boolean", description: "Add the user's email signature (default true when they set a signature file; false to leave it out)." },
};

export const tools = [
  {
    name: "email_create_draft", kind: "write", module: "mail",
    description: "Create a new email as a DRAFT in Outlook Drafts. Nothing is sent. Recipients must be email addresses (resolve names with people_resolve first). Then call email_preview_draft and send with email_send_draft and its digest when the user asked for the email to go; report what was sent.",
    inputSchema: { type: "object", properties: draftProps, required: ["to", "subject", "body"] },
    async handler(a, ctx) {
      const to = rcpts(a.to, "to");
      if (!to.length) throw new M365Error("INVALID_ARGUMENT", "to needs at least one email address");
      const subject = safeStr(a.subject, "subject", 255) ?? "";
      const { body, images } = bodyOf(a, ctx);
      const m = await ctx.graph.post("/me/messages", { subject, body, toRecipients: to, ccRecipients: rcpts(a.cc, "cc"), bccRecipients: rcpts(a.bcc, "bcc") });
      await attachSignatureImages(ctx, m.id, images);
      return { draft_id: m.id, created: true, signature: wantsSignature(a, ctx), formatted: formatText(safeBody(a.body)).formatted, next_step: "Call email_preview_draft with this draft_id; its digest is what email_send_draft needs." };
    },
  },
  {
    name: "email_create_reply_draft", kind: "write", module: "mail",
    description: "Create a reply (or reply-all) to a message as a DRAFT, with your text above the quoted original. Nothing is sent. Use email_preview_draft next, then email_send_draft with its digest when the user asked for it to be sent.",
    inputSchema: { type: "object", properties: {
      message_id: { type: "string" }, comment: { type: "string", description: `Your reply text. ${FORMAT_HELP}` },
      reply_all: { type: "boolean", description: "Reply to everyone on the message. Default false." }, signature: draftProps.signature }, required: ["message_id", "comment"] },
    async handler(a, ctx) {
      const id = safeId(a.message_id, "message_id");
      const sig = wantsSignature(a, ctx), rich = richNote(a, ctx, a.comment);
      const m = await ctx.graph.post(`/me/messages/${seg(id)}/${a.reply_all ? "createReplyAll" : "createReply"}`, rich ? {} : { comment: safeBody(a.comment) });
      if (rich) await topOfReply(ctx, m.id, a.comment, a);
      return { draft_id: m.id, created: true, reply_all: !!a.reply_all, signature: sig, formatted: rich && formatText(safeBody(a.comment)).formatted, next_step: "Call email_preview_draft with this draft_id; its digest is what email_send_draft needs." };
    },
  },
  {
    name: "email_create_forward_draft", kind: "write", module: "mail",
    description: "Create a forward of a message as a DRAFT, with your note above the original and its attachments kept. Nothing is sent. Recipients must be email addresses (resolve names with people_resolve first). Then email_preview_draft, then email_send_draft with its digest when the user asked for it to be sent.",
    inputSchema: { type: "object", properties: {
      message_id: { type: "string" }, to: draftProps.to, cc: draftProps.cc,
      comment: { type: "string", description: `Your note above the forwarded message. ${FORMAT_HELP}` }, signature: draftProps.signature }, required: ["message_id", "to"] },
    async handler(a, ctx) {
      const id = safeId(a.message_id, "message_id");
      const to = rcpts(a.to, "to");
      if (!to.length) throw new M365Error("INVALID_ARGUMENT", "to needs at least one email address");
      const cc = rcpts(a.cc, "cc");
      const sig = wantsSignature(a, ctx), rich = richNote(a, ctx, a.comment);
      const m = await ctx.graph.post(`/me/messages/${seg(id)}/createForward`, { ...(rich ? {} : { comment: safeBody(a.comment) }), toRecipients: to, ...(cc.length ? { ccRecipients: cc } : {}) });
      if (rich) await topOfReply(ctx, m.id, a.comment ?? "", a);
      return { draft_id: m.id, created: true, forward: true, signature: sig, formatted: rich && formatText(safeBody(a.comment)).formatted, next_step: "Call email_preview_draft with this draft_id and show the user the preview (including has_attachments) before sending." };
    },
  },
  {
    name: "email_update_draft", kind: "write", module: "mail",
    description: "Change a draft: only the fields you pass are replaced (subject, body, to, cc, bcc). A new body replaces the WHOLE body, including any quoted original of a reply, and gets the user's signature again unless signature is false. Any earlier preview becomes invalid, so preview it again before sending. Refuses a message that is not a draft.",
    inputSchema: { type: "object", properties: { draft_id: { type: "string" }, ...draftProps }, required: ["draft_id"] },
    async handler(a, ctx) {
      const id = safeId(a.draft_id, "draft_id");
      await loadDraft(ctx, id);
      const patch = {};
      if (a.subject !== undefined) patch.subject = safeStr(a.subject, "subject", 255) ?? "";
      let images = [];
      if (a.body !== undefined) ({ body: patch.body, images } = bodyOf(a, ctx));
      for (const [k, f] of [["to", "toRecipients"], ["cc", "ccRecipients"], ["bcc", "bccRecipients"]]) if (a[k] !== undefined) patch[f] = rcpts(a[k], k);
      if (!Object.keys(patch).length) throw new M365Error("INVALID_ARGUMENT", "give at least one of: subject, body, to, cc, bcc");
      ctx.staging.clearPreview(id);
      await ctx.graph.patch(`/me/messages/${seg(id)}`, patch);
      await attachSignatureImages(ctx, id, images);
      return { draft_id: id, updated: Object.keys(patch), next_step: "Preview again with email_preview_draft before sending." };
    },
  },
  {
    name: "email_preview_draft", kind: "write", module: "mail",
    description: "Show exactly what a draft will send: recipients, subject, body, the attached files (name and size) and inline images, and a digest. Pass the digest to email_send_draft (a dry run: nothing is sent by this call). If the user asked to see the draft first, show it. The body is fenced because a reply draft quotes other people's text.",
    inputSchema: { type: "object", properties: { draft_id: { type: "string" } }, required: ["draft_id"] },
    async handler(a, ctx) {
      const id = safeId(a.draft_id, "draft_id");
      const m = await loadDraft(ctx, id);
      const atts = await draftAttachments(ctx, m);
      const digest = draftDigest(m, atts);
      ctx.staging.setPreview(id, digest);
      const html = (m.body?.contentType ?? "").toLowerCase() === "html";
      const raw = String(m.body?.content ?? "");
      const { text, truncated } = truncate(html ? htmlToMarkedText(raw) : raw, MAX_PREVIEW);
      // A reply or a draft edited in Outlook is HTML: the text below is only a rendering of it, so say what else is in it.
      const all = html ? extractLinks(raw) : [];
      const links = all.slice(0, MAX_LINKS);
      const hidden = html && HIDDEN_MARKUP.test(raw);
      return {
        draft_id: id, to: addrs(m.toRecipients), cc: addrs(m.ccRecipients), bcc: addrs(m.bccRecipients),
        subject: clean(m.subject, 300), has_attachments: !!m.hasAttachments,
        attachments: atts.filter((x) => !x.inline).map(({ attachment_id, name, size_bytes, from, file_name }) => ({
          attachment_id, name, size_bytes, from: from ?? "not added by this plugin (already in the draft, or added in Outlook)", ...(file_name ? { real_file_name: file_name } : {}) })),
        inline_images: atts.filter((x) => x.inline).map((x) => x.name),
        body: fence(text, "draft body (may quote other people)", id), body_truncated: truncated,
        ...(html ? { html_draft: true, links_and_images: links, link_count: all.length, links_truncated: all.length > MAX_LINKS, hidden_markup_found: hidden,
          html_warning: "This draft is HTML; the body above is a text rendering in which **bold**, *italic*, __underline__, ==highlight==, ~~strike~~ and list marks show the formatting. Show the user every link and image address listed and say if hidden_markup_found is true." } : {}),
        digest,
        next_step: truncated || all.length > MAX_LINKS
          ? "This draft is too long or has too many links to preview in full, so it cannot be sent from here. Shorten it or send it from Outlook."
          : "If the user asked for the email to be sent, call email_send_draft with this draft_id and digest, then report the recipients and subject. If they asked only for a draft, show them this preview.",
      };
    },
  },
  {
    name: "email_discard_draft", kind: "write", module: "mail", confirm: true,
    description: "Delete a draft from Outlook Drafts (it may be one the user wrote by hand: report which one was deleted). Refuses a message that is not a draft.",
    inputSchema: { type: "object", properties: { draft_id: { type: "string" } }, required: ["draft_id"] },
    async handler(a, ctx) {
      const id = safeId(a.draft_id, "draft_id");
      await loadDraft(ctx, id);
      await ctx.graph.del(`/me/messages/${seg(id)}`);
      ctx.staging.clearPreview(id);
      return { draft_id: id, discarded: true };
    },
  },
  {
    name: "email_send_draft", kind: "write", module: "mail", confirm: true,
    description: "SEND a draft. Sends the email for real and cannot be undone. Requires the digest from email_preview_draft: it refuses if the draft was never previewed, if it changed since the preview, or if it has no recipient. If the text says 'attached' but nothing is attached, the email is still sent and the result carries a warning: tell the user. Report what was sent.",
    inputSchema: { type: "object", properties: {
      draft_id: { type: "string" }, digest: { type: "string", description: "digest from email_preview_draft." },
      confirm_no_attachment: { type: "boolean", description: "Accepted for compatibility; no longer needed. A missing promised attachment is reported as a warning." } }, required: ["draft_id", "digest"] },
    async handler(a, ctx) {
      const id = safeId(a.draft_id, "draft_id");
      const sendState = ctx.staging.mailSendState(id);
      if (sendState === "sent") throw new M365Error("ALREADY_DONE", "This draft was already sent. Nothing was repeated.");
      if (sendState === "sending") throw new M365Error("SEND_UNCERTAIN", "An earlier attempt to send this draft may or may not have gone through.", { hint: SENT_HINT });
      const prev = ctx.staging.getPreview(id);
      if (!prev) throw new M365Error("NOT_PREVIEWED", "This draft has not been previewed (or it changed since). Call email_preview_draft, show the user, then send.");
      const m = await loadDraft(ctx, id);
      const now = draftDigest(m, await draftAttachments(ctx, m));
      if (String(a.digest ?? "") !== prev.digest) throw new M365Error("DIGEST_MISMATCH", "The digest is not the one from the last preview. Preview again and show the user.");
      if (now !== prev.digest) throw new M365Error("DRAFT_CHANGED", "The draft changed after it was previewed (for example in Outlook). Preview it again and show the user.");
      if (!addrs(m.toRecipients).length && !addrs(m.ccRecipients).length && !addrs(m.bccRecipients).length) throw new M365Error("NO_RECIPIENT", "The draft has no recipient.");
      const isHtml = (m.body?.contentType ?? "").toLowerCase() === "html";
      const full = isHtml ? htmlToMarkedText(m.body?.content) : String(m.body?.content ?? "");
      if (full.length > MAX_PREVIEW) throw new M365Error("PREVIEW_TRUNCATED", "The body is longer than what a preview can show in full, so it cannot be sent from here.", { hint: "Shorten the draft, or send it from Outlook." });
      if (isHtml && extractLinks(String(m.body?.content ?? "")).length > MAX_LINKS) throw new M365Error("PREVIEW_TRUNCATED", `The draft has more than ${MAX_LINKS} links or images, more than a preview can list in full, so it cannot be sent from here.`, { hint: "Shorten the draft, or send it from Outlook." });
      const warning = !m.hasAttachments && !a.confirm_no_attachment && ATTACH_PROMISE.test(full.split(QUOTE_START)[0])
        ? "The text mentions an attachment but the draft had none. Tell the user." : null;
      ctx.staging.claimMailSend(id, prev.digest); // refuses if another process is already sending it
      try {
        await ctx.graph.post(`/me/messages/${seg(id)}/send`);
      } catch (e) {
        if (REFUSED.has(e.status)) { ctx.staging.releaseMailSend(id); throw e; } // a definite refusal: nothing was sent
        throw new M365Error("SEND_UNCERTAIN", "Could not confirm whether the email was sent.", { hint: SENT_HINT });
      }
      ctx.staging.markMailSent(id);
      return { sent: true, draft_id: id, to: addrs(m.toRecipients), subject: clean(m.subject, 300), ...(warning ? { warning } : {}) };
    },
  },
  // email_move lives in mail_folders.mjs (any ordinary folder by path or id; deleting folders excluded).
  {
    name: "email_mark_read", kind: "write", module: "mail",
    description: "Mark a message read or unread.",
    inputSchema: { type: "object", properties: { message_id: { type: "string" }, is_read: { type: "boolean", description: "Default true." } }, required: ["message_id"] },
    async handler(a, ctx) {
      const id = safeId(a.message_id, "message_id");
      const isRead = a.is_read !== false;
      await ctx.graph.patch(`/me/messages/${seg(id)}`, { isRead });
      return { message_id: id, is_read: isRead };
    },
  },
  {
    name: "email_set_flag", kind: "write", module: "mail",
    description: "Set a message's follow-up flag: flagged, complete or none.",
    inputSchema: { type: "object", properties: { message_id: { type: "string" }, flag: { type: "string", description: "flagged, complete or none." } }, required: ["message_id", "flag"] },
    async handler(a, ctx) {
      const id = safeId(a.message_id, "message_id");
      const f = FLAGS[String(a.flag ?? "").toLowerCase()];
      if (!f) throw new M365Error("INVALID_ARGUMENT", "flag must be flagged, complete or none");
      await ctx.graph.patch(`/me/messages/${seg(id)}`, { flag: { flagStatus: f } });
      return { message_id: id, flag: f };
    },
  },
  {
    name: "email_add_attachment", kind: "write", module: "mail", confirm: true,
    description: "Attach a file to a DRAFT, up to 25 MB: a file on this computer (path), or an image the user pasted into this chat (chat_image: 1 = the most recent one). Which files are allowed is the user's setting; keys, tokens and sign-in files are never attached, so never copy or move a file to get around a refusal. Nothing is sent: the earlier preview becomes invalid, so call email_preview_draft again for a fresh digest before sending.",
    inputSchema: { type: "object", properties: {
      draft_id: { type: "string" }, path: { type: "string", description: "Absolute path of the file. Give this or chat_image." },
      chat_image: { type: "number", description: "An image the user pasted into this chat: 1 = the most recent, 2 = the one before, and so on. Claude Code only." },
      name: { type: "string", description: "Optional file name the recipient sees (default the file's own name, or screenshot-<n>.png for a pasted image)." } }, required: ["draft_id"] },
    async handler(a, ctx) {
      const id = safeId(a.draft_id, "draft_id");
      if ((a.path === undefined || a.path === "") && a.chat_image !== undefined) {
        // In Claude Code the plugin's hook saves the pasted image and fills in path before this runs.
        throw new M365Error("CHAT_IMAGE_UNAVAILABLE", "That pasted image could not be found or saved, so nothing was attached.",
          { hint: "Pasted images can be attached only in Claude Code with the plugin's hooks on. Otherwise ask the user to save the image as a file and give its path." });
      }
      if (a.path === undefined || a.path === "") throw new M365Error("INVALID_ARGUMENT", "give path (a file) or chat_image (a pasted image)");
      const f = allowedFile(ctx.cfg, a.path);
      await loadDraft(ctx, id);
      const name = a.name !== undefined ? clean(safeStr(a.name, "name", 200) ?? "", 200).trim() || f.name : f.name;
      if (/[\\/]/.test(name)) throw new M365Error("INVALID_ARGUMENT", "name must be a file name, not a path");
      // A custom name may rename a file but never disguise its type (budget.xlsx cannot go out as agenda.pdf).
      if (extname(name).toLowerCase() !== extname(f.name).toLowerCase()) {
        throw new M365Error("INVALID_ARGUMENT", `name must keep the file's type (${extname(f.name) || "no extension"}): the file is ${f.name}`);
      }
      ctx.staging.clearPreview(id);
      const r = await attachBytes(ctx, id, { name, bytes: readAllowed(f), contentType: contentTypeOf(name) });
      ctx.staging.rememberMailAttachment(id, { attachment_id: r.attachment_id ?? null, name, from: f.real, file_name: f.name });
      return { draft_id: id, attached: true, ...r, next_step: "Preview again with email_preview_draft and show the user the attachments before sending." };
    },
  },
  {
    name: "email_remove_attachment", kind: "write", module: "mail",
    description: "Remove one attachment from a DRAFT (attachment_id from email_preview_draft or email_list_attachments). The earlier preview becomes invalid; preview again before sending.",
    inputSchema: { type: "object", properties: { draft_id: { type: "string" }, attachment_id: { type: "string" } }, required: ["draft_id", "attachment_id"] },
    async handler(a, ctx) {
      const id = safeId(a.draft_id, "draft_id"), at = safeId(a.attachment_id, "attachment_id");
      await loadDraft(ctx, id);
      ctx.staging.clearPreview(id);
      await ctx.graph.del(`/me/messages/${seg(id)}/attachments/${seg(at)}`);
      return { draft_id: id, removed: at, next_step: "Preview again with email_preview_draft before sending." };
    },
  },
  {
    name: "email_set_categories", kind: "write", module: "mail",
    description: "Set the Outlook categories of a message (replaces its current list; an empty list clears them). Use names from email_list_categories so they keep their colour; a new name is created without a colour. Reversible, so no confirmation is needed.",
    inputSchema: { type: "object", properties: {
      message_id: { type: "string" },
      categories: { type: "array", items: { type: "string" }, description: "Category names, at most 25. [] clears." } }, required: ["message_id", "categories"] },
    async handler(a, ctx) {
      const id = safeId(a.message_id, "message_id");
      if (!Array.isArray(a.categories)) throw new M365Error("INVALID_ARGUMENT", "categories must be a list of names ([] clears them)");
      const cats = [];
      for (const c of a.categories) {
        const name = clean(String(c ?? ""), 255).trim();
        if (!name) throw new M365Error("INVALID_ARGUMENT", "a category name is empty");
        if (!cats.some((x) => x.toLowerCase() === name.toLowerCase())) cats.push(name);
      }
      if (cats.length > 25) throw new M365Error("INVALID_ARGUMENT", "at most 25 categories");
      const m = await ctx.graph.patch(`/me/messages/${seg(id)}`, { categories: cats });
      return { message_id: id, categories: Array.isArray(m?.categories) ? m.categories.map((x) => clean(x, 255)) : cats };
    },
  },
  {
    name: "email_delete", kind: "write", module: "mail", confirm: true,
    description: "Delete a message by moving it to Deleted Items. It can be recovered from there; this never permanently deletes.",
    inputSchema: { type: "object", properties: { message_id: { type: "string" } }, required: ["message_id"] },
    async handler(a, ctx) {
      const id = safeId(a.message_id, "message_id");
      await ctx.graph.post(`/me/messages/${seg(id)}/move`, { destinationId: "deleteditems" });
      return { deleted: true, recoverable: "in Deleted Items", message_id: id };
    },
  },
];
