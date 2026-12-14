/*
 * Kweli Afya report form: settings.
 *
 * endpoint      Where reports are sent. Either:
 *               - the Kweli Afya API, e.g. "https://api.kweliafya.org/v1/reports"
 *                 (see docs/deploy-own-server.md), or
 *               - the Google Apps Script web app URL (ends in /exec), the
 *                 temporary option (see docs/setup-google-sheet.md).
 *               Leave it empty to run in demo mode: the form works and
 *               shows a reference number, but nothing is saved.
 * parentOrigin  The address of the website that embeds this form, for
 *               example "https://willowhealthmedia.org". The form tells
 *               that page its height so the frame grows to fit. "*" works
 *               everywhere but is less strict.
 */
window.KWELI_CONFIG = {
  endpoint: "https://script.google.com/macros/s/AKfycbxC6m9nCa7noBf1q7H6FALYsph2czUhA9tMZNp_wiWnCkHWzoYcMV87jxGzBEbkxFnO/exec",
  parentOrigin: "*",
  maxPhotos: 3,
  maxPhotoEdge: 1600,
  photoQuality: 0.82,
  requestTimeoutMs: 60000
};
