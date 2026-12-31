import { test, expect } from '@playwright/test';
const real = process.env.E2E_REAL_API === '1';
test.beforeEach(async ({ page }) => {
  if (real) return;
  let loggedIn = false;
  const auth = { user: { id: 'test', email: 'author@example.com', display_name: 'Deneme Yazarı' }, csrf_token: 'test-csrf' };
  await page.route('**/api/auth/**', async route => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (path.endsWith('/login')) {
      loggedIn = request.postDataJSON().password === 'synthetic-browser-password';
      await route.fulfill({ status: loggedIn ? 200 : 401, json: loggedIn ? auth : { detail: 'E-posta veya parola hatalı.' } });
    } else if (path.endsWith('/logout')) { loggedIn = false; await route.fulfill({ status: 204 }); }
    else await route.fulfill({ status: loggedIn ? 200 : 401, json: loggedIn ? auth : { detail: 'Oturum açmanız gerekiyor.' } });
  });
});

test('Turkish login, dashboard, reload and logout', async ({ page }, info) => {
  const errors: string[] = [];
  page.on('pageerror', e => errors.push(e.message));
  await page.goto('/login');
  await expect(page.locator('html')).toHaveAttribute('lang', 'tr');
  await page.getByLabel('E-posta adresi').fill('author@example.com');
  await page.getByLabel('Parola', { exact: true }).fill('incorrect-password');
  await page.getByRole('button', { name: 'Oturum aç', exact: true }).click();
  await expect(page.locator('form').getByRole('alert')).toContainText('E-posta veya parola hatalı.');
  await page.getByLabel('Parola', { exact: true }).fill('synthetic-browser-password');
  await page.getByRole('button', { name: 'Oturum aç', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Fikir defteri' })).toBeVisible();
  const draft = page.getByLabel('Aklınızdaki fikri yazın');
  await draft.fill('İlkbaharda kuzey kapısı açılır.');
  await expect(page.getByText(/Taslak kaydedildi/)).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.screenshot({ path: info.outputPath('dashboard.png'), fullPage: true });
  await page.reload();
  await expect(draft).toHaveValue('İlkbaharda kuzey kapısı açılır.');
  if (real) {
    const cookies = await page.context().cookies();
    const session = cookies.find(cookie => cookie.name === 'fantasy_session');
    expect(session?.httpOnly).toBe(true);
    expect(session?.sameSite).toBe('Lax');
    const denied = await page.request.post('/api/auth/logout', { headers: { Origin: 'http://localhost:3000' } });
    expect(denied.status()).toBe(403);
    if (process.env.GITHUB_ACTIONS === 'true') {
      // Only the isolated Compose job has a disposable database and disabled AI.
      await page.getByRole('button', { name: 'Fikri gönder' }).click();
      await page.locator('a[href^="/tasks/"]').first().click();
      await expect(page.getByText('İlkbaharda kuzey kapısı açılır.', { exact: true })).toBeVisible();
    }
  }
  await page.getByRole('button', { name: 'Oturumu kapat' }).click();
  await expect(page).toHaveURL('/login');
  await page.goto('/dashboard');
  await expect(page).toHaveURL('/login');
  expect(errors).toEqual([]);
});

test('unauthenticated access and accessible mobile form', async ({ page }, info) => {
  await page.goto('/dashboard');
  await expect(page).toHaveURL('/login');
  await expect(page.getByRole('heading', { name: 'Çalışma alanınıza girin' })).toBeVisible();
  await page.keyboard.press('Tab');
  await expect(page.getByRole('link', { name: 'İçeriğe geç' })).toBeFocused();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.screenshot({ path: info.outputPath('login.png'), fullPage: true });
});

test('installability assets and private offline policy', async ({ page, context }) => {
  await page.goto('/login');
  const manifest = await (await page.request.get('/manifest.webmanifest')).json();
  expect(manifest.display).toBe('standalone');
  expect(manifest.icons.map((i: { sizes: string }) => i.sizes)).toContain('512x512');
  await page.evaluate(async () => { await navigator.serviceWorker.ready; });
  await page.waitForFunction(() => navigator.serviceWorker.controller !== null);
  const paths = await page.evaluate(async () => {
    const keys = await caches.keys();
    const requests = await Promise.all(keys.map(async key => (await caches.open(key)).keys()));
    return requests.flat().map(r => new URL(r.url).pathname);
  });
  expect(paths).toContain('/offline.html');
  expect(paths.some(path => path.startsWith('/api') || path === '/dashboard' || path === '/login')).toBe(false);
  await context.setOffline(true);
  await page.goto('/dashboard');
  await expect(page.getByRole('heading', { name: 'Şu anda çevrimdışısınız.' })).toBeVisible();
  await context.setOffline(false);
});
