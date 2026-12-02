// Apply the stored or system theme, and the language direction of public pages, before
// first paint (no flash). Served as a same-origin file so the Content-Security-Policy
// needs no inline script. The demo workbench always stays English, left to right.
(function () {
  var theme = null;
  try { theme = localStorage.getItem("talentflow-theme"); } catch (error) { theme = null; }
  if (theme !== "light" && theme !== "dark")
    theme = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  document.documentElement.dataset.theme = theme;

  var language = null;
  try { language = localStorage.getItem("talentflow-language"); } catch (error) { language = null; }
  var publicPage = /^\/(welcome|register|login|verify-email|forgot-password|reset-password|account|legal|claim)(\/|$)/.test(window.location.pathname);
  if (!publicPage) language = "en";
  else if (language !== "en" && language !== "ar") language = "fr";
  document.documentElement.lang = language;
  document.documentElement.dir = language === "ar" ? "rtl" : "ltr";
})();
