import { createClient } from "https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2/+esm";
import { SUPABASE_URL, SUPABASE_PUBLISHABLE_KEY } from "./config.js";

if (
  SUPABASE_URL.includes("YOUR_PROJECT_REF") ||
  SUPABASE_PUBLISHABLE_KEY.includes("REPLACE_ME")
) {
  throw new Error("Configure frontend/config.js with your Supabase project URL and publishable key.");
}

export const supabase = createClient(SUPABASE_URL, SUPABASE_PUBLISHABLE_KEY, {
  auth: {
    persistSession: true,
    autoRefreshToken: true,
    detectSessionInUrl: true,
    flowType: "pkce"
  }
});
