const addLine = document.getElementById('add-line');
if (addLine) {
    addLine.addEventListener('click', () => {
        const lines = document.getElementById('receipt-lines');
        if (lines.children.length >= 100) return;
        const row = lines.firstElementChild.cloneNode(true);
        row.querySelectorAll('input').forEach(input => { input.value = ''; });
        lines.appendChild(row);
    });
}
