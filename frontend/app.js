const byId = (id) => document.getElementById(id);
const state = { user: null, assets: [], segments: [], sites: [], users: [] };

const labels = {
  server: "Сервер", vm: "Виртуальная машина", network_device: "Сетевое устройство",
  storage: "Хранилище", gateway: "Шлюз", service: "Сервис", other: "Другое",
  unknown: "Нет данных", online: "На связи", offline: "Недоступен", stale: "Устарел",
  maintenance: "Обслуживание", error: "Ошибка", low: "Низкая", medium: "Средняя",
  high: "Высокая", critical: "Критическая",
};

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[char]);
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    credentials: "same-origin",
    ...options,
    headers: { ...(options.body ? { "Content-Type": "application/json" } : {}), ...(options.headers || {}) },
  });
  if (response.status === 401 && path !== "/api/auth/login") {
    showLogin("Сессия завершена. Войдите снова.");
    throw new Error("Требуется вход");
  }
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(body.detail || `Ошибка запроса (${response.status})`);
  return body;
}

function showLogin(message = "") {
  byId("catalog-view").classList.add("hidden");
  byId("user-bar").classList.add("hidden");
  byId("login-view").classList.remove("hidden");
  byId("login-error").textContent = message;
  byId("login-error").classList.toggle("hidden", !message);
  byId("connection-status").textContent = "Требуется вход";
}

function showCatalog(user) {
  state.user = user;
  byId("login-view").classList.add("hidden");
  byId("catalog-view").classList.remove("hidden");
  byId("user-bar").classList.remove("hidden");
  byId("user-name").textContent = `${user.display_name} · ${user.roles.join(", ") || "без роли"}`;
  byId("admin-tools").classList.toggle("hidden", !user.roles.includes("admin"));
  byId("connection-status").textContent = "API и сессия активны";
  refreshCatalog();
}

async function refreshCatalog() {
  byId("catalog-message").textContent = "Загружаю каталог…";
  try {
    const [assets, segments, sites, users] = await Promise.all([
      api("/api/catalog/assets"), api("/api/catalog/segments"), api("/api/catalog/sites"),
      state.user?.roles.includes("admin") ? api("/api/catalog/users") : Promise.resolve([]),
    ]);
    state.assets = assets;
    state.segments = segments;
    state.sites = sites;
    state.users = users;
    renderCatalog();
    byId("catalog-message").textContent = "";
  } catch (error) {
    byId("catalog-message").textContent = error.message;
  }
}

function renderCatalog() {
  byId("asset-count").textContent = state.assets.length;
  byId("segment-count").textContent = state.segments.length;
  byId("online-count").textContent = state.assets.filter((asset) => asset.status === "online").length;
  byId("unknown-count").textContent = state.assets.filter((asset) => asset.status === "unknown" || asset.status === "stale").length;
  renderAssets();

  const segmentMarkup = state.segments.length
    ? state.segments.map((segment) => `<article class="network-chip"><strong>${escapeHtml(segment.name)}</strong><span>${escapeHtml(segment.cidr)}${segment.vlan_id ? ` · VLAN ${segment.vlan_id}` : ""}</span><em>${escapeHtml(labels[segment.verification_status] || segment.verification_status)}</em></article>`).join("")
    : '<p class="empty">Нет доступных сегментов.</p>';
  byId("segments-list").innerHTML = segmentMarkup;

  fillSelect("segment-form", "site_id", state.sites, "Без площадки", (row) => row.name);
  fillSelect("asset-form", "segment_id", state.segments, "Не назначен", (row) => `${row.name} · ${row.cidr}`);
  syncUserScopeOptions();
  renderUsers();
}

function fillSelect(formId, fieldName, rows, emptyLabel, format) {
  const select = document.querySelector(`#${formId} [name="${fieldName}"]`);
  if (!select) return;
  const previous = select.value;
  select.innerHTML = `<option value="">${escapeHtml(emptyLabel)}</option>` + rows.map((row) =>
    `<option value="${escapeHtml(row.id)}">${escapeHtml(format(row))}</option>`).join("");
  if (rows.some((row) => row.id === previous)) select.value = previous;
}

function syncUserScopeOptions() {
  const form = byId("user-form");
  if (!form) return;
  const role = form.elements.role_code.value;
  const scopeType = form.elements.scope_type;
  if (role === "admin") scopeType.value = "global";
  else if (scopeType.value === "global") scopeType.value = "segment";
  const isGlobal = role === "admin";
  const targetLabel = byId("user-scope-target-label");
  targetLabel.classList.toggle("hidden", isGlobal);
  scopeType.disabled = isGlobal;
  const siteScope = scopeType.value === "site";
  fillSelect("user-form", "scope_id", siteScope ? state.sites : state.segments,
    siteScope ? "Выберите площадку" : "Выберите сегмент",
    siteScope ? (row) => row.name : (row) => `${row.name} · ${row.cidr}`);
}

function renderUsers() {
  if (!state.user?.roles.includes("admin")) return;
  byId("users-panel").classList.remove("hidden");
  byId("user-rows").innerHTML = state.users.length
    ? state.users.map((user) => `<tr><td>${escapeHtml(user.display_name)}</td><td>${escapeHtml(user.username)}</td><td>${escapeHtml(user.role_name)}</td><td>${escapeHtml(user.scope)}</td><td>${user.is_active ? "Активен" : "Отключён"}</td></tr>`).join("")
    : '<tr><td colspan="5" class="empty">Пока нет пользователей.</td></tr>';
}

function renderAssets() {
  const query = byId("search").value.trim().toLocaleLowerCase("ru");
  const rows = state.assets.filter((asset) =>
    [asset.name, asset.hostname, asset.primary_ip, labels[asset.kind]].some((value) => String(value || "").toLocaleLowerCase("ru").includes(query)),
  );
  byId("asset-rows").innerHTML = rows.length
    ? rows.map((asset) => `<tr><td>${escapeHtml(asset.name)}</td><td>${escapeHtml(labels[asset.kind] || asset.kind)}</td><td>${escapeHtml(asset.primary_ip || "—")}</td><td><span class="status status-${escapeHtml(asset.status)}">${escapeHtml(labels[asset.status] || asset.status)}</span></td><td>${escapeHtml(labels[asset.criticality] || asset.criticality)}</td><td><span class="pill ${asset.is_production ? "pill-production" : ""}">${asset.is_production ? "Продуктив" : "Обычный"}</span></td></tr>`).join("")
    : '<tr><td colspan="6" class="empty">Объекты не найдены.</td></tr>';
}

async function submitJson(form, endpoint, transform = (data) => data) {
  const submitButton = form.querySelector("button[type=submit]");
  submitButton.disabled = true;
  try {
    const data = Object.fromEntries(new FormData(form).entries());
    const result = await api(endpoint, { method: "POST", body: JSON.stringify(transform(data)) });
    form.reset();
    await refreshCatalog();
    byId("catalog-message").textContent = "Сохранено.";
    return result;
  } catch (error) {
    byId("catalog-message").textContent = error.message;
  } finally {
    submitButton.disabled = false;
  }
}

byId("login-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const data = Object.fromEntries(new FormData(form).entries());
  try {
    const user = await api("/api/auth/login", { method: "POST", body: JSON.stringify(data) });
    form.reset();
    showCatalog(user);
  } catch (error) {
    showLogin(error.message);
  }
});

byId("logout").addEventListener("click", async () => {
  await api("/api/auth/logout", { method: "POST" }).catch(() => null);
  showLogin();
});
byId("refresh").addEventListener("click", refreshCatalog);
byId("search").addEventListener("input", renderAssets);

byId("site-form").addEventListener("submit", (event) => {
  event.preventDefault();
  submitJson(event.currentTarget, "/api/catalog/sites");
});
byId("segment-form").addEventListener("submit", (event) => {
  event.preventDefault();
  submitJson(event.currentTarget, "/api/catalog/segments", (data) => ({
    ...data,
    vlan_id: data.vlan_id ? Number(data.vlan_id) : null,
    site_id: data.site_id || null,
  }));
});
byId("asset-form").addEventListener("submit", (event) => {
  event.preventDefault();
  submitJson(event.currentTarget, "/api/catalog/assets", (data) => ({
    ...data,
    site_id: null,
    segment_id: data.segment_id || null,
    primary_ip: data.primary_ip || null,
    hostname: data.hostname || null,
    is_production: event.currentTarget.elements.is_production.checked,
  }));
});
byId("user-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  submitJson(form, "/api/catalog/users", (data) => ({
    ...data,
    scope_id: data.scope_type === "global" ? null : (data.scope_id || null),
  }));
});
byId("user-form").elements.role_code.addEventListener("change", syncUserScopeOptions);
byId("user-form").elements.scope_type.addEventListener("change", syncUserScopeOptions);

api("/api/auth/me").then(showCatalog).catch(() => showLogin());
