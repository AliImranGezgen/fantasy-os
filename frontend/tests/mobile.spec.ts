import { expect, test, type Page } from "@playwright/test";

test.skip(process.env.E2E_REAL_API === "1", "Synthetic API responses only");

const auth = {
  user: { id: "writer", display_name: "Yazar", email: "writer@example.com" },
  csrf_token: "synthetic-csrf",
};
const id = "38289ebb-5507-4090-9b04-eb50c9f67812";
const target = "38289ebb-5507-4090-9b04-eb50c9f67813";
const revision = "38289ebb-5507-4090-9b04-eb50c9f67814";
const taskId = "38289ebb-5507-4090-9b04-eb50c9f67815";
const created_at = "2026-01-01T00:00:00Z";
const checksum = "b".repeat(64);
const path = "Kentler/İncihisar.md";
const entity = {
  id,
  type: "city",
  name: "İncihisar",
  aliases: ["Ak Kent"],
  path,
  revision,
  checksum,
  status: "canon",
  available: true,
  external_change: false,
  sources: [{ document: path, revision, checksum }],
  markdown:
    "**Sedef surları** [[Dağyolu]]\n\n<img src=x onerror=alert(1)>\n\n[bağlantı](javascript:alert(1))",
};
const source = {
  entity_id: id,
  revision,
  checksum,
  name: entity.name,
  status: entity.status,
  document: path,
  passage: "Sedef surları",
};
const proposal = {
  operation: "update",
  entity_id: id,
  before: "Tek kapı",
  after: "İki kapı",
  expected_revision: revision,
  expected_checksum: checksum,
  risk: "review",
  status: "canon",
  sources: [source],
};
const task = {
  task_id: taskId,
  status: "awaiting_approval",
  original: "İncihisarda iki kapı var",
  corrected_text: "İncihisar’da iki kapı var.",
  proposal,
  sources: [source],
  findings: [
    {
      kind: "contradiction",
      explanation: "Kapı sayısı farklı.",
      quote: "Tek kapı",
      source_entity_ids: [id],
    },
  ],
};
const approval = {
  id: "38289ebb-5507-4090-9b04-eb50c9f67816",
  status: "pending",
  task_id: taskId,
  proposal_hash: "a".repeat(64),
  proposal,
};
const list = (...items: unknown[]) => ({ items, has_more: false });
const idea = (page: Page) => page.getByLabel("Aklınızdaki fikri yazın");
const button = (page: Page, name: string) =>
  page.getByRole("button", { name, exact: true });
async function fits(page: Page) {
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
}

test.beforeEach(async ({ page }) => {
  await page.route("**/api/auth/me", (route) => route.fulfill({ json: auth }));
  await page.route("**/api/v1/tasks", (route) =>
    route.fulfill({ json: list() }),
  );
  await page.route("**/api/v1/tasks?*", (route) =>
    route.fulfill({
      json: list({ task_id: taskId, status: task.status, created_at }),
    }),
  );
  await page.route("**/api/v1/tasks/" + taskId, (route) =>
    route.fulfill({ json: task }),
  );
  await page.route("**/api/v1/approvals*", (route) =>
    route.fulfill({ json: list(approval) }),
  );
});

test("offline reload persists the draft, then retries a lost response with one key", async ({
  page,
  context,
}) => {
  const attempts: { text: string; idempotency_key: string }[] = [];
  let offline = false;
  await page.route("**/api/auth/me", (route) =>
    offline ? route.abort() : route.fulfill({ json: auth }),
  );
  await page.route("**/api/v1/ideas", (route) => {
    expect(route.request().headers()["x-csrf-token"]).toBe(auth.csrf_token);
    attempts.push(route.request().postDataJSON());
    return attempts.length === 1
      ? route.fulfill({ status: 503, json: { detail: "Sunucu meşgul." } })
      : route.fulfill({ status: 202, json: task });
  });
  await page.goto("/dashboard");
  await expect(idea(page)).toBeEnabled();
  await page.evaluate(async () => {
    await navigator.serviceWorker.ready;
  });
  await page.waitForFunction(() => navigator.serviceWorker.controller !== null);
  await page.reload();
  await expect(idea(page)).toBeEnabled();
  offline = true;
  await context.setOffline(true);
  await page.reload();
  await expect(page.getByText(/Çevrimdışı/).first()).toBeVisible();
  await idea(page).fill(task.original);
  await expect(page.getByText(/Taslak kaydedildi/)).toBeVisible();
  await page.reload();
  await expect(idea(page)).toHaveValue(task.original);
  await button(page, "Fikri gönder").click();
  await expect(
    page.getByRole("listitem").getByText(task.original, { exact: true }),
  ).toBeVisible();
  await page.reload();
  await expect(idea(page)).toHaveValue("");
  await expect(
    page.getByRole("listitem").getByText(task.original, { exact: true }),
  ).toBeVisible();
  expect(attempts).toEqual([]);
  offline = false;
  await context.setOffline(false);
  await expect(page.getByText("Sunucu meşgul.")).toBeVisible();
  expect(attempts).toHaveLength(1);
  await page.reload();
  await expect(
    page.locator('a[href="/tasks/' + taskId + '"]').first(),
  ).toBeVisible({ timeout: 15000 });
  expect(attempts).toHaveLength(2);
  expect(attempts[0]).toMatchObject({
    text: task.original,
    idempotency_key: expect.any(String),
  });
  expect(attempts[1]).toEqual(attempts[0]);
  const paths = await page.evaluate(async () => {
    const entries = await Promise.all(
      (await caches.keys()).map(async (key) => (await caches.open(key)).keys()),
    );
    return entries.flat().map((r) => new URL(r.url).pathname);
  });
  expect(paths.some((p) => p.startsWith("/api/"))).toBe(false);
});

test("unsent drafts survive logout and remain scoped to the same writer", async ({
  page,
}) => {
  let owner = auth.user.id;
  await page.route("**/api/auth/me", (route) =>
    route.fulfill({ json: { ...auth, user: { ...auth.user, id: owner } } }),
  );
  await page.route("**/api/auth/logout", (route) =>
    route.fulfill({ status: 204 }),
  );
  await page.goto("/dashboard");
  await idea(page).fill(task.original);
  await expect(page.getByText(/Taslak kaydedildi/)).toBeVisible();
  await button(page, "Oturumu kapat").click();
  await expect(page).toHaveURL("/login");
  owner = "other";
  await page.goto("/dashboard");
  await expect(idea(page)).toBeEnabled();
  await expect(idea(page)).toHaveValue("");
  owner = auth.user.id;
  await page.reload();
  await expect(idea(page)).toHaveValue(task.original);
});

test("recording requires explicit transcription, editing and insertion", async ({
  page,
}) => {
  await page.addInitScript(() => {
    navigator.mediaDevices.getUserMedia = async () => {
      const ctx = new AudioContext();
      const oscillator = ctx.createOscillator();
      const output = ctx.createMediaStreamDestination();
      oscillator.connect(output);
      oscillator.start();
      await ctx.resume();
      return output.stream;
    };
  });
  let uploads = 0,
    submissions = 0;
  await page.route("**/api/v1/ideas", (route) => {
    submissions++;
    return route.fulfill({ json: task });
  });
  const job = {
    id,
    status: "queued",
    transcript: null,
    duration_seconds: 2,
    created_at,
    error: null,
    message: "Sırada",
    estimated_cost_micros: 0,
    reserved_cost_micros: 0,
  };
  await page.route("**/api/v1/transcriptions", (route) => {
    uploads++;
    const request = route.request();
    expect(request.headers()["x-csrf-token"]).toBe(auth.csrf_token);
    expect(request.headers()["idempotency-key"]).toBeTruthy();
    expect(request.headers()["content-type"]).toContain("audio/wav");
    const wav = request.postDataBuffer()!;
    expect(wav.toString("ascii", 0, 4)).toBe("RIFF");
    expect(wav.readUInt32LE(24)).toBe(16000);
    expect(wav.readUInt16LE(22)).toBe(1);
    expect(wav.length).toBeLessThanOrEqual(3000000);
    return route.fulfill({ status: 202, json: job });
  });
  await page.route("**/api/v1/transcriptions/" + id, (route) =>
    route.fulfill({
      json: { ...job, status: "completed", transcript: task.original },
    }),
  );
  await page.goto("/dashboard");
  await idea(page).fill("Giriş");
  await button(page, "Kaydı başlat").click();
  await expect(button(page, "Kaydı durdur")).toBeEnabled();
  await page.waitForTimeout(1500); // Provide enough actual samples for the encoder.
  await button(page, "Kaydı durdur").click();
  await expect(button(page, "Yazıya çevir")).toBeEnabled();
  expect(uploads).toBe(0);
  await button(page, "Yazıya çevir").click();
  const transcript = page.getByLabel("Döküm");
  await expect(transcript).toHaveValue(task.original, { timeout: 10000 });
  await expect(idea(page)).toHaveValue("Giriş");
  await transcript.fill(task.corrected_text);
  await button(page, "Metne ekle").click();
  await expect(idea(page)).toHaveValue(/Giriş\s+İncihisar’da iki kapı var\./);
  expect([uploads, submissions]).toEqual([1, 0]);
});

test("history opens task progress and the resulting document", async ({
  page,
}) => {
  await page.route("**/api/v1/tasks/" + taskId, (route) =>
    route.fulfill({ json: { ...task, status: "completed", entity_id: id } }),
  );
  await page.goto("/ideas");
  const link = page.locator('a[href="/tasks/' + taskId + '"]');
  await link.focus();
  await expect(link).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByText("Tamamlandı", { exact: true })).toBeVisible();
  await expect(page.getByText(task.original, { exact: true })).toBeVisible();
  await expect(
    page.getByText(task.corrected_text, { exact: true }),
  ).toBeVisible();
  await expect(
    page.locator('a[href="/entities/' + id + '"]').first(),
  ).toBeVisible();
});

for (const action of ["approve", "reject", "stale", "revise"]) {
  test("inspect proposal and submit " + action, async ({ page }, info) => {
    const decisions: unknown[] = [];
    const ideas: unknown[] = [];
    await page.route(
      "**/api/v1/approvals/" + approval.id + "/decision",
      (route) => {
        expect(route.request().headers()["x-csrf-token"]).toBe(auth.csrf_token);
        decisions.push(route.request().postDataJSON());
        return action === "stale"
          ? route.fulfill({
              status: 409,
              json: {
                code: "stale_approval",
                detail: "Kaynak değişti; yeni öneri gerekiyor.",
              },
            })
          : route.fulfill({
              json: {
                ...task,
                status: action === "approve" ? "approved" : "rejected",
              },
            });
      },
    );
    await page.route("**/api/v1/ideas", (route) => {
      ideas.push(route.request().postDataJSON());
      return route.fulfill({
        status: 202,
        json: { ...task, status: "queued" },
      });
    });
    await page.goto("/approvals");
    await button(page, "Öneriyi incele").click();
    for (const value of [
      task.original,
      task.corrected_text,
      task.findings[0].explanation,
      proposal.before,
      proposal.after,
      revision,
    ]) {
      await expect(page.getByText(value).first()).toBeVisible();
    }
    await fits(page);
    if (action === "approve")
      await page.screenshot({
        path: info.outputPath("approval.png"),
        fullPage: true,
      });
    if (action === "revise") {
      await page
        .getByLabel("Yeni öneri olarak düzenle")
        .fill("Üçüncü kapı düşünülsün.");
      await button(page, "Yeni incelemeye gönder").click();
      await expect.poll(() => ideas.length).toBe(1);
      expect(ideas[0]).toMatchObject({
        text: "Üçüncü kapı düşünülsün.",
        idempotency_key: expect.any(String),
      });
      expect(decisions).toEqual([]);
      return;
    }
    await button(page, action === "reject" ? "Reddet" : "Onayla").click();
    if (action === "stale")
      await expect(page.getByRole("main").getByRole("alert")).toContainText(
        /Sürüm|Kaynak değişti/,
      );
    else await expect(button(page, "Onayla")).not.toBeVisible();
    expect(decisions).toEqual([
      {
        decision: action === "reject" ? "reject" : "approve",
        proposal_hash: approval.proposal_hash,
      },
    ]);
    expect(ideas).toEqual([]);
  });
}

async function mockWorld(page: Page) {
  await page.route(/\/api\/v1\/(search|entities)(\?.*)?$/, (route) => {
    const query = new URL(route.request().url()).searchParams;
    const filter = query.get("q");
    if (filter && filter !== "İnci") return route.fulfill({ json: list() });
    return route.fulfill({
      json: list(
        query.get("status") === "draft"
          ? { ...entity, status: "draft", name: "Gizli taslak", id: target }
          : entity,
      ),
    });
  });
  await page.route("**/api/v1/entities/" + id, (route) =>
    route.fulfill({ json: entity }),
  );
  await page.route("**/api/v1/entities/" + target, (route) =>
    route.fulfill({ json: { ...entity, id: target, name: "Dağyolu" } }),
  );
  await page.route("**/api/v1/entities/*/relations*", (route) => {
    const url = new URL(route.request().url());
    const outgoing =
      url.pathname.includes(id) && url.searchParams.get("backlinks") !== "true";
    return route.fulfill({
      json: outgoing
        ? list({
            target_id: target,
            target: "Dağyolu",
            type: "sınır",
            attachment: false,
            resolved: true,
            source_entity: id,
            source_document: path,
            source_revision: revision,
            source_line: 4,
            fragment: null,
          })
        : list(),
    });
  });
  await page.route("**/api/v1/entities/*/revisions*", (route) =>
    route.fulfill({
      json: list({
        id: revision,
        checksum,
        path,
        operation: "create",
        created_at,
      }),
    }),
  );
}

test("search filters separate drafts from canon and detail renders safe Markdown", async ({
  page,
}) => {
  await mockWorld(page);
  await page.goto("/encyclopedia");
  await expect(page.getByRole("link", { name: /İncihisar/ })).toBeVisible();
  await page.getByLabel("Kayıt durumu").selectOption("draft");
  await expect(page.getByRole("link", { name: /Gizli taslak/ })).toBeVisible();
  await expect(page.getByRole("link", { name: /İncihisar/ })).toHaveCount(0);
  await page.goto("/search");
  await page.getByLabel("Varlık türü").selectOption("city");
  const request = page.waitForRequest((r) => {
    const u = new URL(r.url());
    return (
      u.pathname === "/api/v1/search" &&
      u.searchParams.get("q") === "İnci" &&
      u.searchParams.get("type") === "city"
    );
  });
  await page.getByLabel("Aranacak metin").fill("İnci");
  await request;
  await page.getByRole("link", { name: /İncihisar/ }).click();
  await expect(
    page.locator("strong").filter({ hasText: "Sedef surları" }),
  ).toBeVisible();
  await expect(
    page.getByText("Ak Kent", { exact: false }).first(),
  ).toBeVisible();
  await expect(page.getByText(path).first()).toBeVisible();
  await expect(
    page.locator(
      'main [onerror], main img[src="x"], main a[href^="javascript:" i]',
    ),
  ).toHaveCount(0);
  await fits(page);
});

test("bounded graph supports keyboard selection, zoom and navigation", async ({
  page,
}, info) => {
  await mockWorld(page);
  await page.goto("/graph");
  const related = page.getByRole("button", { name: /Dağyolu/ }).first();
  await expect(related).toBeVisible();
  await button(page, "Yakınlaştır").click();
  await button(page, "Uzaklaştır").click();
  await button(page, "Merkeze dön").click();
  await fits(page);
  await page.screenshot({ path: info.outputPath("graph.png"), fullPage: true });
  await related.focus();
  await page.keyboard.press("Enter");
  const link = page.getByRole("link", { name: "Kaydı aç" });
  await expect(link).toHaveAttribute("href", "/entities/" + target);
  await link.click();
  await expect(page).toHaveURL("/entities/" + target);
});

test("timeline preserves authored relative dates and unknowns", async ({
  page,
}) => {
  await page.route("**/api/v1/timeline*", (route) =>
    route.fulfill({
      json: list(
        {
          ...entity,
          type: "event",
          chronology: {
            label: "Göçten sonra",
            calendar: "Güneş",
            start_label: null,
            end_label: null,
            sort_order: null,
          },
        },
        {
          ...entity,
          id: target,
          type: "war",
          name: "Sessiz Savaş",
          chronology: null,
        },
      ),
    }),
  );
  await page.goto("/timeline");
  await expect(page.getByText(/Göçten sonra/)).toBeVisible();
  await expect(page.getByText(/Tarih bilinmiyor/i)).toBeVisible();
});

test("usage shows server model, tokens and configured limits", async ({
  page,
}) => {
  const total = {
    calls: 1,
    input_tokens: 4378,
    output_tokens: 473,
    cached_tokens: 191,
    estimated_cost_micros: 126500,
    reserved_cost_micros: 0,
  };
  const daily = {
    limit_micros: 5000000,
    spent_micros: 126500,
    reserved_micros: 0,
  };
  await page.route("**/api/v1/usage*", (route) =>
    route.fulfill({
      json: {
        currency: "USD",
        unit: "microdollar",
        items: [{ status: "completed", ...total }],
        models: [{ model: "test-model", ...total }],
        tasks: list({ task_id: taskId, transcription_id: null, ...total }),
        failures: { blocked_provider: 2 },
        budgets: {
          task_limit_micros: 500000,
          speech_limit_micros: 100000,
          daily,
          monthly: { ...daily, limit_micros: 50000000 },
        },
      },
    }),
  );
  await page.goto("/usage");
  const main = page.getByRole("main");
  for (const pattern of [
    /test-model/,
    /4\.?378/,
    /473/,
    /191/,
    /Günlük/i,
    /Aylık/i,
  ])
    await expect(main).toContainText(pattern);
  await fits(page);
});

test("settings and server status expose failures in Turkish", async ({
  page,
}) => {
  await page.goto("/settings");
  await expect(page.getByText(auth.user.email)).toBeVisible();
  await page.route("**/api/v1/index/status", (route) =>
    route.fulfill({ status: 503, json: { detail: "Dizin kullanılamıyor." } }),
  );
  await page.route("**/api/v1/conflicts*", (route) =>
    route.fulfill({ json: list() }),
  );
  await page.route("**/api/ready", (route) =>
    route.fulfill({ json: { status: "ok" } }),
  );
  await page.goto("/sync");
  await expect(page.getByRole("main").getByRole("alert")).toContainText(
    "Dizin kullanılamıyor.",
  );
});

test("aborting an outbox transaction retains the draft and publishes nothing", async ({
  page,
}) => {
  let sent = 0;
  await page.route("**/api/v1/ideas", (route) => {
    sent++;
    return route.fulfill({ json: task });
  });
  await page.goto("/dashboard");
  await idea(page).fill(task.original);
  await expect(page.getByText("Taslak kaydedildi")).toBeVisible();
  await page.evaluate(() => {
    const original = IDBObjectStore.prototype.delete;
    IDBObjectStore.prototype.delete = function (key) {
      const result = original.call(this, key);
      if (String(key).endsWith(":draft:current")) this.transaction.abort();
      return result;
    };
  });
  await button(page, "Fikri gönder").click();
  await expect(page.getByRole("main").getByRole("alert")).toBeVisible();
  await page.reload();
  await expect(idea(page)).toHaveValue(task.original);
  await expect(page.getByText(/Henüz gönderim yok/)).toBeVisible();
  expect(sent).toBe(0);
});

for (const [name, entity_type] of [
  ["İlke: Qel’Thar", "character"],
  ["Şûr #1", "city"],
]) {
  test("revise only prose for a new " + entity_type, async ({ page }) => {
    const create = {
      ...approval,
      creation: { name, entity_type },
      proposal: {
        ...proposal,
        operation: "create",
        expected_revision: null,
        expected_checksum: null,
        before: "",
        after:
          "---\nname: '" +
          name +
          "'\ntype: " +
          entity_type +
          "\n---\nİlk metin.",
      },
    };
    await page.route("**/api/v1/approvals?*", (route) =>
      route.fulfill({ json: list(create) }),
    );
    const requests: Record<string, string>[] = [];
    await page.route("**/api/v1/ideas", (route) => {
      requests.push(route.request().postDataJSON());
      return route.fulfill({
        status: 202,
        json: { ...task, status: "queued" },
      });
    });
    await page.goto("/approvals");
    await button(page, "Öneriyi incele").click();
    const field = page.getByLabel("Yeni öneri olarak düzenle");
    await expect(field).toHaveValue("İlk metin.");
    for (const text of ["Yeni metin.", "Son metin."]) {
      await field.fill(text);
      await button(page, "Yeni incelemeye gönder").click();
      await expect(field).toHaveValue("");
      expect(requests.at(-1)).toEqual({
        name,
        entity_type,
        text,
        intent: "create",
        requested_status: "proposed",
        idempotency_key: expect.stringMatching(/^[a-f0-9-]{36}$/),
      });
    }
    expect(requests[0].idempotency_key).not.toBe(requests[1].idempotency_key);
  });
}

test("Büyü filters and labels magic_system records", async ({ page }) => {
  await mockWorld(page);
  const magic = { ...entity, type: "magic_system", name: "Ay Yazısı" };
  await page.route("**/api/v1/search?*", (route) =>
    route.fulfill({
      json:
        new URL(route.request().url()).searchParams.get("type") ===
        "magic_system"
          ? list(magic)
          : list(),
    }),
  );
  await page.route("**/api/v1/entities/" + id, (route) =>
    route.fulfill({ json: magic }),
  );
  await page.goto("/encyclopedia");
  await page.getByLabel("Varlık türü").selectOption({ label: "Büyü" });
  await page.getByRole("link", { name: magic.name }).click();
  await expect(page.getByRole("heading", { name: magic.name })).toBeVisible();
  await expect(
    page.locator("main p").filter({ hasText: "Büyü" }).first(),
  ).toBeVisible();
  await expect(page.getByRole("main")).not.toContainText("magic_system");
});
