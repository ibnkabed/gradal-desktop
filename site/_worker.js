// The page is static; this worker only joins the downloads, which are cut into parts under /_dl/ (a manifest.json lists
// each one's; Pages serves static files of at most 25 MiB). Written by tools/site_files.py.
const FILES = {
  "/download/Gradal-Desktop.exe": "win", "/download/Gradal-Desktop-Mac.dmg": "mac",
  "/download/Gradal-Scan-Android.apk": "android", "/download/Gradal-Scan-iPhone.ipa": "iphone",
};

async function join(request, env, folder) {
  const listed = await env.ASSETS.fetch(new Request(new URL(`/_dl/${folder}/manifest.json`, request.url)));
  if (!listed.ok) return new Response("Not available yet.", { status: 404 });
  const m = await listed.json();
  const headers = { "content-type": m.type, "content-length": String(m.size), "content-disposition": `attachment; filename="${m.name}"`, "cache-control": "no-store", "x-checksum-sha256": m.sha256 };
  if (request.method === "HEAD") return new Response(null, { headers });
  const { readable, writable } = new FixedLengthStream(m.size);
  (async () => {
    try {
      for (const part of m.parts) {
        const reply = await env.ASSETS.fetch(new Request(new URL(`/_dl/${folder}/${part}`, request.url)));
        if (!reply.ok) throw new Error("missing part " + part);
        await reply.body.pipeTo(writable, { preventClose: true });
      }
      await writable.close();
    } catch (error) {
      await writable.abort(error);
    }
  })().catch(() => {});
  return new Response(readable, { headers });
}

export default {
  async fetch(request, env) {
    const folder = FILES[new URL(request.url).pathname];
    return folder ? join(request, env, folder) : env.ASSETS.fetch(request);
  },
};
