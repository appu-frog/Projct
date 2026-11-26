// Экран «Магазины и настройки» (§13): адрес, магазины, способы, время, предпочтение.
import { api } from "../api.js";

const METHODS = [
  ["in_store", "Покупка в магазине"],
  ["pickup", "Самовывоз"],
  ["courier", "Курьерская доставка"],
  ["robot", "Доставка роботом"],
];

export function renderStoresSettingsScreen(root) {
  root.innerHTML = `
    <section class="screen stores-screen">
      <h1>Магазины и настройки</h1>

      <h2>Адрес</h2>
      <input type="text" id="address-input" placeholder="Адрес доставки">
      <button id="save-address">Сохранить адрес</button>

      <h2>Магазины</h2>
      <p class="note">Список магазинов предоставляется владельцем продукта; здесь ручная настройка.</p>
      <div id="vkusvill-auth" class="note"></div>
      <div id="stores-list"></div>
      <button id="add-store">Добавить магазин</button>

      <h2>Настройки</h2>
      <label>Длительность покупок, минут
        <input type="number" id="shopping-duration" min="1">
      </label>
      <fieldset>
        <legend>Предпочтение цена/время</legend>
        <span>Важнее цена</span>
        <input type="range" id="price-weight" min="0" max="1" step="0.05">
        <span>Важнее время</span>
      </fieldset>
      <button id="save-settings">Сохранить настройки</button>
    </section>
  `;

  const addressInput = root.querySelector("#address-input");
  const storesList = root.querySelector("#stores-list");
  const durationInput = root.querySelector("#shopping-duration");
  const weightInput = root.querySelector("#price-weight");

  api.getSettings().then((s) => {
    addressInput.value = s.address;
    durationInput.value = s.shopping_duration_min;
    weightInput.value = s.price_weight;
  });

  api.getStores().then(({ stores }) => renderStores(stores));
  renderVkusvillAuth();

  function renderVkusvillAuth() {
    const box = root.querySelector("#vkusvill-auth");
    api.vkusvillAuthStatus().then((status) => {
      if (status.connected) {
        box.innerHTML =
          "<p>ВкусВилл подключён: цены и наличие по вашему адресу доступны. Приложение только читает каталог и ничего не заказывает.</p>";
        return;
      }
      box.innerHTML = `
        <p>ВкусВилл доступен через официальный MCP. Без входа видны цены каталога, но наличие
        по вашему адресу не подтверждается.</p>
        <button id="vkusvill-connect">Подключить ВкусВилл</button>
        <p class="note">Если подключение недоступно, зарегистрируйте OAuth-клиент:
        <a href="${status.registration_url}" target="_blank" rel="noopener">регистрация</a>.</p>
      `;
      box.querySelector("#vkusvill-connect").addEventListener("click", async () => {
        const res = await api.vkusvillAuthStart();
        if (res.error) {
          box.innerHTML = `<p class="source-errors">${res.error}</p>`;
          return;
        }
        window.open(res.url, "_blank", "noopener");
        box.innerHTML += "<p>Открылось окно входа ВкусВилла. После входа вернитесь сюда.</p>";
      });
    });
  }

  function renderStores(stores) {
    storesList.innerHTML = stores.length
      ? stores
          .map(
            (s, i) => `
        <div class="store-card ${s.enabled ? "" : "disabled"}" data-index="${i}">
          <strong>${s.name}</strong>
          ${s.enabled ? "" : "— отключён"}
          ${s.connector ? "· источник подключён" : s.source_verified === false ? "· источник не проверен" : "· источник не подключён"}
          ${s.source_note ? `<div class="note">${s.source_note}</div>` : ""}
          <div>${s.address || ""}</div>
          ${
            s.connector === "lenta" || s.connector === "magnit"
              ? `<label>Код точки
                   <input type="text" class="store-code" value="${s.store_code ?? ""}">
                 </label>
                 ${
                   s.connector === "lenta"
                     ? `<label>Регион (slug)
                         <input type="text" class="region" value="${s.region || "moscow"}">
                       </label>`
                     : ""
                 }`
              : ""
          }
          <label>Пешком в одну сторону, минут
            <input type="number" class="travel-time" value="${s.travel_time_one_way_min ?? ""}">
          </label>
          <div class="methods">
            ${METHODS.map(
              ([id, label]) => `
              <label>
                <input type="checkbox" class="method" value="${id}"
                  ${s.fulfillment_methods?.includes(id) ? "checked" : ""}>
                ${label}
              </label>`
            ).join("")}
          </div>
          <button class="toggle-store">${s.enabled ? "Отключить" : "Включить"}</button>
        </div>`
          )
          .join("")
      : "<p>Магазины пока не добавлены.</p>";

    storesList.querySelectorAll(".toggle-store").forEach((btn, i) => {
      btn.addEventListener("click", () => {
        stores[i].enabled = !stores[i].enabled;
        saveStores(stores);
      });
    });
    storesList.querySelectorAll(".store-card").forEach((card, i) => {
      card.querySelector(".travel-time").addEventListener("change", (e) => {
        stores[i].travel_time_one_way_min = Number(e.target.value) || null;
      });
      const codeInput = card.querySelector(".store-code");
      if (codeInput) {
        codeInput.addEventListener("change", (e) => {
          stores[i].store_code = e.target.value.trim();
        });
      }
      const regionInput = card.querySelector(".region");
      if (regionInput) {
        regionInput.addEventListener("change", (e) => {
          stores[i].region = e.target.value.trim();
        });
      }
      card.querySelectorAll(".method").forEach((cb) => {
        cb.addEventListener("change", () => {
          const ids = [...card.querySelectorAll(".method:checked")].map((c) => c.value);
          stores[i].fulfillment_methods = ids;
        });
      });
    });
  }

  function saveStores(stores) {
    api.saveStores(stores).then(({ stores: fresh }) => renderStores(fresh));
  }

  root.querySelector("#save-address").addEventListener("click", () => {
    api.setAddress(addressInput.value.trim());
  });

  root.querySelector("#save-settings").addEventListener("click", () => {
    api.updateSettings({
      shopping_duration_min: Number(durationInput.value) || 20,
      price_weight: Number(weightInput.value),
    });
  });

  root.querySelector("#add-store").addEventListener("click", async () => {
    const { stores } = await api.getStores();
    stores.push({
      name: "Новый магазин",
      address: "",
      enabled: true,
      fulfillment_methods: [],
      travel_time_one_way_min: null,
    });
    saveStores(stores);
  });
}
