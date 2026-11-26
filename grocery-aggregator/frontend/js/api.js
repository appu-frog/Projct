// Вызовы локального бэкенда.
const BASE = "/api";

async function request(path, options = {}) {
  const res = await fetch(`${BASE}${path}`, options);
  if (!res.ok) {
    throw new Error(`Ошибка запроса: ${res.status}`);
  }
  return res.json();
}

export const api = {
  getSettings: () => request("/settings"),
  updateSettings: (data) => request("/settings", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  }),
  setAddress: (address) => request("/address", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ address }),
  }),
  getStores: () => request("/stores"),
  saveStores: (stores) => request("/stores", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ stores }),
  }),
  getRequirements: () => request("/requirements"),
  importExcel: async (file) => {
    const form = new FormData();
    form.append("file", file);
    const res = await fetch(`${BASE}/import`, { method: "POST", body: form });
    if (!res.ok) throw new Error(`Ошибка импорта: ${res.status}`);
    return res.json();
  },
  compare: (priceWeight) => request("/compare", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ price_weight: priceWeight }),
  }),
  getResults: () => request("/results"),
  vkusvillAuthStatus: () => request("/vkusvill/auth/status"),
  vkusvillAuthStart: () => request("/vkusvill/auth/start"),
};
