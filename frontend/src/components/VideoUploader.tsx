"use client";

import { Clapperboard, Loader2, Play, RotateCcw, X } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { api, ApiError } from "@/lib/api";

/** One short video per listing: picked here, checked for length in the browser first, then again from the file itself
 *  on our side (the browser's word is never trusted), stripped of its metadata and made playable everywhere. */
export interface UploadedVideo {
  assetId: string;
  previewUrl: string;        // the poster once ready, the local file before
  seconds: number | null;
  status: "uploading" | "processing" | "done" | "failed";
  error?: VideoError;
  file?: File;
}

export type VideoError = "too_long" | "too_large" | "type" | "unreadable" | "failed";

export const VIDEO_TYPES: Record<string, string> = {
  "video/mp4": "video/mp4", "video/x-m4v": "video/mp4", "video/quicktime": "video/quicktime", "video/webm": "video/webm",
};
export const DEFAULT_VIDEO_SECONDS = 30;
const DEFAULT_MAX_BYTES = 100 * 1024 * 1024;
// A phone's "30 s" clip is 30.03 s or so: the same leeway as on our side.
const TOLERANCE_S = 0.5;

export function videoMime(file: File): string | null {
  if (VIDEO_TYPES[file.type]) return VIDEO_TYPES[file.type]!;
  if (/\.(mp4|m4v)$/i.test(file.name)) return "video/mp4";
  if (/\.mov$/i.test(file.name)) return "video/quicktime";
  if (/\.webm$/i.test(file.name)) return "video/webm";
  return null;
}

/** The clip's length from the browser's own reading of the file (null when the browser can't tell, e.g. HEVC on some
 *  desktops: the server check still applies). */
export function readDuration(file: File): Promise<number | null> {
  return new Promise((resolve) => {
    const el = document.createElement("video");
    const url = URL.createObjectURL(file);
    const done = (v: number | null) => { clearTimeout(timer); URL.revokeObjectURL(url); el.removeAttribute("src"); resolve(v); };
    const timer = setTimeout(() => done(null), 8000);
    el.preload = "metadata";
    el.muted = true;
    el.onloadedmetadata = () => done(Number.isFinite(el.duration) && el.duration > 0 ? el.duration : null);
    el.onerror = () => done(null);
    el.src = url;
  });
}

export function formatSeconds(s: number | null | undefined): string {
  if (s == null || !Number.isFinite(s)) return "";
  const total = Math.round(s);
  return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, "0")}`;
}

async function sha256Hex(file: File): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", await file.arrayBuffer());
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

const REASONS: Record<string, VideoError> = { too_long: "too_long", too_large: "too_large", not_a_video: "unreadable", unreadable: "unreadable" };

/** Browser → presigned PUT straight to storage → the API checks the length and prepares it. */
export async function uploadListingVideo(file: File, onStage?: (s: "processing") => void): Promise<UploadedVideo> {
  const local = URL.createObjectURL(file);
  const fail = (error: VideoError): UploadedVideo => ({ assetId: `failed-${crypto.randomUUID()}`, previewUrl: local, seconds: null, status: "failed", error, file });
  const mime = videoMime(file);
  if (!mime) return fail("type");
  try {
    const init = await api<{ asset_id: string; upload_url: string; headers: Record<string, string> }>("/v1/media/uploads", {
      method: "POST",
      body: { kind: "video", purpose: "listing", mime_type: mime, bytes: file.size, sha256: await sha256Hex(file) },
    });
    const put = await fetch(init.upload_url, { method: "PUT", headers: init.headers, body: file });
    if (!put.ok) throw new Error(`upload ${put.status}`);
    onStage?.("processing");
    const done = await api<{ status: string; reason?: string }>(`/v1/media/${init.asset_id}/complete`, { method: "POST" });
    let asset: { status: string; reason?: string; urls?: Record<string, string>; duration_ms?: number | null } = done;
    // Usually ready when /complete answers (the API prepares it in the request); otherwise a worker does, in a minute.
    for (let i = 0; i < 90; i++) {
      if (asset.status === "rejected" || (asset.status === "ready" && asset.urls)) break;
      if (asset.status !== "ready") await new Promise((r) => setTimeout(r, Math.min(800 + i * 200, 2500)));
      asset = await api<typeof asset>(`/v1/media/${init.asset_id}`);
    }
    if (asset.status === "rejected") return fail(REASONS[asset.reason ?? ""] ?? "unreadable");
    if (asset.status !== "ready") return fail("failed");
    URL.revokeObjectURL(local);
    return { assetId: init.asset_id, previewUrl: asset.urls?.poster ?? "", seconds: asset.duration_ms ? asset.duration_ms / 1000 : null, status: "done" };
  } catch (e) {
    if (e instanceof ApiError && e.problem.code === "too_large") return fail("too_large");
    if (e instanceof ApiError && e.problem.code === "mime_not_allowed") return fail("type");
    return fail("failed");
  }
}

export function VideoUploader({ video, onChange, maxSeconds = DEFAULT_VIDEO_SECONDS, maxBytes = DEFAULT_MAX_BYTES }: {
  video: UploadedVideo | null; onChange(v: UploadedVideo | null): void; maxSeconds?: number; maxBytes?: number;
}) {
  const t = useTranslations("sell");
  const [checking, setChecking] = useState(false);
  const mb = Math.round(maxBytes / (1024 * 1024));

  async function start(file: File) {
    const local = URL.createObjectURL(file);
    const reject = (error: VideoError) => onChange({ assetId: `failed-${crypto.randomUUID()}`, previewUrl: local, seconds: null, status: "failed", error, file });
    if (!videoMime(file)) return reject("type");
    if (file.size > maxBytes) return reject("too_large");
    setChecking(true);
    const seconds = await readDuration(file);
    setChecking(false);
    if (seconds != null && seconds > maxSeconds + TOLERANCE_S) return reject("too_long");
    onChange({ assetId: `uploading-${crypto.randomUUID()}`, previewUrl: local, seconds, status: "uploading", file });
    const out = await uploadListingVideo(file, () => onChange({ assetId: `processing-${crypto.randomUUID()}`, previewUrl: local, seconds, status: "processing", file }));
    URL.revokeObjectURL(local);
    onChange(out.status === "done" ? { ...out, seconds: out.seconds ?? seconds } : out);
  }

  const busy = checking || video?.status === "uploading" || video?.status === "processing";
  const retryable = video?.status === "failed" && (video.error === "failed" || video.error === "unreadable") && video.file;

  return (
    <div className="space-y-2">
      <p className="text-sm text-ink-soft">{t("videoHint", { seconds: maxSeconds })}</p>
      {!video || (video.status === "failed" && !busy) ? (
        <>
          {video?.status === "failed" && (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-[var(--radius-control)] bg-danger/10 px-4 py-3 text-sm text-danger" role="alert">
              <span>{t(`videoErrors.${video.error ?? "failed"}`, { seconds: maxSeconds, mb })}</span>
              <span className="flex gap-2">
                {retryable && (
                  <button type="button" onClick={() => void start(video.file!)} className="chip h-8 text-ink"><RotateCcw size={14} /> {t("retry")}</button>
                )}
                <button type="button" onClick={() => onChange(null)} className="chip h-8 text-ink"><X size={14} /> {t("removeVideo")}</button>
              </span>
            </div>
          )}
          <label className="flex aspect-[16/7] max-w-md cursor-pointer flex-col items-center justify-center gap-1 rounded-xl border-2 border-dashed border-line text-center text-sm text-ink-soft hover:border-brand">
            {checking ? <Loader2 size={22} className="animate-spin" /> : <Clapperboard size={22} />}
            <span className="font-semibold text-ink">{t("addVideo")}</span>
            <span>{t("videoUpTo", { seconds: maxSeconds })}</span>
            <input type="file" accept="video/mp4,video/quicktime,video/webm,.mp4,.m4v,.mov,.webm" className="sr-only" disabled={checking}
                   onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) void start(f); }} />
          </label>
        </>
      ) : (
        <div className="relative aspect-video max-w-md overflow-hidden rounded-xl bg-night">
          {video.status === "done" && video.previewUrl ? (
            // eslint-disable-next-line @next/next/no-img-element -- poster frame from the media CDN
            <img src={video.previewUrl} alt="" className="h-full w-full object-cover" />
          ) : (
            <video src={video.previewUrl} muted playsInline preload="metadata" className="h-full w-full object-cover opacity-70" />
          )}
          <span className="absolute inset-0 m-auto flex h-12 w-12 items-center justify-center rounded-full bg-black/55 text-white">
            {video.status === "done" ? <Play size={22} fill="currentColor" /> : <Loader2 size={22} className="animate-spin" />}
          </span>
          {video.status !== "done" && (
            <span className="absolute inset-x-0 bottom-0 bg-black/60 py-1 text-center text-xs font-semibold text-white" aria-live="polite">
              {video.status === "uploading" ? t("videoUploading") : t("videoProcessing")}
            </span>
          )}
          {video.status === "done" && video.seconds != null && (
            <span className="tabular absolute bottom-2 start-2 rounded-full bg-black/60 px-2 py-0.5 text-xs font-semibold text-white">{formatSeconds(video.seconds)}</span>
          )}
          {!busy && (
            <button type="button" aria-label={t("removeVideo")} onClick={() => onChange(null)}
                    className="absolute end-2 top-2 rounded-full bg-white/90 p-1.5"><X size={14} /></button>
          )}
        </div>
      )}
    </div>
  );
}
