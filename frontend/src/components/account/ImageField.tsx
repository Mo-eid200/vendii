"use client";

import { Camera, Loader2, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useRef, useState } from "react";
import { api } from "@/lib/api";
import { uploadImage, type UploadPurpose } from "@/lib/media";

/** Pick → upload straight to storage → wait for the resized variants → hand the asset id to the form. */
export function ImageField({ purpose, current, shape, actingAccount, onUploaded, onRemove, label }: {
  purpose: UploadPurpose;
  current: string | null;
  shape: "round" | "square" | "wide";
  actingAccount?: string;
  onUploaded(assetId: string, preview: string): void;
  onRemove(): void;
  label: string;
}) {
  const t = useTranslations("profileEdit");
  const input = useRef<HTMLInputElement>(null);
  const [preview, setPreview] = useState<string | null>(null);
  const [stage, setStage] = useState<"idle" | "uploading" | "processing" | "error">("idle");
  const src = preview ?? current;
  const box = shape === "wide" ? "aspect-[3/1] w-full rounded-[var(--radius-card)]"
    : shape === "round" ? "h-28 w-28 rounded-full" : "h-28 w-28 rounded-[24%] bg-white";

  async function pick(file: File | undefined) {
    if (!file) return;
    if (!file.type.startsWith("image/") || file.size > 15 * 1024 * 1024) return setStage("error");
    const local = URL.createObjectURL(file);
    setPreview(local);
    setStage("uploading");
    try {
      const r = await uploadImage(file, purpose, api, { actingAccount, onStage: (s) => s !== "ready" && setStage(s) });
      onUploaded(r.asset_id, local);
      setStage("idle");
    } catch {
      setStage("error");
      setPreview(null);
    }
  }

  return (
    <div className={shape === "wide" ? "w-full" : "flex items-center gap-4"}>
      <button type="button" onClick={() => input.current?.click()} aria-label={label}
              className={`group relative overflow-hidden border border-line-strong bg-canvas ${box}`}>
        {src ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={src} alt="" className={`h-full w-full ${purpose === "logo" ? "object-contain p-3" : "object-cover"}`} />
        ) : (
          <span className="flex h-full w-full items-center justify-center text-ink-faint"><Camera size={26} /></span>
        )}
        <span className="absolute inset-0 flex items-center justify-center bg-night/45 text-white opacity-0 transition-opacity group-hover:opacity-100 group-focus-visible:opacity-100">
          {stage === "uploading" || stage === "processing" ? <Loader2 className="animate-spin" /> : <Camera />}
        </span>
      </button>
      <div className={shape === "wide" ? "mt-2 flex items-center gap-3" : "space-y-1"}>
        <p className="font-semibold">{label}</p>
        <p className="text-sm text-ink-soft">
          {stage === "uploading" ? t("uploading") : stage === "processing" ? t("processing") : stage === "error" ? t("imageError") : t(`hint.${purpose}`)}
        </p>
        <div className="flex gap-2">
          <button type="button" className="chip" onClick={() => input.current?.click()}>{src ? t("change") : t("upload")}</button>
          {src && (
            <button type="button" className="chip text-danger" onClick={() => { setPreview(null); onRemove(); }}>
              <Trash2 size={14} /> {t("remove")}
            </button>
          )}
        </div>
      </div>
      <input ref={input} type="file" accept="image/jpeg,image/png,image/webp,image/heic" hidden onChange={(e) => void pick(e.target.files?.[0])} />
    </div>
  );
}
