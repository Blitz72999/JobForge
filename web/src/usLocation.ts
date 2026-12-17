// Interpret state names and abbreviations for domestic filtering and preferred-state matching
// across inconsistent location strings.
import stateNames from "../../server/states.json";
export const stateOptions: Record<string, string> = stateNames;
const states = new Set(
  Object.values(stateNames).map((name) => name.toLowerCase()),
);
const codes = new Set(Object.keys(stateNames));
export function inState(location: string, code: string) {
  const name = stateOptions[code];
  return (
    !!name &&
    (new RegExp("\\b" + name + "\\b", "i").test(location) ||
      new RegExp("\\b" + code + "\\b").test(location.replaceAll(".", "")))
  );
}
export function usLocation(value = "", country = "") {
  if (country?.trim())
    return /^(us|usa|united states( of america)?|pr|gu|vi|mp|as|puerto rico|guam|american samoa|northern mariana islands|us virgin islands)$/i.test(
      country.replaceAll(".", "").trim(),
    );
  const place = value
    .replaceAll(".", "")
    .replace(/[ \t]+/g, " ")
    .trim();
  if (/\b(?:united states|usa|us)\b/i.test(place)) return true;
  return place.split(/\s*[;|/•\n]\s*|\s+[-–—]\s+/).some((part) => {
    const text = part
      .replace(/\b(?:remote|hybrid|on[- ]?site)\b/gi, "")
      .replace(/[()]/g, "")
      .trim()
      .replace(/^[, -]+|[, -]+$/g, "");
    const region = text
      .split(",")
      .pop()!
      .trim()
      .replace(/\s+\d{5}(-\d{4})?$/, "");
    if (states.has(region.toLowerCase())) return true;
    const code = region.match(/(?:^| )([A-Z]{2})$/)?.[1];
    // CA and IN alone can denote Canada and India.
    return (
      !!code &&
      codes.has(code) &&
      (text !== code ||
        ![
          "CA",
          "IN",
          "DE",
          "IL",
          "CO",
          "ID",
          "AL",
          "AR",
          "MA",
          "MD",
          "ME",
          "PA",
          "MN",
          "GA",
          "KY",
          "LA",
          "NE",
          "TN",
          "VA",
          "AS",
        ].includes(code))
    );
  });
}
