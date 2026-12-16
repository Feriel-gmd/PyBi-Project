import { getSupabase } from "./supabase-client.js";

export const PROJECT_HUB_PATH = "/";

export function redirectToProjectHub() {
  window.location.replace(PROJECT_HUB_PATH);
}

export function redirectToSampleProjects() {
  window.location.replace("/?view=samples");
}

export async function initializeDemoProjects(session) {
  if (!session?.access_token) {
    throw new Error("Sign in before creating your personal sample projects.");
  }
  const response = await fetch("/api/demo-projects/initialize", {
    method: "POST",
    headers: { Authorization: `Bearer ${session.access_token}` },
  });
  let data = {};
  try {
    data = await response.json();
  } catch {
    // The status check below reports non-JSON responses.
  }
  if (!response.ok) {
    throw new Error(data.detail || `Could not create sample projects (${response.status}).`);
  }
  return data;
}

export async function signUp({ name, email, password }) {
  const supabase = await getSupabase();
  const { data, error } = await supabase.auth.signUp({
    email: String(email || "").trim(),
    password,
    options: {
      data: { display_name: String(name || "").trim() },
      emailRedirectTo: `${window.location.origin}/auth/callback`,
    },
  });
  if (error) throw error;
  return data;
}

export async function signIn({ email, password }) {
  const supabase = await getSupabase();
  const { data, error } = await supabase.auth.signInWithPassword({
    email: String(email || "").trim(),
    password,
  });
  if (error) throw error;
  return data;
}

export async function resendSignUpEmail(email) {
  const cleanEmail = String(email || "").trim();
  if (!cleanEmail) throw new Error("Enter your email address first.");
  const supabase = await getSupabase();
  const { error } = await supabase.auth.resend({
    type: "signup",
    email: cleanEmail,
    options: {
      emailRedirectTo: `${window.location.origin}/auth/callback`,
    },
  });
  if (error) throw error;
}

export async function signOut() {
  const supabase = await getSupabase();
  const { error } = await supabase.auth.signOut({ scope: "local" });
  localStorage.removeItem("pybi.project");
  localStorage.removeItem("pybi.dataset");
  sessionStorage.removeItem("pybi.dashboardChartEdit");
  if (error) throw error;
}

export async function sendPasswordReset(email) {
  const supabase = await getSupabase();
  const { error } = await supabase.auth.resetPasswordForEmail(String(email || "").trim(), {
    redirectTo: `${window.location.origin}/reset-password`,
  });
  if (error) throw error;
}

export async function updatePassword(password) {
  const supabase = await getSupabase();
  const { data, error } = await supabase.auth.updateUser({ password });
  if (error) throw error;
  return data;
}

export async function getSession() {
  const supabase = await getSupabase();
  const { data, error } = await supabase.auth.getSession();
  if (error) throw error;
  return data.session;
}

export async function validateSessionWithServer(session) {
  if (!session?.access_token) return false;
  try {
    const response = await fetch("/api/v1/auth/me", {
      headers: { Authorization: `Bearer ${session.access_token}` },
    });
    if (response.status === 401) return false;
    return response.ok;
  } catch {
    return false;
  }
}

export async function completeAuthCallback() {
  const query = new URLSearchParams(window.location.search);
  const hash = new URLSearchParams(window.location.hash.replace(/^#/, ""));
  const errorMessage =
    query.get("error_description") ||
    hash.get("error_description") ||
    query.get("error") ||
    hash.get("error");
  if (errorMessage) {
    throw new Error(errorMessage.replace(/\+/g, " "));
  }

  const supabase = await getSupabase();
  const type = query.get("type") || hash.get("type") || "";
  const code = query.get("code");
  const tokenHash = query.get("token_hash");

  let {
    data: { session },
    error,
  } = await supabase.auth.getSession();
  if (error) throw error;

  if (!session && code) {
    const exchanged = await supabase.auth.exchangeCodeForSession(code);
    if (exchanged.error) {
      const msg = exchanged.error.message || "Could not verify the authentication code.";
      if (/code verifier|pkce/i.test(msg)) {
        throw new Error(
          "Verification link was opened on a different browser or host (e.g. localhost vs 127.0.0.1) than where you signed up. Try signing in directly or request a new link from the same URL."
        );
      }
      throw exchanged.error;
    }
    session = exchanged.data.session;
  } else if (!session && tokenHash && type) {
    const verified = await supabase.auth.verifyOtp({ token_hash: tokenHash, type });
    if (verified.error) throw verified.error;
    session = verified.data.session;
  } else if (!session && (hash.get("access_token") || query.get("code"))) {
    session = await new Promise((resolve) => {
      const { data: listener } = supabase.auth.onAuthStateChange((_event, nextSession) => {
        if (nextSession) {
          clearTimeout(timer);
          listener.subscription.unsubscribe();
          resolve(nextSession);
        }
      });
      const timer = setTimeout(() => {
        listener.subscription.unsubscribe();
        resolve(null);
      }, 1500);
    });
  }

  return { session, type };
}

export async function requireSession() {
  const session = await getSession();
  if (!session) {
    window.location.replace("/login");
    return null;
  }
  return session;
}

export async function callProtectedApi(path) {
  const session = await getSession();
  if (!session) {
    window.location.replace("/login");
    throw new Error("Please sign in.");
  }

  const response = await fetch(path, {
    headers: { Authorization: `Bearer ${session.access_token}` },
  });

  if (response.status === 401) {
    await signOut();
    window.location.replace("/login");
    throw new Error("Your session expired. Please sign in again.");
  }
  if (!response.ok) throw new Error(`API request failed (${response.status}).`);
  return response.json();
}

export function formatAuthError(error, fallback = "Authentication failed.") {
  const msg = String(error?.message || "");
  if (!msg) return fallback;
  if (/email rate limit exceeded|over_email_send_rate_limit/i.test(msg)) {
    return "Email sending rate limit reached on Supabase. Wait a few minutes or configure custom SMTP in your Supabase project.";
  }
  if (/invalid login credentials/i.test(msg)) {
    return "Invalid email or password.";
  }
  return msg;
}
