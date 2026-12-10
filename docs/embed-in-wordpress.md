# Put the report form on your WordPress site

## 1. Publish the form

The form in `report-form/` is a static page. The repository publishes it with GitHub Pages:

1. Push the repository to GitHub.
2. On GitHub, open **Settings › Pages** and set **Source** to **GitHub Actions**.
3. The **Deploy report form** workflow runs on every push to `main` that changes `report-form/`. When it finishes, the form is at an address like `https://YOUR-ACCOUNT.github.io/kweli-afya/`.

> GitHub Pages is free for public repositories. For a private repository it needs a paid GitHub plan (Pro, Team or Enterprise). The form contains no secrets, but if the repository must stay private on a free plan, host the `report-form/` folder elsewhere: for example a subfolder of your own site, Netlify or Cloudflare Pages.

## 2. Install the plugin

1. Zip the folder `wordpress/kweli-afya-report/` so the zip contains `kweli-afya-report/kweli-afya-report.php`.
2. In WordPress, go to **Plugins › Add New › Upload Plugin**, upload the zip and click **Activate**.
3. Go to **Settings › Kweli Afya**, paste the form address from step 1, and save.

## 3. Add the form to a page

Add a **Shortcode** block to any page or post:

```
[kweli_afya_report]
```

For Kiswahili by default:

```
[kweli_afya_report lang="sw"]
```

The form opens in a frame that grows to fit its content, so there are no inner scrollbars. Reporters can switch language inside the form.

## Without the plugin

If you can't install plugins, add a **Custom HTML** block instead:

```html
<div data-kweli-afya-report data-lang="en"></div>
<script src="https://YOUR-ACCOUNT.github.io/kweli-afya/embed.js" defer></script>
```

Some WordPress hosts strip `<script>` from Custom HTML blocks for non-admin users. If that happens, use the plugin.

## Checklist before going live

- [ ] `report-form/config.js` has the Apps Script `/exec` URL as `endpoint`.
- [ ] `parentOrigin` in `config.js` is your site's address, for example `https://willowhealthmedia.org`.
- [ ] Send a test incident report with a photo and a test claim from a phone. Check both rows and the photo in the sheet and Drive folder.
- [ ] Your privacy policy mentions the report form and how reports are used.
