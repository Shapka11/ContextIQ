import { describe, expect, it } from "vitest";
import { parseCsv, validateCsvRows } from "../src/features/intake/csv";

describe("intake CSV parsing", () => {
  it("handles BOM, semicolons, escaped quotes, and embedded newlines", () => {
    const parsed = parseCsv(
      '\uFEFFОтзыв;Оценка;Источник\r\n"Первая строка\nи ""цитата""";5;Сайт\r\n',
    );
    expect(parsed.headers).toEqual(["Отзыв", "Оценка", "Источник"]);
    expect(parsed.rows).toEqual([['Первая строка\nи "цитата"', "5", "Сайт"]]);
    expect(parsed.rowNumbers).toEqual([2]);
  });

  it("handles quoted commas and rejects malformed quotes", () => {
    expect(parseCsv('text,rating\n"Good, but slow",4').rows[0]).toEqual([
      "Good, but slow",
      "4",
    ]);
    expect(() => parseCsv('text,rating\n"unfinished,5')).toThrow(
      "не закрыта кавычка",
    );
  });

  it("reports invalid ratings and dates by source row", () => {
    const table = parseCsv("Текст;Оценка;Дата\nОтзыв;6;17.12.2026\n");
    const mapping = {
      text: "Текст",
      source: "",
      rating: "Оценка",
      externalId: "",
      occurredAt: "Дата",
    };
    expect(validateCsvRows(table, mapping)).toEqual([
      { row: 2, message: "Оценка должна быть целым числом от 1 до 5." },
      {
        row: 2,
        message:
          "Дата должна быть в формате ГГГГ-ММ-ДД или ISO 8601 с часовым поясом.",
      },
    ]);
  });

  it("keeps physical starting lines across quoted newlines and blank rows", () => {
    const table = parseCsv(
      'Текст,Оценка,Дата\r\n"Первая\r\nвторая",5,2026-02-30\r\n\r\nЛишняя,4,2026-01-01,extra\r\n',
    );
    expect(table.rowNumbers).toEqual([2, 5]);
    expect(
      validateCsvRows(table, {
        text: "Текст",
        source: "",
        rating: "Оценка",
        externalId: "",
        occurredAt: "Дата",
      }),
    ).toEqual([
      {
        row: 2,
        message:
          "Дата должна быть в формате ГГГГ-ММ-ДД или ISO 8601 с часовым поясом.",
      },
      {
        row: 5,
        message: "В строке найдено колонок: 4, ожидалось: 3.",
      },
    ]);
  });

  it("requires a timezone on date-time values and rejects invalid calendar days", () => {
    const table = parseCsv(
      "Текст,Дата\nБез зоны,2026-12-17T12:30:00\nНеверный день,2026-02-30\n",
    );
    const issues = validateCsvRows(table, {
      text: "Текст",
      source: "",
      rating: "",
      externalId: "",
      occurredAt: "Дата",
    });
    expect(issues).toEqual([
      {
        row: 2,
        message:
          "Дата должна быть в формате ГГГГ-ММ-ДД или ISO 8601 с часовым поясом.",
      },
      {
        row: 3,
        message:
          "Дата должна быть в формате ГГГГ-ММ-ДД или ISO 8601 с часовым поясом.",
      },
    ]);
  });
});
