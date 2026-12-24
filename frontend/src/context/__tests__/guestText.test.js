import { describe, expect, it } from 'vitest';
import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { guestText, hasTranslation } from '../guestText';

const files = (dir) => readdirSync(dir, { withFileTypes: true }).flatMap((f) =>
  (f.isDirectory() ? files(join(dir, f.name)) : f.name.endsWith('.jsx') ? [join(dir, f.name)] : []));

/** Русские строки внутри каждого вызова say(…), включая вложенные выборы «а ? б : в». */
const phrases = (code) => [...code.matchAll(/\bsay\(/g)].flatMap(({ index }) => {
  let depth = 0;
  let end = index + 3;
  do { depth += code[end] === '(' ? 1 : code[end] === ')' ? -1 : 0; end += 1; } while (depth > 0 && end < code.length);
  return [...code.slice(index, end).matchAll(/'((?:[^'\\]|\\.)*)'/g)].map((m) => m[1]).filter((x) => /[А-Яа-яЁё]/.test(x));
});

describe('подписи экранов гостя', () => {
  it('каждая подпись переведена', () => {
    const missing = files(join(process.cwd(), 'src')).flatMap((f) => phrases(readFileSync(f, 'utf8'))).filter((x) => !hasTranslation(x));
    expect([...new Set(missing)]).toEqual([]);
  });
  it('подставляет значения и сохраняет значок ресторана', () => {
    expect(guestText('Стол №{n}', 'en', { n: 5 })).toBe('Table 5');
    expect(guestText('🧊 Лёд и вода', 'tj')).toBe('🧊 Ях ва об');
    expect(guestText('🎂 Торт со свечами', 'en')).toBe('🎂 Торт со свечами');
  });
  it('выбирает понятный гостю язык, когда своего перевода нет', () => {
    expect([guestText('Счёт', 'kk'), guestText('Счёт', 'ar'), guestText('Счёт', 'ru')]).toEqual(['Счёт', 'Bill', 'Счёт']);
  });
});
