(function () {
    let charts = [];

    function updateProductBars() {
        document.querySelectorAll('.product-bar-fill').forEach(bar => {
            const sales = Number(bar.dataset.sales);
            const maxSales = Number(bar.dataset.maxSales);
            const pct = Number.isFinite(sales) && Number.isFinite(maxSales) && maxSales > 0
                ? Math.min(100, Math.max(0, (sales / maxSales) * 100))
                : 0;
            bar.style.width = pct + '%';
        });
    }

    function renderCharts() {
        charts.forEach(c => c.destroy());
        charts = [];
        const dataEl = document.getElementById('report-data');
        if (!dataEl || typeof Chart === 'undefined') return;

        let data;
        try {
            data = JSON.parse(dataEl.textContent || '{}');
        } catch (e) {
            console.error('Could not read report chart data.', e);
            return;
        }

        const money = v => Number(v || 0).toLocaleString('en-US', {
            minimumFractionDigits: 2,
            maximumFractionDigits: 2
        });
        const add = (id, config) => {
            const el = document.getElementById(id);
            if (el) charts.push(new Chart(el, config));
        };

        add('salesChart', {
            type: 'line',
            data: {
                labels: data.dailyLabels || [],
                datasets: [
                    {
                        label: 'Sales',
                        data: data.dailyTotals || [],
                        borderColor: '#1877f2',
                        backgroundColor: 'rgba(24,119,242,.10)',
                        borderWidth: 2,
                        pointRadius: 3,
                        pointHoverRadius: 5,
                        pointBackgroundColor: '#1877f2',
                        fill: false,
                        tension: 0.32
                    },
                    {
                        label: 'Profit',
                        data: data.dailyProfits || [],
                        borderColor: '#17b978',
                        backgroundColor: 'rgba(23,185,120,.10)',
                        borderWidth: 2,
                        pointRadius: 3,
                        pointHoverRadius: 5,
                        pointBackgroundColor: '#17b978',
                        fill: false,
                        tension: 0.32
                    }
                ]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                interaction: { mode: 'index', intersect: false },
                plugins: {
                    legend: { display: false },
                    tooltip: { callbacks: { label: c => c.dataset.label + ': $' + money(c.parsed.y) } }
                },
                scales: {
                    x: { grid: { display: false }, ticks: { color: '#5f789a', maxRotation: 0, autoSkip: true } },
                    y: { beginAtZero: true, grid: { color: '#edf2f8' }, ticks: { color: '#5f789a', callback: v => '$' + v } }
                }
            }
        });

        add('dailySalesChart', {
            type: 'bar',
            data: {
                labels: data.dailyLabels || [],
                datasets: [{ label: 'Sales ($)', data: data.dailyTotals || [], backgroundColor: '#087cf5', borderRadius: 6 }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                scales: {
                    x: { title: { display: true, text: 'Date' }, grid: { display: false } },
                    y: { beginAtZero: true, title: { display: true, text: 'Sales Amount ($)' }, ticks: { callback: v => '$' + v } }
                },
                plugins: { tooltip: { callbacks: { label: c => 'Sales: $' + Number(c.parsed.y || 0).toFixed(2) } } }
            }
        });

        const payValues = data.paymentTotals || [];
        const hasPay = payValues.some(v => Number(v) > 0);
        add('paymentBreakdownChart', {
            type: 'doughnut',
            data: {
                labels: data.paymentLabels || [],
                datasets: [{ data: hasPay ? payValues : [], backgroundColor: ['#123a60', '#58a6ff'], borderWidth: 0 }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    legend: { position: 'bottom' },
                    tooltip: { callbacks: { label: c => c.label + ': $' + Number(c.parsed || 0).toFixed(2) } }
                }
            }
        });

        const marginValues = data.categoryMargins || [];
        const hasMargin = marginValues.some(v => Number(v) > 0);
        add('paymentChart', {
            type: 'doughnut',
            data: {
                labels: data.categoryLabels || [],
                datasets: [{
                    data: hasMargin ? marginValues : [1],
                    backgroundColor: hasMargin ? ['#1877f2', '#17b978', '#8250df', '#ff8b1f', '#12a8b4'] : ['#e5edf6'],
                    borderWidth: 0,
                    hoverOffset: 4
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                cutout: '72%',
                plugins: {
                    legend: { display: false },
                    tooltip: { enabled: hasMargin, callbacks: { label: c => c.label + ': ' + Number(c.parsed || 0).toFixed(1) + '%' } }
                }
            }
        });
    }

    function destroyCharts() {
        charts.forEach(c => c.destroy());
        charts = [];
    }

    window.ReportView = { updateProductBars, renderCharts, destroyCharts };

    document.addEventListener('DOMContentLoaded', () => {
        updateProductBars();
        renderCharts();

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

        const periodPanel = document.getElementById('periodPanel');
        if (periodPanel) {
            periodPanel.addEventListener('mousedown', e => e.stopPropagation());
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
        const coarsePointer = window.matchMedia('(pointer: coarse)');
        if (coarsePointer.matches) {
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

        window.addEventListener('popstate', () => {
            const params = new URLSearchParams(window.location.search);
            const start = fromISO(params.get('start'));
            const end = fromISO(params.get('end'));

            picker.setDates(start || { clear: true }, end || { clear: true });
            lastQuery = params.toString();
            updatePeriodLabel();
            loadReport(window.location.pathname + window.location.search, false);
        });

        periodToggle.addEventListener('shown.bs.dropdown', () => {
            if (!coarsePointer.matches) startInput.focus();
        });
        updatePeriodLabel();
    });
})();
