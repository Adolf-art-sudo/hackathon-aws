/* Login session (signed token from POST /auth/login). The server enforces roles on every call;
 * this file only decides which screen to show. */
const KEY = "pp.session";

export function getSession() {
  try {
    const s = JSON.parse(localStorage.getItem(KEY) || "null");
    if (s && s.token && s.exp * 1000 > Date.now()) return s;
  } catch {
    /* corrupt value: fall through */
  }
  localStorage.removeItem(KEY);
  return null;
}

export function saveSession({ token, exp, user }) {
  localStorage.setItem(KEY, JSON.stringify({ token, exp, ...user }));
}

export const homeFor = (role) => (role === "owner" ? "/" : "/helper");

export function toLogin(next) {
  localStorage.removeItem(KEY);
  const q = next && next !== "/login" ? `?next=${encodeURIComponent(next)}` : "";
  window.location.replace(`/login${q}`);
}

export function logout() {
  toLogin();
}
