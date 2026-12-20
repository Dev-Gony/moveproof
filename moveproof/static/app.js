// MoveProof — small progressive enhancements (no build step, no external deps)
(function () {
  "use strict";

  var copyBtn = document.getElementById("copy-letter");
  if (copyBtn) {
    copyBtn.addEventListener("click", function () {
      var url = copyBtn.getAttribute("data-letter-url");
      var original = copyBtn.textContent;
      fetch(url)
        .then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.text(); })
        .then(function (text) {
          if (navigator.clipboard && navigator.clipboard.writeText) {
            return navigator.clipboard.writeText(text);
          }
          // Fallback for non-secure contexts
          var ta = document.createElement("textarea");
          ta.value = text;
          document.body.appendChild(ta);
          ta.select();
          document.execCommand("copy");
          document.body.removeChild(ta);
        })
        .then(function () {
          copyBtn.textContent = "Copied ✓";
          setTimeout(function () { copyBtn.textContent = original; }, 1800);
        })
        .catch(function (err) {
          copyBtn.textContent = "Copy failed";
          setTimeout(function () { copyBtn.textContent = original; }, 1800);
          console.error(err);
        });
    });
  }

  // Prevent double-submits on analysis / letter buttons.
  document.querySelectorAll("form").forEach(function (form) {
    form.addEventListener("submit", function () {
      var btn = form.querySelector("button[type=submit]");
      if (btn && !form.dataset.allowDouble) {
        setTimeout(function () { btn.disabled = true; btn.classList.add("busy"); }, 0);
        setTimeout(function () { btn.disabled = false; btn.classList.remove("busy"); }, 12000);
      }
    });
  });
})();
