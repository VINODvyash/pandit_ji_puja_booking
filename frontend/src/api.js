// Small API client. Tokens live in localStorage; an expired access token is refreshed once automatically.
export const API = (import.meta.env.VITE_API_URL ?? "http://127.0.0.1:8000" /* "" = same domain */).replace(/\/$/, "");
const PREFIX = `${API}/api/v1`;

const store = {
  get(k) { try { return localStorage.getItem(k); } catch { return null; } },
  set(k, v) { try { v == null ? localStorage.removeItem(k) : localStorage.setItem(k, v); } catch { /* private mode */ } },
};

export const auth = {
  get access() { return store.get("access"); },
  get refresh() { return store.get("refresh"); },
  user() { try { return JSON.parse(store.get("user") || "null"); } catch { return null; } },
  save({ access, refresh, user }) { store.set("access", access); store.set("refresh", refresh); if (user) store.set("user", JSON.stringify(user)); },
  clear() { ["access", "refresh", "user"].forEach((k) => store.set(k, null)); },
};

// Bookings made on this device (guests have no account, so the booking token is kept here).
export const mine = {
  all() { try { return JSON.parse(store.get("bookings") || "[]"); } catch { return []; } },
  add(orderId, token) {
    const rest = this.all().filter((b) => b.orderId !== orderId);
    store.set("bookings", JSON.stringify([{ orderId, token }, ...rest].slice(0, 20)));
  },
  token(orderId) { return this.all().find((b) => b.orderId === orderId)?.token; },
};

export class ApiError extends Error {
  constructor(message, { status = 0, code = "error", details } = {}) {
    super(message);
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

async function send(method, path, body, headers) {
  let res;
  try {
    res = await fetch(`${PREFIX}${path}`, {
      method,
      headers: { ...(body !== undefined ? { "Content-Type": "application/json" } : {}), ...headers },
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ApiError("Cannot reach the server. Please check that the backend is running and try again.", { code: "network" });
  }
  const data = res.status === 204 ? null : await res.json().catch(() => null);
  if (!res.ok) {
    const e = data?.error || {};
    throw new ApiError(explain(e) || `Request failed (${res.status})`, { status: res.status, code: e.code, details: e.details });
  }
  return data;
}

// Turn the API's error object into one readable sentence.
function explain(e) {
  if (e.code === "validation_error" && e.details && typeof e.details === "object") {
    const parts = [];
    const walk = (obj, path) => {
      for (const [k, v] of Object.entries(obj)) {
        const label = [...path, k].filter((x) => !/^\d+$/.test(x)).join(" ").replace(/_/g, " ");
        if (Array.isArray(v) && v.every((x) => typeof x === "string")) parts.push(`${label}: ${v.join(" ")}`);
        else if (v && typeof v === "object") walk(v, [...path, k]);
        else if (typeof v === "string") parts.push(`${label}: ${v}`);
      }
    };
    walk(e.details, []);
    if (parts.length) return parts.join(" · ");
  }
  return e.message;
}

export async function request(method, path, body, { token, guestOrder } = {}) {
  const headers = {};
  if (auth.access) headers.Authorization = `Bearer ${auth.access}`;
  const bt = token || (guestOrder && mine.token(guestOrder));
  if (bt) headers["X-Booking-Token"] = bt;
  try {
    return await send(method, path, body, headers);
  } catch (err) {
    if (err.status === 401 && auth.refresh && !path.startsWith("/auth/")) {
      try {
        const t = await send("POST", "/auth/refresh", { refresh: auth.refresh });
        auth.save({ access: t.access, refresh: t.refresh });
        return await send(method, path, body, { ...headers, Authorization: `Bearer ${t.access}` });
      } catch {
        auth.clear();
      }
    }
    throw err;
  }
}

export const get = (p, o) => request("GET", p, undefined, o);
export const post = (p, b, o) => request("POST", p, b ?? {}, o);

export const patch = (p, b, o) => request("PATCH", p, b ?? {}, o);

// Download a protected file (needs the login header, so a plain link will not do).
export async function download(path, filename) {
  const res = await fetch(`${PREFIX}${path}`, { headers: { Authorization: `Bearer ${auth.access}` } });
  if (!res.ok) throw new ApiError(`Download failed (${res.status})`, { status: res.status });
  const url = URL.createObjectURL(await res.blob());
  const a = Object.assign(document.createElement("a"), { href: url, download: filename });
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 5000);
}
