document.addEventListener("DOMContentLoaded", () => {
  // Mobile sidebar toggle
  const toggleBtn = document.getElementById("sidebarToggle");
  const sidebar = document.getElementById("sentinelSidebar");
  if (toggleBtn && sidebar) {
    toggleBtn.addEventListener("click", () => sidebar.classList.toggle("open"));
  }

  // Loading spinner on heavy AI/upload form submissions
  document.querySelectorAll("form[data-loading='true']").forEach((form) => {
    form.addEventListener("submit", () => {
      const overlay = document.getElementById("globalLoadingOverlay");
      if (overlay) overlay.classList.add("show");
    });
  });

  // Mark notifications read
  const markReadBtn = document.getElementById("markNotificationsReadBtn");
  if (markReadBtn) {
    markReadBtn.addEventListener("click", async () => {
      const csrfToken = document.querySelector("[name=csrfmiddlewaretoken]")?.value || getCookie("csrftoken");
      try {
        const res = await fetch("/notifications/mark-read/", {
          method: "POST",
          headers: { "X-CSRFToken": csrfToken },
        });
        if (res.ok) {
          const badge = document.getElementById("notifBadge");
          if (badge) badge.remove();
        }
      } catch (err) {
        console.error("Failed to mark notifications read", err);
      }
    });
  }
});

function getCookie(name) {
  const value = `; ${document.cookie}`;
  const parts = value.split(`; ${name}=`);
  if (parts.length === 2) return parts.pop().split(";").shift();
  return "";
}

function confirmSafeAction(message) {
  return window.confirm(message || "Confirm this administrative operation?");
}

function copyText(text) {
  if (navigator.clipboard) {
    navigator.clipboard.writeText(text);
  }
}
