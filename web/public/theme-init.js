/* Sets <html data-theme> to the resolved theme before first paint.
   Keep in step with src/lib/theme.ts (storage key and resolution rule). */
(function () {
  var theme = 'light';
  try {
    var pref = window.localStorage.getItem('insureit.theme');
    var systemDark = window.matchMedia('(prefers-color-scheme: dark)').matches;
    if (pref === 'dark' || (pref !== 'light' && systemDark)) theme = 'dark';
  } catch (e) {
    /* storage blocked: fall back to light */
  }
  document.documentElement.setAttribute('data-theme', theme);
})();
