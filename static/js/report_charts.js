(function () {
    let charts = [];
    function updateProductBars() {
        document.querySelectorAll('.product-bar-fill').forEach(bar => {
            const sales = Number(bar.dataset.sales);
            const maxSales = Number(bar.dataset.maxSales);
            const pct = Number.isFinite(sales) && Number.isFinite(maxSales) && maxSales > 0
                ? Math.min(100, Math.max(0, (sales / maxSales) * 100)) : 0;
            bar.style.width = pct + '%';
        });
    }

    function renderCharts() {
        charts.forEach(c => c.destroy());
        charts = [];
        const dataEl = document.getElementById('report-data');
        if (!dataEl || typeof Chart === 'undefined') return;
        let data;
        try { data = JSON.parse(dataEl.textContent || '{}'); }
        catch (e) { console.error('Could not read report chart data.', e); return; }
        
        const money = v => Number(v || 0).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
        const add = (id, config) => {
            const el = document.getElementById(id);
            if (el) charts.push(new Chart(el, config));
        };

        add('salesChart', {
            type: 'line',
            data: { labels: data.dailyLabels || [], datasets: [
                { label: 'Sales', data: data.dailyTotals || [], borderColor: '#1877f2', backgroundColor: 'rgba(24,119,242,.10)',
                  borderWidth: 2, pointRadius: 3, pointHoverRadius: 5, pointBackgroundColor: '#1877f2', fill: false, tension: .32 },
                { label: 'Profit', data: data.dailyProfits || [], borderColor: '#17b978', backgroundColor: 'rgba(23,185,120,.10)',
                  borderWidth: 2, pointRadius: 3, pointHoverRadius: 5, pointBackgroundColor: '#17b978', fill: false, tension: .32 }
            ] },
            options: { responsive: true, maintainAspectRatio: false, interaction: { mode: 'index', intersect: false },
                plugins: { legend: { display: false }, tooltip: { callbacks: { label: c => c.dataset.label + ': $' + money(c.parsed.y) } } },
                scales: { x: { grid: { display: false }, ticks: { color: '#5f789a', maxRotation: 0, autoSkip: true } },
                          y: { beginAtZero: true, grid: { color: '#edf2f8' }, ticks: { color: '#5f789a', callback: v => '$' + v } } } }
        });

        add('dailySalesChart', {
            type: 'bar',
            data: { labels: data.dailyLabels || [], datasets: [{ label: 'Sales ($)', data: data.dailyTotals || [], backgroundColor: '#087cf5', borderRadius: 6 }] },
            options: { responsive: true, maintainAspectRatio: false,
                scales: { x: { title: { display: true, text: 'Date' }, grid: { display: false } },
                          y: { beginAtZero: true, title: { display: true, text: 'Sales Amount ($)' }, ticks: { callback: v => '$' + v } } },
                plugins: { tooltip: { callbacks: { label: c => 'Sales: $' + Number(c.parsed.y || 0).toFixed(2) } } } }
        });

        const payValues = data.paymentTotals || [];
        const hasPay = payValues.some(v => Number(v) > 0);

        add('paymentBreakdownChart', {
            type: 'doughnut',
            data: { labels: data.paymentLabels || [], datasets: [{ data: hasPay ? payValues : [], backgroundColor: ['#123a60', '#58a6ff'], borderWidth: 0 }] },
            options: { responsive: true, maintainAspectRatio: false,
                plugins: { legend: { position: 'bottom' }, tooltip: { callbacks: { label: c => c.label + ': $' + Number(c.parsed || 0).toFixed(2) } } } }
        });

        const marginValues = data.categoryMargins || [];
        const hasMargin = marginValues.some(v => Number(v) > 0);

        add('paymentChart', {
            type: 'doughnut',
            data: { labels: data.categoryLabels || [], datasets: [{ data: hasMargin ? marginValues : [1],
                backgroundColor: hasMargin ? ['#1877f2', '#17b978', '#8250df', '#ff8b1f', '#12a8b4'] : ['#e5edf6'], borderWidth: 0, hoverOffset: 4 }] },
            options: { responsive: true, maintainAspectRatio: false, cutout: '72%',
                plugins: { legend: { display: false }, tooltip: { enabled: hasMargin, callbacks: { label: c => c.label + ': ' + Number(c.parsed || 0).toFixed(1) + '%' } } } }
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
    });
})();
