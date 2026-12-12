"use strict";

const STATUS = {new: "Новая", in_progress: "В работе", done: "Выполнена", cancelled: "Отменена"};
const PRIORITY = {low: "Низкий", medium: "Средний", high: "Высокий"};
const $ = (id) => document.getElementById(id);
let editId = null;
let tickets = [];
let noticeTimer = null;

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, char => ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[char]));
}

function message(text, isError = false) {
  const el = $("notice");
  el.textContent = text;
  el.classList.toggle("error", isError);
  el.hidden = false;
  if (noticeTimer) clearTimeout(noticeTimer);
  noticeTimer = setTimeout(() => { el.hidden = true; }, isError ? 9000 : 5000);
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: {"Content-Type": "application/json", ...(options.headers || {})},
  });
  let body;
  try { body = await response.json(); }
  catch (_) { throw new Error("Ответ сервера не является JSON"); }
  if (!response.ok) throw new Error(body.error || `Ошибка HTTP ${response.status}`);
  return body;
}

function fmtDate(value) {
  try { return new Date(value).toLocaleString("ru-RU", {dateStyle:"short", timeStyle:"short"}); }
  catch (_) { return value; }
}

async function loadReport() {
  const report = await api("/api/report");
  $("s-total").textContent = report.total;
  $("s-new").textContent = report.by_status.new;
  $("s-progress").textContent = report.by_status.in_progress;
  $("s-done").textContent = report.by_status.done;
  $("s-cancelled").textContent = report.by_status.cancelled;
}

function ticketHtml(t) {
  const options = Object.entries(STATUS).map(([key, name]) =>
    `<option value="${key}" ${key === t.status ? "selected" : ""}>${name}</option>`).join("");
  return `<article class="ticket" data-id="${t.id}">
    <div class="ticket-top"><h3 class="ticket-title"><span class="ticket-id">#${t.id}</span>${escapeHtml(t.title)}</h3>
      <div class="badges"><span class="pill pill-status-${escapeHtml(t.status)}">${STATUS[t.status] || escapeHtml(t.status)}</span><span class="pill pill-priority-${escapeHtml(t.priority)}">${PRIORITY[t.priority] || escapeHtml(t.priority)}</span></div></div>
    <div class="ticket-desc">${escapeHtml(t.description || "Описание не задано")}</div>
    <div class="ticket-meta">Создана ${fmtDate(t.created_at)} · Изменена ${fmtDate(t.updated_at)}</div>
    <div class="ticket-actions">
      <select aria-label="Новый статус заявки №${t.id}" class="status-select">${options}</select>
      <button class="btn btn-small btn-quiet" data-action="status">Сменить статус</button>
      <button class="btn btn-small btn-quiet" data-action="edit">Изменить</button>
      <button class="btn btn-small btn-quiet" data-action="history">История</button>
      <button class="btn btn-small btn-danger" data-action="delete">Удалить</button>
    </div><div class="history" hidden></div>
  </article>`;
}

async function loadTickets() {
  const params = new URLSearchParams();
  for (const [param, id] of [["query","filter-query"],["status","filter-status"],["priority","filter-priority"]]) {
    const value = $(id).value.trim();
    if (value) params.set(param, value);
  }
  const body = await api(`/api/tickets?${params.toString()}`);
  tickets = body.tickets;
  $("visible-count").textContent = tickets.length;
  $("ticket-list").innerHTML = tickets.length ? tickets.map(ticketHtml).join("") :
    '<div class="empty">Заявки не найдены.<br>Измените фильтры или создайте новую заявку.</div>';
}

async function refresh() {
  try { await Promise.all([loadTickets(), loadReport()]); }
  catch (error) { message(error.message, true); }
}

function resetForm() {
  editId = null;
  $("ticket-form").reset();
  $("form-heading").textContent = "Новая заявка";
  $("save-btn").textContent = "Создать заявку";
  $("cancel-edit").hidden = true;
}

$("ticket-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const payload = {title: $("title").value, description: $("description").value, priority: $("priority").value};
  try {
    if (editId !== null) {
      await api(`/api/tickets/${editId}`, {method:"PATCH", body:JSON.stringify(payload)});
      message(`Заявка №${editId} изменена`);
    } else {
      const result = await api("/api/tickets", {method:"POST", body:JSON.stringify(payload)});
      message(`Заявка №${result.ticket.id} создана`);
    }
    resetForm();
    await refresh();
  } catch (error) { message(error.message, true); }
});

$("cancel-edit").addEventListener("click", resetForm);
$("refresh-btn").addEventListener("click", refresh);

let searchTimer = null;
$("filter-query").addEventListener("input", () => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(() => loadTickets().catch(e => message(e.message, true)), 250);
});
for (const id of ["filter-status","filter-priority"]) {
  $(id).addEventListener("change", () => loadTickets().catch(e => message(e.message, true)));
}

$("ticket-list").addEventListener("click", async (event) => {
  const button = event.target.closest("button[data-action]");
  if (!button) return;
  const item = button.closest("article[data-id]");
  const id = Number(item.dataset.id);
  const ticket = tickets.find(ticket => ticket.id === id);
  if (!ticket) return;
  const action = button.dataset.action;
  try {
    if (action === "edit") {
      editId = id;
      $("title").value = ticket.title;
      $("description").value = ticket.description;
      $("priority").value = ticket.priority;
      $("form-heading").textContent = `Изменение заявки №${id}`;
      $("save-btn").textContent = "Сохранить изменения";
      $("cancel-edit").hidden = false;
      $("title").focus();
      window.scrollTo({top: 0, behavior: "smooth"});
    } else if (action === "status") {
      const newStatus = item.querySelector(".status-select").value;
      await api(`/api/tickets/${id}/status`, {method:"PATCH", body:JSON.stringify({status:newStatus})});
      message(`Статус заявки №${id} обновлён`);
      await refresh();
    } else if (action === "delete") {
      if (!confirm(`Удалить заявку №${id}? Действие необратимо.`)) return;
      await api(`/api/tickets/${id}`, {method:"DELETE"});
      if (editId === id) resetForm();
      message(`Заявка №${id} удалена`);
      await refresh();
    } else if (action === "history") {
      const block = item.querySelector(".history");
      if (!block.hidden) { block.hidden = true; return; }
      const result = await api(`/api/tickets/${id}/history`);
      block.innerHTML = result.history.length ? result.history.map(entry =>
        `<div class="history-line">${fmtDate(entry.changed_at)} · ${STATUS[entry.previous_status] || escapeHtml(entry.previous_status)} → ${STATUS[entry.new_status] || escapeHtml(entry.new_status)}</div>`).join("") :
        "История переходов пока пуста";
      block.hidden = false;
    }
  } catch (error) { message(error.message, true); }
});

api("/api/meta").then(meta => { $("version").textContent = meta.version; }).catch(() => {});
refresh();
