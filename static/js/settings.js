document.addEventListener("DOMContentLoaded", function () {
    const settings = [
        { id: "settingsCompact", key: "happyDeliCompactTables", className: "settings-compact" },
        { id: "settingsMotion", key: "happyDeliReduceMotion", className: "settings-reduce-motion" }
    ];

    const alertBox = document.getElementById("settingsAlert");
    const themeSelect = document.getElementById("settingsTheme");

    try {
        themeSelect.value = localStorage.getItem("happyDeliTheme") || "light";
    } catch (error) {
        themeSelect.value = "light";
    }

    settings.forEach(item => {
        const input = document.getElementById(item.id);
        try {
            input.checked = localStorage.getItem(item.key) === "true";
        } catch (error) {
            input.checked = false;
        }
        document.body.classList.toggle(item.className, input.checked);
    });

    document.getElementById("saveSettings").addEventListener("click", function () {
        try {
            localStorage.setItem("happyDeliTheme", themeSelect.value);
            document.documentElement.setAttribute("data-bs-theme", themeSelect.value);

            settings.forEach(item => {
                const checked = document.getElementById(item.id).checked;
                localStorage.setItem(item.key, String(checked));
                document.body.classList.toggle(item.className, checked);
            });

            alertBox.className = "alert alert-success";
            alertBox.textContent = "Display preferences saved successfully.";
        } catch (error) {
            alertBox.className = "alert alert-warning";
            alertBox.textContent = "Unable to save preferences in this browser.";

            settings.forEach(item => {
                const checked = document.getElementById(item.id).checked;
                document.body.classList.toggle(item.className, checked);
            });
            document.documentElement.setAttribute("data-bs-theme", themeSelect.value);
        }
    });
});
