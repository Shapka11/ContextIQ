import { createHash } from 'node:crypto'
import { expect, test } from '@playwright/test'

const sampleUrl = 'https://huggingface.co/csukuangfj/sherpa-onnx-nemo-transducer-giga-am-russian-2024-10-24/resolve/f53860a00bd74cdbf462f3a12365f01e5d7e7d87/test_wavs/example.wav'
const sampleSha = 'd8aaaa18a5098d7c6de0595ae7ac1e64cacd0d4022af3595213bdaf23be77e69'

test('a calm billing complaint gets a high response priority', async ({ page }) => {
  await page.goto('/')
  await page.getByLabel('Текст отзыва').fill('Деньги списали дважды.')
  await page.getByRole('button', { name: 'Проанализировать' }).click()
  await expect(page.getByText('Повторное списание денег', { exact: true })).toBeVisible({ timeout: 30_000 })
  await expect(page.getByText('Высокий', { exact: true })).toBeVisible()
  await expect(page.getByText('Жалоба', { exact: true })).toBeVisible()
})

test('a spoken WAV passes through the browser, API and local speech models', async ({ page, request }) => {
  test.setTimeout(300_000)
  await page.goto('/')
  await page.getByRole('button', { name: 'Голос', exact: true }).click()
  const input = page.getByLabel('Загрузить WAV')
  const wav = process.env.E2E_VOICE_WAV
  if (wav) {
    await input.setInputFiles(wav)
  } else {
    const download = await request.get(sampleUrl)
    expect(download.ok()).toBe(true)
    const buffer = await download.body()
    expect(createHash('sha256').update(buffer).digest('hex')).toBe(sampleSha)
    await input.setInputFiles({ name: 'example.wav', mimeType: 'audio/wav', buffer })
  }
  const response = page.waitForResponse(r => r.url().endsWith('/api/reviews/voice'), { timeout: 220_000 })
  await page.getByRole('button', { name: 'Проанализировать' }).click()
  const result = await response
  expect(result.status()).toBe(200)
  const { text } = await result.json()
  expect(text).toMatch(/[а-яё]/i)
  if (!wav) {
    const words = new Set(text.toLowerCase().replaceAll('ё', 'е').match(/[а-я]+/g))
    const expected = ['похвал', 'надеждой', 'сладкой', 'любви', 'песни', 'лукоморья']
    expect(expected.filter(w => words.has(w)).length).toBeGreaterThanOrEqual(3)
  }
  await expect(page.locator('.review-transcript')).toHaveText(text)
  await expect(page.getByText('Эмоциональная окраска записи', { exact: true })).toBeVisible()
})
