const listeners = new Set<() => void>();

function notify() {
  listeners.forEach((l) => l());
}

export function setToken(token: string) {
  localStorage.setItem("token", token);
  notify();
}

export function getToken(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem("token");
}

export function clearToken() {
  localStorage.removeItem("token");
  notify();
}

export function isLoggedIn(): boolean {
  return !!getToken();
}

/* Small external store so the nav can subscribe to auth changes instead of
 * syncing state from an effect (which cascades renders). */
export function subscribeAuth(callback: () => void): () => void {
  listeners.add(callback);
  const onStorage = (e: StorageEvent) => {
    if (e.key === "token" || e.key === null) callback();
  };
  window.addEventListener("storage", onStorage);
  return () => {
    listeners.delete(callback);
    window.removeEventListener("storage", onStorage);
  };
}

export function getAuthSnapshot(): boolean {
  return isLoggedIn();
}

export function getServerAuthSnapshot(): boolean {
  return false;
}
