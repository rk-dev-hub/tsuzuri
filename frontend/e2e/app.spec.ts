import { expect, test } from "@playwright/test";
import { ADMIN, STAFF, expectToast, login } from "./helpers";

test.describe.configure({ mode: "serial" });

test("ログインしていないと API は 401、画面はログインへ", async ({ page, request }) => {
  const res = await request.get("/api/customers");
  expect(res.status()).toBe(401);
  await page.goto("/customers");
  await expect(page).toHaveURL(/\/login$/);
});

test("管理者: 初回ログインでパスワードを変え、ホームが表示される", async ({ page }) => {
  await login(page, ADMIN);
  await expect(page.getByRole("heading", { name: /さん$/ })).toBeVisible();
  await expect(page.getByText("今日のお客様")).toBeVisible();
});

test("来店前ブリーフィングを開き、来店済みにする", async ({ page }) => {
  await login(page, ADMIN);
  await page.getByRole("button", { name: "ブリーフィング" }).first().click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByText("前回までの様子")).toBeVisible();
  await expect(dialog.getByText("今日気をつけること")).toBeVisible();
  await dialog.getByRole("button", { name: "来店済みにする" }).click();
  await expectToast(page, "「完了」にしました");
});

test("お客様を登録し、チケット付与・メモの清書・予約まで行う", async ({ page }) => {
  await login(page, ADMIN);
  await page.goto("/customers");
  await page.getByRole("button", { name: "お客様を登録" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("お名前").fill("試験 太郎");
  await dialog.getByLabel("フリガナ").fill("シケン タロウ");
  await dialog.getByLabel("電話番号").fill("090-0000-1234");
  await dialog.getByRole("button", { name: /登録/ }).click();
  await expect(page.getByRole("heading", { name: "試験 太郎" })).toBeVisible();

  await page.getByRole("tab", { name: "チケット" }).click();
  await page.getByRole("button", { name: "チケットを付与" }).click();
  const grant = page.getByRole("dialog");
  await grant.getByLabel("チケットプラン").selectOption({ label: "パーソナルトレーニング10回券（10回・79,200円）" });
  await grant.getByRole("button", { name: "付与する" }).click();
  await expectToast(page, "チケットを付与しました");
  await expect(page.getByText("10/10")).toBeVisible();

  await page.getByRole("tab", { name: "メモ" }).click();
  await page.getByLabel("メモ", { exact: true }).fill("初回カウンセリング 肩こり 姿勢改善したい 運動は学生以来");
  await page.getByRole("button", { name: "Tsuzuri で整える" }).click();
  await expect(page.getByLabel("下書き 1")).toHaveValue(/肩こり/);
  await page.getByRole("button", { name: "下書きを保存" }).click();
  await expectToast(page, "メモを保存しました");
  await expect(page.locator("li.card").filter({ hasText: "肩こり" })).toBeVisible();

  await page.getByRole("button", { name: "予約を追加" }).click();
  const form = page.getByRole("dialog");
  const tomorrow = new Date(Date.now() + 9 * 3600_000 + 86_400_000).toISOString().slice(0, 10);
  await form.locator("#r-date").fill(tomorrow);
  await form.locator("#r-time").fill("10:00");
  await form.getByLabel("担当").selectOption({ label: "佐藤 美咲" });
  await form.getByRole("button", { name: "予約する" }).click();
  await expect(page.getByRole("button", { name: /10:00 パーソナルトレーニング10回券・佐藤 美咲/ })).toBeVisible();
});

test("フォロー: 連絡文の下書きを作る", async ({ page }) => {
  await login(page, ADMIN);
  await page.goto("/follow-ups");
  await page.getByRole("button", { name: "連絡文をつくる" }).first().click();
  const drawer = page.getByRole("dialog");
  await expect(drawer.getByLabel("連絡文")).toHaveValue(/様/);
  await drawer.getByRole("radio", { name: "親しみやすく" }).click();
  await expect(drawer.getByLabel("連絡文")).toHaveValue(/様/);
});

test("営業終了: 残った予約を来店済みにして前日を締める", async ({ page }) => {
  await login(page, ADMIN);
  await page.goto("/closing");
  const pending = page.getByRole("button", { name: /未締め/ }).filter({ hasNotText: "今日" }).first();
  await pending.click();
  await page.getByRole("button", { name: "残りを来店済みにして締める" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "来店済みにして締める" }).click();
  await expectToast(page, "営業を終了しました");
  await expect(page.getByText(/に締めました/)).toBeVisible();
});

test("売上レポート: Tsuzuri の解説を表示する", async ({ page }) => {
  await login(page, ADMIN);
  await page.goto("/reports");
  await expect(page.getByText("売上合計")).toBeVisible();
  await page.getByRole("button", { name: "解説してもらう" }).click();
  await expect(page.getByText(/売上合計は/)).toBeVisible();
  await page.getByRole("radio", { name: "表" }).click();
  await expect(page.getByRole("columnheader", { name: "合計" })).toBeVisible();
});

test("スタッフは管理メニューを使えない", async ({ page }) => {
  await login(page, STAFF);
  await expect(page.getByRole("link", { name: "スタッフ" })).toHaveCount(0);
  await page.goto("/staff");
  await expect(page.getByText("ページが見つかりません")).toBeVisible();
  const res = await page.request.get("/api/audit-logs");
  expect(res.status()).toBe(403);
});
