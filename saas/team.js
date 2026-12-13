// Filtering never changes the submitted selection, including hidden matches.
for (const container of document.querySelectorAll('[data-filter]')) {
  const search = container.querySelector('input[type=search]');
  const rows = [...container.querySelectorAll('[data-match]')];
  const empty = container.querySelector('.no-match');
  const count = container.querySelector('output');
  const update = () => {
    const term = search.value.trim().toLowerCase();
    for (const row of rows) row.hidden = !row.textContent.toLowerCase().includes(term);
    empty.hidden = !rows.length || rows.some(row => !row.hidden);
    if (count) count.textContent = '已选 ' + container.querySelectorAll('input:checked').length + ' / ' + rows.length;
  };
  if (rows.length > 1) search.closest('label').hidden = false;
  search.addEventListener('input', update);
  container.addEventListener('change', update);
  window.addEventListener('pageshow', update);
  update();
}
