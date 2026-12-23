// Shared helpers for both pages.
import { finishSignIn, getUser, signIn, signOut } from "./auth.js";

export const PROGRAMS = {
  "computer-science": "Computer Science",
  "data-science": "Data Science",
  business: "Business",
  engineering: "Engineering",
};
export const DOCUMENTS = { transcript: "Transcript", "photo-id": "Photo ID" };
export const STATUSES = {
  DRAFT: "Draft",
  SUBMITTED: "Submitted",
  UNDER_REVIEW: "Under review",
  ACCEPTED: "Accepted",
  REJECTED: "Not accepted",
};

// Builds an element. Text is always added as text, never as HTML, so an applicant
// cannot sneak a script into a page that staff will open.
export function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children.filter((child) => child !== null));
  return node;
}

export function badge(status) {
  return el("span", { className: `badge ${status.toLowerCase()}`, textContent: STATUSES[status] });
}

// The line of steps on each card: done, current, or still to come.
export function progress(status) {
  const decided = status === "ACCEPTED" || status === "REJECTED";
  const steps = ["Draft", "Submitted", "Under review", decided ? STATUSES[status] : "Decision"];
  const current = decided ? 3 : ["DRAFT", "SUBMITTED", "UNDER_REVIEW"].indexOf(status);
  const items = steps.map((label, index) => {
    const done = index < current || status === "ACCEPTED";
    const item = el("li", { className: done ? "done" : "", textContent: label });
    if (index === current) item.setAttribute("aria-current", "step");
    return item;
  });
  return el("ol", { className: `progress ${status.toLowerCase()}` }, ...items);
}

export function formatDate(iso) {
  return new Date(iso).toLocaleDateString(undefined, { dateStyle: "medium" });
}

export function showMessage(text, isError = false) {
  const box = document.querySelector("#message");
  box.textContent = text;
  box.className = isError ? "message error" : "message";
  box.hidden = !text;
}

// Runs an action with its button disabled, and shows any error to the visitor.
export async function run(button, action) {
  showMessage("");
  if (button) button.disabled = true;
  try {
    await action();
  } catch (error) {
    showMessage(error.message, true);
  } finally {
    if (button) button.disabled = false;
  }
}

// Shows the page if signed in, or a sign-in prompt if not.
export async function startPage(showPage) {
  await run(null, async () => {
    if (await finishSignIn()) return;
    const user = getUser();
    document.querySelector("#signed-out").hidden = Boolean(user);
    document.querySelector("#signed-in").hidden = !user;
    document.querySelector("#sign-in").onclick = signIn;
    if (!user) return;
    document.querySelector("#account").replaceChildren(
      el("span", { textContent: user.email }),
      el("button", { className: "link", textContent: "Sign out", onclick: signOut }),
    );
    await showPage(user);
  });
}
