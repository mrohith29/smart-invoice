import { useId, useRef, useState } from "react";

const ACCEPT = ".pdf,.png,.jpg,.jpeg,.webp,application/pdf,image/*";

interface Props {
  onFile: (file: File) => void;
  busy: boolean;
}

/** Drag-and-drop with a real file input behind it, so it stays keyboard
 *  reachable and usable with a screen reader. */
export default function UploadZone({ onFile, busy }: Props) {
  const inputId = useId();
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);

  function handleDrop(event: React.DragEvent) {
    event.preventDefault();
    setDragging(false);
    const file = event.dataTransfer.files?.[0];
    if (file && !busy) onFile(file);
  }

  return (
    <div
      className={`dropzone${dragging ? " dropzone--active" : ""}`}
      onDragOver={(event) => {
        event.preventDefault();
        setDragging(true);
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={handleDrop}
    >
      <h2>Upload an invoice</h2>
      <p>PDF, PNG or JPEG — including photos and scans. Drag one here, or:</p>

      <label htmlFor={inputId} className="visually-hidden">
        Choose an invoice file
      </label>
      <input
        id={inputId}
        ref={inputRef}
        type="file"
        accept={ACCEPT}
        className="visually-hidden"
        disabled={busy}
        onChange={(event) => {
          const file = event.target.files?.[0];
          if (file) onFile(file);
          // Reset so re-selecting the same file still fires a change event.
          event.target.value = "";
        }}
      />
      <button
        type="button"
        className="primary"
        disabled={busy}
        onClick={() => inputRef.current?.click()}
      >
        {busy ? "Reading the invoice…" : "Choose a file"}
      </button>

      <p className="small muted" style={{ marginTop: "1rem" }}>
        The document is kept with the fields read from it, so whoever approves
        it can see the original.
      </p>
    </div>
  );
}
