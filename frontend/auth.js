// Sign-in using Cognito's hosted page (OAuth 2.0 authorization code with PKCE).
import { config } from "./config.js";

const redirectUri = `${location.origin}/`;

function base64Url(bytes) {
  return btoa(String.fromCharCode(...bytes)).replaceAll("+", "-").replaceAll("/", "_").replaceAll("=", "");
}

function randomText() {
  return base64Url(crypto.getRandomValues(new Uint8Array(32)));
}

function readClaims(token) {
  // Only used to show the right screen. The API makes the real decision,
  // because anyone can edit what runs in their own browser.
  const payload = token.split(".")[1].replaceAll("-", "+").replaceAll("_", "/");
  const bytes = Uint8Array.from(atob(payload), (c) => c.charCodeAt(0));
  return JSON.parse(new TextDecoder().decode(bytes));
}

export function getToken() {
  const token = sessionStorage.getItem("token");
  if (!token) return null;
  if (readClaims(token).exp * 1000 < Date.now()) {
    sessionStorage.removeItem("token");
    return null;
  }
  return token;
}

export function getUser() {
  const token = getToken();
  if (!token) return null;
  const claims = readClaims(token);
  return { email: claims.email, isAdmin: (claims["cognito:groups"] ?? []).includes("admins") };
}

export async function signIn() {
  sessionStorage.setItem("returnTo", location.pathname);
  if (config.local) {
    location.assign("/local-login.html");
    return;
  }

  // PKCE: send a fingerprint of a secret now, and prove we hold the secret later.
  // A stolen login code is useless without it.
  const verifier = randomText();
  const state = randomText();
  sessionStorage.setItem("pkceVerifier", verifier);
  sessionStorage.setItem("loginState", state);
  const hash = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(verifier));

  const query = new URLSearchParams({
    response_type: "code",
    client_id: config.clientId,
    redirect_uri: redirectUri,
    scope: "openid email",
    state,
    code_challenge: base64Url(new Uint8Array(hash)),
    code_challenge_method: "S256",
  });
  location.assign(`${config.loginUrl}/oauth2/authorize?${query}`);
}

// Runs when Cognito sends the visitor back with ?code=... in the address.
// Returns true if the page is about to change.
export async function finishSignIn() {
  const query = new URLSearchParams(location.search);
  const code = query.get("code");
  if (!code) return false;

  const verifier = sessionStorage.getItem("pkceVerifier");
  const expectedState = sessionStorage.getItem("loginState");
  sessionStorage.removeItem("pkceVerifier");
  sessionStorage.removeItem("loginState");
  history.replaceState(null, "", location.pathname);
  if (!expectedState || query.get("state") !== expectedState) {
    throw new Error("Sign-in could not be verified. Please try again.");
  }

  const response = await fetch(`${config.loginUrl}/oauth2/token`, {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({
      grant_type: "authorization_code",
      client_id: config.clientId,
      redirect_uri: redirectUri,
      code,
      code_verifier: verifier,
    }),
  });
  if (!response.ok) throw new Error("Sign-in failed. Please try again.");
  sessionStorage.setItem("token", (await response.json()).id_token);
  return returnToPage();
}

export function returnToPage() {
  const page = sessionStorage.getItem("returnTo");
  sessionStorage.removeItem("returnTo");
  if (!page || page === location.pathname) return false;
  location.replace(page);
  return true;
}

export function signOut() {
  sessionStorage.clear();
  if (config.local) {
    location.assign("/");
    return;
  }
  const query = new URLSearchParams({ client_id: config.clientId, logout_uri: redirectUri });
  location.assign(`${config.loginUrl}/logout?${query}`);
}
