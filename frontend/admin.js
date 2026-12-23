import { api, downloadDocument } from "./api.js";
import { DOCUMENTS, PROGRAMS, STATUSES, badge, el, formatDate, run, showMessage, startPage } from "./ui.js";

const list = document.querySelector("#applications");
const tabs = document.querySelector("#status-tabs");
const more = document.querySelector("#load-more");
const NEXT_STEPS = {
  SUBMITTED: { UNDER_REVIEW: "Start review" },
  UNDER_REVIEW: { ACCEPTED: "Accept", REJECTED: "Decline" },
};
let currentStatus = "SUBMITTED";
let nextCursor = null;

function card(application) {
  const id = application.application_id;
  const note = el("textarea", { rows: 2, maxLength: 500, placeholder: "Optional note to the applicant" });
  note.setAttribute("aria-label", "Note to the applicant");
  const steps = Object.entries(NEXT_STEPS[application.status] ?? {}).map(([status, label]) => {
    const button = el("button", { textContent: label, className: status === "REJECTED" ? "secondary" : "" });
    button.onclick = () =>
      run(button, async () => {
        await api("POST", `/admin/applications/${id}/status`, { status, note: note.value });
        await load();
        showMessage(`${application.full_name} moved to ${STATUSES[status]}.`);
      });
    return button;
  });
  const documents = Object.keys(application.documents).map((docType) => {
    const button = el("button", { className: "link", textContent: `Download ${DOCUMENTS[docType]}` });
    button.onclick = () => run(button, () => downloadDocument(id, docType));
    return button;
  });
  return el(
    "article",
    { className: "card" },
    el("header", {}, el("h3", { textContent: application.full_name }), badge(application.status)),
    el("p", {
      className: "muted",
      textContent: `${PROGRAMS[application.program]} · Submitted ${formatDate(application.submitted_at)}`,
    }),
    el("p", { className: "contact", textContent: `${application.email} · ${application.phone}` }),
    el("p", { className: "statement", textContent: application.statement }),
    el("div", { className: "actions" }, ...documents),
    steps.length ? note : null,
    steps.length ? el("div", { className: "actions" }, ...steps) : null,
  );
}

async function load(cursor = null) {
  const status = currentStatus;
  const query = new URLSearchParams({ status, ...(cursor && { cursor }) });
  const { items, next_cursor } = await api("GET", `/admin/applications?${query}`);
  if (status !== currentStatus) return; // Another tab was clicked while this one loaded.
  if (!cursor) list.replaceChildren();
  list.append(...items.map(card));
  if (!list.children.length) {
    const text = `No applications with the status "${STATUSES[status]}".`;
    list.append(el("div", { className: "empty" }, el("p", { className: "muted", textContent: text })));
  }
  nextCursor = next_cursor;
  more.hidden = !nextCursor;
}

function showStatus(status) {
  currentStatus = status;
  for (const tab of tabs.children) tab.setAttribute("aria-pressed", tab.value === status);
  return load();
}

for (const [value, label] of Object.entries(STATUSES)) {
  if (value === "DRAFT") continue;
  const tab = el("button", { value, textContent: label });
  tab.onclick = () => run(tab, () => showStatus(value));
  tabs.append(tab);
}
more.onclick = () => run(more, () => load(nextCursor));

startPage(async (user) => {
  if (!user.isAdmin) throw new Error("This page is for admissions staff only.");
  document.querySelector("#staff-tools").hidden = false;
  await showStatus(currentStatus);
});
