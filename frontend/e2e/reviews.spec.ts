import { createHash, randomUUID } from "node:crypto";
import { readFile } from "node:fs/promises";
import { expect, test } from "@playwright/test";

const sampleUrl =
  "https://huggingface.co/csukuangfj/sherpa-onnx-nemo-transducer-giga-am-russian-2024-10-24/resolve/f53860a00bd74cdbf462f3a12365f01e5d7e7d87/test_wavs/example.wav";
const sampleSha =
  "d8aaaa18a5098d7c6de0595ae7ac1e64cacd0d4022af3595213bdaf23be77e69";

test("account, empty project, real analysis, workflow, CSV and responsive inbox", async ({
  page,
}, testInfo) => {
  test.setTimeout(180_000);
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto("/");
  await page
    .getByRole("button", { name: "Создать аккаунт", exact: true })
    .click();
  await page
    .getByLabel("Электронная почта")
    .fill(`acceptance-${randomUUID()}@example.invalid`);
  await page
    .getByLabel("Пароль", { exact: true })
    .fill(`ContextIQ-${randomUUID()}`);
  await page
    .getByRole("button", { name: "Зарегистрироваться", exact: true })
    .click();
  await expect(
    page.getByRole("heading", { name: "Создайте первый проект" }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Создать проект", exact: true })
    .click();
  const creation = page.getByRole("dialog", { name: "Как называется проект?" });
  await creation
    .getByLabel("Название", { exact: true })
    .fill("Проверка релиза");
  await creation
    .getByRole("button", { name: "Создать проект", exact: true })
    .click();
  await expect(
    page.getByRole("heading", { name: "Пока нет отзывов" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Добавить вручную", exact: true }).click();
  const intake = page.getByRole("dialog", {
    name: "Добавление отзыва",
    exact: true,
  });
  await intake
    .getByLabel("Текст отзыва", { exact: true })
    .fill("Приложение нравится, но деньги списали дважды");
  await intake
    .getByRole("combobox", { name: "Оценка", exact: true })
    .selectOption("5");
  await intake.getByLabel("Источник", { exact: true }).fill("Сайт");
  await intake
    .getByRole("button", { name: "Добавить и проанализировать" })
    .click();
  const drawer = page.getByRole("dialog", { name: "Карточка отзыва" });
  await expect(
    drawer.getByText("Повторное списание денег", { exact: true }),
  ).toBeVisible({ timeout: 90_000 });
  await expect(drawer.getByText("Жалоба", { exact: true })).toBeVisible();
  await drawer
    .getByLabel("Изменить статус обращения")
    .selectOption("in_progress");
  await expect(drawer.getByLabel("Изменить статус обращения")).toHaveValue(
    "in_progress",
  );
  await drawer
    .getByRole("button", { name: "Исправить классификацию", exact: true })
    .click();
  await drawer
    .getByRole("checkbox", { name: "Благодарность", exact: true })
    .check();
  await drawer
    .getByRole("button", { name: "Сохранить исправление", exact: true })
    .click();
  await expect(
    drawer.getByRole("heading", { name: "История исправлений", exact: true }),
  ).toBeVisible();
  await expect(
    drawer.getByText("Жалоба, Благодарность", { exact: false }),
  ).toBeVisible();
  await page.keyboard.press("Escape");
  await page.reload();
  await expect(
    page.getByRole("cell", { name: "В работе", exact: true }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Импорт CSV", exact: true })
    .first()
    .click();
  const csvDialog = page.getByRole("dialog", {
    name: "Импорт отзывов",
    exact: true,
  });
  const download = page.waitForEvent("download");
  await csvDialog.getByRole("link", { name: /Скачать.*шаблон/ }).click();
  expect((await download).suggestedFilename()).toContain(".csv");
  await csvDialog.getByLabel("Файл CSV").setInputFiles({
    name: "acceptance.csv",
    mimeType: "text/csv",
    buffer: Buffer.from(
      'ID;Текст;Оценка\nui-1;"Спасибо; всё хорошо";5\nui-2;"Ошибка рейтинга";9\n',
    ),
  });
  await expect(csvDialog.getByText("Предпросмотр · 2 строк")).toBeVisible();
  await csvDialog
    .getByRole("button", { name: "Импортировать CSV", exact: true })
    .click();
  await expect(
    csvDialog.getByText("Импорт завершён", { exact: true }),
  ).toBeVisible({ timeout: 60_000 });
  await expect(csvDialog.getByText(/добавлено 1.*ошибок 1/)).toBeVisible();
  await csvDialog.getByRole("button", { name: "Закрыть", exact: true }).click();
  await page.getByRole("button", { name: "Входящие", exact: true }).click();
  await expect(
    page.getByRole("cell", { name: "Сайт", exact: true }),
  ).toBeVisible();
  for (const width of [1440, 1366, 390]) {
    await page.setViewportSize({ width, height: 1000 });
    await expect.poll(() => page.evaluate(() => window.innerHeight)).toBe(1000);
    await expect(
      page.getByRole("heading", { name: "Входящие", exact: true }),
    ).toBeVisible();
    await expect
      .poll(() => page.evaluate(() => document.documentElement.scrollWidth))
      .toBeLessThanOrEqual(width);
    await page.screenshot({
      path: testInfo.outputPath(`inbox-${width}.png`),
      fullPage: false,
    });
  }
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.getByLabel("Поиск по тексту").fill("деньги");
  await expect(page).toHaveURL(/q=/);
  const row = page.getByRole("row").filter({ hasText: "деньги списали" });
  await row.click();
  await expect(drawer).toBeVisible();
  await page.screenshot({
    path: testInfo.outputPath("drawer-desktop.png"),
    fullPage: false,
  });
  await page.setViewportSize({ width: 390, height: 844 });
  await expect.poll(() => page.evaluate(() => window.innerWidth)).toBe(390);
  await expect.poll(() => page.evaluate(() => window.innerHeight)).toBe(844);
  await page.screenshot({
    path: testInfo.outputPath("drawer-mobile.png"),
    fullPage: false,
  });
  await page.keyboard.press("Escape");
  await expect(page.getByLabel("Поиск по тексту")).toHaveValue("деньги");
  await page.getByRole("button", { name: "Меню проекта", exact: true }).click();
  await page.getByRole("button", { name: "Аналитика", exact: true }).click();
  await page.getByRole("button", {name: /^Негативных/}).click();
  await page.getByRole("button", { name: /Фильтры \(/ }).click();
  await expect(
    page.getByRole("combobox", { name: "Признак", exact: true }),
  ).toHaveValue("tone_negative");
  await page.keyboard.press("Escape");
  await expect(
    page.getByText("Негативные отзывы", { exact: true }).last(),
  ).toBeVisible();
  expect(errors).toEqual([]);
});

test("real speech upload preserves transcript and local model version", async ({
  page,
  request,
}) => {
  test.setTimeout(300_000);
  const response = await request.post("/api/accounts/register", {
    data: {
      email: `voice-${randomUUID()}@example.invalid`,
      password: `ContextIQ-${randomUUID()}`,
    },
  });
  expect(response.ok()).toBe(true);
  const session = await response.json();
  const projectResponse = await request.post("/api/v1/projects", {
    headers: { Authorization: `Bearer ${session.token}` },
    data: { name: "Проверка голоса" },
  });
  expect(projectResponse.status()).toBe(201);
  const project = await projectResponse.json();
  await page.goto("/");
  await page.evaluate(
    (value) => localStorage.setItem("contextiq.session", JSON.stringify(value)),
    session,
  );
  await page.goto(`/?project=${project.id}`);
  await page
    .getByRole("button", { name: "Добавить вручную", exact: true })
    .last()
    .click();
  const intake = page.getByRole("dialog", {
    name: "Добавление отзыва",
    exact: true,
  });
  await intake.getByRole("button", { name: "Голос", exact: true }).click();
  const buffer = process.env.E2E_VOICE_WAV
    ? await readFile(process.env.E2E_VOICE_WAV)
    : await (await request.get(sampleUrl)).body();
  if (!process.env.E2E_VOICE_WAV)
    expect(createHash("sha256").update(buffer).digest("hex")).toBe(sampleSha);
  await intake
    .getByLabel("Загрузить WAV")
    .setInputFiles({ name: "speech.wav", mimeType: "audio/wav", buffer });
  await intake
    .getByRole("button", { name: "Добавить и проанализировать" })
    .click();
  const drawer = page.getByRole("dialog", { name: "Карточка отзыва" });
  await expect(
    drawer.getByRole("heading", { name: "Расшифровка", exact: true }),
  ).toBeVisible({ timeout: 240_000 });
  await expect(drawer.locator("blockquote").first()).not.toBeEmpty();
  await drawer.getByText("Разбор модели", { exact: true }).click();
  await expect(
    drawer.getByText(/Спектр · 12 эмоций|Базовый анализ/),
  ).toBeVisible();
});

test("microphone records PCM WAV and allows manual stop before submitting", async ({
  page,
  request,
}) => {
  test.setTimeout(90_000);
  const registration = await request.post("/api/accounts/register", {
    data: {
      email: `microphone-${randomUUID()}@example.invalid`,
      password: `ContextIQ-${randomUUID()}`,
    },
  });
  expect(registration.ok()).toBe(true);
  const session = await registration.json();
  const created = await request.post("/api/v1/projects", {
    headers: { Authorization: `Bearer ${session.token}` },
    data: { name: "Проверка микрофона" },
  });
  expect(created.status()).toBe(201);
  const project = await created.json();
  await page.goto("/");
  await page.evaluate(
    (value) => localStorage.setItem("contextiq.session", JSON.stringify(value)),
    session,
  );
  await page.goto(`/?project=${project.id}`);
  await page
    .getByRole("button", { name: "Добавить вручную", exact: true })
    .last()
    .click();
  const intake = page.getByRole("dialog", {
    name: "Добавление отзыва",
    exact: true,
  });
  await intake.getByRole("button", { name: "Голос", exact: true }).click();
  await intake
    .getByRole("button", { name: "Записать с микрофона", exact: true })
    .click();
  const stop = intake.getByRole("button", { name: /Остановить · [1-9]/ });
  await expect(stop).toBeEnabled({ timeout: 10_000 });
  await stop.click();
  await expect(intake.locator("audio")).toBeVisible();
  const recorded = await intake.locator("audio").evaluate(async (element) => {
    const data = await (
      await fetch((element as HTMLAudioElement).src)
    ).arrayBuffer();
    const bytes = new Uint8Array(data);
    return {
      riff: String.fromCharCode(...bytes.slice(0, 4)),
      wave: String.fromCharCode(...bytes.slice(8, 12)),
      size: bytes.length,
    };
  });
  expect(recorded.riff).toBe("RIFF");
  expect(recorded.wave).toBe("WAVE");
  expect(recorded.size).toBeGreaterThan(44);
  await expect(
    intake.getByRole("button", { name: "Записать с микрофона", exact: true }),
  ).toBeEnabled();
  const submission = page.waitForResponse(
    (r) =>
      r.url().endsWith("/feedback/voice") && r.request().method() === "POST",
  );
  await intake
    .getByRole("button", { name: "Добавить и проанализировать" })
    .click();
  const upload = await submission;
  expect(upload.status()).toBe(202);
  await expect(
    page.getByRole("dialog", { name: "Карточка отзыва" }),
  ).toBeVisible({ timeout: 60_000 });
});
