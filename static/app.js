(function () {
  const filtro = document.getElementById('filtro');
  const chips = document.querySelectorAll('.chip');
  let estado = 'todos';

  const aplicar = () => {
    const q = filtro ? filtro.value.trim().toLowerCase() : '';
    document.querySelectorAll('#tabla tbody tr').forEach((tr) => {
      const texto = tr.textContent.toLowerCase().includes(q);
      const porEstado = estado === 'todos' || tr.dataset.status === estado;
      tr.style.display = texto && porEstado ? '' : 'none';
    });
  };

  if (filtro) filtro.addEventListener('input', aplicar);
  chips.forEach((chip) => {
    chip.addEventListener('click', () => {
      chips.forEach((c) => c.classList.remove('activo'));
      chip.classList.add('activo');
      estado = chip.dataset.f;
      aplicar();
    });
  });

  const host = document.getElementById('spark');
  const dataEl = document.getElementById('datos-historial');
  if (!host || !dataEl) return;

  let data = [];
  try {
    data = JSON.parse(dataEl.textContent);
  } catch (e) {
    return;
  }
  data = data.filter((d) => d.health_pct !== null && d.health_pct !== undefined);
  if (data.length < 2) return;

  const threshold = parseFloat(host.dataset.threshold || '80');
  const W = 600, H = 170, padL = 38, padR = 14, padT = 14, padB = 26;
  const values = data.map((d) => d.health_pct);
  const min = Math.min.apply(null, values.concat([threshold])) - 4;
  const max = Math.max.apply(null, values.concat([threshold])) + 4;
  const span = max - min || 1;

  const x = (i) => padL + (W - padL - padR) * (i / (data.length - 1));
  const y = (v) => padT + (H - padT - padB) * (1 - (v - min) / span);

  const pts = data.map((d, i) => x(i).toFixed(1) + ',' + y(d.health_pct).toFixed(1)).join(' ');
  const area = padL + ',' + y(min) + ' ' + pts + ' ' + x(data.length - 1) + ',' + y(min);
  const yT = y(threshold);
  const fmt = (s) => (s || '').slice(0, 10);

  host.innerHTML =
    '<svg viewBox="0 0 ' + W + ' ' + H + '">' +
    '<line class="axis" x1="' + padL + '" y1="' + padT + '" x2="' + padL + '" y2="' + (H - padB) + '"/>' +
    '<line class="axis" x1="' + padL + '" y1="' + (H - padB) + '" x2="' + (W - padR) + '" y2="' + (H - padB) + '"/>' +
    '<line x1="' + padL + '" y1="' + yT + '" x2="' + (W - padR) + '" y2="' + yT +
    '" stroke="#c0392b" stroke-width="1" stroke-dasharray="5 4"/>' +
    '<text class="lbl" x="2" y="' + (yT + 4) + '" fill="#c0392b">' + threshold + '%</text>' +
    '<polygon class="area" points="' + area + '"/>' +
    '<polyline class="line" points="' + pts + '"/>' +
    data.map((d, i) => '<circle class="pt" cx="' + x(i).toFixed(1) + '" cy="' +
      y(d.health_pct).toFixed(1) + '" r="3"><title>' + fmt(d.measured_at) + ': ' +
      d.health_pct + '%</title></circle>').join('') +
    '<text class="lbl" x="' + padL + '" y="' + (H - 7) + '">' + fmt(data[0].measured_at) + '</text>' +
    '<text class="lbl" x="' + (W - padR) + '" y="' + (H - 7) +
    '" text-anchor="end">' + fmt(data[data.length - 1].measured_at) + '</text>' +
    '</svg>';
})();
