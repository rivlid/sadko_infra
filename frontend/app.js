const byId = (id) => document.getElementById(id);
const page = document.body.dataset.page;
const state = { user: null, assets: [], segments: [], sites: [], users: [], pendingDelete: null };

const labels = {
  server: "Сервер", vm: "Виртуальная машина", container: "Контейнер LXC", network_device: "Сетевое устройство",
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
      fillSelect("asset-form", "parent_id", state.assets.filter((row) => row.external_source === "proxmox" && row.kind === "server"), "Выберите узел Proxmox", (row) => row.name);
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
    ? rows.map((asset) => `<tr><td>${escapeHtml(asset.name)}</td><td>${escapeHtml(labels[asset.kind] || asset.kind)}</td><td>${escapeHtml(asset.primary_ip || "—")}</td><td>${escapeHtml(asset.parent_name || "—")}</td><td>${asset.proxmox_vmid ?? "—"}</td><td><span class="status status-${escapeHtml(asset.status)}">${escapeHtml(labels[asset.status] || asset.status)}</span></td><td>${escapeHtml(labels[asset.criticality] || asset.criticality)}</td><td><span class="pill ${asset.is_production ? "pill-production" : ""}">${asset.is_production ? "Продуктив" : "Обычный"}</span></td>${state.user.roles.includes("admin") ? `<td>${actionMarkup("asset", asset.id)}</td>` : ""}</tr>`).join("")
    : `<tr><td colspan="${state.user.roles.includes("admin") ? 9 : 8}" class="empty">Объекты не найдены.</td></tr>`;
}

function renderSegments() {
  byId("segment-rows").innerHTML = state.segments.length
    ? state.segments.map((segment) => {
      const site = state.sites.find((row) => row.id === segment.site_id);
      return `<tr><td>${escapeHtml(segment.name)}</td><td>${escapeHtml(segment.cidr)}</td><td>${segment.vlan_id ? escapeHtml(segment.vlan_id) : "—"}</td><td>${escapeHtml(site?.name || "—")}</td><td><span class="pill">${escapeHtml(labels[segment.verification_status] || segment.verification_status)}</span></td>${state.user.roles.includes("admin") ? `<td>${actionMarkup("segment", segment.id)}</td>` : ""}</tr>`;
    }).join("")
    : `<tr><td colspan="${state.user.roles.includes("admin") ? 6 : 5}" class="empty">Нет доступных сетевых сегментов.</td></tr>`;
}

function renderSites() {
  byId("site-rows").innerHTML = state.sites.length
    ? state.sites.map((site) => `<tr><td>${escapeHtml(site.name)}</td><td>${escapeHtml(site.code)}</td>${state.user.roles.includes("admin") ? `<td>${actionMarkup("site", site.id)}</td>` : ""}</tr>`).join("")
    : `<tr><td colspan="${state.user.roles.includes("admin") ? 3 : 2}" class="empty">Нет доступных площадок.</td></tr>`;
}

function actionMarkup(kind, id) {
  if (state.pendingDelete === `${kind}:${id}`) {
    return `<span class="delete-confirm">Удалить запись?</span><button class="row-action danger" data-confirm-delete="${kind}" data-id="${escapeHtml(id)}">Подтвердить</button><button class="row-action" data-cancel-delete="1">Отмена</button>`;
  }
  return `<button class="row-action edit-action" data-edit="${kind}" data-id="${escapeHtml(id)}">Изменить</button><button class="row-action danger" data-delete="${kind}" data-id="${escapeHtml(id)}">Удалить</button>`;
}

function closeEditor() {
  byId("inline-editor")?.remove();
}

function openEditor(kind, row) {
  closeEditor();
  state.pendingDelete = null;
  const editor = document.createElement("form");
  editor.id = "inline-editor";
  editor.className = "panel inline-editor";
  editor.dataset.kind = kind;
  editor.dataset.id = row.id;
  const field = (label, name, value, options = {}) => `<label>${label}<input name="${name}" value="${escapeHtml(value ?? "")}" ${options.required ? "required" : ""} ${options.type ? `type="${options.type}"` : ""} ${options.min !== undefined ? `min="${options.min}"` : ""} ${options.max ? `maxlength="${options.max}"` : ""} placeholder="${options.placeholder || ""}" /></label>`;
  const select = (label, name, options, value) => `<label>${label}<select name="${name}">${options.map(([optionValue, text]) => `<option value="${escapeHtml(optionValue)}" ${String(value ?? "") === String(optionValue) ? "selected" : ""}>${escapeHtml(text)}</option>`).join("")}</select></label>`;
  let fields = "";
  if (kind === "site") {
    fields = field("Название", "name", row.name, { required: true, max: 160 }) + field("Код", "code", row.code, { required: true, max: 64 }) + field("Описание", "description", row.description, { max: 500 });
  } else if (kind === "segment") {
    fields = field("Название", "name", row.name, { required: true, max: 160 }) + field("CIDR", "cidr", row.cidr, { required: true, max: 49 }) + field("VLAN ID", "vlan_id", row.vlan_id, { type: "number", min: 1, max: 4094 }) + select("Площадка", "site_id", [["", "Без площадки"], ...state.sites.map((site) => [site.id, site.name])], row.site_id) + field("Назначение", "purpose", row.purpose, { max: 240 }) + field("Шлюз", "gateway", row.gateway, { max: 45 });
  } else {
    fields = field("Название", "name", row.name, { required: true, max: 180 }) + field("Имя узла", "hostname", row.hostname, { max: 253 }) + field("IP-адрес", "primary_ip", row.primary_ip, { max: 45 }) + field("ID Proxmox", "proxmox_vmid", row.proxmox_vmid, { type: "number", min: 1, max: 999999999 }) + select("Гипервизор", "parent_id", [["", "Без гипервизора"], ...state.assets.filter((asset) => asset.external_source === "proxmox" && asset.kind === "server").map((asset) => [asset.id, asset.name])], row.parent_id) + select("Критичность", "criticality", [["low", "Низкая"], ["medium", "Средняя"], ["high", "Высокая"], ["critical", "Критическая"]], row.criticality) + `<label class="check-label"><input name="is_production" type="checkbox" ${row.is_production ? "checked" : ""} /> Продуктивный объект</label>` + field("Описание", "description", row.description, { max: 500 });
  }
  editor.innerHTML = `<div class="inline-editor-heading"><div><p class="eyebrow">РЕДАКТИРОВАНИЕ</p><h2>${kind === "site" ? "Площадка" : kind === "segment" ? "Сетевой сегмент" : "Объект"}</h2></div><button type="button" class="row-action" data-editor-cancel>Закрыть</button></div><div class="inline-editor-fields">${fields}</div><div class="inline-editor-actions"><button class="button button-primary" type="submit">Сохранить</button><button type="button" class="button button-secondary" data-editor-cancel>Отмена</button></div>`;
  byId("page-content").insertBefore(editor, document.querySelector(".table-panel"));
  editor.querySelector("input")?.focus();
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
    const result = await api(endpoint, { method: "POST", body: JSON.stringify(transform(data)) });
    form.reset();
    if (form.id === "asset-form") form.elements.kind.dispatchEvent(new Event("change"));
    await loadPageData();
    setMessage(result.warning || "Сохранено.");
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
    parent_id: data.parent_id || null,
    proxmox_vmid: data.proxmox_vmid ? Number(data.proxmox_vmid) : null,
    is_production: event.currentTarget.elements.is_production.checked,
  }));
byId("asset-form")?.elements.kind.addEventListener("change", (event) => {
  const isGuest = ["vm", "container"].includes(event.currentTarget.value);
  document.querySelectorAll("#asset-form .proxmox-guest-field").forEach((label) => label.classList.toggle("hidden", !isGuest));
  byId("asset-form").elements.proxmox_vmid.required = isGuest;
  byId("asset-form").elements.parent_id.required = isGuest;
});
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
    output.textContent = `Готово: узлов ${result.nodes}, ВМ/контейнеров ${result.guests}; добавлено ${result.created}, обновлено ${result.updated}.${result.warning ? ` Предупреждение: ${result.warning}` : ""}`;
  } catch (error) {
    output.textContent = error.message;
  } finally {
    button.disabled = false;
  }
});

document.addEventListener("click", async (event) => {
  const control = event.target.closest("[data-delete], [data-edit], [data-confirm-delete], [data-cancel-delete], [data-editor-cancel]");
  if (!control) return;
  if (control.hasAttribute("data-editor-cancel")) {
    closeEditor();
    return;
  }
  if (control.hasAttribute("data-cancel-delete")) {
    state.pendingDelete = null;
    if (page === "catalog") renderAssets();
    else if (page === "networks") renderSegments();
    else renderSites();
    return;
  }
  const kind = control.dataset.delete || control.dataset.edit || control.dataset.confirmDelete;
  const id = control.dataset.id;
  const base = { asset: "/api/catalog/assets", segment: "/api/catalog/segments", site: "/api/catalog/sites" }[kind];
  if (control.hasAttribute("data-delete")) {
    state.pendingDelete = `${kind}:${id}`;
    if (page === "catalog") renderAssets();
    else if (page === "networks") renderSegments();
    else renderSites();
    return;
  }
  if (control.hasAttribute("data-confirm-delete")) {
    control.disabled = true;
    try {
      await api(`${base}/${encodeURIComponent(id)}`, { method: "DELETE" });
      state.pendingDelete = null;
      await loadPageData();
      setMessage("Запись удалена.");
    } catch (error) {
      control.disabled = false;
      setMessage(error.message);
    }
    return;
  }
  const row = ({ asset: state.assets, segment: state.segments, site: state.sites }[kind]).find((item) => item.id === id);
  if (row) openEditor(kind, row);
});

document.addEventListener("submit", async (event) => {
  const form = event.target.closest("#inline-editor");
  if (!form) return;
  event.preventDefault();
  const kind = form.dataset.kind;
  const id = form.dataset.id;
  const base = { asset: "/api/catalog/assets", segment: "/api/catalog/segments", site: "/api/catalog/sites" }[kind];
  const data = Object.fromEntries(new FormData(form).entries());
  let payload = data;
  if (kind === "site") payload = { ...data, description: data.description || null };
  if (kind === "segment") payload = { ...data, vlan_id: data.vlan_id ? Number(data.vlan_id) : null, site_id: data.site_id || null, purpose: data.purpose || null, gateway: data.gateway || null };
  if (kind === "asset") payload = { ...data, hostname: data.hostname || null, primary_ip: data.primary_ip || null, description: data.description || null, parent_id: data.parent_id || null, proxmox_vmid: data.proxmox_vmid ? Number(data.proxmox_vmid) : null, is_production: form.elements.is_production.checked, criticality: data.criticality };
  const button = form.querySelector("button[type=submit]");
  button.disabled = true;
  try {
    const result = await api(`${base}/${encodeURIComponent(id)}`, { method: "PUT", body: JSON.stringify(payload) });
    closeEditor();
    await loadPageData();
    setMessage(result.warning || "Изменения сохранены.");
  } catch (error) {
    setMessage(error.message);
    button.disabled = false;
  }
});

api("/api/auth/me").then(showApp).catch(() => showLogin());
