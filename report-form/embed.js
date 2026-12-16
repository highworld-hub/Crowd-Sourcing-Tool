/*
 * Kweli Afya report form: embed script for websites that are not WordPress.
 * (On WordPress, use the plugin in wordpress/kweli-afya-report instead.)
 *
 * Usage, on any page:
 *   <div data-kweli-afya-report data-lang="en"></div>
 *   <script src="https://YOUR-FORM-ADDRESS/embed.js" defer></script>
 *
 * The form is loaded from the same address as this script, in a frame that
 * resizes itself to fit.
 */
(function () {
  "use strict";
  var me = document.currentScript;
  var base = me ? new URL(".", me.src) : null;
  if (!base) return;
  var origin = base.origin;

  document.querySelectorAll("[data-kweli-afya-report]").forEach(function (host) {
    if (host.dataset.kweliMounted) return;
    host.dataset.kweliMounted = "1";
    var lang = host.getAttribute("data-lang") === "sw" ? "sw" : "en";
    var frame = document.createElement("iframe");
    frame.src = new URL("index.html?embed=1&lang=" + lang, base).href;
    frame.title = host.getAttribute("data-title") || "Kweli Afya health report form";
    frame.loading = "lazy";
    frame.referrerPolicy = "strict-origin-when-cross-origin";
    // Lets the form record a video from the scene and, if the reporter agrees, share their location.
    // The browser still asks the reporter before using any of them.
    frame.allow = "camera; microphone; geolocation";
    frame.style.cssText = "display:block;width:100%;max-width:760px;min-height:900px;border:0;margin:0 auto;";
    host.appendChild(frame);

    window.addEventListener("message", function (e) {
      if (e.origin !== origin || e.source !== frame.contentWindow) return;
      var d = e.data || {};
      if (d.type === "kweli-afya:height" && typeof d.height === "number") {
        frame.style.minHeight = "0";
        frame.style.height = Math.min(Math.max(d.height, 300), 6000) + "px";
      } else if (d.type === "kweli-afya:scroll-top") {
        frame.scrollIntoView({ behavior: "smooth", block: "start" });
      }
    });
  });
})();
