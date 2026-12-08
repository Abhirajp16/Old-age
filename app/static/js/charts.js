/* Chart.js wrappers - every dashboard chart is created here.

Requires Chart.js (vendored at /static/vendor/chart.umd.js).
*/

const CHART_COLORS = {
  blue: '#1976D2',
  lightBlue: '#64B5F6',
  green: '#2E7D32',
  red: '#C62828',
  amber: '#EF6C00',
  grey: '#90A4AE',
  purple: '#7B1FA2',
};

/* Use the app typeface (Nunito, vendored in css/fonts.css) for chart text. */
if (typeof Chart !== 'undefined' && Chart.defaults && Chart.defaults.font) {
  Chart.defaults.font.family =
    "'Nunito', 'Segoe UI', system-ui, sans-serif";
}

const STATUS_PALETTE = ['#2E7D32', '#C62828', '#EF6C00']; // given, missed, pending

/* Colours that follow the current colour theme (dark / light). */
function chartTheme() {
  const dark = document.documentElement.getAttribute('data-theme') === 'dark';
  return dark ? {
    tick: '#A3B2C8',
    grid: '#25314A',
    slice: '#151D2C',
    tipBg: 'rgba(21, 29, 44, .96)',
    tipTitle: '#E7EDF7',
    tipBody: '#A3B2C8',
  } : {
    tick: '#45506A',
    grid: '#EDF2F9',
    slice: '#FFFFFF',
    tipBg: 'rgba(26, 34, 51, .95)',
    tipTitle: '#FFFFFF',
    tipBody: '#E3EAF4',
  };
}

function makeChart(canvasId, config) {
  const el = document.getElementById(canvasId);
  if (!el || typeof Chart === 'undefined') return null;
  return new Chart(el.getContext('2d'), config);
}

function doughnut(labels, data, colors) {
  const th = chartTheme();
  return {
    type: 'doughnut',
    data: {
      labels: labels,
      datasets: [{
        data: data,
        backgroundColor: colors || STATUS_PALETTE,
        borderWidth: 3,
        borderColor: th.slice,
        hoverOffset: 8,
      }],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      cutout: '62%',
      plugins: {
        legend: {
          position: 'bottom',
          labels: {
            color: th.tick,
            font: { size: 14, weight: '600' },
            padding: 16,
          },
        },
        tooltip: {
          backgroundColor: th.tipBg,
          titleColor: th.tipTitle,
          bodyColor: th.tipBody,
          titleFont: { size: 15 },
          bodyFont: { size: 14 },
        },
      },
    },
  };
}

function stackedBar(labels, datasets) {
  const th = chartTheme();
  return {
    type: 'bar',
    data: { labels: labels, datasets: datasets },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      scales: {
        x: {
          stacked: true,
          grid: { display: false },
          ticks: { color: th.tick, font: { size: 13 } },
        },
        y: {
          stacked: true,
          beginAtZero: true,
          ticks: { precision: 0, color: th.tick, font: { size: 13 } },
          grid: { color: th.grid },
        },
      },
      plugins: {
        legend: {
          position: 'bottom',
          labels: {
            color: th.tick,
            font: { size: 13, weight: '600' },
            padding: 14,
          },
        },
        tooltip: {
          backgroundColor: th.tipBg,
          titleColor: th.tipTitle,
          bodyColor: th.tipBody,
        },
      },
    },
  };
}

function hBar(labels, data, reorder) {
  const th = chartTheme();
  const ds = [{
    label: 'Units in stock',
    data: data,
    backgroundColor: data.map((v, i) =>
      reorder && v <= reorder[i] ? '#EF6C00' : '#1976D2'),
    borderRadius: 6,
    barThickness: 18,
  }];
  return {
    type: 'bar',
    data: { labels: labels, datasets: ds },
    options: {
      indexAxis: 'y',
      responsive: true,
      maintainAspectRatio: false,
      scales: {
        x: { beginAtZero: true,
             ticks: { precision: 0, color: th.tick, font: { size: 13 } },
             grid: { color: th.grid } },
        y: { grid: { display: false }, ticks: { color: th.tick, font: { size: 13 } } },
      },
      plugins: {
        legend: { display: false },
        tooltip: {
          backgroundColor: th.tipBg,
          titleColor: th.tipTitle,
          bodyColor: th.tipBody,
          callbacks: {
            afterLabel: (ctx) => reorder && reorder[ctx.dataIndex] !== undefined
              ? 'Re-order level: ' + reorder[ctx.dataIndex] : '',
          },
        },
      },
    },
  };
}

function bar(labels, data, label, color) {
  const th = chartTheme();
  return {
    type: 'bar',
    data: {
      labels: labels,
      datasets: [{
        label: label || tt('Count'),
        data: data,
        backgroundColor: color || '#1976D2',
        borderRadius: 7,
        maxBarThickness: 42,
      }],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      scales: {
        x: { grid: { display: false }, ticks: { color: th.tick, font: { size: 13 } } },
        y: { beginAtZero: true, ticks: { precision: 0, color: th.tick, font: { size: 13 } },
             grid: { color: th.grid } },
      },
      plugins: {
        legend: { display: false },
        tooltip: {
          backgroundColor: th.tipBg,
          titleColor: th.tipTitle,
          bodyColor: th.tipBody,
          titleFont: { size: 15 },
          bodyFont: { size: 14 },
        },
      },
    },
  };
}

/* Build all charts declared in the page via window.CHART_SPECS.
   They are kept in a list so the whole set can be rebuilt with the
   new colours whenever the colour theme changes.                    */
const builtCharts = [];

function renderAllCharts() {
  builtCharts.forEach(c => { try { c.destroy(); } catch (e) {} });
  builtCharts.length = 0;
  if (!window.CHART_SPECS || typeof Chart === 'undefined') return;

  window.CHART_SPECS.forEach(spec => {
    let cfg = null;
    if (spec.kind === 'doughnut') {
      cfg = doughnut(spec.labels, spec.data, spec.colors);
    } else if (spec.kind === 'stackedBar') {
      cfg = stackedBar(spec.labels, [
        { label: tt('Given'), data: spec.given,
          backgroundColor: '#2E7D32', borderRadius: 4 },
        { label: tt('Missed'), data: spec.missed,
          backgroundColor: '#C62828', borderRadius: 4 },
        { label: tt('Not yet given'), data: spec.pending,
          backgroundColor: '#EF6C00', borderRadius: 4 },
      ]);
    } else if (spec.kind === 'hBar') {
      cfg = hBar(spec.labels, spec.data, spec.reorder);
    } else if (spec.kind === 'bar') {
      cfg = bar(spec.labels, spec.data, spec.label, spec.color);
    }
    const chart = cfg ? makeChart(spec.canvas, cfg) : null;
    if (chart) builtCharts.push(chart);
  });
}

document.addEventListener('DOMContentLoaded', renderAllCharts);

/* Only repaint on a theme switch once the first render has happened,
   otherwise the two listeners would build the charts twice. */
document.addEventListener('themechange', () => {
  if (builtCharts.length) renderAllCharts();
});
