import { useEffect } from "react";

interface DocumentMetaOptions {
  robots?: string;
}

function upsertMeta(name: string, content: string): () => void {
  let el = document.querySelector<HTMLMetaElement>(`meta[name="${name}"]`);
  const created = !el;
  const prevContent = el?.getAttribute("content") ?? null;

  if (!el) {
    el = document.createElement("meta");
    el.setAttribute("name", name);
    document.head.appendChild(el);
  }
  el.setAttribute("content", content);

  return () => {
    if (!el) return;
    if (created) {
      el.remove();
    } else if (prevContent !== null) {
      el.setAttribute("content", prevContent);
    }
  };
}

/**
 * Memperbarui document.title serta meta description dan robots secara dinamis per halaman.
 */
export function useDocumentTitle(
  title: string,
  description?: string,
  options?: DocumentMetaOptions,
): void {
  const robots = options?.robots;

  useEffect(() => {
    const prevTitle = document.title;
    document.title = title;

    const cleanups: Array<() => void> = [];
    if (description) {
      cleanups.push(upsertMeta("description", description));
    }
    if (robots) {
      cleanups.push(upsertMeta("robots", robots));
    }

    return () => {
      document.title = prevTitle;
      for (const cleanup of cleanups) {
        cleanup();
      }
    };
  }, [title, description, robots]);
}
