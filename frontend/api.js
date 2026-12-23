import { getToken, signIn } from "./auth.js";
import { config } from "./config.js";

export async function api(method, path, body) {
  const response = await fetch(config.apiUrl + path, {
    method,
    headers: {
      Authorization: `Bearer ${getToken()}`,
      ...(body && { "Content-Type": "application/json" }),
    },
    body: body && JSON.stringify(body),
  });
  if (response.status === 401) {
    await signIn();
    return new Promise(() => {}); // The page is leaving for the sign-in screen.
  }
  const result = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(result.error ?? result.message ?? "Something went wrong.");
  return result;
}

// Sends a file straight to S3. It never passes through our Lambda.
export async function uploadDocument(applicationId, docType, file) {
  if (file.size > 5 * 1024 * 1024) throw new Error("Files must be 5 MB or smaller.");
  const slip = await api("POST", `/applications/${applicationId}/documents`, {
    doc_type: docType,
    content_type: file.type,
  });
  const form = new FormData();
  for (const [name, value] of Object.entries(slip.fields)) form.append(name, value);
  form.append("file", file); // S3 requires the file to come last.
  const response = await fetch(slip.url, { method: "POST", body: form });
  if (!response.ok) throw new Error("The upload was refused. Check the file and try again.");
}

export async function downloadDocument(applicationId, docType) {
  const { url } = await api("GET", `/applications/${applicationId}/documents/${docType}`);
  location.assign(url);
}
