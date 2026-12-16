"use client";
import { useEffect, useId, useRef, useState, type DragEvent, type RefObject } from "react";
import { UploadImageIcon } from "@/components/Icons";
import { Button } from "@/components/ui/Button";
import type { Copy } from "@/lib/copy";
import { fileTypeName, formatFileSize, type ImageProblem } from "@/lib/requestInput";
interface ScreenshotUploaderProps {
  copy: Copy;
  inputRef: RefObject<HTMLInputElement | null>;
  previewUrl: string;
  fileName: string | null;
  fileType: string | null;
  fileSize: number | null;
  /** A refused file (wrong type, too large, empty). The previous screenshot, if any, is kept. */
  problem: { reason: ImageProblem; size: number } | null;
  disabled: boolean;
  onSelect: (file: File) => void;
  onRemove: () => void;
}
/**
 * Choose, drop, preview, replace and remove a screenshot.
 *
 * The real file input is visually hidden but stays focusable, so the keyboard and screen readers use the native
 * control. The visible button is its label. The original File goes to the parent untouched: no base64 conversion and
 * no re-encoding happens here. The preview is aspect-preserving and its enlarged view is a native modal dialog.
 */
export function ScreenshotUploader({
  copy,
  inputRef,
  previewUrl,
  fileName,
  fileType,
  fileSize,
  problem,
  disabled,
  onSelect,
  onRemove,
}: ScreenshotUploaderProps) {
  const t = copy.request;
  const hintId = useId();
  const errorId = useId();
  const [dragging, setDragging] = useState(false);
  const [extraFiles, setExtraFiles] = useState(false);
  const [enlarged, setEnlarged] = useState(false);
  const hasFile = previewUrl !== "";
  function choose(files: FileList | null) {
    if (!files || files.length === 0) return;
    const images = Array.from(files);
    setExtraFiles(images.length > 1);
    onSelect(images[0]);
  }
  function onDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragging(false);
    if (disabled) return;
    choose(event.dataTransfer.files);
  }
  const problemText = problem
    ? problem.reason === "type"
      ? t.problemImageType
      : problem.reason === "size"
        ? t.problemImageSize(formatFileSize(problem.size))
        : problem.reason === "empty_file"
          ? t.problemImageEmpty
          : t.problemImageMissing
    : null;
  return (
    <div className="k-stack">
      <div
        className={`k-dropzone${dragging ? " is-dragging" : ""}${hasFile ? " has-file" : ""}${disabled ? " is-disabled" : ""}`}
        onDragOver={(event) => {
          event.preventDefault();
          if (!disabled) setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
      >
        <input
          id="screenshot-input"
          ref={inputRef}
          className="k-dropzone__input"
          type="file"
          accept="image/png,image/jpeg,image/webp"
          disabled={disabled}
          aria-describedby={[hintId, problemText ? errorId : null].filter(Boolean).join(" ")}
          onChange={(event) => {
            choose(event.target.files);
            // Emptied so that choosing the same file again (after removing it) still fires a change event.
            event.target.value = "";
          }}
        />
        {hasFile ? (
          <div className="k-preview-card">
            <div className="k-preview-card__frame">
              {/* A native img is intentional: the source is a local blob: URL that never leaves the browser, so
                  next/image would add no optimisation and would need fixed dimensions. */}
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={previewUrl} alt={t.previewAlt} className="k-preview-card__image" />
            </div>
            <p className="k-preview-card__info">
              <strong className="k-preview-card__name">{fileName}</strong>
              <span className="k-hint">{t.fileInfo(fileType ? fileTypeName(fileType) : "", fileSize !== null ? formatFileSize(fileSize) : "")}</span>
            </p>
            <div className="k-preview-card__actions">
              <label htmlFor="screenshot-input" className={`k-btn k-btn--secondary${disabled ? " is-disabled" : ""}`}>
                <span>{t.replaceScreenshot}</span>
              </label>
              <Button variant="secondary" disabled={disabled} onClick={() => setEnlarged(true)}>
                {t.enlarge}
              </Button>
              <Button variant="tertiary" disabled={disabled} onClick={onRemove}>
                {t.removeScreenshot}
              </Button>
            </div>
          </div>
        ) : (
          <div className="k-dropzone__empty">
            <span className="k-dropzone__icon" aria-hidden="true">
              <UploadImageIcon />
            </span>
            <p className="k-dropzone__lead">{dragging ? t.uploadDropActive : t.uploadLead}</p>
            <label htmlFor="screenshot-input" className={`k-btn k-btn--primary${disabled ? " is-disabled" : ""}`}>
              <span>{t.uploadChoose}</span>
            </label>
          </div>
        )}
      </div>
      <p id={hintId} className="k-hint">
        {t.uploadFormats}. {t.uploadSynthetic}
      </p>
      {extraFiles ? <p className="k-hint">{t.uploadMany}</p> : null}
      {problemText ? (
        <p id={errorId} className="k-field__error" role="alert">
          {problemText}
        </p>
      ) : null}
      <PreviewDialog
        open={enlarged && hasFile}
        url={previewUrl}
        alt={t.previewAlt}
        title={t.previewTitle}
        closeLabel={t.closePreview}
        onClose={() => setEnlarged(false)}
      />
    </div>
  );
}
interface PreviewDialogProps {
  open: boolean;
  url: string;
  alt: string;
  title: string;
  closeLabel: string;
  onClose: () => void;
}
/** An enlarged preview. Native <dialog>: Escape closes it, focus stays inside it and returns to the button that opened it. */
function PreviewDialog({ open, url, alt, title, closeLabel, onClose }: PreviewDialogProps) {
  const ref = useRef<HTMLDialogElement | null>(null);
  const titleId = useId();
  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) dialog.showModal();
    if (!open && dialog.open) dialog.close();
  }, [open]);
  return (
    <dialog
      ref={ref}
      className="k-dialog k-dialog--image"
      aria-labelledby={titleId}
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
    >
      <h2 id={titleId} className="k-dialog__title">
        {title}
      </h2>
      {open ? (
        <div className="k-dialog__image-frame">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={url} alt={alt} className="k-dialog__image" />
        </div>
      ) : null}
      <div className="k-dialog__actions">
        <Button variant="primary" autoFocus onClick={onClose}>
          {closeLabel}
        </Button>
      </div>
    </dialog>
  );
}
