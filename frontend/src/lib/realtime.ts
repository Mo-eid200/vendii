import { API_URL, DIRECT_API_URL, currentAccessToken, getActingAccount, onActingAccount, setActingAccount } from "./api";

export type LiveEvent = { type: string; [k: string]: unknown };
type Listener = (event: LiveEvent) => void;
type StateListener = (connected: boolean) => void;

/**
 * One shared socket per tab: every live update in the app arrives here (messages, receipts, typing,
 * presence, notifications, offers, deals). Authenticates with its first frame (no token in the URL),
 * pings every 25 s, and reconnects with capped exponential backoff + jitter. Frames sent while
 * disconnected are dropped on purpose: they are ephemeral (typing, idle, delivered acks).
 */
class Realtime {
  private ws: WebSocket | null = null;
  private listeners = new Set<Listener>();
  private stateListeners = new Set<StateListener>();
  private attempt = 0;
  private ping: ReturnType<typeof setInterval> | null = null;
  private ready = false;

  get connected(): boolean {
    return this.ready;
  }

  subscribe(fn: Listener): () => void {
    this.listeners.add(fn);
    if (!this.ws) this.connect();
    return () => {
      this.listeners.delete(fn);
      if (this.listeners.size === 0) this.close();
    };
  }

  onState(fn: StateListener): () => void {
    this.stateListeners.add(fn);
    return () => this.stateListeners.delete(fn);
  }

  send(frame: Record<string, unknown>): void {
    if (this.ws?.readyState === WebSocket.OPEN && this.ready) this.ws.send(JSON.stringify(frame));
  }

  /** Reconnect now (after sign-in, or when the token was refreshed). */
  restart(): void {
    this.close();
    if (this.listeners.size) this.connect();
  }

  private setReady(v: boolean) {
    if (this.ready === v) return;
    this.ready = v;
    this.stateListeners.forEach((l) => l(v));
  }

  private connect() {
    const token = currentAccessToken();
    if (!token) {
      setTimeout(() => this.listeners.size && !this.ws && this.connect(), 1500);
      return;
    }
    const ws = new WebSocket((DIRECT_API_URL || API_URL).replace(/^http/, "ws") + "/v1/realtime");
    this.ws = ws;
    ws.onopen = () => {
      const acting = getActingAccount();
      ws.send(JSON.stringify(acting ? { token, acting } : { token }));
      this.ping = setInterval(() => ws.readyState === WebSocket.OPEN && ws.send("ping"), 25_000);
    };
    ws.onmessage = (m) => {
      if (m.data === "pong") return;
      try {
        const event = JSON.parse(String(m.data)) as LiveEvent;
        if (event.type === "ready") {
          this.attempt = 0;
          this.setReady(true);
        }
        this.listeners.forEach((l) => l(event));
      } catch {
        /* ignore malformed frames */
      }
    };
    ws.onclose = (e) => {
      if (this.ping) clearInterval(this.ping);
      this.ws = null;
      this.setReady(false);
      if (e.code === 4403 && getActingAccount()) {
        setActingAccount(null); // no longer in that business: continue as the personal account
        return;
      }
      if (this.listeners.size === 0 || e.code === 4403) return; // signed out / suspended: don't knock again
      const delay = Math.min(30_000, 500 * 2 ** this.attempt++) * (0.7 + Math.random() * 0.6);
      setTimeout(() => this.listeners.size && !this.ws && this.connect(), delay);
    };
  }

  private close() {
    this.ws?.close();
    this.ws = null;
    this.setReady(false);
  }
}

export const realtime = new Realtime();

// Switching between the personal and a business account moves the live channel to that account.
if (typeof window !== "undefined") onActingAccount(() => realtime.restart());
