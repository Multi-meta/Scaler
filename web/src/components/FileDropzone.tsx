"use client";

import { useRef, useState } from "react";

const MAX_UPLOAD_BYTES = 10 * 1024 * 1024; // 10 MB — mirrors the server-side cap

interface FileDropzoneProps {
  file: File | null;
  onFileSelected: (file: File) => void;
  disabled?: boolean;
}

export default function FileDropzone({ file, onFileSelected, disabled }: FileDropzoneProps) {
  const [isDragging, setIsDragging] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  function validateAndSelect(candidate: File | undefined) {
    if (!candidate) return;
    if (!candidate.name.toLowerCase().endsWith(".docx")) {
      setError("Only .docx files are supported.");
      return;
    }
    if (candidate.size > MAX_UPLOAD_BYTES) {
      setError("File exceeds the 10 MB limit.");
      return;
    }
    setError(null);
    onFileSelected(candidate);
  }

  return (
    <div>
      <div
        role="button"
        tabIndex={0}
        onClick={() => !disabled && inputRef.current?.click()}
        onKeyDown={(e) => {
          if (!disabled && (e.key === "Enter" || e.key === " ")) inputRef.current?.click();
        }}
        onDragOver={(e) => {
          e.preventDefault();
          if (!disabled) setIsDragging(true);
        }}
        onDragLeave={() => setIsDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setIsDragging(false);
          if (!disabled) validateAndSelect(e.dataTransfer.files?.[0]);
        }}
        className={`flex flex-col items-center justify-center gap-2 rounded-xl border-2 border-dashed p-10 text-center transition-colors ${
          disabled
            ? "cursor-not-allowed border-slate-200 bg-white/50 backdrop-blur-md"
            : isDragging
              ? "cursor-pointer border-indigo-400 bg-indigo-50/80 backdrop-blur-md shadow-md scale-[1.02]"
              : "cursor-pointer border-slate-300/60 bg-white/80 backdrop-blur-md shadow-sm hover:shadow-md hover:border-indigo-300 hover:bg-white"
        }`}
      >
        <input
          ref={inputRef}
          type="file"
          accept=".docx"
          disabled={disabled}
          className="hidden"
          onChange={(e) => validateAndSelect(e.target.files?.[0])}
        />
        {file ? (
          <>
            <p className="font-semibold text-slate-800">{file.name}</p>
            <p className="text-sm text-zinc-500">{(file.size / 1024).toFixed(0)} KB &middot; click or drop to replace</p>
          </>
        ) : (
          <>
            <p className="font-medium text-slate-700">Drop a .docx file here, or click to browse</p>
            <p className="text-sm text-zinc-500">Max 10 MB</p>
          </>
        )}
      </div>
      {error && <p className="mt-2 text-sm text-red-600">{error}</p>}
    </div>
  );
}
