import { api, ApiError, type Auth } from "./api";
import { listQueue, removeLocal, saveLocal } from "./local-vault";
import { message, type Task } from "./world";

export function retryWhileActive(owner: string) {
  let alive = true,
    running = false,
    again = false;
  async function flush() {
    if (!navigator.onLine || document.visibilityState !== "visible") return;
    if (running) {
      again = true;
      return;
    }
    running = true;
    try {
      const items = await listQueue(owner);
      const pending = items
        .filter((i) => i.status === "pending" || i.status === "retry")
        .reverse();
      if (!pending.length) return;
      const auth = await api<Auth>("/auth/me");
      if (auth.user.id !== owner) return;
      for (const item of pending.slice(0, 10)) {
        if (!alive) break;
        try {
          const task = await api<Task>("/v1/ideas", {
            method: "POST",
            headers: { "X-CSRF-Token": auth.csrf_token },
            body: JSON.stringify(item.body),
          });
          await saveLocal(owner, "queue", item.id, {
            ...item,
            status: "submitted",
            task_id: task.task_id,
            error: undefined,
          });
        } catch (e) {
          const blocked =
            e instanceof ApiError && [400, 409, 413, 422].includes(e.status);
          await saveLocal(owner, "queue", item.id, {
            ...item,
            status: blocked ? "blocked" : "retry",
            error: message(e),
          });
          if (!blocked) break;
        } finally {
          window.dispatchEvent(new Event("outbox-change"));
        }
      }
      for (const old of items.filter((i) => i.status === "submitted").slice(19))
        await removeLocal(owner, "queue", old.id);
    } catch {
      /* A failed owner check must leave the queue untouched. */
    } finally {
      running = false;
      if (again && alive) {
        again = false;
        void flush();
      }
    }
  }
  const timer = setInterval(flush, 30000);
  window.addEventListener("online", flush);
  window.addEventListener("outbox", flush);
  document.addEventListener("visibilitychange", flush);
  void flush();
  return () => {
    alive = false;
    clearInterval(timer);
    window.removeEventListener("online", flush);
    window.removeEventListener("outbox", flush);
    document.removeEventListener("visibilitychange", flush);
  };
}
