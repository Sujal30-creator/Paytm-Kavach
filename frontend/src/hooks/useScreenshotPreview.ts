"use client";

import { useCallback, useEffect, useRef, useState } from "react";

/**
 * The customer's screenshot and its local preview.
 *
 * The original File is kept untouched and is what gets uploaded. The preview is a browser blob: URL. It is
 * created when a file is chosen (in the event handler, never in an effect), revoked when the file is replaced or
 * removed, and revoked when the component unmounts. The file input is emptied on removal so that choosing the same
 * file again fires a change event.
 */
export function useScreenshotPreview() {
  const [file, setFile] = useState<File | null>(null);
  const [previewUrl, setPreviewUrl] = useState("");
  const inputRef = useRef<HTMLInputElement | null>(null);
  const activeUrlRef = useRef<string | null>(null);

  const releaseActiveUrl = useCallback(() => {
    if (activeUrlRef.current) {
      URL.revokeObjectURL(activeUrlRef.current);
      activeUrlRef.current = null;
    }
  }, []);

  const selectFile = useCallback(
    (selected: File | null) => {
      releaseActiveUrl();
      if (!selected) {
        setFile(null);
        setPreviewUrl("");
        if (inputRef.current) inputRef.current.value = "";
        return;
      }
      const url = URL.createObjectURL(selected);
      activeUrlRef.current = url;
      setFile(selected);
      setPreviewUrl(url);
    },
    [releaseActiveUrl],
  );

  useEffect(() => releaseActiveUrl, [releaseActiveUrl]);

  return { file, previewUrl, inputRef, selectFile };
}
