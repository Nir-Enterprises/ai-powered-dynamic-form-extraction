/** Dev: set VITE_API_BASE=http://127.0.0.1:8000 so the browser calls the API directly (avoids Vite/Node proxy ETIMEDOUT). */
const base = (import.meta.env.VITE_API_BASE ?? "").replace(/\/$/, "");

export function apiUrl(path: string): string {
  const p = path.startsWith("/") ? path : `/${path}`;
  return base ? `${base}${p}` : p;
}
