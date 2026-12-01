function initInventoryPage() {
    const search = document.getElementById('inventory-search');
    let searchTimer;
    search.addEventListener('input', function () {
        clearTimeout(searchTimer);
        searchTimer = setTimeout(() => {
            const params = new URLSearchParams(window.location.search);
            params.delete('page');
            if (search.value.trim()) params.set('q', search.value.trim());
            else params.delete('q');
            window.location.search = params.toString();
        }, 400);
    });
    if (search.value) {
        search.focus();
        search.setSelectionRange(search.value.length, search.value.length);
    }

    const modal = document.getElementById('receiveStockModal');
    const form = document.getElementById('receive-stock-form');
    const cases = document.getElementById('number-cases');
    const unitsPerCase = document.getElementById('units-per-case');
    const totalUnits = document.getElementById('total-units');
    const submittedTotal = document.getElementById('submitted-total-units');
    const calculated = document.getElementById('calculated-units');
    const caseOption = document.getElementById('case-entry-option');
    const unitsOption = document.getElementById('units-entry-option');
    const error = document.getElementById('stock-entry-error');
    const nextButton = document.getElementById('stock-next');
    let entryMode = 'units';

    function currentTotal() {
        if (entryMode === 'cases') return Number(cases.value || 0) * Number(unitsPerCase.value || 0);
        return Number(totalUnits.value || 0);
    }

    function updateTotal() {
        const total = currentTotal();
        calculated.textContent = Number.isSafeInteger(total) ? total.toLocaleString() : '—';
        submittedTotal.value = Number.isSafeInteger(total) && total > 0 ? String(total) : '';
    }

    window.selectStockEntryMode = function (mode, clickEvent) {
        if (mode !== entryMode) {
            if (mode === 'cases') {
                totalUnits.value = '';
            } else {
                cases.value = '';
                unitsPerCase.value = '';
            }
            entryMode = mode;
        }
        caseOption.classList.toggle('stock-entry-selected', mode === 'cases');
        unitsOption.classList.toggle('stock-entry-selected', mode === 'units');
        error.hidden = true;
        updateTotal();

        if (clickEvent && !clickEvent.target.closest('input')) {
            (mode === 'cases' ? cases : totalUnits).focus();
        }
    };

    [cases, unitsPerCase, totalUnits].forEach(input => input.addEventListener('input', updateTotal));

    modal.addEventListener('show.bs.modal', function (event) {
        const trigger = event.relatedTarget;
        document.getElementById('receive-product-label').textContent = trigger.dataset.productName;
        document.getElementById('current-stock-label').textContent = Number(trigger.dataset.productQuantity || 0).toLocaleString();
        document.getElementById('receive-product-id').value = trigger.dataset.productId;
        form.reset();
        nextButton.disabled = false;
        nextButton.innerHTML = 'Next <i class="bi bi-arrow-right ms-1"></i>';
        entryMode = 'units';
        selectStockEntryMode('units');
    });

    modal.addEventListener('shown.bs.modal', () => totalUnits.focus());

    form.addEventListener('submit', function (event) {
        if (!document.getElementById('receive-product-id').value) {
            event.preventDefault();
            error.textContent = 'No product selected. Close this window and click the + button on a product row.';
            error.hidden = false;
            return;
        }
        const received = currentTotal();
        let message = '';

        if (entryMode === 'cases') {
            const numberCases = Number(cases.value);
            const perCase = Number(unitsPerCase.value);
            if (!Number.isSafeInteger(numberCases) || numberCases < 1 || !Number.isSafeInteger(perCase) || perCase < 1) {
                message = 'Enter a positive whole number for both cases and units per case.';
            }
        }
        if (!message && (!Number.isSafeInteger(received) || received < 1)) {
            message = 'Enter a valid total quantity of at least 1 unit.';
        }
        if (message) {
            event.preventDefault();
            error.textContent = message;
            error.hidden = false;
            return;
        }

        submittedTotal.value = String(received);
        nextButton.disabled = true;
        nextButton.textContent = 'Saving…';
    });

    const importBtn = document.getElementById('import-csv-btn');
    const importFile = document.getElementById('import-csv-file');
    if (importBtn && importFile) {
        importBtn.addEventListener('click', () => importFile.click());
        importFile.addEventListener('change', function () {
            if (!this.files.length) return;
            importBtn.disabled = true;
            importBtn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Importing…';
            document.getElementById('import-csv-form').submit();
        });
    }

    document.querySelectorAll('.row-actions-toggle').forEach(toggle =>
        new bootstrap.Dropdown(toggle, { popperConfig: { strategy: 'fixed' } })
    );

    const historyModal = document.getElementById('inventoryHistoryModal');
    const historyUrl = historyModal.dataset.historyUrl;
    const historyBody = document.getElementById('history-body');
    const historyParts = {
        loading: document.getElementById('history-loading'),
        error: document.getElementById('history-error'),
        empty: document.getElementById('history-empty'),
        table: document.getElementById('history-table-wrap')
    };
    const historyNote = document.getElementById('history-note');
    let historyRequest = 0;

    function showHistory(state) {
        Object.keys(historyParts).forEach(key => { historyParts[key].hidden = key !== state; });
    }

    function addCell(row, text, className) {
        const cell = row.insertCell();
        if (className) cell.className = className;
        cell.textContent = text;
        return cell;
    }

    historyModal.addEventListener('show.bs.modal', function (event) {
        const trigger = event.relatedTarget;
        const token = ++historyRequest;
        document.getElementById('history-product-label').textContent = trigger.dataset.productName;
        document.getElementById('history-current-stock').textContent = Number(trigger.dataset.productQuantity || 0).toLocaleString();
        historyBody.innerHTML = '';
        historyNote.hidden = true;
        showHistory('loading');

        fetch(historyUrl + '?product_id=' + encodeURIComponent(trigger.dataset.productId), {
            headers: { 'Accept': 'application/json' }
        })
            .then(response => { if (!response.ok) throw new Error('Request failed'); return response.json(); })
            .then(data => {
                if (token !== historyRequest) return;
                if (!data.items.length) { showHistory('empty'); return; }
                data.items.forEach(item => {
                    const row = historyBody.insertRow();
                    addCell(row, item.username);
                    const change = Number(item.quantity_changed);
                    addCell(
                        row,
                        (change > 0 ? '+' : '') + change.toLocaleString(),
                        'text-center' + (change > 0 ? ' text-success' : change < 0 ? ' text-danger' : '')
                    );
                    const typeCell = addCell(row, item.adjustment_type.charAt(0).toUpperCase() + item.adjustment_type.slice(1));
                    if (item.reason) {
                        const reason = document.createElement('div');
                        reason.className = 'text-muted small';
                        reason.textContent = item.reason;
                        typeCell.appendChild(reason);
                    }
                    addCell(row, item.date, 'text-nowrap');
                });
                historyNote.hidden = !data.truncated;
                showHistory('table');
            })
            .catch(() => {
                if (token !== historyRequest) return;
                historyParts.error.textContent = 'Could not load the adjustment history. Please try again.';
                showHistory('error');
            });
    });

    const adjustModal = document.getElementById('adjustInventoryModal');
    const adjustForm = document.getElementById('adjust-inventory-form');
    const adjustName = document.getElementById('adjust-name');
    const adjustQty = document.getElementById('adjust-quantity');
    const adjustType = document.getElementById('adjust-type');
    const adjustChange = document.getElementById('adjust-change');
    const adjustError = document.getElementById('adjust-error');
    const adjustSave = document.getElementById('adjust-save');
    let adjustCurrent = 0;

    function updateAdjustPreview() {
        const raw = adjustQty.value.trim();
        const next = Number(raw);
        const delta = raw !== '' && Number.isInteger(next) && next >= 0 ? next - adjustCurrent : null;

        Array.from(adjustType.options).forEach(option => {
            if (!option.value) return;
            const direction = option.dataset.direction;
            option.disabled = delta !== null && delta !== 0 &&
                ((direction === 'up' && delta < 0) || (direction === 'down' && delta > 0));
        });
        if (adjustType.selectedOptions[0] && adjustType.selectedOptions[0].disabled) adjustType.value = '';

        adjustChange.textContent = delta === null ? '—' : (delta > 0 ? '+' : '') + delta.toLocaleString();
        adjustError.hidden = true;
    }

    adjustQty.addEventListener('input', updateAdjustPreview);
    adjustType.addEventListener('change', () => { adjustError.hidden = true; });

    adjustModal.addEventListener('show.bs.modal', function (event) {
        const trigger = event.relatedTarget;
        adjustCurrent = Number(trigger.dataset.productQuantity || 0);
        adjustForm.reset();
        document.getElementById('adjust-product-id').value = trigger.dataset.productId;
        document.getElementById('adjust-product-label').textContent = trigger.dataset.productName;
        document.getElementById('adjust-current-stock').textContent = adjustCurrent.toLocaleString();
        if (adjustName) adjustName.placeholder = trigger.dataset.productName;
        adjustQty.placeholder = String(adjustCurrent);
        adjustSave.disabled = false;
        adjustSave.innerHTML = '<i class="bi bi-check-lg me-1"></i>Save Changes';
        updateAdjustPreview();
    });

    adjustModal.addEventListener('shown.bs.modal', () => adjustQty.focus());

    adjustForm.addEventListener('submit', function (event) {
        const raw = adjustQty.value.trim();
        const name = adjustName ? adjustName.value.trim() : '';
        let message = '';

        if (!document.getElementById('adjust-product-id').value) {
            message = 'No product selected. Close this window and choose a product row.';
        } else if (!name && raw === '') {
            message = 'Enter a new product name or a new quantity.';
        } else if (raw !== '') {
            const next = Number(raw);
            if (!Number.isInteger(next) || next < 0 || next > 1000000) {
                message = 'New quantity must be a whole number between 0 and 1,000,000.';
            } else if (next !== adjustCurrent && !adjustType.value) {
                message = 'Select an adjustment type for the quantity change.';
            }
        }
        if (message) {
            event.preventDefault();
            adjustError.textContent = message;
            adjustError.hidden = false;
            return;
        }
        adjustSave.disabled = true;
        adjustSave.textContent = 'Saving…';
    });
}

if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', initInventoryPage);
else initInventoryPage();
