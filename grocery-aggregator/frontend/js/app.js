// Роутинг экранов (§13): корзина, магазины и настройки, результаты.
import { renderBasketScreen } from "./screens/basket.js";
import { renderStoresSettingsScreen } from "./screens/stores_settings.js";
import { renderResultsScreen } from "./screens/results.js";

const screens = {
  basket: renderBasketScreen,
  stores: renderStoresSettingsScreen,
  results: renderResultsScreen,
};

const app = document.getElementById("app");

export function navigate(name) {
  const render = screens[name];
  if (!render) return;
  app.innerHTML = "";
  render(app);
}

document.querySelectorAll(".top-nav button").forEach((btn) => {
  btn.addEventListener("click", () => navigate(btn.dataset.screen));
});

navigate("basket");
