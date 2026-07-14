const spotifyConfiguredRow = document.querySelector("#spotifyConfiguredRow");
const spotifyConfiguredStatus = document.querySelector("#spotifyConfiguredStatus");
const spotifyClientId = document.querySelector("#spotifyClientId");
const spotifyClientSecret = document.querySelector("#spotifyClientSecret");
const spotifySaveButton = document.querySelector("#spotifySaveButton");
const spotifyTestButton = document.querySelector("#spotifyTestButton");
const spotifyConfigStatus = document.querySelector("#spotifyConfigStatus");

async function loadSpotifySettings() {
  spotifyConfigStatus.textContent = "Loading...";
  try {
    const response = await fetch("/api/settings/spotify");
    const data = await response.json();
    spotifyClientId.value = data.client_id || "";
    spotifyConfiguredRow.classList.remove("hidden");
    spotifyConfiguredStatus.textContent = data.configured ? "Configured" : "Not configured";
    spotifyConfigStatus.textContent = data.configured
      ? "Spotify credentials are saved. Leave the secret field blank to keep it."
      : "Enter a Client ID and Client Secret, then Save.";
  } catch (err) {
    spotifyConfigStatus.textContent = `Could not load settings: ${err}`;
  }
}

spotifySaveButton.addEventListener("click", async () => {
  const clientId = spotifyClientId.value.trim();
  if (!clientId) {
    spotifyConfigStatus.textContent = "Client ID is required.";
    return;
  }
  spotifyConfigStatus.textContent = "Saving...";
  try {
    const response = await fetch("/api/settings/spotify", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ client_id: clientId, client_secret: spotifyClientSecret.value || null }),
    });
    const data = await response.json();
    if (!response.ok) {
      spotifyConfigStatus.textContent = data.error || "Save failed.";
      return;
    }
    spotifyClientSecret.value = "";
    spotifyConfigStatus.textContent = "Saved.";
    await loadSpotifySettings();
  } catch (err) {
    spotifyConfigStatus.textContent = `Save failed: ${err}`;
  }
});

spotifyTestButton.addEventListener("click", async () => {
  spotifyConfigStatus.textContent = "Testing connection...";
  try {
    const response = await fetch("/api/settings/spotify/test", { method: "POST" });
    const data = await response.json();
    spotifyConfigStatus.textContent = data.ok ? "Connection succeeded." : `Connection failed: ${data.error}`;
  } catch (err) {
    spotifyConfigStatus.textContent = `Connection failed: ${err}`;
  }
});

loadSpotifySettings();
