import { api, downloadDocument, uploadDocument } from "./api.js";
import { DOCUMENTS, PROGRAMS, badge, el, formatDate, progress, run, showMessage, startPage } from "./ui.js";

const form = document.querySelector("#application-form");
const list = document.querySelector("#applications");
let editingId = null;

function openForm(application) {
  editingId = application?.application_id ?? null;
  form.reset();
  for (const field of ["full_name", "phone", "program", "statement"]) {
    if (application) form.elements[field].value = application[field];
  }
  document.querySelector("#form-title").textContent = editingId ? "Edit your draft" : "New application";
  form.hidden = false;
  list.querySelector(".empty")?.remove();
  form.elements.full_name.focus();
}

function uploadRow(application, docType) {
  const status = el("span", { className: "muted", textContent: "PDF, JPEG or PNG, up to 5 MB" });
  const input = el("input", { type: "file", accept: ".pdf,.jpg,.jpeg,.png" });
  const box = el(
    "label",
    { className: "upload" },
    el("strong", { textContent: DOCUMENTS[docType] }),
    status,
    input,
    el("span", { className: "choose", textContent: "Choose file" }),
  );
  input.onchange = () =>
    run(input, async () => {
      if (!input.files[0]) return;
      status.textContent = "Uploading…";
      try {
        await uploadDocument(application.application_id, docType, input.files[0]);
        status.textContent = `Uploaded: ${input.files[0].name}`;
        box.classList.add("uploaded");
      } catch (error) {
        status.textContent = "Not uploaded";
        box.classList.remove("uploaded");
        input.value = "";
        throw error;
      }
    });
  return box;
}

function draftActions(application) {
  const submit = el("button", { textContent: "Submit application" });
  submit.onclick = () =>
    run(submit, async () => {
      await api("POST", `/applications/${application.application_id}/submit`);
      await refresh();
      showMessage("Submitted. We will email you when there is news.");
    });
  const edit = el("button", { className: "secondary", textContent: "Edit answers" });
  edit.onclick = () => openForm(application);
  return el(
    "div",
    {},
    el("div", { className: "uploads" }, ...Object.keys(DOCUMENTS).map((docType) => uploadRow(application, docType))),
    el("div", { className: "actions" }, submit, edit),
  );
}

function documentLinks(application) {
  const buttons = Object.keys(application.documents).map((docType) => {
    const button = el("button", { className: "link", textContent: `Download ${DOCUMENTS[docType]}` });
    button.onclick = () => run(button, () => downloadDocument(application.application_id, docType));
    return button;
  });
  return el("div", { className: "actions" }, ...buttons);
}

function card(application) {
  return el(
    "article",
    { className: "card" },
    el("header", {}, el("h3", { textContent: PROGRAMS[application.program] }), badge(application.status)),
    el("p", { className: "muted", textContent: `Started ${formatDate(application.created_at)}` }),
    progress(application.status),
    application.note
      ? el("div", { className: "note" }, el("strong", { textContent: "Note from admissions" }), el("p", { textContent: application.note }))
      : null,
    application.status === "DRAFT" ? draftActions(application) : documentLinks(application),
  );
}

function emptyState() {
  const start = el("button", { textContent: "Start your application", onclick: () => openForm() });
  return el(
    "div",
    { className: "empty" },
    el("h2", { textContent: "No applications yet" }),
    el("p", { className: "muted", textContent: "Have your transcript and photo ID ready. You can save a draft and finish later." }),
    start,
  );
}

async function refresh() {
  const { items } = await api("GET", "/applications");
  document.querySelector("#new-application").hidden = items.length === 0;
  list.replaceChildren(...(items.length ? items.map(card) : [emptyState()]));
}

form.onsubmit = (event) => {
  event.preventDefault();
  run(form.querySelector("[type=submit]"), async () => {
    const answers = Object.fromEntries(new FormData(form));
    if (editingId) await api("PUT", `/applications/${editingId}`, answers);
    else await api("POST", "/applications", answers);
    form.hidden = true;
    await refresh();
    showMessage("Draft saved. Upload your documents, then submit.");
  });
};
document.querySelector("#cancel").onclick = () =>
  run(null, async () => {
    form.hidden = true;
    await refresh();
  });
document.querySelector("#new-application").onclick = () => openForm();

startPage(async (user) => {
  document.querySelector("#staff-link").hidden = !user.isAdmin;
  await refresh();
});
