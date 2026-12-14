/*
 * Kweli Afya desk app: settings.
 *
 * apiBase  Where the Kweli Afya API runs, without a trailing slash.
 *          On your PC (docker compose up): "http://localhost:8000"
 *          On the server: "https://api.willowhealthmedia.org" (or your API address)
 *          The API must list this desk app's address in KWELI_ALLOWED_ORIGINS.
 */
window.KWELI_DESK_CONFIG = {
  apiBase: "http://localhost:8000",
  pageSize: 25,
  refreshSeconds: 60
};
