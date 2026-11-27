import { type Page, expect } from "@playwright/test";

export const ADMIN = { email: "admin@example.com", password: "ChangeMe123!" };
export const STAFF = { email: "sato@example.com", password: "Password123!" };
export const NEW_PASSWORD = "E2e-New-Password-2026";

// パスワードを変えたアカウント（失敗ログインを重ねるとロックされるので、覚えておく）
const changed = new Set<string>();

/** ログインする。初回のパスワード変更を求められたら新しいパスワードにする。 */
export async function login(page: Page, user: { email: string; password: string }) {
  await page.goto("/login");
  for (const password of changed.has(user.email) ? [NEW_PASSWORD] : [user.password, NEW_PASSWORD]) {
    await page.getByLabel("メールアドレス").fill(user.email);
    await page.getByLabel("パスワード", { exact: true }).fill(password);
    const [res] = await Promise.all([
      page.waitForResponse((r) => r.url().endsWith("/api/auth/login")),
      page.getByRole("button", { name: "ログイン" }).click(),
    ]);
    if (!res.ok()) continue;
    await page.waitForURL((url) => url.pathname === "/" || url.pathname === "/change-password");
    if (new URL(page.url()).pathname === "/change-password") {
      const fields = page.locator("input[type=password]");
      await fields.nth(0).fill(password);
      await fields.nth(1).fill(NEW_PASSWORD);
      await fields.nth(2).fill(NEW_PASSWORD);
      await page.getByRole("button", { name: "変更して始める" }).click();
      await page.waitForURL((url) => url.pathname === "/");
      changed.add(user.email);
    }
    if (password === NEW_PASSWORD) changed.add(user.email);
    return;
  }
  throw new Error(`${user.email} でログインできませんでした`);
}

export async function expectToast(page: Page, text: string | RegExp) {
  await expect(page.getByRole("status").filter({ hasText: text }).first()).toBeVisible();
}
