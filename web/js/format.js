/** Tiện ích định dạng số tiếng Việt và escape HTML. */
export const $ = (s) => document.querySelector(s);

export function nf(v, d) {
  if (v == null || Number.isNaN(Number(v))) return "–";
  const num = Number(v);
  const dec = d ?? (Math.abs(num) >= 1000 ? 0 : Math.abs(num) >= 100 ? 1 : Math.abs(num) >= 10 ? 2 : 3);
  return num.toLocaleString("vi-VN", {
    minimumFractionDigits: dec,
    maximumFractionDigits: dec,
  });
}

export function esc(s) {
  return String(s ?? "").replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]));
}
