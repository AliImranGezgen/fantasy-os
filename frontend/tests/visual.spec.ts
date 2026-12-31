import { expect, test, type Page } from "@playwright/test";

test.skip(process.env.E2E_REAL_API === "1", "Synthetic image provider only");
const id = "20202eba-a117-4f02-bbaf-6bcb9756fc3a";
const ref = "20202eba-a117-4f02-bbaf-6bcb9756fc3b";
const entity = "20202eba-a117-4f02-bbaf-6bcb9756fc3c";
const source = {
  entity_id: entity,
  name: "Gümişik",
  path: "Kule.md",
  revision: "v1",
  checksum: "a".repeat(64),
  status: "canon",
  passage: "Kule yedi katlı.",
};
const image = {
  id,
  entity_ids: [entity],
  original: "Kule gün batımında",
  prompt: "Kule",
  provider: "openai",
  model: "mock",
  sources: [source],
  reference_ids: [ref],
  created_at: "2026-01-01T00:00:00Z",
  checksum: "b".repeat(64),
  width: 1024,
  height: 1024,
  format: "png",
  cost_micros: 20000,
  status: "draft",
  proposal_hash: "c".repeat(64),
  path: `Visuals/${id}.md`,
  quality: "medium",
  size: "1024x1024",
};
const reference = {
  ...image,
  id: ref,
  status: "canon",
  original: "Eski kule",
  reference_ids: [],
};
const brief = {
  description: image.original,
  sources: image.sources,
  required_traits: ["Yedi kat"],
  unknown_details: ["Duvar rengi bilinmiyor."],
  assumptions: [],
  conflicts: ["Kapı sayısı çelişkili."],
  estimate_micros: 20000,
  model: "mock",
  enabled: true,
  brief_hash: "d".repeat(64),
};
async function fits(page: Page) {
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
}
test.beforeEach(async ({ page }) => {
  await page.route("**/api/auth/me", (route) =>
    route.fulfill({
      json: { user: { id: "owner" }, csrf_token: "test-token" },
    }),
  );
  await page.route("**/api/v1/search?*", (route) =>
    route.fulfill({
      json: { items: [{ ...source, id: entity }], has_more: false },
    }),
  );
  await page.route("**/api/v1/images?*", (route) => {
    const params = new URL(route.request().url()).searchParams;
    expect(params.get("limit")).toBe("12");
    const approved = params.get("approved") === "true";
    const first = params.get("offset") === "0";
    return route.fulfill({
      json: {
        items: [approved || !first ? reference : image],
        has_more: !approved && first,
      },
    });
  });
  await page.route("**/api/v1/images/*/media*", (r) =>
    r.fulfill({ path: "public/icon-192.png", contentType: "image/png" }),
  );
  await page.route("**/api/v1/images/" + id, (r) => r.fulfill({ json: image }));
});

test("preview, choose references, explicitly generate and open the task", async ({
  page,
}, info) => {
  let generated = 0;
  await page.route("**/api/v1/images/brief", (route) => {
    expect(route.request().headers()["x-csrf-token"]).toBe("test-token");
    expect(route.request().postDataJSON()).toEqual({
      original: image.original,
      entity_ids: [entity],
      reference_ids: [ref],
      include_drafts: false,
      format: "webp",
      quality: "low",
      size: "1024x1024",
    });
    return route.fulfill({ json: brief });
  });
  await page.route("**/api/v1/images/generate", (route) => {
    generated++;
    expect(route.request().headers()["x-csrf-token"]).toBe("test-token");
    expect(route.request().postDataJSON()).toMatchObject({
      brief_hash: brief.brief_hash,
      request_key: expect.stringMatching(/^[\da-f-]{36}$/),
    });
    return route.fulfill({ json: { task_id: id, status: "pending" } });
  });
  let polls = 0;
  await page.route("**/api/v1/tasks/" + id, (r) =>
    r.fulfill({
      json: {
        task_id: id,
        image_id: id,
        original: image.original,
        status: polls++ ? "completed" : "generating",
        sources: [source],
        findings: [],
      },
    }),
  );
  await page.goto("/images");
  await page.getByLabel("Nasıl bir görsel").fill(image.original);
  await page.getByLabel("Kalite").selectOption("low");
  await page.getByLabel("Biçim").selectOption("webp");
  await page.getByLabel("Varlık ara").fill(source.name);
  await page.getByRole("button", { name: /Gümişik/ }).press("Enter");
  await page.getByRole("button", { name: /Referans seç/ }).click();
  await fits(page);
  await page.screenshot({
    path: info.outputPath("workshop.png"),
    fullPage: true,
  });
  await page.getByRole("button", { name: "Planı hazırla" }).click();
  await expect(page.getByText(source.passage)).toBeVisible();
  await expect(page.getByText(brief.conflicts[0])).toBeVisible();
  expect(generated).toBe(0);
  await page.getByRole("button", { name: /Görsel üret/ }).click();
  await expect(page.getByText("Görsel üretiliyor")).toBeVisible();
  await page.getByText("Görseli incele").click({ timeout: 10000 });
  await expect(
    page.getByRole("heading", { name: "Görsel İnceleme" }),
  ).toBeVisible();
  expect(generated).toBe(1);
});

test("gallery pages, compares, approves the reviewed hash and opens regeneration without charging", async ({
  page,
}, info) => {
  await page.route("**/api/v1/images/*/decision", (route) => {
    expect(route.request().headers()["x-csrf-token"]).toBe("test-token");
    expect(route.request().postDataJSON()).toEqual({
      decision: "approve",
      proposal_hash: image.proposal_hash,
    });
    return route.fulfill({ json: { ...image, status: "canon" } });
  });
  await page.goto("/gallery");
  await expect(page.getByRole("img", { name: image.original })).toHaveAttribute(
    "loading",
    "lazy",
  );
  await page.getByRole("button", { name: "Sonraki" }).click();
  await expect(
    page.getByRole("img", { name: reference.original }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Önceki" }).click();
  await page.getByRole("img", { name: image.original }).click();
  await expect(page.getByText("Obsidian’da aç")).toHaveAttribute(
    "href",
    /obsidian:\/\/open\?vault=owner&file=Visuals%2F/,
  );
  await page.getByText("Referansla karşılaştır").click();
  await page.getByRole("button", { name: /Referans seç/ }).click();
  await expect(page.locator("figure")).toHaveCount(2);
  await fits(page);
  await page.screenshot({
    path: info.outputPath("review.png"),
    fullPage: true,
  });
  await page
    .getByRole("button", { name: "Görseli kanon olarak onayla" })
    .click();
  await expect(page.getByRole("status")).toHaveText("Kanon");
  await page.getByText("Yeniden üretime hazırla").click();
  await expect(page.getByLabel("Nasıl bir görsel")).toHaveValue(image.original);
  await expect(page.getByRole("button", { name: /Yeniden üret/ })).toHaveCount(
    0,
  );
});

test("upload uses CSRF and idempotency, disabled provider never generates", async ({
  page,
}) => {
  await page.route("**/api/v1/images/brief", (route) =>
    route.fulfill({ json: { ...brief, enabled: false } }),
  );
  await page.route("**/api/v1/images/upload?*", (r) => {
    expect(
      new URL(r.request().url()).searchParams.getAll("entity_ids"),
    ).toEqual([entity]);
    expect(r.request().headers()).toMatchObject({
      "x-csrf-token": "test-token",
      "content-type": "image/png",
      "idempotency-key": expect.stringMatching(/^[\da-f-]{36}$/),
    });
    return r.fulfill({ json: image });
  });
  await page.goto("/images");
  await page.getByLabel("Nasıl bir görsel").fill(image.original);
  await page.getByRole("button", { name: /Gümişik/ }).click();
  await page.getByRole("button", { name: "Planı hazırla" }).click();
  await expect(
    page.getByRole("button", { name: /Görsel üret/ }),
  ).toBeDisabled();
  await page.getByText("Referans yükle").click();
  await page.locator("input[type=file]").setInputFiles("public/icon-192.png");
  await page.getByRole("button", { name: "Taslak olarak yükle" }).click();
  await expect(
    page.getByRole("heading", { name: "Görsel Onayları" }),
  ).toBeVisible();
});

test("uncertain jobs offer no direct provider retry", async ({ page }) => {
  await page.route("**/api/v1/tasks/" + id, (r) =>
    r.fulfill({
      json: {
        task_id: id,
        image_id: id,
        original: image.original,
        status: "uncertain",
        sources: [],
        findings: [],
      },
    }),
  );
  await page.goto("/tasks/" + id);
  await expect(page.getByRole("main").getByRole("alert")).toContainText(
    "Ücret alınmış olabilir",
  );
  await expect(page.getByRole("button", { name: "Yeniden dene" })).toHaveCount(
    0,
  );
  await expect(
    page.getByRole("link", { name: "Atölyede yeni bir istek hazırla" }),
  ).toHaveAttribute("href", "/images?task=" + id);
});

for (const status of ["pending", "queued", "pending_queue"]) {
  test(`recover an existing ${status} image task without generating again`, async ({
    page,
  }) => {
    const task = {
      task_id: id,
      image_id: id,
      original: image.original,
      status,
      sources: [],
      findings: [],
    };
    let resumed = 0;
    let generated = 0;
    await page.route("**/api/v1/images/generate", (route) => {
      generated++;
      return route.abort();
    });
    await page.route("**/api/v1/tasks/" + id, (route) =>
      route.fulfill({ json: task }),
    );
    await page.route(`**/api/v1/tasks/${id}/resume`, (route) => {
      expect(route.request().method()).toBe("POST");
      expect(route.request().headers()["x-csrf-token"]).toBe("test-token");
      resumed++;
      return route.fulfill({ json: { ...task, status: "completed" } });
    });
    await page.goto("/tasks/" + id);
    const recover = page.getByRole("button", { name: /Üretim kuyruğunu/ });
    await recover.click();
    await expect(page.getByRole("link", { name: "Görseli incele" })).toBeVisible();
    await expect(recover).toHaveCount(0);
    expect(resumed).toBe(1);
    expect(generated).toBe(0);
  });
}
