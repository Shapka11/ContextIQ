import { expect, test } from "@playwright/test";

test("local voice → editable transcript → explicit constraints and change goal", async ({
  page,
  request,
}) => {
  test.skip(
    !process.env.E2E_VOICE_WAV,
    "Set E2E_VOICE_WAV to a local held-out speech WAV",
  );
  const health = await (await request.get("/api/health")).json();
  test.skip(
    health.python?.textAnalysisMode !== "local",
    "Legacy recommendation voice API requires its optional local model bundle. Review voice is covered by reviews.spec.ts.",
  );
  await page.goto("/welcome");
  await page.getByRole("button", { name: /Войти в свой ритм/ }).click();
  await page.getByRole("button", { name: "Всё готово, начнём" }).click();
  await expect(page).toHaveURL(/\/dashboard$/);
  const response = page.waitForResponse((r) =>
    r.url().endsWith("/api/audio/voice"),
  );
  await page
    .getByLabel("Загрузить голосовой WAV")
    .setInputFiles(process.env.E2E_VOICE_WAV!);
  const voice = await response;
  expect(voice.status()).toBe(200);
  const input = await voice.json();
  expect(input.status).toBe("ok");
  expect(input.probabilities).toHaveLength(4);
  await expect(page.getByLabel("Что сейчас у тебя на душе?")).toHaveValue(
    input.transcript,
  );
  await page
    .getByLabel("Что сейчас у тебя на душе?")
    .fill("Не хочу фильмы, хочу музыку");
  await page.getByRole("button", { name: /Изменить настроение/ }).click();
  await page.getByRole("button", { name: "Грустно", exact: true }).click();
  const checkin = page.waitForResponse((r) =>
    r.url().endsWith("/api/checkins"),
  );
  await page.locator("button.find-vibe").click();
  const result = await checkin;
  expect(result.status()).toBe(200);
  const body = await result.json();
  expect(body.moodEntry.text).toBe("Не хочу фильмы, хочу музыку");
  expect(body.moodEntry.goal).toBe("change");
  expect(body.moodEntry.analysis.mood).toBe("sad");
  expect(body.moodEntry.analysis.wantedCategories).toEqual(["music"]);
  expect(body.moodEntry.analysis.excludedCategories).toEqual(["movie"]);
  expect(body.recommendations.length).toBeGreaterThan(0);
  expect(
    body.recommendations.every(
      (r: { item: { category: string } }) => r.item.category === "music",
    ),
  ).toBe(true);
});
