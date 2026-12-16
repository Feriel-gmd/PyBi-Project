async function startWorkspaceSession() {
  if (!window.pybiAuthEnabled) {
    const email = document.querySelector("#account-email");
    if (email) email.textContent = "Local test mode";
    const avatar = document.querySelector("#account-avatar");
    if (avatar) avatar.textContent = "L";
    const signOutButton = document.querySelector("#account-sign-out");
    if (signOutButton) signOutButton.hidden = true;
    window.pybiAuth = null;
    window.dispatchEvent(new Event("pybi-auth-ready"));
    return;
  }

  try {
    const { getSession, signOut, validateSessionWithServer } = await import("./auth.js");
    const session = await getSession();
    window.pybiAuth = { getSession, signOut };
    window.dispatchEvent(new Event("pybi-auth-ready"));

    if (!session) {
      window.location.replace("/login");
      return;
    }
    if (!(await validateSessionWithServer(session))) {
      await signOut().catch(() => {});
      window.location.replace("/login");
      return;
    }

    const email = document.querySelector("#account-email");
    const accountEmail = session.user?.email || "Signed in";
    if (email) email.textContent = accountEmail;
    const avatar = document.querySelector("#account-avatar");
    if (avatar) avatar.textContent = accountEmail.slice(0, 1).toUpperCase();

    document.querySelector("#account-sign-out")?.addEventListener("click", async () => {
      const button = document.querySelector("#account-sign-out");
      if (button) button.disabled = true;
      try {
        await signOut();
      } catch (error) {
        window.pybiAuthError = error.message || "Signed out locally; server session revocation failed.";
      } finally {
        window.location.replace("/login");
      }
    });
  } catch (error) {
    window.pybiAuthError = error.message || "Unable to load authentication.";
    window.pybiAuth = null;
    window.dispatchEvent(new Event("pybi-auth-ready"));
    window.location.replace("/login");
  }
}

startWorkspaceSession();
