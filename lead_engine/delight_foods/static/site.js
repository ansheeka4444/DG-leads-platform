// Keep the visitor's source (utm_source / s) on every internal link, so a visit that
// starts on Instagram is still counted as Instagram when they click "Buy" two pages later.
(function () {
  var q = new URLSearchParams(location.search);
  var src = q.get("utm_source") || q.get("s");
  if (src) {
    try { sessionStorage.setItem("df_src", src); } catch (e) {}
  } else {
    try { src = sessionStorage.getItem("df_src"); } catch (e) {}
  }
  if (!src) return;
  document.querySelectorAll('a[href^="/delight/"]').forEach(function (a) {
    var url = new URL(a.getAttribute("href"), location.origin);
    if (!url.searchParams.get("s")) url.searchParams.set("s", src);
    a.setAttribute("href", url.pathname + url.search + url.hash);
  });
  document.querySelectorAll('input[name="utm_source"]').forEach(function (i) {
    if (!i.value || i.value === "direct") i.value = src;
  });
})();
