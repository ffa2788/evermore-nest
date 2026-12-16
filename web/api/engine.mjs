// Same-origin proxy to the nesting engine. ENGINE_URL + ENGINE_API_KEY live only in Vercel env vars (never in the browser).
// Forwards the NEST session cookie to the engine and Set-Cookie back to the browser (cookie has no Domain, Path=/nest,
// so it works on https://evermore.hn/nest through the Netlify proxy and on the vercel.app URL).
import { Readable } from 'node:stream';
import { pipeline } from 'node:stream/promises';
export const config = { maxDuration: 60 };
const OK = /^(api\/(jobs(\/[\w-]+)?|upload|demand|piecesets|auth\/(me|request|verify|password|logout)|audit(\.csv)?|approved(\/version\/\d+(\/(file\/(plt|dxf|png|svg)|update|new-version|status|cut|mpo))?)?|demo\/[\w.\-]+)|files\/[\w-]+\/[\w.\-]+)$/;
async function readRaw(req) { const chunks = []; for await (const c of req) chunks.push(c); return Buffer.concat(chunks); }
export default async function handler(req, res) {
  const base = (process.env.ENGINE_URL || '').replace(/\/$/, '');
  if (!base) { res.status(503).json({ error: 'engine not configured' }); return; }
  const url = new URL(req.url, 'http://x');
  const path = (url.searchParams.get('path') || '').replace(/^\/+/, '');
  if (!OK.test(path)) { res.status(400).json({ error: 'bad path' }); return; }
  url.searchParams.delete('path');
  const qs = url.searchParams.toString();
  const xff = String(req.headers['x-forwarded-for'] || '').split(',')[0].trim() || String(req.headers['x-real-ip'] || '');
  const headers = { 'x-api-key': process.env.ENGINE_API_KEY || '', 'x-nest-client-ip': xff };
  for (const h of ['content-type', 'cookie', 'user-agent']) if (req.headers[h]) headers[h] = req.headers[h];
  let body;
  if (req.method === 'POST') body = await readRaw(req);
  try {
    const ctl = new AbortController(); const t = setTimeout(() => ctl.abort(), 55000);
    const r = await fetch(`${base}/${path}${qs ? '?' + qs : ''}`, { method: req.method, headers, body, signal: ctl.signal, redirect: 'manual' });
    clearTimeout(t);
    res.status(r.status);
    for (const h of ['content-type', 'content-disposition', 'content-length', 'cache-control']) { const v = r.headers.get(h); if (v) res.setHeader(h, v); }
    const sc = typeof r.headers.getSetCookie === 'function' ? r.headers.getSetCookie() : (r.headers.get('set-cookie') ? [r.headers.get('set-cookie')] : []);
    if (sc.length) res.setHeader('set-cookie', sc);
    const fm = path.match(/^files\/([\w-]+)\/([\w.\-]+)$/);
    const am = /^approved\/version\/\d+\/file\//.test(path);
    if ((fm || am) && r.ok) {
      // files: real downloads with a filename, streamed (no size limit from buffering), never cached (each download is logged)
      if (fm && !/\.(png|svg)$/i.test(fm[2])) res.setHeader('content-disposition', `attachment; filename="NEST_${fm[1]}_${fm[2]}"`);
      res.setHeader('cache-control', 'private, no-store');
      if (!r.body) { res.end(); return; }
      await pipeline(Readable.fromWeb(r.body), res); return;
    }
    if (!r.headers.get('cache-control')) res.setHeader('cache-control', 'no-store');
    res.send(Buffer.from(await r.arrayBuffer()));
  } catch (e) { res.status(502).json({ error: 'engine unreachable' }); }
}
