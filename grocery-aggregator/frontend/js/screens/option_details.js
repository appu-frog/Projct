// Детали варианта (§13): магазин, разбор сборов, время, товары, ошибки источников.
import { escapeHtml as esc } from "../escape.js";

export function renderOptionDetails(container, option) {
  const items = option.items || [];
  const confirmed = items.filter((i) => i.state === "confirmed");
  const unresolved = items.filter((i) => i.state !== "confirmed");

  container.innerHTML = `
    <section class="option-details">
      <h2>${option.store_name} — ${option.method_label || ""}</h2>
      <p>${option.store_address || "Адрес точки не задан"}</p>

      <div class="total red-big">${option.total_payable ?? "неизвестно"} ₽</div>
      <h3>Разбор суммы</h3>
      <ul class="charges">
        <li>Товары: ${option.product_subtotal ?? "неизвестно"} ₽</li>
        <li>Доставка: ${option.charges?.delivery ?? "неизвестно"} ₽</li>
        <li>Сборка: ${option.charges?.assembly ?? "неизвестно"} ₽</li>
        <li>Сервисный сбор: ${option.charges?.service_fee ?? "неизвестно"} ₽</li>
        <li>Прочее: ${option.charges?.other ?? "неизвестно"} ₽</li>
      </ul>

      <h3>Время</h3>
      <p>${option.time_label || option.delivery_range || "неизвестно"}</p>

      <h3>Покрытие списка</h3>
      <p>${option.coverage_label || "—"}</p>

      <h3>Подобранные товары</h3>
      <ul class="matched">
        ${
          confirmed.length
            ? confirmed
                .map(
                  (i) => `<li>${esc(i.requirement)}: ${i.product} — ${i.product_size} × ${i.quantity} =
                    ${i.line_total ?? "неизвестно"} ₽ ${i.unit_price != null ? `(цена ${i.unit_price} ₽)` : ""}
                    ${i.source_url ? `<a href="${i.source_url}" target="_blank" rel="noopener">источник</a>` : ""}</li>`
                )
                .join("")
            : "<li>—</li>"
        }
      </ul>

      <h3>Не подтверждено</h3>
      <ul>
        ${unresolved.map((i) => `<li>${esc(i.requirement)} — ${i.state_label}</li>`).join("") || "<li>—</li>"}
      </ul>

      ${
        unresolved.some((i) => i.candidates?.length)
          ? `<h3>Кандидаты из каталога</h3>
             <p class="note">Наличие по вашему адресу источником не подтверждено — это цены каталога.</p>
             <ul>${unresolved
               .filter((i) => i.candidates?.length)
               .map(
                 (i) => `<li>${esc(i.requirement)}:
                   ${i.candidates
                     .map(
                       (c) => `${c.name} — ${c.package_size} ${c.unit}, ${c.unit_price} ₽ ${
                         c.source_url ? `<a href="${c.source_url}" target="_blank" rel="noopener">источник</a>` : ""
                       }`
                     )
                     .join("; ")}</li>`
               )
               .join("")}</ul>`
          : ""
      }

      ${
        option.shared_comparison
          ? `<h3>Сравнение с полной корзиной</h3>
             <p>Общих позиций: ${option.shared_comparison.shared_count}. Разница по ним:
             ${option.shared_comparison.difference} ₽.</p>
             <ul>${(option.shared_comparison.shared_positions || [])
               .map(
                 (s) => `<li>${esc(s.requirement)}: ${s.incomplete_product ?? "—"} (${s.incomplete_total ?? "неизвестно"} ₽)
                   против ${s.complete_product ?? "—"} (${s.complete_total ?? "неизвестно"} ₽)</li>`
               )
               .join("")}</ul>`
          : ""
      }

      <h3>Ошибки источников</h3>
      <ul>${(option.source_errors || []).map((e) => `<li>${e}</li>`).join("") || "<li>—</li>"}</ul>

      <p class="check-time">Проверено: ${option.last_checked || "—"}</p>
    </section>
  `;
}
