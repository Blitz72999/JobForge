// Require explicit US evidence. A bare "Remote" or "London" is ambiguous.
const states = new Set(
  "alabama|alaska|arizona|arkansas|california|colorado|connecticut|delaware|florida|georgia|hawaii|idaho|illinois|indiana|iowa|kansas|kentucky|louisiana|maine|maryland|massachusetts|michigan|minnesota|mississippi|missouri|montana|nebraska|nevada|new hampshire|new jersey|new mexico|new york|north carolina|north dakota|ohio|oklahoma|oregon|pennsylvania|rhode island|south carolina|south dakota|tennessee|texas|utah|vermont|virginia|washington|west virginia|wisconsin|wyoming|district of columbia|puerto rico|guam|american samoa|northern mariana islands|us virgin islands".split(
    "|",
  ),
);
const codes = new Set(
  "AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC PR GU AS MP VI".split(
    " ",
  ),
);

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
