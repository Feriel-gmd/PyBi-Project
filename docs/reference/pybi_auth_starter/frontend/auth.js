import { supabase } from "./supabase-client.js";
import { API_BASE_URL } from "./config.js";

export async function signUp({ name, email, password }) {
  const { data, error } = await supabase.auth.signUp({
    email,
    password,
    options: {
      data: { display_name: name },
      emailRedirectTo: `${window.location.origin}/auth/callback.html`
    }
  });
  if (error) throw error;
  return data;
}

export async function signIn({ email, password }) {
  const { data, error } = await supabase.auth.signInWithPassword({ email, password });
  if (error) throw error;
  return data;
}

export async function signOut() {
  const { error } = await supabase.auth.signOut();
  if (error) throw error;
}

export async function sendPasswordReset(email) {
  const { error } = await supabase.auth.resetPasswordForEmail(email, {
    redirectTo: `${window.location.origin}/reset-password.html`
  });
  if (error) throw error;
}

export async function updatePassword(password) {
  const { data, error } = await supabase.auth.updateUser({ password });
  if (error) throw error;
  return data;
}

export async function getSession() {
  const { data, error } = await supabase.auth.getSession();
  if (error) throw error;
  return data.session;
}

export async function requireSession() {
  const session = await getSession();
  if (!session) {
    window.location.replace("/login.html");
    return null;
  }
  return session;
}

export async function callProtectedApi(path) {
  const session = await getSession();
  if (!session) {
    window.location.replace("/login.html");
    throw new Error("Please sign in.");
  }

  const response = await fetch(`${API_BASE_URL}${path}`, {
    headers: { Authorization: `Bearer ${session.access_token}` }
  });

  if (response.status === 401) {
    await supabase.auth.signOut();
    window.location.replace("/login.html");
    throw new Error("Your session expired. Please sign in again.");
  }
  if (!response.ok) throw new Error(`API request failed (${response.status}).`);
  return response.json();
}
