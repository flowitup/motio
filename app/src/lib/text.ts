import type { Clip } from "@/lib/api";

export const isLink = (s: string) => /^https?:\/\/\S+$/i.test(s.trim());

/** Lower case, without accents: "Đồ ăn" is found by "do an". */
const plain = (s: string) =>
  s
    .toLowerCase()
    .normalize("NFD")
    .replace(/\p{Diacritic}/gu, "")
    .replace(/đ/g, "d");

/** The words typed in a search box; none for a pasted link (it is something to open, not to look for). */
export const wordsOf = (s: string) => (isLink(s) ? [] : plain(s).split(/\s+/).filter(Boolean));
export const holds = (text: string, words: string[]) => {
  const p = plain(text);
  return words.every((w) => p.includes(w));
};
/** Every word is in the title or the channel's name. */
export const matches = (c: Clip, words: string[]) => !words.length || holds(`${c.title} ${c.uploader ?? ""} ${c.watch_name ?? ""}`, words);
