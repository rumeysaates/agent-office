// Calls to serve.py.

export async function load() {
  const res = await fetch("/api/data", { cache: "no-store" });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function post(url, payload) {
  try {
    const res = await fetch(url, { method: "POST", cache: "no-store",
      headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
    return await res.json();
  } catch (err) {
    return { ok: false, message: String(err.message), code: "offline", params: {}, detail: "", warnings: [] };
  }
}
