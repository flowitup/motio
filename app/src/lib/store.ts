/** Choices remembered on this machine (localStorage). With storage blocked they last until the page closes. */
export const store = {
  get(key: string, fallback: string): string {
    try {
      return localStorage.getItem(key) ?? fallback;
    } catch {
      return fallback;
    }
  },
  set(key: string, value: string) {
    try {
      localStorage.setItem(key, value);
    } catch {
      // storage blocked
    }
  },
};

const COUNTRY = "motio.market.country";
/** The country last chosen on the Market (Scan starts from it too). */
export const savedCountry = () => store.get(COUNTRY, "FR");
export const saveCountry = (c: string) => store.set(COUNTRY, c);
