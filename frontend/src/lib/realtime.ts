import { API_URL, currentAccessToken } from "./api";

type Listener = (event: { type: string; [k: string]: unknown }) => void;

/**
 * One shared socket per tab. Authenticates with its first frame (no token in the URL), pings to
 * keep proxies from idling it out, and reconnects with capped exponential backoff + jitter.
 */
class Realtime {
  private ws: WebSocket | null = null;
  private listeners = new Set<Listener>();
  private attempt = 0;
  private ping: ReturnType<typeof setInterval> | null = null;

  subscribe(fn: Listener): () => void {
    this.listeners.add(fn);
    if (!this.ws) this.connect();
    return () => {
      this.listeners.delete(fn);
      if (this.listeners.size === 0) this.close();
    };
  }

  private connect() {
    const token = currentAccessToken();
    if (!token) {
      setTimeout(() => this.listeners.size && !this.ws && this.connect(), 1500);
      return;
    }
    const ws = new WebSocket(API_URL.replace(/^http/, "ws") + "/v1/realtime");
    this.ws = ws;
    ws.onopen = () => {
      ws.send(JSON.stringify({ token }));
      this.attempt = 0;
      this.ping = setInterval(() => ws.readyState === WebSocket.OPEN && ws.send("ping"), 25_000);
    };
    ws.onmessage = (m) => {
      if (m.data === "pong") return;
      try {
        const event = JSON.parse(String(m.data));
        this.listeners.forEach((l) => l(event));
      } catch {
        /* ignore malformed frames */
      }
    };
    ws.onclose = () => {
      if (this.ping) clearInterval(this.ping);
      this.ws = null;
      if (this.listeners.size === 0) return;
      const delay = Math.min(30_000, 500 * 2 ** this.attempt++) * (0.7 + Math.random() * 0.6);
      setTimeout(() => this.listeners.size && !this.ws && this.connect(), delay);
    };
  }

  private close() {
    this.ws?.close();
    this.ws = null;
  }
}

export const realtime = new Realtime();
