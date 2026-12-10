    const barcodeInput = document.getElementById('barcode');
    const nameInput = document.getElementById('product_name');
    const priceInput = document.getElementById('price');
    const categoryInput = document.getElementById('category');
    const supplierInput = document.getElementById('supplier');
    const minOrderInput = document.getElementById('minimum_order');
    const costInput = document.getElementById('cost_price');
    const marginInput = document.getElementById('margin_percent');
    const statusBox = document.getElementById('product_status');
    const priceNote = document.getElementById('price_suggestion_note');
    let priceWasSuggested = false;

    function setLookupStatus(message, kind) {
        statusBox.textContent = message;
        statusBox.className = 'product-lookup-status' + (kind ? ' status-' + kind : '');
    }

    async function lookupProduct() {
        const barcode = barcodeInput.value.trim();
        if (!barcode) {
            setLookupStatus('Please enter or scan a barcode first.', 'error');
            barcodeInput.focus();
            return;
        }

        const lookupButton = document.getElementById('lookupBarcodeButton');
        lookupButton.disabled = true;
        lookupButton.innerHTML = '<span class="spinner-border spinner-border-sm me-1" aria-hidden="true"></span>Checking';

        try {
            const response = await fetch('/product-lookup/' + encodeURIComponent(barcode), {
                headers: { 'Accept': 'application/json' }
            });
            if (!response.ok) throw new Error('Barcode lookup failed.');
            const data = await response.json();

            if (data.found) {
                nameInput.value = data.name || '';
                priceInput.value = Number(data.price || 0).toFixed(2);
                categoryInput.value = data.category_id ? String(data.category_id) : '';
                supplierInput.value = data.supplier_id ? String(data.supplier_id) : '';
                minOrderInput.value = data.reorder_threshold !== null && data.reorder_threshold !== undefined ? String(data.reorder_threshold) : '';
                nameInput.readOnly = true;
                setLookupStatus('Product found. Current stock: ' + data.quantity + ' units. Submitting will add the entered quantity to existing stock.', 'success');
                document.getElementById('quantity').focus();
                priceWasSuggested = false;
                priceNote.textContent = 'Current selling price loaded. You can change it if needed.';
            } else {
                nameInput.value = '';
                categoryInput.value = '';
                supplierInput.value = '';
                minOrderInput.value = '';
                nameInput.readOnly = false;
                setLookupStatus('New barcode. Enter the product name, category, price, and quantity.', 'info');
                nameInput.focus();
            }
        } catch (error) {
            setLookupStatus('Could not check this barcode. Please try again.', 'error');
        } finally {
            lookupButton.disabled = false;
            lookupButton.innerHTML = '<i class="bi bi-upc-scan me-1" aria-hidden="true"></i>Check Barcode';
        }
    }

    function calculateSuggestedPrice() {
        const costRaw = costInput.value.trim();
        const marginRaw = marginInput.value.trim();
        if (costRaw === '' || marginRaw === '') {
            if (priceWasSuggested) priceInput.value = '';
            priceWasSuggested = false;
            priceNote.textContent = 'Enter cost price and desired margin to calculate a suggested price.';
            return;
        }

        const cost = Number(costRaw);
        const margin = Number(marginRaw);
        if (!Number.isFinite(cost) || cost < 0 || !Number.isFinite(margin) || margin < 0 || margin >= 100) {
            if (priceWasSuggested) priceInput.value = '';
            priceWasSuggested = false;
            priceNote.textContent = 'Enter a cost of $0 or more and a margin from 0% to less than 100%.';
            return;
        }

        // Gross margin = (selling price - cost) / selling price.
        const suggested = margin === 0 ? cost : cost / (1 - margin / 100);
        priceInput.value = suggested.toFixed(2);
        priceWasSuggested = true;
        priceNote.textContent = 'Suggested selling price: $' + suggested.toFixed(2) + ' (based on gross margin). You can edit it manually.';
    }

    costInput.addEventListener('input', calculateSuggestedPrice);
    marginInput.addEventListener('input', calculateSuggestedPrice);
    priceInput.addEventListener('input', () => {
        priceWasSuggested = false;
        if (priceInput.value.trim()) priceNote.textContent = 'Selling price entered manually.';
    });

    document.getElementById('productEntryForm').addEventListener('submit', (event) => {
        const quantity = Number(document.getElementById('quantity').value);
        const price = Number(priceInput.value);
        const minOrderRaw = minOrderInput.value.trim();
        const minOrder = Number(minOrderRaw);
        if (minOrderRaw !== '' && (!Number.isInteger(minOrder) || minOrder < 0 || minOrder > 1000000)) {
            event.preventDefault();
            event.stopPropagation();
            setLookupStatus('Minimum order must be a whole number of 0 or more.', 'error');
            return;
        }
        if (!barcodeInput.value.trim() || !nameInput.value.trim() || !categoryInput.value.trim() ||
            priceInput.value.trim() === '' || !Number.isFinite(price) || price < 0 ||
            !Number.isInteger(quantity) || quantity < 1 || quantity > 1000000) {
            event.preventDefault();
            event.stopPropagation();
            setLookupStatus('Please complete all required fields and enter a valid price and whole-number quantity.', 'error');
            return;
        }
    });
