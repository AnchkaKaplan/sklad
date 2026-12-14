"use strict";

const byId = (id) => document.getElementById(id);
const loginForm = byId("login-form");
const editor = byId("operation-dialog");
const form = byId("operation-form");
const actionDialog = byId("action-dialog");
const actionForm = byId("action-form");
const selectOrg = byId("organization");
const kinds = {
    receipt: "Приёмка", shipment: "Отгрузка", transfer: "Перемещение",
    write_off: "Списание", return: "Возврат от покупателя", adjustment: "Корректировка", reversal: "Сторно",
};
const statuses = { draft: "Черновик", posted: "Проведена", reversed: "Сторнирована", cancelled: "Отменена" };
let tokens, refreshRequest, currentTab = "operations", scope = 0;
let warehouses = [], variants = [], counterparties = [], operations = [];
let balancePage = 1, editingId = null, pendingAction = null;
const locations = new Map();
const items = (data) => data?.results ?? data ?? [];
const orgPath = () => `/api/organizations/${selectOrg.value}/`;

function message(element, error, success = false) {
    element.textContent = error?.message ?? error ?? "";
    element.hidden = !element.textContent;
    element.classList.toggle("success", success);
}

function explain(error) {
    if (typeof error === "string") return error;
    if (Array.isArray(error)) return error.map(explain).join(" ");
    if (error && typeof error === "object") {
        return Object.entries(error).map(([field, value]) => field === "detail" ? explain(value) : `${field}: ${explain(value)}`).join(" ");
    }
    return "Не удалось выполнить запрос.";
}

async function api(url, method = "GET", data, retry = true) {
    const activeTokens = tokens;
    const publicRequest = ["/api/auth/login/", "/api/auth/refresh/", "/api/auth/logout/"].includes(url);
    const response = await fetch(url, {
        method,
        headers: {
            Accept: "application/json",
            ...(data === undefined ? {} : { "Content-Type": "application/json" }),
            ...(!publicRequest && tokens ? { Authorization: `Bearer ${tokens.access}` } : {}),
        },
        body: data === undefined ? undefined : JSON.stringify(data),
    });
    if (response.status === 401 && !publicRequest && retry && tokens?.refresh) {
        if (tokens === activeTokens) {
            refreshRequest ??= api("/api/auth/refresh/", "POST", { refresh: tokens.refresh }, false)
                .then((pair) => { if (tokens === activeTokens) tokens = pair; })
                .catch(() => {
                    if (tokens === activeTokens) showLogin("Сеанс истёк. Войди снова.");
                    throw new Error("Сеанс истёк.");
                })
                .finally(() => { refreshRequest = null; });
            await refreshRequest;
        }
        return api(url, method, data, false);
    }
    const payload = response.status === 204 ? null : await response.json().catch(() => null);
    if (!response.ok) throw new Error(payload ? explain(payload) : `Ошибка HTTP ${response.status}.`);
    return payload;
}

function options(element, values, placeholder, label = (item) => item.name, selected = "") {
    const list = values.map((value) => new Option(label(value), value.id));
    if (placeholder !== null) list.unshift(new Option(placeholder, ""));
    element.replaceChildren(...list);
    if (selected !== "") element.value = String(selected);
}

function showLogin(text) {
    ++scope;
    tokens = null;
    if (editor.open) editor.close();
    if (actionDialog.open) actionDialog.close();
    byId("workspace").hidden = true;
    byId("login-screen").hidden = false;
    message(byId("login-notice"), text);
}

loginForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const submit = event.submitter;
    submit.disabled = true;
    message(byId("login-notice"), "");
    try {
        const credentials = Object.fromEntries(new FormData(loginForm));
        tokens = await api("/api/auth/login/", "POST", credentials);
        const organizations = items(await api("/api/organizations/"));
        byId("username").textContent = credentials.username;
        loginForm.reset();
        options(selectOrg, organizations, organizations.length ? null : "Нет доступных организаций");
        byId("login-screen").hidden = true;
        byId("workspace").hidden = false;
        await loadOrganization();
    } catch (error) {
        showLogin(error);
    } finally {
        submit.disabled = false;
    }
});

byId("logout").addEventListener("click", async () => {
    const refresh = tokens?.refresh;
    showLogin("");
    if (refresh) await api("/api/auth/logout/", "POST", { refresh }).catch(() => {});
});

async function loadOrganization() {
    const requestScope = ++scope;
    operations = [];
    warehouses = [];
    variants = [];
    counterparties = [];
    locations.clear();
    balancePage = 1;
    byId("new-operation").disabled = true;
    byId("balances-body").replaceChildren();
    renderOperations();
    message(byId("notice"), selectOrg.value ? "" : "Нет доступных организаций.");
    if (!selectOrg.value) return;
    const root = orgPath();
    const result = await Promise.allSettled(["warehouses/", "product-variants/", "counterparties/"].map((path) => api(root + path)));
    if (requestScope !== scope) return;
    [warehouses, variants, counterparties] = result.map(({ value }) => items(value));
    options(byId("balance-warehouse"), warehouses, "Все доступные склады");
    byId("variants-list").replaceChildren(...variants.map((variant) => new Option(`${variant.article} · ${variant.name}`, variant.id)));
    byId("new-operation").disabled = !warehouses.some((warehouse) => warehouse.is_active);
    await loadTab();
}

selectOrg.addEventListener("change", loadOrganization);

function addCell(row, value) {
    row.insertCell().textContent = value ?? "—";
}

function emptyTable(body, columns, text) {
    const cell = body.insertRow().insertCell();
    cell.colSpan = columns;
    cell.className = "empty";
    cell.textContent = text;
}

function labelFor(collection, id) {
    return id == null ? "—" : collection.find((entry) => entry.id === id)?.name ?? `#${id}`;
}

function rowButton(cell, title, handle) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = title;
    button.addEventListener("click", handle);
    cell.append(button);
}

function renderOperations() {
    const body = byId("operations-body");
    const query = byId("operation-search").value.trim().toLowerCase();
    const status = byId("operation-status").value;
    const filtered = operations.filter((operation) => operation.number.toLowerCase().includes(query) && (!status || operation.status === status));
    body.replaceChildren();
    for (const operation of filtered) {
        const row = body.insertRow();
        addCell(row, operation.number);
        addCell(row, kinds[operation.kind]);
        addCell(row, operation.operation_date);
        addCell(row, [operation.source_warehouse, operation.destination_warehouse].filter(Boolean).map((id) => labelFor(warehouses, id)).join(" → "));
        const badge = document.createElement("span");
        badge.className = `badge ${operation.status}`;
        badge.textContent = statuses[operation.status];
        row.insertCell().append(badge);
        const actions = row.insertCell();
        actions.className = "row-actions";
        if (operation.status === "draft") {
            rowButton(actions, "Изменить", () => openEditor(operation));
            rowButton(actions, "Провести", () => confirmAction(operation, "post"));
            rowButton(actions, "Отменить", () => confirmAction(operation, "cancel"));
        } else if (operation.status === "posted" && !operation.reversal_of) {
            rowButton(actions, "Сторнировать", () => confirmAction(operation, "reverse"));
        }
    }
    if (!filtered.length) emptyTable(body, 6, "Операций нет");
    byId("operations-count").textContent = `Документов: ${filtered.length}`;
}

async function loadTab() {
    if (!selectOrg.value) return;
    const requestScope = scope;
    const tab = currentTab;
    message(byId("notice"), "");
    try {
        if (tab === "operations") {
            const result = await api(orgPath() + "stock-operations/");
            if (requestScope !== scope) return;
            operations = items(result);
            renderOperations();
        } else {
            const params = new URLSearchParams({ page: balancePage });
            if (byId("balance-warehouse").value) params.set("warehouse", byId("balance-warehouse").value);
            if (byId("balance-variant").value) params.set("variant", byId("balance-variant").value);
            const result = await api(orgPath() + `stock/balances/?${params}`);
            if (requestScope !== scope) return;
            const body = byId("balances-body");
            body.replaceChildren();
            for (const balance of items(result)) {
                const row = body.insertRow();
                const variant = variants.find((entry) => entry.id === balance.variant);
                for (const value of [
                    variant ? `${variant.article} · ${variant.name}` : `#${balance.variant}`,
                    labelFor(warehouses, balance.warehouse), balance.location, balance.batch,
                    balance.quantity, balance.reserved_quantity, balance.available_quantity,
                ]) addCell(row, value);
            }
            if (!result.count) emptyTable(body, 7, "Остатков по выбранным условиям нет");
            byId("balance-count").textContent = `Строк: ${result.count} · Страница ${balancePage}`;
            byId("prev-page").disabled = !result.previous;
            byId("next-page").disabled = !result.next;
        }
    } catch (error) {
        if (requestScope === scope && tab === currentTab) message(byId("notice"), error);
    }
}

document.querySelectorAll("[data-tab]").forEach((button) => button.addEventListener("click", () => {
    currentTab = button.dataset.tab;
    document.querySelectorAll("[data-tab]").forEach((entry) => {
        entry.classList.toggle("active", entry === button);
        entry.setAttribute("aria-current", entry === button ? "page" : "false");
        byId(entry.dataset.tab).hidden = entry !== button;
    });
    loadTab();
}));
byId("operation-search").addEventListener("input", renderOperations);
byId("operation-status").addEventListener("change", renderOperations);
byId("refresh-operations").addEventListener("click", loadTab);
byId("refresh-balances").addEventListener("click", () => { balancePage = 1; loadTab(); });
byId("balance-warehouse").addEventListener("change", () => { balancePage = 1; loadTab(); });
byId("prev-page").addEventListener("click", () => { balancePage--; loadTab(); });
byId("next-page").addEventListener("click", () => { balancePage++; loadTab(); });

function direction() {
    const kind = form.elements.kind.value;
    const outgoing = ["shipment", "transfer", "write_off"].includes(kind) || (kind === "adjustment" && form.elements.direction.value === "out");
    const incoming = ["receipt", "return", "transfer"].includes(kind) || (kind === "adjustment" && !outgoing);
    return { kind, outgoing, incoming };
}

function updateEditor() {
    const { kind, outgoing, incoming } = direction();
    byId("adjustment-direction").hidden = kind !== "adjustment";
    byId("source-field").hidden = !outgoing;
    byId("destination-field").hidden = !incoming;
    form.elements.source_warehouse.required = outgoing;
    form.elements.destination_warehouse.required = incoming;
    form.elements.counterparty.required = kind === "return";
    form.elements.comment.required = kind === "adjustment";
    for (const row of byId("lines").children) updateLineLocations(row);
}

async function lookupLocations(warehouseId) {
    if (!warehouseId) return [];
    const url = orgPath() + `warehouses/${warehouseId}/locations/`;
    if (!locations.has(url)) locations.set(url, api(url).then(items).catch(() => []));
    const result = await locations.get(url);
    return result.filter((location) => location.is_active);
}

async function updateLineLocations(row) {
    const { kind, outgoing } = direction();
    const source = form.elements.source_warehouse.value;
    const destination = form.elements.destination_warehouse.value;
    const filter = row.querySelector("[data-location]");
    const target = row.querySelector("[data-destination]");
    const revision = String(Number(row.dataset.revision || 0) + 1);
    row.dataset.revision = revision;
    target.closest("label").hidden = kind !== "transfer";
    const [available, targets] = await Promise.all([
        lookupLocations(outgoing ? source : destination), lookupLocations(kind === "transfer" ? destination : ""),
    ]);
    if (row.dataset.revision !== revision || !row.isConnected) return;
    options(filter, available, "Без ячейки", (location) => location.code, filter.value || row.dataset.location || "");
    options(target, targets, "Без ячейки", (location) => location.code, target.value || row.dataset.destination || "");
    delete row.dataset.location;
    delete row.dataset.destination;
}

function addLine(line = {}) {
    const row = document.createElement("div");
    row.className = "line-row";
    row.innerHTML = '<label>Вариант<input data-variant type="number" min="1" list="variants-list" required></label><label>Количество<input data-quantity type="number" min="0.001" step="0.001" required></label><label>Партия<input data-batch type="number" min="1" placeholder="ID партии"></label><label>Ячейка<select data-location></select></label><label>Ячейка назначения<select data-destination></select></label><button data-remove type="button" aria-label="Удалить строку">×</button>';
    row.querySelector("[data-variant]").value = line.variant ?? "";
    row.querySelector("[data-quantity]").value = line.quantity ?? "";
    row.querySelector("[data-batch]").value = line.batch ?? "";
    row.dataset.location = line.location ?? "";
    row.dataset.destination = line.destination_location ?? "";
    row.querySelector("[data-remove]").addEventListener("click", () => row.remove());
    byId("lines").append(row);
}

function openEditor(operation) {
    if (!selectOrg.value) return;
    editingId = operation?.id ?? null;
    form.reset();
    const today = new Date();
    const date = new Date(today.getTime() - today.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
    const fields = form.elements;
    fields.number.value = operation?.number ?? "";
    fields.kind.value = operation?.kind ?? "receipt";
    fields.direction.value = operation?.source_warehouse ? "out" : "in";
    fields.operation_date.value = operation?.operation_date ?? date;
    fields.comment.value = operation?.comment ?? "";
    const available = warehouses.filter((warehouse) => warehouse.is_active);
    options(fields.source_warehouse, available, "Выбери склад", undefined, operation?.source_warehouse ?? "");
    options(fields.destination_warehouse, available, "Выбери склад", undefined, operation?.destination_warehouse ?? "");
    options(fields.counterparty, counterparties, "Без контрагента", undefined, operation?.counterparty ?? "");
    byId("editor-title").textContent = editingId ? `Операция ${operation.number}` : "Новая операция";
    byId("lines").replaceChildren();
    (operation?.lines.length ? operation.lines : [{}]).forEach(addLine);
    message(byId("editor-notice"), "");
    updateEditor();
    editor.showModal();
}

byId("new-operation").addEventListener("click", () => openEditor());
for (const field of ["kind", "direction", "source_warehouse", "destination_warehouse"]) form.elements[field].addEventListener("change", updateEditor);
byId("add-line").addEventListener("click", () => { addLine(); updateEditor(); });
for (const id of ["close-editor", "discard-editor"]) byId(id).addEventListener("click", () => editor.close());

form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const { kind, outgoing, incoming } = direction();
    const fields = form.elements;
    const value = (row, selector) => row.querySelector(selector).value;
    const data = {
        kind, number: fields.number.value, operation_date: fields.operation_date.value,
        comment: fields.comment.value, counterparty: Number(fields.counterparty.value) || null,
        source_warehouse: outgoing ? Number(fields.source_warehouse.value) : null,
        destination_warehouse: incoming ? Number(fields.destination_warehouse.value) : null,
        lines: Array.from(byId("lines").children, (row) => ({
            variant: Number(value(row, "[data-variant]")),
            quantity: value(row, "[data-quantity]"),
            batch: Number(value(row, "[data-batch]")) || null,
            location: Number(value(row, "[data-location]")) || null,
            destination_location: kind === "transfer" ? Number(value(row, "[data-destination]")) || null : null,
        })),
    };
    event.submitter.disabled = true;
    try {
        await api(orgPath() + `stock-operations/${editingId ? `${editingId}/` : ""}`, editingId ? "PATCH" : "POST", data);
        editor.close();
        await loadTab();
        message(byId("notice"), "Черновик сохранён.", true);
    } catch (error) {
        message(byId("editor-notice"), error);
    } finally {
        event.submitter.disabled = false;
    }
});

function confirmAction(operation, action) {
    const descriptions = {
        post: ["Провести операцию", "Остатки и журнал движений обновятся."],
        cancel: ["Отменить черновик", "После отмены черновик нельзя будет провести."],
        reverse: ["Сторнировать операцию", "Система создаст отдельный документ с обратными движениями."],
    };
    pendingAction = { operation, action };
    byId("action-title").textContent = `${descriptions[action][0]} ${operation.number}`;
    byId("action-description").textContent = descriptions[action][1];
    byId("reverse-number-field").hidden = action !== "reverse";
    actionForm.elements.number.required = action === "reverse";
    actionForm.elements.number.value = action === "reverse" ? `REV-${operation.id}` : "";
    message(byId("action-notice"), "");
    actionDialog.showModal();
}

byId("close-action").addEventListener("click", () => actionDialog.close());
actionForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const { operation, action } = pendingAction;
    event.submitter.disabled = true;
    try {
        await api(orgPath() + `stock-operations/${operation.id}/${action}/`, "POST",
            action === "reverse" ? { number: actionForm.elements.number.value } : {});
        actionDialog.close();
        await loadTab();
        message(byId("notice"), "Статус операции обновлён.", true);
    } catch (error) {
        message(byId("action-notice"), error);
    } finally {
        event.submitter.disabled = false;
    }
});
