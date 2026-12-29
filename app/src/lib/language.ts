import { t } from "@/i18n";

/** The title languages the engine knows (motio/language.py), in the order the filter lists them. */
export const LANGUAGES = ["vi", "fr", "de", "en", "zh"];

/** Filter choices for the languages present in `list`, each with how many videos it has: "Vietnamese (14)". */
export function languageOptions(list: { language?: string | null }[], all: string, allValue: string): [string, string][] {
  const count = new Map<string, number>();
  for (const c of list) if (c.language) count.set(c.language, (count.get(c.language) ?? 0) + 1);
  return [
    [allValue, all],
    ...LANGUAGES.filter((l) => count.has(l)).map((l): [string, string] => [l, `${t.page.languages[l] ?? l} (${count.get(l)})`]),
  ];
}
