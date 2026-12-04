"use client";

import { ImagePlus, Star, X } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { api } from "@/lib/api";

export interface UploadedPhoto {
  assetId: string;
  previewUrl: string;
  status: "uploading" | "done" | "failed";
}

async function sha256Hex(file: File): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", await file.arrayBuffer());
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

/** Browser → presigned PUT straight to object storage → tell the API it's there. The API never sees the bytes. */
export function PhotoUploader({ photos, onChange, cover, onCover }: {
  photos: UploadedPhoto[]; onChange(p: UploadedPhoto[]): void; cover: string | null; onCover(id: string): void;
}) {
  const t = useTranslations("sell");
  const [busy, setBusy] = useState(0);

  async function upload(file: File): Promise<UploadedPhoto> {
    const previewUrl = URL.createObjectURL(file);
    try {
      const init = await api<{ asset_id: string; upload_url: string; headers: Record<string, string> }>("/v1/media/uploads", {
        method: "POST",
        body: { kind: "image", purpose: "listing", mime_type: file.type, bytes: file.size, sha256: await sha256Hex(file) },
      });
      const put = await fetch(init.upload_url, { method: "PUT", headers: init.headers, body: file });
      if (!put.ok) throw new Error(`upload ${put.status}`);
      await api(`/v1/media/${init.asset_id}/complete`, { method: "POST" });
      return { assetId: init.asset_id, previewUrl, status: "done" };
    } catch {
      return { assetId: `failed-${crypto.randomUUID()}`, previewUrl, status: "failed" };
    }
  }

  async function onFiles(list: FileList | null) {
    const files = [...(list ?? [])].filter((f) => f.type.startsWith("image/")).slice(0, 30 - photos.length);
    setBusy((n) => n + files.length);
    let current = photos;
    // Three at a time: fast on good connections, gentle on mobile data.
    for (let i = 0; i < files.length; i += 3) {
      const done = await Promise.all(files.slice(i, i + 3).map(upload));
      current = [...current, ...done];
      onChange(current);
      setBusy((n) => n - done.length);
    }
  }

  return (
    <div>
      <div className="grid grid-cols-3 gap-2 sm:grid-cols-5">
        {photos.map((p) => (
          <div key={p.assetId} className={`group relative aspect-square overflow-hidden rounded-xl border-2 ${cover === p.assetId ? "border-brand" : "border-transparent"}`}>
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={p.previewUrl} alt="" className={`h-full w-full object-cover ${p.status === "failed" ? "opacity-30" : ""}`} />
            {p.status === "done" && (
              <button type="button" onClick={() => onCover(p.assetId)} aria-label={t("cover")}
                      className="absolute start-1.5 top-1.5 rounded-full bg-white/90 p-1.5">
                <Star size={14} fill={cover === p.assetId ? "currentColor" : "none"} />
              </button>
            )}
            <button type="button" aria-label="remove" onClick={() => onChange(photos.filter((x) => x.assetId !== p.assetId))}
                    className="absolute end-1.5 top-1.5 rounded-full bg-white/90 p-1.5"><X size={14} /></button>
          </div>
        ))}
        <label className="flex aspect-square cursor-pointer flex-col items-center justify-center gap-1 rounded-xl border-2 border-dashed border-line text-sm text-ink-soft hover:border-brand">
          <ImagePlus size={22} />
          {busy > 0 ? t("uploading") : t("addPhotos")}
          <input type="file" accept="image/jpeg,image/png,image/webp,image/heic" multiple className="sr-only"
                 onChange={(e) => void onFiles(e.target.files)} />
        </label>
      </div>
    </div>
  );
}
