export type CsvTable = {
  headers: string[];
  rows: string[][];
  rowNumbers: number[];
};

export function parseCsv(input: string): CsvTable {
  const text = input.replace(/^\uFEFF/, "");
  const delimiter = detectDelimiter(text);
  const rows: string[][] = [];
  const rowNumbers: number[] = [];
  let row: string[] = [];
  let cell = "";
  let quoted = false;
  let physicalLine = 1;
  let rowStartLine = 1;

  for (let index = 0; index < text.length; index += 1) {
    const char = text[index];
    if (quoted) {
      if (char === '"' && text[index + 1] === '"') {
        cell += '"';
        index += 1;
      } else if (char === '"') {
        quoted = false;
      } else {
        cell += char;
        if (char === "\r" || char === "\n") {
          if (char === "\r" && text[index + 1] === "\n") {
            cell += "\n";
            index += 1;
          }
          physicalLine += 1;
        }
      }
      continue;
    }

    if (char === '"' && cell.length === 0) {
      quoted = true;
    } else if (char === delimiter) {
      row.push(cell);
      cell = "";
    } else if (char === "\n" || char === "\r") {
      if (char === "\r" && text[index + 1] === "\n") index += 1;
      row.push(cell);
      rows.push(row);
      rowNumbers.push(rowStartLine);
      physicalLine += 1;
      rowStartLine = physicalLine;
      row = [];
      cell = "";
    } else {
      cell += char;
    }
  }

  if (quoted) throw new Error("В CSV не закрыта кавычка.");
  if (cell.length || row.length) {
    row.push(cell);
    rows.push(row);
    rowNumbers.push(rowStartLine);
  }
  while (
    rows.length &&
    rows[rows.length - 1].every((value) => value.trim() === "")
  ) {
    rows.pop();
    rowNumbers.pop();
  }
  if (!rows.length) throw new Error("Файл пустой.");

  const headers = rows[0].map((value) => value.trim());
  if (!headers.length || headers.some((value) => !value))
    throw new Error("В заголовке есть пустые названия колонок.");
  if (new Set(headers).size !== headers.length)
    throw new Error("Названия колонок должны быть уникальными.");

  const dataRows = rows.slice(1);
  const dataRowNumbers = rowNumbers.slice(1);
  const nonEmptyRowIndexes = dataRows
    .map((values, index) =>
      values.some((value) => value.trim() !== "") ? index : -1,
    )
    .filter((index) => index >= 0);
  return {
    headers,
    rows: nonEmptyRowIndexes.map((index) => dataRows[index]),
    rowNumbers: nonEmptyRowIndexes.map((index) => dataRowNumbers[index]),
  };
}

function detectDelimiter(text: string): "," | ";" {
  let comma = 0;
  let semicolon = 0;
  let quoted = false;
  for (let index = 0; index < text.length; index += 1) {
    const char = text[index];
    if (char === '"') {
      if (quoted && text[index + 1] === '"') index += 1;
      else quoted = !quoted;
    } else if (!quoted && (char === "\n" || char === "\r")) break;
    else if (!quoted && char === ",") comma += 1;
    else if (!quoted && char === ";") semicolon += 1;
  }
  return semicolon > comma ? ";" : ",";
}

export type CsvMapping = {
  text: string;
  source: string;
  rating: string;
  externalId: string;
  occurredAt: string;
};
export type CsvRowIssue = { row: number; message: string };

const isoDate = (value: string) => {
  if (!value.trim()) return true;
  const dateOnly = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
  const dateTime =
    /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})(?::(\d{2})(?:\.(\d{1,3}))?)?(Z|[+-]\d{2}:\d{2})$/.exec(
      value,
    );
  const match = dateOnly ?? dateTime;
  if (!match) return false;
  const year = Number(match[1]);
  const month = Number(match[2]);
  const day = Number(match[3]);
  if (year < 1 || month < 1 || month > 12) return false;
  const leapYear = year % 4 === 0 && (year % 100 !== 0 || year % 400 === 0);
  const daysInMonth = [
    31,
    leapYear ? 29 : 28,
    31,
    30,
    31,
    30,
    31,
    31,
    30,
    31,
    30,
    31,
  ];
  if (day < 1 || day > daysInMonth[month - 1]) return false;
  if (dateOnly) return true;

  const hours = Number(match[4]);
  const minutes = Number(match[5]);
  const seconds = Number(match[6] ?? 0);
  if (hours > 23 || minutes > 59 || seconds > 59) return false;
  const zone = match[8];
  if (zone !== "Z") {
    const offsetHours = Number(zone.slice(1, 3));
    const offsetMinutes = Number(zone.slice(4, 6));
    if (
      offsetHours > 14 ||
      offsetMinutes > 59 ||
      (offsetHours === 14 && offsetMinutes !== 0)
    )
      return false;
  }
  return Number.isFinite(Date.parse(value));
};

export function validateCsvRows(
  table: CsvTable,
  mapping: CsvMapping,
): CsvRowIssue[] {
  const issues: CsvRowIssue[] = [];
  const indexes = Object.fromEntries(
    Object.entries(mapping).map(([field, header]) => [
      field,
      table.headers.indexOf(header),
    ]),
  );
  if (indexes.text < 0)
    return [{ row: 1, message: "Выберите колонку с текстом отзыва." }];

  table.rows.forEach((values, index) => {
    const line = table.rowNumbers[index] ?? index + 2;
    if (values.length !== table.headers.length) {
      issues.push({
        row: line,
        message: `В строке найдено колонок: ${values.length}, ожидалось: ${table.headers.length}.`,
      });
    }
    const text = values[indexes.text]?.trim() ?? "";
    if (!text) issues.push({ row: line, message: "Не заполнен текст отзыва." });
    if (text.length > 8000)
      issues.push({ row: line, message: "Текст длиннее 8000 символов." });
    const rating =
      indexes.rating < 0 ? "" : (values[indexes.rating]?.trim() ?? "");
    if (rating && !/^[1-5]$/.test(rating))
      issues.push({
        row: line,
        message: "Оценка должна быть целым числом от 1 до 5.",
      });
    const date =
      indexes.occurredAt < 0 ? "" : (values[indexes.occurredAt]?.trim() ?? "");
    if (!isoDate(date))
      issues.push({
        row: line,
        message:
          "Дата должна быть в формате ГГГГ-ММ-ДД или ISO 8601 с часовым поясом.",
      });
  });
  return issues;
}
