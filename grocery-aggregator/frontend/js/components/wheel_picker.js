// Колесо-селектор в стиле телефонного выбора времени (§13).
// Поведение: клик открывает; прокрутка — превью; клик по превью — подтверждение;
// клик вне — отмена и возврат ранее подтверждённого варианта.
export function createWheelPicker(slot, options, onConfirm) {
  let confirmedIndex = 0;
  let previewIndex = 0;
  let open = false;

  const trigger = document.createElement("button");
  trigger.className = "wheel-trigger";
  trigger.textContent = "Другие варианты";

  const popup = document.createElement("div");
  popup.className = "wheel-popup hidden";

  const list = document.createElement("ul");
  list.className = "wheel-list";
  list.innerHTML = options
    .map((o) => `<li data-idx="${options.indexOf(o)}">${o.store_name} — ${o.total_payable ?? "?"} ₽</li>`)
    .join("");

  popup.appendChild(list);
  slot.appendChild(trigger);
  slot.appendChild(popup);

  function renderPreview() {
    [...list.children].forEach((li, i) => {
      li.classList.toggle("previewing", i === previewIndex);
    });
  }

  trigger.addEventListener("click", () => {
    if (open) return;
    open = true;
    previewIndex = confirmedIndex;
    renderPreview();
    popup.classList.remove("hidden");
  });

  list.addEventListener("wheel", (e) => {
    e.preventDefault();
    previewIndex = Math.min(options.length - 1, Math.max(0, previewIndex + (e.deltaY > 0 ? 1 : -1)));
    renderPreview();
  });

  list.addEventListener("click", (e) => {
    const li = e.target.closest("li");
    if (!li || !li.classList.contains("previewing")) return;
    confirmedIndex = previewIndex;
    close();
    onConfirm(options[confirmedIndex]);
  });

  function onOutside(e) {
    if (!open) return;
    if (!popup.contains(e.target) && e.target !== trigger) {
      close(); // отмена: вернуть подтверждённый вариант
      previewIndex = confirmedIndex;
    }
  }

  function close() {
    open = false;
    popup.classList.add("hidden");
  }

  document.addEventListener("click", onOutside);
}
