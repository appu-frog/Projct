// Значения из Excel и других источников — данные, а не разметка: перед вставкой
// в HTML через шаблонные строки текст экранируется.
export function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}
