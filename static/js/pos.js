(function () {
    const posApp = document.getElementById("posApp");
    if (!posApp) return;

    const productEntryUrl = posApp.dataset.productEntryUrl;
    const reorderUrl = posApp.dataset.reorderUrl;
    const csrfToken = posApp.dataset.csrfToken;

    let cart = [];
    let paymentMethod = null;
    const taxRate = 0.0635;
    const $ = id => document.getElementById(id);

    const escapeHtml = value => String(value).replace(/[&<>"']/g, character => ({
        '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
    })[character]);

    function showAlert(message, type = "danger") {
        const alertBox = $("posAlert");
        alertBox.className = "alert alert-" + type;
        alertBox.innerHTML = message;
        window.scrollTo({ top: 0, behavior: "auto" });
        $("productSearch").focus({ preventScroll: true });
    }

    function clearAlert() {
        $("posAlert").className = "alert d-none";
    }

    function displayCart() {
        const cartTable = $("cart");
        cartTable.innerHTML = "";

        for (const item of cart) {
            const row = document.createElement("tr");

            const removeCell = document.createElement("td");
            removeCell.className = "text-center";

            const nameCell = document.createElement("td");
            nameCell.textContent = item.name;

            const quantityCell = document.createElement("td");
            quantityCell.textContent = item.quantity;

            const priceCell = document.createElement("td");
            priceCell.textContent = "$" + item.price.toFixed(2);

            const totalCell = document.createElement("td");
            totalCell.className = "text-end fw-semibold";
            totalCell.textContent = "$" + (item.price * item.quantity).toFixed(2);

            const decreaseButton = document.createElement("button");
            decreaseButton.type = "button";
            decreaseButton.className = "btn btn-sm btn-outline-secondary me-2";
            decreaseButton.textContent = "−";
            decreaseButton.title = "Remove one item";
            decreaseButton.addEventListener("click", function () {
                if (item.quantity > 1) {
                    item.quantity -= 1;
                } else {
                    cart = cart.filter(cartItem => cartItem !== item);
                }
                displayCart();
                calculateTotals();
                clearAlert();
            });

            const removeButton = document.createElement("button");
            removeButton.type = "button";
            removeButton.className = "btn btn-sm btn-outline-danger";
            removeButton.textContent = "×";
            removeButton.title = "Remove entire product";
            removeButton.addEventListener("click", function () {
                cart = cart.filter(cartItem => cartItem !== item);
                displayCart();
                calculateTotals();
                clearAlert();
            });

            removeCell.append(decreaseButton, removeButton);
            row.append(removeCell, nameCell, quantityCell, priceCell, totalCell);
            cartTable.appendChild(row);
        }

        const itemCount = cart.reduce((sum, item) => sum + item.quantity, 0);
        $("cartCount").textContent = itemCount + (itemCount === 1 ? " Item" : " Items");
        $("emptyCart").style.display = cart.length === 0 ? "block" : "none";
    }

    function calculateChange() {
        const cashReceived = Number($("cashReceived").value);
        const total = Number($("total").textContent);
        const change = Math.max(0, cashReceived - total);
        $("changeDue").textContent = change.toFixed(2);
    }

    function calculateTotals() {
        let subtotal = 0;
        for (const item of cart) {
            subtotal += item.price * item.quantity;
        }
        const tax = subtotal * taxRate;
        const total = subtotal + tax;

        $("subtotal").textContent = subtotal.toFixed(2);
        $("tax").textContent = tax.toFixed(2);
        $("total").textContent = total.toFixed(2);

        if (paymentMethod === "Cash") {
            calculateChange();
        }
    }

    function resetTransaction() {
        cart = [];
        paymentMethod = null;
        displayCart();
        calculateTotals();

        $("paymentMethod").textContent = "None Selected";
        $("cashSection").style.display = "none";
        $("cashReceived").value = "";
        $("changeDue").textContent = "0.00";
        $("cashButton").classList.remove("active");
        $("cardButton").classList.remove("active");
        $("productSearch").value = "";
        $("productSearch").focus();
    }

    $("addItemButton").addEventListener("click", function () {
        clearAlert();
        const search = $("productSearch").value.trim();
        if (!search) return;

        fetch("/product-lookup/" + encodeURIComponent(search))
            .then(response => response.json())
            .then(product => {
                if (!product.found) {
                    showAlert(
                        "Product not found. " +
                        "<a href='" + productEntryUrl + "?barcode=" + encodeURIComponent(search) +
                        "' class='alert-link'>Add to inventory.</a>"
                    );
                    return;
                }

                const existingItem = cart.find(item => item.barcode === search);
                const currentQuantity = existingItem ? existingItem.quantity : 0;

                if (currentQuantity >= product.quantity) {
                    showAlert(
                        product.name + " is out of stock or has reached " +
                        "the available quantity. " +
                        "<a href='" + reorderUrl + "?product_id=" + product.id +
                        "' class='alert-link'>Reorder product.</a>"
                    );
                    return;
                }

                if (existingItem) {
                    existingItem.quantity += 1;
                } else {
                    cart.push({
                        barcode: search,
                        name: product.name,
                        price: Number(product.price),
                        quantity: 1
                    });
                }

                displayCart();
                calculateTotals();
                $("productSearch").value = "";
                $("productSearch").focus();
            })
            .catch(error => {
                console.error(error);
                showAlert("Unable to add product.");
            });
    });

    $("cashButton").addEventListener("click", function () {
        paymentMethod = "Cash";
        $("paymentMethod").textContent = "Cash";
        $("cashSection").style.display = "block";
        $("cashButton").classList.add("active");
        $("cardButton").classList.remove("active");
        $("cashReceived").focus();
    });

    $("cardButton").addEventListener("click", function () {
        paymentMethod = "Card";
        $("paymentMethod").textContent = "Card";
        $("cashSection").style.display = "none";
        $("cashReceived").value = "";
        $("changeDue").textContent = "0.00";
        $("cardButton").classList.add("active");
        $("cashButton").classList.remove("active");
    });

    $("cashReceived").addEventListener("input", calculateChange);

    $("completeSaleButton").addEventListener("click", function () {
        clearAlert();
        if (cart.length === 0) {
            showAlert("Please add a product before completing the sale.");
            return;
        }
        if (paymentMethod === null) {
            showAlert("Please select Cash or Card.");
            return;
        }
        if (
            paymentMethod === "Cash" &&
            Number($("cashReceived").value) < Number($("total").textContent)
        ) {
            showAlert("Cash received is less than the total due.");
            return;
        }

        const formData = new FormData();
        formData.append("csrf_token", csrfToken);
        formData.append("cart", JSON.stringify(cart));
        formData.append("total", $("total").textContent);
        formData.append("payment_method", paymentMethod);

        fetch("/complete-sale", {
            method: "POST",
            body: formData
        })
            .then(response => response.json())
            .then(data => {
                if (data.success) {
                    resetTransaction();
                    const alerts = data.alerts || [];
                    const messages = alerts.map(alert => {
                        const label = alert.kind === "out" ? "Out of stock" : "Low stock";
                        return `${label}: ${escapeHtml(alert.name)} (${alert.qty} left)`;
                    });
                    showAlert(["Sale completed successfully!", ...messages].join("<br>"),
                        alerts.length ? "warning" : "success");
                } else {
                    showAlert(data.error || "Unable to complete sale.");
                }
            })
            .catch(error => {
                console.error(error);
                showAlert("Unable to complete sale.");
            });
    });

    $("voidTransactionButton").addEventListener("click", function () {
        resetTransaction();
        clearAlert();
    });

    $("productSearch").addEventListener("keydown", function (event) {
        if (event.key === "Enter") {
            event.preventDefault();
            $("addItemButton").click();
        }
    });

    displayCart();
})();
