const byId = (id) => document.getElementById(id);
const page = document.body.dataset.page;
const state = { user: null, assets: [], segments: [], sites: [], users: [] };

const labels = {
  server: "Сервер", vm: "Виртуальная машина", network_device: "Сетевое устройство",
  storage: "Хранилище", gateway: "Шлюз", service: "Сервис", other: "Другое",
  unknown: "Нет данных", online: "На связи", offline: "Недоступен", stale: "Устарел",
  maintenance: "Обслуживание", error: "Ошибка", low: "Низкая", medium: "Средняя",
  high: "Высокая", critical: "Критическая", viewer: "Только просмотр",
  line1: "Первая линия", line2: "Вторая линия", admin: "Администратор",
  unverified: "Не проверен", verified: "Проверен",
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
  byId("page-content").classList.add("hidden");
  byId("user-bar").classList.add("hidden");
  byId("login-view").classList.remove("hidden");
  byId("login-error").textContent = message;
  byId("login-error").classList.toggle("hidden", !message);
  byId("connection-status").textContent = "Требуется вход";
}

function showApp(user) {
  state.user = user;
  byId("login-view").classList.add("hidden");
  byId("page-content").classList.remove("hidden");
  byId("user-bar").classList.remove("hidden");
  byId("user-name").textContent = `${user.display_name} · ${user.roles.map((role) => labels[role] || role).join(", ") || "без роли"}`;
  document.querySelectorAll(".admin-only, .admin-nav").forEach((element) => {
    element.classList.toggle("hidden", !user.roles.includes("admin"));
  });
  document.querySelectorAll(".main-nav a").forEach((link) => {
    if (new URL(link.href).pathname === window.location.pathname) link.classList.add("active");
  });
  byId("connection-status").textContent = "API и сессия активны";
  loadPageData();
}

async function loadPageData() {
  setMessage("Загружаю данные…");
  try {
    if (page === "overview") {
      [state.assets, state.segments, state.sites] = await Promise.all([
        api("/api/catalog/assets"), api("/api/catalog/segments"), api("/api/catalog/sites"),
      ]);
      renderOverview();
    } else if (page === "catalog") {
      [state.assets, state.segments] = await Promise.all([
        api("/api/catalog/assets"), api("/api/catalog/segments"),
      ]);
      renderAssets();
      fillSelect("asset-form", "segment_id", state.segments, "Не назначен", (row) => `${row.name} · ${row.cidr}`);
      fillSelect("asset-scope-form", "asset_id", state.assets, "Выберите объект", (row) => `${row.name}${row.primary_ip ? ` · ${row.primary_ip}` : ""}`);
      fillSelect("asset-scope-form", "segment_id", state.segments, "Выберите сегмент", (row) => `${row.name} · ${row.cidr}`);
    } else if (page === "networks") {
      [state.segments, state.sites] = await Promise.all([
        api("/api/catalog/segments"), api("/api/catalog/sites"),
      ]);
      renderSegments();
      fillSelect("segment-form", "site_id", state.sites, "Без площадки", (row) => row.name);
    } else if (page === "sites") {
      state.sites = await api("/api/catalog/sites");
      renderSites();
    } else if (page === "users") {
      if (!state.user.roles.includes("admin")) {
        setMessage("Для этой страницы нужна роль администратора.");
        return;
      }
      [state.users, state.sites, state.segments] = await Promise.all([
        api("/api/catalog/users"), api("/api/catalog/sites"), api("/api/catalog/segments"),
      ]);
      renderUsers();
      syncUserScopeOptions();
    } else if (page === "integrations") {
      if (!state.user.roles.includes("admin")) {
        setMessage("Для этой страницы нужна роль администратора.");
        return;
      }
      const integration = await api("/api/integrations/proxmox");
      renderProxmox(integration);
    }
    setMessage("");
  } catch (error) {
    setMessage(error.message);
  }
}

function setMessage(message) {
  const element = byId("page-message");
  if (element) element.textContent = message;
}

function fillSelect(formId, fieldName, rows, emptyLabel, format) {
  const select = document.querySelector(`#${formId} [name="${fieldName}"]`);
  if (!select) return;
  const previous = select.value;
  select.innerHTML = `<option value="">${escapeHtml(emptyLabel)}</option>` + rows.map((row) =>
    `<option value="${escapeHtml(row.id)}">${escapeHtml(format(row))}</option>`).join("");
  if (rows.some((row) => row.id === previous)) select.value = previous;
}

function renderOverview() {
  byId("asset-count").textContent = state.assets.length;
  byId("segment-count").textContent = state.segments.length;
  byId("online-count").textContent = state.assets.filter((asset) => asset.status === "online").length;
  byId("unknown-count").textContent = state.assets.filter((asset) => asset.status === "unknown" || asset.status === "stale").length;
}

function renderAssets() {
  const filter = byId("search")?.value.trim().toLocaleLowerCase("ru") || "";
  const rows = state.assets.filter((asset) =>
    [asset.name, asset.hostname, asset.primary_ip, labels[asset.kind]].some((value) => String(value || "").toLocaleLowerCase("ru").includes(filter)),
  );
  byId("asset-rows").innerHTML = rows.length
    ? rows.map((asset) => `<tr><td>${escapeHtml(asset.name)}</td><td>${escapeHtml(labels[asset.kind] || asset.kind)}</td><td>${escapeHtml(asset.primary_ip || "—")}</td><td><span class="status status-${escapeHtml(asset.status)}">${escapeHtml(labels[asset.status] || asset.status)}</span></td><td>${escapeHtml(labels[asset.criticality] || asset.criticality)}</td><td><span class="pill ${asset.is_production ? "pill-production" : ""}">${asset.is_production ? "Продуктив" : "Обычный"}</span></td>${state.user.roles.includes("admin") ? `<td><button class="row-action" data-edit="asset" data-id="${escapeHtml(asset.id)}">Изменить</button> <button class="row-action danger" data-delete="asset" data-id="${escapeHtml(asset.id)}">Удалить</button></td>` : ""}</tr>`).join("")
    : `<tr><td colspan="${state.user.roles.includes("admin") ? 7 : 6}" class="empty">Объекты не найдены.</td></tr>`;
}

function renderSegments() {
  byId("segment-rows").innerHTML = state.segments.length
    ? state.segments.map((segment) => {
      const site = state.sites.find((row) => row.id === segment.site_id);
      return `<tr><td>${escapeHtml(segment.name)}</td><td>${escapeHtml(segment.cidr)}</td><td>${segment.vlan_id ? escapeHtml(segment.vlan_id) : "—"}</td><td>${escapeHtml(site?.name || "—")}</td><td><span class="pill">${escapeHtml(labels[segment.verification_status] || segment.verification_status)}</span></td>${state.user.roles.includes("admin") ? `<td><button class="row-action" data-edit="segment" data-id="${escapeHtml(segment.id)}">Изменить</button> <button class="row-action danger" data-delete="segment" data-id="${escapeHtml(segment.id)}">Удалить</button></td>` : ""}</tr>`;
    }).join("")
    : `<tr><td colspan="${state.user.roles.includes("admin") ? 6 : 5}" class="empty">Нет доступных сетевых сегментов.</td></tr>`;
}

function renderSites() {
  byId("site-rows").innerHTML = state.sites.length
    ? state.sites.map((site) => `<tr><td>${escapeHtml(site.name)}</td><td>${escapeHtml(site.code)}</td>${state.user.roles.includes("admin") ? `<td><button class="row-action" data-edit="site" data-id="${escapeHtml(site.id)}">Изменить</button> <button class="row-action danger" data-delete="site" data-id="${escapeHtml(site.id)}">Удалить</button></td>` : ""}</tr>`).join("")
    : '<tr><td colspan="2" class="empty">Нет доступных площадок.</td></tr>';
}

function renderUsers() {
  byId("user-rows").innerHTML = state.users.length
    ? state.users.map((user) => `<tr><td>${escapeHtml(user.display_name)}</td><td>${escapeHtml(user.username)}</td><td>${escapeHtml(user.role_name)}</td><td>${escapeHtml(user.scope)}</td><td>${user.is_active ? "Активен" : "Отключён"}</td></tr>`).join("")
    : '<tr><td colspan="5" class="empty">Пока нет пользователей.</td></tr>';
}

function renderProxmox(integration) {
  byId("pve-url").textContent = integration.url || "Адрес не задан";
  byId("pve-tls").textContent = integration.verify_tls ? "Включена" : "Отключена";
  byId("pve-state").textContent = integration.configured ? "Настроен" : "Не настроен";
  byId("pve-state").classList.toggle("state-ready", integration.configured);
  byId("pve-state").classList.toggle("state-missing", !integration.configured);
  byId("pve-sync").disabled = !integration.configured;
}

function syncUserScopeOptions() {
  const form = byId("user-form");
  if (!form) return;
  const role = form.elements.role_code.value;
  const scopeType = form.elements.scope_type;
  if (role === "admin") scopeType.value = "global";
  else if (scopeType.value === "global") scopeType.value = "segment";
  const global = role === "admin";
  byId("user-scope-target-label").classList.toggle("hidden", global);
  scopeType.disabled = global;
  const siteScope = scopeType.value === "site";
  fillSelect("user-form", "scope_id", siteScope ? state.sites : state.segments,
    siteScope ? "Выберите площадку" : "Выберите сегмент",
    siteScope ? (row) => row.name : (row) => `${row.name} · ${row.cidr}`);
}

async function submitJson(form, endpoint, transform = (data) => data) {
  const button = form.querySelector("button[type=submit]");
  button.disabled = true;
  try {
    const data = Object.fromEntries(new FormData(form).entries());
    await api(endpoint, { method: "POST", body: JSON.stringify(transform(data)) });
    form.reset();
    await loadPageData();
    setMessage("Сохранено.");
  } catch (error) {
    setMessage(error.message);
  } finally {
    button.disabled = false;
  }
}

byId("login-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const data = Object.fromEntries(new FormData(form).entries());
  try {
    const user = await api("/api/auth/login", { method: "POST", body: JSON.stringify(data) });
    form.reset();
    showApp(user);
  } catch (error) {
    showLogin(error.message);
  }
});

byId("logout").addEventListener("click", async () => {
  await api("/api/auth/logout", { method: "POST" }).catch(() => null);
  showLogin();
});
byId("refresh").addEventListener("click", loadPageData);
byId("search")?.addEventListener("input", renderAssets);

byId("site-form")?.addEventListener("submit", (event) => {
  event.preventDefault();
  submitJson(event.currentTarget, "/api/catalog/sites");
});
byId("segment-form")?.addEventListener("submit", (event) => {
  event.preventDefault();
  submitJson(event.currentTarget, "/api/catalog/segments", (data) => ({
    ...data,
    vlan_id: data.vlan_id ? Number(data.vlan_id) : null,
    site_id: data.site_id || null,
  }));
});
byId("asset-form")?.addEventListener("submit", (event) => {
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
byId("asset-scope-form")?.addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const button = form.querySelector("button[type=submit]");
  const data = Object.fromEntries(new FormData(form).entries());
  button.disabled = true;
  try {
    await api(`/api/catalog/assets/${encodeURIComponent(data.asset_id)}/scope`, {
      method: "PATCH",
      body: JSON.stringify({
        segment_id: data.segment_id,
        is_production: form.elements.is_production.checked,
        criticality: data.criticality,
      }),
    });
    form.reset();
    await loadPageData();
    setMessage("Сегмент и параметры объекта сохранены.");
  } catch (error) {
    setMessage(error.message);
  } finally {
    button.disabled = false;
  }
});
byId("user-form")?.addEventListener("submit", (event) => {
  event.preventDefault();
  submitJson(event.currentTarget, "/api/catalog/users", (data) => ({
    ...data,
    scope_id: data.scope_type === "global" ? null : (data.scope_id || null),
  }));
});
byId("user-form")?.elements.role_code.addEventListener("change", syncUserScopeOptions);
byId("user-form")?.elements.scope_type.addEventListener("change", syncUserScopeOptions);
byId("pve-sync")?.addEventListener("click", async () => {
  const button = byId("pve-sync");
  const output = byId("pve-result");
  button.disabled = true;
  output.textContent = "Синхронизация…";
  try {
    const result = await api("/api/integrations/proxmox/sync", { method: "POST" });
    output.textContent = `Готово: узлов ${result.nodes}, ВМ/контейнеров ${result.guests}; добавлено ${result.created}, обновлено ${result.updated}.`;
  } catch (error) {
    output.textContent = error.message;
  } finally {
    button.disabled = false;
  }
});

document.addEventListener("click", async (event) => {
  const button = event.target.closest("[data-delete], [data-edit]");
  if (!button) return;
  const kind = button.dataset.delete || button.dataset.edit;
  const id = button.dataset.id;
  const base = { asset: "/api/catalog/assets", segment: "/api/catalog/segments", site: "/api/catalog/sites" }[kind];
  if (button.dataset.delete) {
    if (!window.confirm("Удалить запись? Это действие нельзя отменить.")) return;
    try {
      await api(`${base}/${id}`, { method: "DELETE" });
      await loadPageData();
    } catch (error) { setMessage(error.message); }
    return;
  }
  const row = ({ asset: state.assets, segment: state.segments, site: state.sites }[kind]).find((item) => item.id === id);
  if (!row) return;
  const name = window.prompt("Название:", row.name);
  if (name === null || !name.trim()) return;
  let payload;
  if (kind === "site") {
    const code = window.prompt("Код площадки:", row.code);
    if (code === null) return;
    payload = { name: name.trim(), code: code.trim(), description: row.description || null };
  } else if (kind === "segment") {
    const cidr = window.prompt("CIDR:", row.cidr);
    if (cidr === null) return;
    payload = { name: name.trim(), cidr: cidr.trim(), vlan_id: row.vlan_id, site_id: row.site_id, purpose: row.purpose || null, gateway: row.gateway || null };
  } else {
    const isProduction = window.confirm("Сделать объект продуктивным? Нажмите «Отмена», чтобы снять признак.");
    payload = { name: name.trim(), hostname: row.hostname, primary_ip: row.primary_ip, description: row.description, is_production: isProduction, criticality: row.criticality };
  }
  try {
    await api(`${base}/${id}`, { method: "PUT", body: JSON.stringify(payload) });
    await loadPageData();
  } catch (error) { setMessage(error.message); }
});

api("/api/auth/me").then(showApp).catch(() => showLogin());
