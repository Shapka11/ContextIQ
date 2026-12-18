import { randomUUID } from "node:crypto";
import { expect, test } from "@playwright/test";

// Run against a disposable API and the local reviews-spectrum checkpoint.
test("six reviews, calendar gaps, model coverage and drilldown totals", async ({
  page,
  request,
}) => {
  test.setTimeout(150_000);
  const signup = await request.post("/api/accounts/register", {
    data: {
      email: `analytics-${randomUUID()}@example.invalid`,
      password: randomUUID(),
    },
  });
  expect(signup.ok()).toBe(true);
  const session = await signup.json();
  const headers = { Authorization: "Bearer " + session.token };
  const project = await (
    await request.post("/api/v1/projects", {
      headers,
      data: { name: "Аналитика отзывов" },
    })
  ).json();
  const base = "/api/v1/projects/" + project.id;
  const texts = [
    "Спасибо, всё получилось с первого раза!",
    "Подскажите, как изменить имя в профиле?",
    "Наконец-то можно пользоваться без регистрации, спасибо!",
    "Добавьте возможность отключать уведомления на ночь.",
    "Как сохранить список избранного?",
    "После обновления всё зависает, пользоваться невозможно.",
  ];
  const add = async (i: number) => {
    const occurredAt = new Date(
      Date.now() - (i < 6 ? 1 : 2 + (i % 11) * 2) * 86400000,
    );
    occurredAt.setUTCHours(12, i, 0, 0);
    const response = await request.post(base + "/feedback", {
      headers,
      data: {
        text: texts[i % 6],
        occurredAt: occurredAt.toISOString(),
        externalId: String(i),
        source: i < 6 ? "site" : "support",
        rating: i === 11 ? 5 : null,
      },
    });
    expect(response.status()).toBe(202);
  };
  const waitForCount = async (total: number) =>
    expect
      .poll(
        async () =>
          (await (await request.get(base + "/analytics", { headers })).json())
            .processed.value,
        { timeout: 60000 },
      )
      .toBe(total);
  for (let i = 0; i < 6; i++) await add(i);
  await waitForCount(6);
  await page.addInitScript(
    (value) => localStorage.setItem("contextiq.session", JSON.stringify(value)),
    session,
  );
  const url = "/cabinet?project=" + project.id;
  await page.goto(url);
  await expect(page.locator(".iq-risk")).toContainText("1 из 6 · 17%");
  await expect(page.locator(".iq-time")).toHaveCount(0);
  await expect(page.getByText("Оценки клиентов")).toHaveCount(0);
  await expect(page.getByText("Что пишут")).toBeVisible();
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: width === 390 ? 844 : 900 });
    for (const name of ["Эмоции и модели", "Обзор"]) {
      await page.getByRole("button", { name, exact: true }).click();
      if (name === "Эмоции и модели")
        await expect(page.locator(".iq-spectrum .iq-scores>div")).toHaveCount(
          12,
        );
      await expect
        .poll(() => page.evaluate(() => document.documentElement.scrollWidth))
        .toBe(width);
      expect((await page.locator(".iq").boundingBox())!.width).toBeGreaterThan(
        width * 0.65,
      );
    }
  }
  for (let i = 6; i < 32; i++) await add(i);
  await waitForCount(32);
  await page.reload();
  const days = page.locator(".iq-plot button");
  await expect(days).toHaveCount(30);
  await days.first().focus();
  await page.keyboard.press("Tab");
  await expect(page.locator(".iq-tip")).toContainText("Всего 0");
  await page.getByRole("button", { name: "90 дней" }).click();
  await expect(days).toHaveCount(13);
  await page.getByRole("button", { name: "30 дней" }).click();
  await expect(days).toHaveCount(30);
  for (const [name, total] of [
    [/^Негативных/, 5],
    [/^Жалобы /, 5],
    [/Поставили 4 или 5/, 1],
    [/^Поддержка /, 26],
  ] as const) {
    await page.getByRole("button", { name }).click();
    await expect(
      page.getByText(total + " по текущему отбору", { exact: true }),
    ).toBeVisible();
    await page.goBack();
    await expect(days).toHaveCount(30);
  }
});
