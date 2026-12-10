document.addEventListener('DOMContentLoaded', () => {
    const reportView = window.ReportView;
    const rangeEl = document.getElementById('reportRange');
    const host = document.getElementById('calendarHost');
    const content = document.getElementById('reportContent');
    const periodToggle = document.getElementById('periodToggle');
    const periodLabel = document.getElementById('periodLabel');
    const clearRangeButton = document.getElementById('clearRange');

    if (!rangeEl || !host || !content || !periodToggle || !periodLabel) return;
    if (typeof DateRangePicker === 'undefined') {
        console.error('Vanilla JS Datepicker did not load.');
        return;
    }
        // Keep the calendar open when clicking inside the dropdown.
    const periodPanel = document.getElementById('periodPanel');

    if (periodPanel) {
        periodPanel.addEventListener('mousedown', (e) => {
            e.stopPropagation();
        });
    }

    const picker = new DateRangePicker(rangeEl, {
        container: host,
        format: 'mm/dd/yyyy',
        autohide: false,
        todayHighlight: true,
        maxDate: new Date(),
        buttonClass: 'btn',
        clearButton: false
    });

    const [startInput, endInput] = picker.inputs;

    // Tablets/phones: use the calendar only, never the on-screen keyboard.
    if (window.matchMedia('(pointer: coarse)').matches) {
        [startInput, endInput].forEach(input => {
            input.readOnly = true;
            input.setAttribute('inputmode', 'none');
        });
    }

    const toISO = date => {
        const year = date.getFullYear();
        const month = String(date.getMonth() + 1).padStart(2, '0');
        const day = String(date.getDate()).padStart(2, '0');
        return `${year}-${month}-${day}`;
    };

    const fromISO = value => {
        if (!value) return null;
        const [year, month, day] = value.split('-').map(Number);
        return new Date(year, month - 1, day);
    };

    let controller = null;
    let lastQuery = new URLSearchParams(window.location.search).toString();

    function updatePeriodLabel() {
        const startValue = startInput.value.trim();
        const endValue = endInput.value.trim();

        if (startValue && endValue) {
            periodLabel.textContent = `${startValue} – ${endValue}`;
        } else if (startValue || endValue) {
            periodLabel.textContent = startValue || endValue;
        } else {
            periodLabel.textContent = 'All Dates';
        }
    }

    // Fetch the filtered page and replace only the report content.
    async function loadReport(url, pushHistory) {
        if (controller) controller.abort();
        controller = new AbortController();
        content.classList.add('is-loading');

        try {
            const response = await fetch(url, {
                signal: controller.signal,
                headers: { 'X-Requested-With': 'fetch' }
            });
            if (!response.ok) throw new Error(`HTTP ${response.status}`);

            const doc = new DOMParser().parseFromString(await response.text(), 'text/html');
            const newContent = doc.getElementById('reportContent');
            const newData = doc.getElementById('report-data');

            if (!newContent || !newData) {
                throw new Error('The reports response is missing report content or chart data.');
            }

            reportView.destroyCharts();
            content.innerHTML = newContent.innerHTML;
            document.getElementById('report-data').textContent = newData.textContent;

            reportView.updateProductBars();
            reportView.renderCharts();
            updatePeriodLabel();

            if (pushHistory) history.pushState(null, '', url);
        } catch (error) {
            if (error.name !== 'AbortError') {
                console.error('Could not update the reports:', error);
                window.location.href = url;
            }
        } finally {
            content.classList.remove('is-loading');
        }
    }

    // Wait until both dates are selected. An empty range means all dates.
    function syncRange() {
        const [start, end] = picker.getDates();
        if ((start && !end) || (!start && end)) return;

        const params = new URLSearchParams();
        if (start && end) {
            params.set('start', toISO(start));
            params.set('end', toISO(end));
        }

        const query = params.toString();
        updatePeriodLabel();
        if (query === lastQuery) return;

        lastQuery = query;
        const url = window.location.pathname + (query ? `?${query}` : '');
        loadReport(url, true);
    }

    startInput.addEventListener('changeDate', () => {
        updatePeriodLabel();
        if (startInput.value && !endInput.value) endInput.focus();
        window.setTimeout(syncRange, 0);
    });

    endInput.addEventListener('changeDate', () => {
        updatePeriodLabel();
        window.setTimeout(syncRange, 0);
    });

    clearRangeButton.addEventListener('click', () => {
        picker.setDates({ clear: true }, { clear: true });
        updatePeriodLabel();
        window.setTimeout(syncRange, 0);
    });

    // Keep the date fields in sync with browser Back/Forward navigation.
    window.addEventListener('popstate', () => {
        const params = new URLSearchParams(window.location.search);
        const start = fromISO(params.get('start'));
        const end = fromISO(params.get('end'));

        picker.setDates(start || { clear: true }, end || { clear: true });
        lastQuery = params.toString();
        updatePeriodLabel();
        loadReport(window.location.pathname + window.location.search, false);
    });

    // Opening the Bootstrap dropdown focuses the first date input.
    periodToggle.addEventListener('shown.bs.dropdown', () => {
        if (!window.matchMedia('(pointer: coarse)').matches) startInput.focus();
    });

    updatePeriodLabel();
});
