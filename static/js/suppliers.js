const supplierSearch = document.getElementById("supplierSearch");

if (supplierSearch) {
    supplierSearch.addEventListener("input", function () {
        const search = this.value.toLowerCase().trim();
        const rows = document.querySelectorAll(".supplier-row");
        let visible = 0;

        rows.forEach(row => {
            const match = row.textContent.toLowerCase().includes(search);
            row.classList.toggle("d-none", !match);
            if (match) visible++;
        });

        document.getElementById("supplierNoResults")
            .classList.toggle("d-none", visible !== 0 || search === "");
    });
}

document.querySelectorAll(".supplier-product-select").forEach(select => {
    const existing = JSON.parse(select.dataset.existing || "[]").map(String);
    const form = select.closest("form");
    const actionInput = form.querySelector('input[name="action"]');

    function updateAction() {
        actionInput.value = existing.includes(select.value) ? "edit_product" : "add_product";
    }

    select.addEventListener("change", updateAction);
    updateAction();
});
