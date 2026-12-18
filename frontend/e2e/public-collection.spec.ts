import { randomUUID } from "node:crypto";
import { expect, test } from "@playwright/test";

test.use({ permissions: [], viewport: { width: 1440, height: 900 } });

test("collects repeat anonymous reviews in an open inbox and revokes old links", async ({
  page: owner, browser, request, baseURL,
}, testInfo) => {
  test.setTimeout(100_000);
  const signup = await request.post("/api/accounts/register", {
    data: { email: `public-${randomUUID()}@example.invalid`, password: randomUUID() },
  });
  expect(signup.ok()).toBe(true);
  const session = await signup.json();
  const created = await request.post("/api/v1/projects", {
    headers: { Authorization: `Bearer ${session.token}` },
    data: { name: "Поддержка клиентов" },
  });
  expect(created.status()).toBe(201);
  const project = await created.json();
  await owner.addInitScript((value) => localStorage.setItem("contextiq.session", JSON.stringify(value)), session);
  await owner.goto(`/?project=${project.id}`);
  await owner.getByRole("button", { name: "Создать ссылку" }).click();
  await owner.getByRole("button", { name: "Создать ссылку" }).click();
  await expect(owner.getByText("Принимает отзывы")).toBeVisible();
  const address = owner.getByLabel("Ссылка для клиентов");
  const oldUrl = await address.inputValue();
  await expect(owner.getByRole("img", { name: "QR-код для формы отзывов" })).toBeVisible();
  await expect(owner.getByRole("link", { name: "Скачать QR" })).toBeVisible();
  await owner.getByRole("button", { name: "Входящие", exact: true }).click();
  await expect(owner.getByRole("heading", { name: "Пока нет отзывов" })).toBeVisible();

  const context = await browser.newContext({ baseURL, viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  try {
    const client = await context.newPage();
    const first = "Приложение нравится, но деньги списали дважды";
    const second = "Доставка пришла вовремя, спасибо";
    const send = client.getByRole("button", { name: "Отправить", exact: true });
    await client.goto(oldUrl);
    await client.getByRole("button", { name: "Оценка 5 из 5" }).tap();
    await client.getByLabel("Ваш отзыв").fill(first);
    const started = Date.now();
    await send.tap();
    await expect(client.getByRole("heading", { name: "Отзыв принят" })).toBeVisible();
    const row = owner.getByRole("row").filter({ hasText: first });
    await expect(row).toBeVisible({ timeout: Math.max(1, 15_000 - (Date.now() - started)) });
    const arrivalMs = Date.now() - started;
    await row.click();
    const drawer = owner.getByRole("dialog", { name: "Карточка отзыва" });
    await expect(drawer.getByText("Повторное списание денег", { exact: true })).toBeVisible({ timeout: 60_000 });
    await testInfo.attach("arrival-and-analysis", {
      body: JSON.stringify({ arrivalMs, analyzedMs: Date.now() - started }),
      contentType: "application/json",
    });
    await drawer.getByRole("button", { name: "Взять в работу" }).click();
    await expect(drawer.getByLabel("Изменить статус обращения")).toHaveValue("in_progress");

    // The server accepts the request, but the mobile client loses the response.
    await client.getByRole("button", { name: "Оставить ещё отзыв" }).tap();
    await client.getByLabel("Ваш отзыв").fill(second);
    await client.route("**/api/v1/public/forms/*", async (route) => {
      expect((await route.fetch()).status()).toBe(202);
      await route.abort("connectionreset");
    }, { times: 1 });
    await send.tap();
    await expect(client.getByRole("alert")).toContainText("Не удалось связаться");
    await expect(client.getByLabel("Ваш отзыв")).toHaveValue(second);
    await send.tap();
    await expect(client.getByRole("heading", { name: "Отзыв принят" })).toBeVisible();
    const refresh = owner.getByRole("button", { name: "Новые отзывы" });
    await expect(refresh).toBeVisible({ timeout: 15_000 });
    const secondRow = owner.getByRole("row").filter({ hasText: second });
    await expect(secondRow).toHaveCount(0);
    await owner.keyboard.press("Escape");
    await expect(row).toBeFocused();
    await refresh.click();
    await expect(secondRow).toHaveCount(1);
    await owner.reload();
    await expect(row).toContainText("В работе");
    await expect(secondRow).toHaveCount(1);
    await owner.getByRole("button", { name: "Аналитика", exact: true }).click();
    const ratedComplaintLink = owner.getByRole("button", {name: /Поставили 4 или 5, но пожаловались/});
    await expect(ratedComplaintLink).toContainText("· 1");
    await ratedComplaintLink.click();
    await expect(owner.getByText("1 по текущему отбору", { exact: true })).toBeVisible();
    await expect(row).toBeVisible();
    await expect(secondRow).toHaveCount(0);
    const filters = owner.getByRole("button", { name: /^Фильтры .*\d+/ });
    await filters.click();
    await expect(owner.getByRole("combobox", { name: "Признак" })).toHaveValue("high_rating_complaint");
    await owner.keyboard.press("Escape");
    await expect(filters).toBeFocused();

    await owner.getByRole("button", { name: "Сбор отзывов", exact: true }).click();
    await expect(owner.getByText("Принято отзывов").locator("..")).toContainText("2");
    await owner.getByRole("button", { name: "Приостановить" }).click();
    await expect(owner.getByText("На паузе")).toBeVisible();
    await client.reload();
    await expect(client.getByRole("heading", { name: "Форма недоступна" })).toBeVisible();
    await owner.getByRole("button", { name: "Сменить адрес" }).click();
    await owner.getByRole("dialog", { name: "Сменить адрес формы?" }).getByRole("button", { name: "Сменить адрес" }).click();
    await expect(address).not.toHaveValue(oldUrl);
    await expect(owner.getByText("На паузе")).toBeVisible();
    await owner.getByRole("button", { name: "Возобновить" }).click();
    await expect(owner.getByText("Принимает отзывы")).toBeVisible();
    await client.reload();
    await expect(client.getByRole("heading", { name: "Форма недоступна" })).toBeVisible();
    await client.goto(await address.inputValue());
    await expect(client.getByRole("heading", { name: "Оставить отзыв" })).toBeVisible();
  } finally {
    await context.close();
  }
});
