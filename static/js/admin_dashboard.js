function toggleDateRange() {
    const period = document.getElementById('dashboardPeriod').value;
    document.getElementById('customDateRange').hidden = period !== 'custom';
}

window.toggleDateRange = toggleDateRange;

document.addEventListener('DOMContentLoaded', function () {
    const dataEl = document.getElementById('dashboard-data');
    if (!dataEl) return;
    const data = JSON.parse(dataEl.textContent);

    const salesCanvas = document.getElementById('dashboardSalesChart');
    const paymentCanvas = document.getElementById('dashboardPaymentChart');

    if (typeof Chart === 'undefined') {
        console.error('Chart.js failed to load.');
        return;
    }

    new Chart(salesCanvas, {
        type: 'line',
        data: {
            labels: data.labels,
            datasets: [{
                label: 'Sales',
                data: data.sales,
                borderColor: '#1877f2',
                backgroundColor: 'rgba(24,119,242,.10)',
                borderWidth: 2,
                pointRadius: 4,
                pointHoverRadius: 6,
                tension: 0.32,
                fill: true
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: { display: false },
                tooltip: {
                    callbacks: {
                        label: context => 'Sales: $' + Number(context.parsed.y).toFixed(2)
                    }
                }
            },
            scales: {
                x: { grid: { display: false } },
                y: {
                    beginAtZero: true,
                    ticks: { callback: value => '$' + value }
                }
            }
        }
    });

    const paymentValues = [Number(data.cash), Number(data.card)];
    const hasPayments = paymentValues.some(value => value > 0);
    if (!hasPayments) {
        document.getElementById('paymentEmpty').classList.remove('d-none');
    }

    new Chart(paymentCanvas, {
        type: 'doughnut',
        data: {
            labels: ['Cash', 'Card'],
            datasets: [{
                data: hasPayments ? paymentValues : [],
                backgroundColor: ['#123a60', '#58a6ff'],
                borderWidth: 0,
                hoverOffset: 4
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            cutout: '62%',
            plugins: {
                legend: { display: false },
                tooltip: {
                    callbacks: {
                        label: context => context.label + ': $' + Number(context.parsed).toFixed(2)
                    }
                }
            }
        }
    });
});
