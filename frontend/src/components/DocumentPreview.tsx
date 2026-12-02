import { useEffect, useState } from "react";

import { api } from "../api";

interface Props {
  invoiceId: string;
  filename: string;
  contentType: string;
}

/** The stored document, fetched back from the server.
 *
 *  Always from the server rather than from the file the browser happens to
 *  hold, so the pane looks the same for the clerk who uploaded it and the
 *  approver who opens it a day later. An approver releasing public money
 *  should be able to see the paper, not just the figures typed off it.
 */
export default function DocumentPreview({
  invoiceId,
  filename,
  contentType,
}: Props) {
  const [url, setUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let objectUrl: string | null = null;
    let cancelled = false;

    setUrl(null);
    setFailed(false);

    // Fetched as a blob rather than pointed at with a bare <img src>, so a
    // missing document shows the explanation below instead of a broken icon.
    api
      .document(invoiceId)
      .then((blob) => {
        if (cancelled) return;
        objectUrl = URL.createObjectURL(blob);
        setUrl(objectUrl);
      })
      .catch(() => {
        if (!cancelled) setFailed(true);
      });

    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [invoiceId]);

  if (failed) {
    return (
      <div className="banner tone-info">
        <span className="banner__icon" aria-hidden="true">
          i
        </span>
        <div>
          <h2>No document stored for {filename}</h2>
          <p>
            The fields below were read from it, but the file itself is not in
            the store — either it was processed before documents were kept, or
            the upload could not be saved. Upload it again to get a preview.
          </p>
        </div>
      </div>
    );
  }

  if (!url) {
    return (
      <p className="muted small" aria-live="polite">
        Loading the document…
      </p>
    );
  }

  if (contentType === "application/pdf") {
    return (
      <iframe className="preview" src={url} title={`Preview of ${filename}`} />
    );
  }

  return (
    <img
      className="preview preview--image"
      src={url}
      alt={`Invoice ${filename}`}
    />
  );
}
