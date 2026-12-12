const field = document.querySelector('#text');
function updateCounter() {
    document.querySelector('#counter').textContent = field.value.length + ' / 3000';
}
field.addEventListener('input', updateCounter);
for (const button of document.querySelectorAll('[data-sample]')) {
    button.addEventListener('click', () => {
        field.value = button.dataset.sample;
        field.focus();
        updateCounter();
    });
}
field.form.addEventListener('submit', () => field.form.querySelector('button').disabled = true);
window.addEventListener('pageshow', () => {
    field.form.querySelector('button').disabled = false;
    updateCounter();
});
