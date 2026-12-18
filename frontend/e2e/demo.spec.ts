import { expect, test } from "@playwright/test";

test("legacy guest text recommendations, preferences, feedback and persistent history", async ({
  page,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto("/welcome");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  const sessionResponse = page.waitForResponse(
    (r) =>
      r.url().endsWith("/api/sessions/guest") &&
      r.request().method() === "POST",
  );
  await page.getByRole("button", { name: /Войти в свой ритм/ }).click();
  expect((await sessionResponse).status()).toBe(201);
  const musicPreferences = page
    .locator(".preference-group")
    .filter({ hasText: "Музыка, которая откликается" });
  await musicPreferences
    .getByRole("button", { name: "Другое", exact: true })
    .click();
  const customPreference = page.getByRole("textbox", { name: /Свой вариант/ });
  await expect(customPreference).toBeFocused();
  await customPreference.fill("  Синтвейв  ");
  await customPreference.press("Enter");
  const synthwave = musicPreferences.getByRole("button", {
    name: "синтвейв",
    exact: true,
  });
  await expect(synthwave).toHaveAttribute("aria-pressed", "true");
  const profileResponse = page.waitForResponse(
    (r) => r.url().endsWith("/api/profile") && r.request().method() === "PATCH",
  );
  await page.getByRole("button", { name: "Всё готово, начнём" }).click();
  const savedProfile = await profileResponse;
  expect(savedProfile.status()).toBe(200);
  expect((await savedProfile.json()).favoriteGenres).toContain("синтвейв");
  await expect(page).toHaveURL(/\/dashboard$/);
  await page.goto("/profile");
  await expect(synthwave).toHaveAttribute("aria-pressed", "true");
  await page.goto("/dashboard");
  await expect(page).toHaveURL(/\/dashboard$/);
  const text =
    "Я устал после университета, хочу расслабиться под атмосферу Человека-паука";
  await page.getByLabel("Что сейчас у тебя на душе?").fill(text);
  const checkinResponse = page.waitForResponse((r) =>
    r.url().endsWith("/api/checkins"),
  );
  await page.locator("button.find-vibe").click();
  const response = await checkinResponse;
  expect(response.status()).toBe(200);
  const result = await response.json();
  expect(["demo", "local"]).toContain(result.moodEntry.analysisMode);
  if (result.moodEntry.analysisMode === "demo")
    expect(result.moodEntry.analysis.themes).toContain("spider-man");
  else expect(result.moodEntry.analysis.modelVersion).toMatch(/^local-/);
  expect(result.recommendations.length).toBeGreaterThan(0);
  expect(result.recommendations.length).toBeLessThanOrEqual(10);
  await expect(page.locator(".recommendation-card")).toHaveCount(
    result.recommendations.length,
  );
  await expect(page.locator(".recommendation-card").last()).toHaveCSS(
    "opacity",
    "1",
  );
  const feedbackResponse = page.waitForResponse((r) =>
    r.url().endsWith("/api/feedback"),
  );
  await page
    .getByRole("button", { name: /^Нравится:/ })
    .first()
    .click();
  expect((await feedbackResponse).status()).toBe(200);
  await expect(
    page.getByRole("button", { name: /^Нравится:/ }).first(),
  ).toHaveAttribute("aria-pressed", "true");
  await page.goto("/history");
  await expect(page.getByText(text, { exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByText(text, { exact: true })).toBeVisible();
  expect(errors).toEqual([]);
});
