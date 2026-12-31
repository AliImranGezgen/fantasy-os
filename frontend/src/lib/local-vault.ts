// Private browser storage: per-account partition, AES-GCM with a non-extractable
// origin-local key. This does not protect against XSS or someone using this profile.
import type { Idea } from "./world";
export type QueueItem = {
  id: string;
  body: Idea;
  created_at: string;
  status: "pending" | "retry" | "blocked" | "submitted";
  task_id?: string;
  error?: string;
};
type Envelope = {
  id: string;
  owner: string;
  kind: string;
  iv: Uint8Array<ArrayBuffer>;
  cipher: ArrayBuffer;
};
let connection: Promise<IDBDatabase> | undefined;
function db() {
  if (!connection)
    connection = new Promise<IDBDatabase>((resolve, reject) => {
      const req = indexedDB.open("fantasy-private-v1", 1);
      req.onupgradeneeded = () => {
        req.result
          .createObjectStore("records", { keyPath: "id" })
          .createIndex("owner", "owner");
        req.result.createObjectStore("keys");
      };
      req.onsuccess = () => resolve(req.result);
      req.onerror = () =>
        reject(
          new Error(
            "Cihaz kaydı açılamadı. Özel gezinme veya depolama izinlerini kontrol edin.",
          ),
        );
    });
  return connection;
}
async function access<T>(
  store: string,
  mode: IDBTransactionMode,
  action: (s: IDBObjectStore) => IDBRequest<T>,
): Promise<T> {
  const database = await db();
  return new Promise((resolve, reject) => {
    const tx = database.transaction(store, mode);
    const request = action(tx.objectStore(store));
    let result: T;
    request.onsuccess = () => {
      result = request.result;
    };
    tx.oncomplete = () => resolve(result);
    tx.onerror = () =>
      reject(
        new Error("Cihaz kaydı saklanamadı. Depolama alanını kontrol edin."),
      );
    tx.onabort = () => reject(new Error("Cihaz kaydı tamamlanamadı."));
  });
}
async function key(owner: string): Promise<CryptoKey> {
  const old = await access<CryptoKey | undefined>("keys", "readonly", (s) =>
    s.get(owner),
  );
  if (old) return old;
  const created = await crypto.subtle.generateKey(
    { name: "AES-GCM", length: 256 },
    false,
    ["encrypt", "decrypt"],
  ); // Serialize first-key creation across tabs via the IDB transaction.
  const database = await db();
  return new Promise((resolve, reject) => {
    const tx = database.transaction("keys", "readwrite");
    const store = tx.objectStore("keys");
    let chosen = created;
    const req = store.get(owner);
    req.onsuccess = () => {
      if (req.result) chosen = req.result;
      else store.put(created, owner);
    };
    tx.oncomplete = () => resolve(chosen);
    tx.onerror = () => reject(new Error("Cihaz anahtarı oluşturulamadı."));
  });
}
export async function saveLocal(
  owner: string,
  kind: string,
  id: string,
  value: unknown,
) {
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const cipher = await crypto.subtle.encrypt(
    { name: "AES-GCM", iv },
    await key(owner),
    new TextEncoder().encode(JSON.stringify(value)),
  );
  await access("records", "readwrite", (s) =>
    s.put({ id: `${owner}:${kind}:${id}`, owner, kind, iv, cipher }),
  );
}
export async function readLocal<T>(
  owner: string,
  kind: string,
  id: string,
): Promise<T | null> {
  const row = await access<Envelope | undefined>("records", "readonly", (s) =>
    s.get(`${owner}:${kind}:${id}`),
  );
  if (!row || row.owner !== owner) return null;
  return decrypt<T>(row);
}
async function decrypt<T>(row: Envelope): Promise<T> {
  const plain = await crypto.subtle.decrypt(
    { name: "AES-GCM", iv: row.iv },
    await key(row.owner),
    row.cipher,
  );
  return JSON.parse(new TextDecoder().decode(plain));
}
export async function listQueue(owner: string): Promise<QueueItem[]> {
  const rows = await access<Envelope[]>("records", "readonly", (s) =>
    s.index("owner").getAll(owner),
  );
  const items = await Promise.all(
    rows.filter((r) => r.kind === "queue").map((r) => decrypt<QueueItem>(r)),
  );
  return items.sort((a, b) => b.created_at.localeCompare(a.created_at));
}
export async function removeLocal(owner: string, kind: string, id: string) {
  await access("records", "readwrite", (s) =>
    s.delete(`${owner}:${kind}:${id}`),
  );
}
export async function saveAudio(owner: string, blob: Blob, id: string) {
  const bytes = new Uint8Array(await blob.arrayBuffer());
  let binary = "";
  for (let i = 0; i < bytes.length; i += 32768)
    binary += String.fromCharCode(...bytes.subarray(i, i + 32768));
  await saveLocal(owner, "audio", "current", { id, data: btoa(binary) });
}
export async function readAudio(
  owner: string,
): Promise<{ id: string; blob: Blob } | null> {
  const record = await readLocal<{ id: string; data: string }>(
    owner,
    "audio",
    "current",
  );
  if (!record) return null;
  const bytes = Uint8Array.from(atob(record.data), (c) => c.charCodeAt(0));
  return { id: record.id, blob: new Blob([bytes], { type: "audio/wav" }) };
}

// Serialize draft edits and move the saved text to the outbox in one transaction.
let writes = Promise.resolve();
export function writeDraft(owner: string, text: string) {
  const next = writes.then(() => saveLocal(owner, "draft", "current", text));
  writes = next.catch(() => undefined);
  return next;
}
export async function enqueueIdea(owner: string, item: QueueItem) {
  await writes;
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const cipher = await crypto.subtle.encrypt(
    { name: "AES-GCM", iv },
    await key(owner),
    new TextEncoder().encode(JSON.stringify(item)),
  );
  await access("records", "readwrite", (store) => {
    store.add({
      id: owner + ":queue:" + item.id,
      owner,
      kind: "queue",
      iv,
      cipher,
    });
    return store.delete(owner + ":draft:current");
  });
  window.dispatchEvent(new Event("outbox"));
}
