let clientPromise;
let sdkPromise;

async function loadCreateClient() {
  if (!sdkPromise) {
    sdkPromise = (async () => {
      const urls = [
        "https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2/+esm",
        "https://esm.sh/@supabase/supabase-js@2",
      ];
      let lastError;
      for (const url of urls) {
        try {
          const mod = await import(url);
          if (typeof mod?.createClient === "function") return mod.createClient;
        } catch (err) {
          lastError = err;
        }
      }
      throw new Error(
        `Unable to load the authentication SDK (${lastError?.message || "network error"}). Check your internet connection and reload.`
      );
    })();
  }
  return sdkPromise;
}

async function createSupabaseClient() {
  const [createClient, response] = await Promise.all([
    loadCreateClient(),
    fetch("/api/auth/config", { headers: { Accept: "application/json" } }),
  ]);

  let config = {};
  try {
    config = await response.json();
  } catch {
    // Non-JSON response handled below.
  }

  if (!response.ok) {
    throw new Error(config.detail || "Unable to load authentication configuration.");
  }
  if (!config.supabaseUrl || !config.supabasePublishableKey) {
    throw new Error("Authentication is not configured. Set the Supabase values in the project .env file.");
  }

  return createClient(config.supabaseUrl, config.supabasePublishableKey, {
    auth: {
      persistSession: true,
      autoRefreshToken: true,
      detectSessionInUrl: true,
      flowType: "pkce",
    },
  });
}

export function getSupabase() {
  if (!clientPromise) {
    clientPromise = createSupabaseClient().catch((err) => {
      clientPromise = null;
      throw err;
    });
  }
  return clientPromise;
}
