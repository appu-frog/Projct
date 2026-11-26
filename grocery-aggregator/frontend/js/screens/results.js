// Экран результатов (§13): колонки «Быстрее», «Дешевле», «Баланс» + колесо-селектор.
import { api } from "../api.js";
import { escapeHtml as esc } from "../escape.js";
import { createWheelPicker } from "../components/wheel_picker.js";
import { renderOptionDetails } from "./option_details.js";

const CATEGORY_TITLES = { fastest: "Быстрее", cheapest: "Дешевле", balanced: "Баланс" };

export function renderResultsScreen(root) {
  root.innerHTML = `
    <section class="screen results-screen">
      <h1>Результаты</h1>
      <div id="results-state"></div>
      <div id="results-columns" class="columns"></div>
      <div id="incomplete-block"></div>
    </section>
  `;

  const stateBox = root.querySelector("#results-state");
  const columnsBox = root.querySelector("#results-columns");
  const incompleteBox = root.querySelector("#incomplete-block");

  api.getResults().then(({ run }) => {
    if (!run) {
      stateBox.innerHTML = "<p>Сравнение ещё не выполнялось. Загрузите список и нажмите «Сравнить корзину».</p>";
      return;
    }
    const parts = [`<p class="check-time">Последняя проверка: ${run.created_at}</p>`];
    if (run.stale) {
      parts.push(
        '<p class="note stale-note">Список или настройки изменились. Обновите сравнение.</p>'
      );
    }
    if (run.failed_sources?.length) {
      parts.push(
        `<p class="source-errors">Не удалось проверить источники: ${run.failed_sources.join(", ")}</p>`
      );
    }
    if (run.no_complete_basket) {
      parts.push(
        "<p class=\"note\">Полной корзины не найдено: ни один источник не подтвердил все позиции списка. Ниже — частичные результаты.</p>"
      );
    }
    if (!run.options?.length) {
      parts.push("<p>Нет вариантов: включите магазины с подключённым источником в настройках.</p>");
    }
    stateBox.innerHTML = parts.join("");
    renderColumns(run);
    renderIncomplete(run);
  });

  function renderColumns(run) {
    const categories = ["fastest", "cheapest", "balanced"];
    columnsBox.innerHTML = categories
      .map(
        (cat) => `
      <div class="column" data-category="${cat}">
        <h2>${CATEGORY_TITLES[cat]}</h2>
        <div class="main-option"></div>
        <div class="alternative"></div>
        <div class="picker-slot"></div>
      </div>`
      )
      .join("");

    categories.forEach((cat) => {
      const options = run[cat] || [];
      const col = columnsBox.querySelector(`[data-category="${cat}"]`);
      if (!options.length) {
        col.querySelector(".main-option").innerHTML =
          "<p>Нет подтверждённых вариантов в этой категории.</p>";
        return;
      }
      const main = col.querySelector(".main-option");
      renderOption(main, options[0]);
      const alternative = options[1];
      col.querySelector(".alternative").innerHTML = alternative
        ? renderAlternative(options[0], alternative)
        : "";
      createWheelPicker(col.querySelector(".picker-slot"), options, (opt) => {
        renderOption(main, opt);
      });
    });
  }

  function renderAlternative(main, alternative) {
    const parts = [];
    if (main.total_payable != null && alternative.total_payable != null) {
      const diff = alternative.total_payable - main.total_payable;
      if (Math.abs(diff) >= 1) {
        parts.push(`${diff > 0 ? "дороже" : "дешевле"} на ${Math.abs(Math.round(diff))} ₽`);
      }
    }
    if (main.total_time_min != null && alternative.total_time_min != null) {
      const diff = alternative.total_time_min - main.total_time_min;
      if (Math.abs(diff) >= 1) {
        parts.push(`${diff > 0 ? "дольше" : "быстрее"} на ${Math.abs(diff)} мин`);
      }
    }
    if (!parts.length) return "";
    return `<p class="note">Альтернатива: ${alternative.store_name} — ${parts.join(", ")}</p>`;
  }

  function renderIncomplete(run) {
    const items = run.incomplete || [];
    if (!items.length) {
      incompleteBox.innerHTML = "";
      return;
    }
    incompleteBox.innerHTML = `
      <h2>Неполные корзины</h2>
      <p class="note">Эти варианты не перекрывают список полностью и показываются отдельно.</p>
      <div class="incomplete-list">
        ${items
          .map(
            (opt) => `
          <div class="option-card">
            <div class="store-line">${opt.store_name} — ${opt.method_label || ""}</div>
            <div class="total red-big">${opt.total_payable ?? "неизвестно"} ₽</div>
            <div class="secondary">${opt.coverage_label}</div>
            ${
              opt.shared_comparison
                ? `<div class="secondary">Общих позиций с полной корзиной: ${
                    opt.shared_comparison.shared_count
                  }, разница по ним ${opt.shared_comparison.difference} ₽</div>`
                : ""
            }
            <div class="secondary">Пропущено: ${
              esc((opt.shared_comparison?.omitted || []).join(", ")) || "—"
            }</div>
            <button class="details">Подробнее</button>
            <div class="details-panel"></div>
          </div>`
          )
          .join("")}
      </div>
    `;
    incompleteBox.querySelectorAll(".details").forEach((btn) => {
      btn.addEventListener("click", () => {
        const card = btn.closest(".option-card");
        const panel = card.querySelector(".details-panel");
        panel.classList.toggle("hidden");
        const opt = items.find((o) => o.store_name === card.querySelector(".store-line").textContent.split(" — ")[0]);
        renderOptionDetails(panel, opt || {});
      });
    });
  }

  function renderOption(el, opt) {
    el.innerHTML = `
      <div class="option-card">
        <div class="store-line">${opt.store_name} — ${opt.method_label || ""}</div>
        <div class="total red-big">${opt.total_payable ?? "неизвестно"} ₽</div>
        <div class="secondary">Товары: ${opt.product_subtotal ?? "неизвестно"} ₽; сборы: ${opt.fees_summary || "неизвестно"}</div>
        <div class="secondary">Время: ${opt.time_label || opt.delivery_range || "неизвестно"}</div>
        <div class="secondary">${opt.coverage_label || ""}</div>
        <div class="check-time">Проверено: ${opt.last_checked || "—"}</div>
        <button class="details">Подробнее</button>
        <div class="details-panel"></div>
      </div>
    `;
    el.querySelector(".details").addEventListener("click", () => {
      const panel = el.querySelector(".details-panel");
      panel.classList.toggle("hidden");
      renderOptionDetails(panel, opt);
    });
  }
}
