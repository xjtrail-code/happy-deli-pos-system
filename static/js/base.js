function updateDateTime() {
    const now = new Date();
    const dateOptions = { month: "short", day: "numeric", year: "numeric" };
    const timeOptions = { hour: "numeric", minute: "2-digit", hour12: true };
    const dateEl = document.getElementById("current-date");
    const timeEl = document.getElementById("current-time");
    if (dateEl) dateEl.textContent = now.toLocaleDateString("en-US", dateOptions);
    if (timeEl) timeEl.textContent = now.toLocaleTimeString("en-US", timeOptions);
}

updateDateTime();
setInterval(updateDateTime, 1000);

// Close sidebar menu when clicking outside of it
document.addEventListener("click", function (event) {
    const nav = document.getElementById("sidebarNav");
    if (!nav || !nav.classList.contains("show")) {
        return;
    }

    const clickedInsideNav = nav.contains(event.target);
    const clickedToggler = event.target.closest(".sidebar-toggler");
    if (!clickedInsideNav && !clickedToggler) {
        bootstrap.Collapse.getOrCreateInstance(nav, { toggle: false }).hide();
    }
});

document.addEventListener("DOMContentLoaded", function () {
    try {
        const compact = localStorage.getItem("happyDeliCompactTables") === "true";
        const reduceMotion = localStorage.getItem("happyDeliReduceMotion") === "true";
        document.body.classList.toggle("settings-compact", compact);
        document.body.classList.toggle("settings-reduce-motion", reduceMotion);
    } catch (error) {
        console.warn("Display preferences could not be loaded.");
    }
});
