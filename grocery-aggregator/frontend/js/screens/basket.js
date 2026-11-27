// Экран корзины (§13): загрузка Excel, шаблон, проверка требований, «Сравнить корзину».
import { api } from "../api.js";
import { escapeHtml as esc } from "../escape.js";

export function renderBasketScreen(root) {
  root.innerHTML = `
    <section class="screen basket-screen">
      <h1>Корзина</h1>

      <div class="upload-block">
        <label for="excel-input">Загрузите файл со списком покупок (.xlsx)</label>
        <input type="file" id="excel-input" accept=".xlsx">
        <a href="/api/template/download" download="Шаблон_списка_покупок.xlsx">Скачать пример шаблона</a>
      </div>

      <div id="address-line" class="address-line"></div>
      <div id="import-errors" class="errors"></div>
      <div id="requirements-table" class="requirements"></div>

      <button id="compare-btn" class="primary">Сравнить корзину</button>
      <div id="compare-note" class="compare-error" role="alert"></div>
      <div id="stale-note" class="stale hidden">Список изменён. Обновите сравнение.</div>
    </section>
  `;

  const NOT_LOADED_TEXT = "Список покупок ещё не загружен. Загрузите файл Excel или скачайте пример шаблона.";

  const fileInput = root.querySelector("#excel-input");
  const errorsBox = root.querySelector("#import-errors");
  const tableBox = root.querySelector("#requirements-table");
  const addressLine = root.querySelector("#address-line");
  const compareBtn = root.querySelector("#compare-btn");
  const compareNote = root.querySelector("#compare-note");
  const staleNote = root.querySelector("#stale-note");

  api.getSettings().then((s) => {
    addressLine.textContent = s.address
      ? `Текущий адрес: ${s.address}`
      : "Адрес не сохранён. Укажите его на экране «Магазины и настройки».";
  });

  // Загруженный список живёт в хранилище: показать его же после возврата на экран,
  // чтобы сравнивался тот список, который видит пользователь.
  tableBox.innerHTML = `<p>${NOT_LOADED_TEXT}</p>`;
  api.getRequirements().then(showImport).catch(() => {});

  fileInput.addEventListener("change", async () => {
    const file = fileInput.files[0];
    if (!file) return;
    try {
      showImport(await api.importExcel(file), true);
      staleNote.classList.remove("hidden");
    } catch (err) {
      errorsBox.innerHTML = `<div class="file-error" role="alert">
        <h2>Файл не принят</h2>
        <p>Не удалось обработать файл «${esc(file.name)}». Убедитесь, что приложение запущено
        (команда <code>python run.py</code>), и загрузите файл снова.</p>
        <p class="note">${esc(err.message)}</p>
      </div>`;
    }
  });

  // Ошибки приходят {"scope", "row", "raw", "errors": [сообщения]}; поддерживается
  // и прежний вид {"row", "error"} от ещё не перезапущенного сервера.
  function messages(error) {
    return error.errors || (error.error ? [error.error] : []);
  }

  function rawLine(raw, row) {
    const values = (Array.isArray(raw) ? raw : Object.values(raw || {})).slice();
    while (values.length && !values[values.length - 1]) values.pop();
    const text = values.map((v) => v || "—").join(" | ");
    const where = row ? `Строка ${row}: ` : "";
    return `<span class="raw-line">${esc(where)}«${esc(text)}»</span>`;
  }

  function showImport(data, afterUpload = false) {
    const requirements = data.requirements || [];
    const errors = data.errors || [];
    const notices = data.notices || [];
    const fileErrors = errors.filter((e) => e.scope === "file");
    const rowErrors = errors.filter((e) => e.scope !== "file");

    errorsBox.innerHTML = [
      fileErrors.length
        ? `<div class="file-error" role="alert">
            <h2>Файл не принят</h2>
            <ul>${fileErrors.map((e) => `
              <li>${messages(e).map((m) => `<p>${esc(m)}</p>`).join("")}
                ${e.raw?.length ? `<div class="note">Заголовки в файле: ${esc(e.raw.join(" | "))}</div>` : ""}
              </li>`).join("")}</ul>
          </div>`
        : "",
      rowErrors.length
        ? `<h2>Ошибки в строках</h2>
           <p class="note">Эти строки не входят в список. Исправьте их в файле и загрузите его снова.</p>
           <ul class="row-errors">${rowErrors.map((e) => `
             <li>${rawLine(e.raw, e.row)}
               <ul>${messages(e).map((m) => `<li>${esc(m)}</li>`).join("")}</ul>
             </li>`).join("")}</ul>`
        : "",
      notices.length
        ? `<h2>Предупреждения</h2>
           <ul class="notices">${notices.map((n) => `<li>${esc(n.message)}</li>`).join("")}</ul>`
        : "",
    ].join("");

    if (!requirements.length) {
      tableBox.innerHTML = `<p>${
        errors.length
          ? "Нет ни одной корректной строки — исправьте ошибки выше и загрузите файл снова."
          : afterUpload
            ? "В файле нет ни одной позиции. Заполните список по шаблону и загрузите снова."
            : NOT_LOADED_TEXT
      }</p>`;
      return;
    }

    // Содержимое ячеек вставляется только через esc(): это данные, а не HTML.
    tableBox.innerHTML = `
      <table>
        <thead><tr>
          <th>Название</th><th>Кол-во уп.</th><th>Размер уп.</th>
          <th>Ед.</th><th>Допуск</th><th>Характеристики</th><th>Как в файле</th>
        </tr></thead>
        <tbody>
          ${requirements
            .map(
              (r) => `<tr>
                <td>${esc(r.name)}</td>
                <td>${esc(r.quantity)}</td>
                <td>${esc(r.package_size)}</td>
                <td>${esc(r.unit)}</td>
                <td>${r.tolerance == null ? "точный размер" : `${esc(r.tolerance)} ${esc(r.unit)}`}</td>
                <td>${esc((r.required_attributes || []).join("; "))}</td>
                <td>${rawLine(r.raw_row, r.source_row)}</td>
              </tr>`
            )
            .join("")}
        </tbody>
      </table>
      <p class="note">Размер и допуск приведены к миллилитрам и граммам: литры и килограммы
        пересчитаны (1 л = 1000 мл, 1 кг = 1000 г). «Точный размер» — допуск в файле не указан,
        подбирается упаковка ровно этого размера.</p>
    `;
  }

  compareBtn.addEventListener("click", async () => {
    compareBtn.disabled = true;
    compareBtn.textContent = "Проверяем источники…";
    try {
      const settings = await api.getSettings();
      const result = await api.compare(settings.price_weight);
      if (result.error) {
        // Сравнить нечего (например, файл не принят): сообщение сервера показываем,
        // а список остаётся несравнённым.
        compareNote.textContent = result.error;
        return;
      }
      compareNote.textContent = "";
      staleNote.classList.add("hidden");
    } catch (err) {
      compareNote.textContent =
        `Не удалось запустить сравнение (${err.message}). Убедитесь, что приложение запущено, и попробуйте снова.`;
    } finally {
      compareBtn.disabled = false;
      compareBtn.textContent = "Сравнить корзину";
    }
  });
}
