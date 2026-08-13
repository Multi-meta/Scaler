"use client";

import { useEffect, useState } from "react";

export default function ProgressState() {
  const [elapsed, setElapsed] = useState(0);

  useEffect(() => {
    const start = Date.now();
    const id = setInterval(() => setElapsed(Math.floor((Date.now() - start) / 1000)), 1000);
    return () => clearInterval(id);
  }, []);

  return (
    <div className="flex flex-col items-center gap-3 rounded-xl border border-zinc-200 p-8 text-center dark:border-zinc-800">
      <div className="h-8 w-8 animate-spin rounded-full border-2 border-zinc-300 border-t-zinc-950 dark:border-zinc-700 dark:border-t-zinc-50" />
      <p className="text-sm font-medium text-black dark:text-zinc-50">Redacting&hellip; {elapsed}s</p>
      {elapsed > 5 && (
        <p className="max-w-xs text-xs text-zinc-500">
          First request after idle may take up to ~50s while the server wakes up.
        </p>
      )}
    </div>
  );
}
