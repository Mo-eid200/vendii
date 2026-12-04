/** Media variants are public, immutable webp files on the CDN; the API returns storage keys. */
export const MEDIA_URL = process.env.NEXT_PUBLIC_MEDIA_URL ?? "http://localhost:9000/vendii-media";

export function mediaUrl(key: string | null | undefined): string | null {
  if (!key) return null;
  return /^https?:\/\//.test(key) ? key : `${MEDIA_URL}/${key}`;
}

export type UploadPurpose = "listing" | "avatar" | "logo" | "cover";

/** Upload one image straight to storage (presigned PUT), then wait until the worker made the variants. */
export async function uploadImage(
  file: File,
  purpose: UploadPurpose,
  apiFn: <T>(path: string, opts?: { method?: string; body?: unknown; actingAccount?: string }) => Promise<T>,
  opts: { actingAccount?: string; onStage?: (s: "uploading" | "processing" | "ready") => void } = {},
): Promise<{ asset_id: string; urls: Record<string, string> }> {
  const sha = await sha256Hex(file);
  const created = await apiFn<{ asset_id: string; upload_url: string; headers?: Record<string, string> }>("/v1/media/uploads", {
    method: "POST",
    body: { kind: "image", purpose, mime_type: file.type, bytes: file.size, sha256: sha },
    actingAccount: opts.actingAccount,
  });
  opts.onStage?.("uploading");
  const put = await fetch(created.upload_url, { method: "PUT", body: file, headers: { "Content-Type": file.type, ...created.headers } });
  if (!put.ok) throw new Error("upload failed");
  await apiFn(`/v1/media/${created.asset_id}/complete`, { method: "POST", body: {}, actingAccount: opts.actingAccount });
  opts.onStage?.("processing");
  for (let i = 0; i < 40; i++) {
    const a = await apiFn<{ status: string; urls?: Record<string, string> }>(`/v1/media/${created.asset_id}`,
      { actingAccount: opts.actingAccount });
    if (a.status === "ready") {
      opts.onStage?.("ready");
      return { asset_id: created.asset_id, urls: a.urls ?? {} };
    }
    if (a.status === "rejected") throw new Error("rejected");
    await new Promise((r) => setTimeout(r, Math.min(400 + i * 150, 1500)));
  }
  return { asset_id: created.asset_id, urls: {} };
}

async function sha256Hex(file: File): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", await file.arrayBuffer());
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, "0")).join("");
}
