(function () {
  try {
    var t = localStorage.getItem("magi-theme");
    if (t === "light" || t === "dark") document.documentElement.setAttribute("data-theme", t);
  } catch (e) { /* без сохранения темы */ }
})();
