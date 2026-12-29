const categories: [RegExp, string][] = [
  [/标普500|S&P500|VOO|SPY/i, "#3478f6"],
  [/纳斯达克100|纳指100|QQQ|NDX/i, "#af52de"],
  [/沪深300|HS300|CSI300/i, "#ff9500"],
  [/红利低波|低波红利/, "#00a88f"],
  [/黄金|GOLD/i, "#d4a017"],
  [/红利质量/, "#59738e"],
];

export function assetColor(name: string) {
  const key = name.replace(/\s/g, "");
  const known = categories.find(([pattern]) => pattern.test(key));
  if (known) return known[1];
  // Custom classes keep their hue when sorted or filtered.
  let hash = 0;
  for (const char of key) hash = (hash * 31 + char.charCodeAt(0)) >>> 0;
  return "hsl(" + (hash % 360) + " 48% 46%)";
}

export function pnlTone(value: string) {
  return Number(value) > 0 ? "gain" : Number(value) < 0 ? "loss" : "flat";
}
