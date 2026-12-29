/** 1 USD is 1,000,000 micro-USD everywhere in Lucid. Rounds up, so an estimate never looks smaller than it is. */
export function dollars(micro: number): string {
  if (micro <= 0) return "$0.00";
  if (micro < 10_000) return "under $0.01";
  return `$${(Math.ceil(micro / 10_000) / 100).toFixed(2)}`;
}
