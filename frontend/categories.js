function sceneColor(index) {
  return 'hsl(' + Math.round((255 + index * 137.508) % 360) + ' 64% 54%)';
}

function renderCategoryDetails(category, total, scenes, colors) {
  $('category-title').textContent = category + ' · 使用场景';
  $('category-total').textContent = categorySnapshot.date + ' · 分类合计 ' + fmtDuration(total);
  const sceneRows = scenes.map((scene, index) => {
    const row = document.createElement('tr');
    const color = document.createElement('span');
    color.className = 'category-swatch';
    color.style.backgroundColor = colors[index];
    color.setAttribute('aria-hidden', 'true');
    row.insertCell().append(color, scene.scene);
    row.insertCell().textContent = scene.process_name;
    row.insertCell().textContent = fmtDuration(scene.total_seconds);
    row.insertCell().textContent = ((100 * scene.total_seconds) / total).toFixed(1) + '%';
    return row;
  });
  $('category-scenes').replaceChildren(...sceneRows);
  const apps = categorySnapshot.applications_by_category?.[category] || [];
  $('category-apps').replaceChildren(
    ...apps.map((app) => {
      const row = document.createElement('tr');
      row.insertCell().textContent = app.process_name;
      row.insertCell().textContent = fmtDuration(app.total_seconds);
      return row;
    })
  );
}

function categoryArcColor(context, color) {
  return categorySelection?.name === context.chart.data.labels[context.dataIndex] ? 'transparent' : color;
}

function categorySceneSegments(start, end, scenes) {
  const total = scenes.reduce((sum, scene) => sum + scene.total_seconds, 0);
  let cursor = start;
  return scenes.map((scene, index) => {
    const next = index === scenes.length - 1 ? end : cursor + ((end - start) * scene.total_seconds) / total;
    const segment = [cursor, next];
    cursor = next;
    return segment;
  });
}

function fillCategoryArc(ctx, x, y, inner, outer, start, end, color) {
  ctx.beginPath();
  ctx.arc(x, y, outer, start, end);
  ctx.arc(x, y, inner, end, start, true);
  ctx.closePath();
  ctx.fillStyle = color;
  ctx.fill();
}

function drawCategoryScenes(chart) {
  if (!categorySelection) return;
  const { name, offset, split } = categorySelection;
  const index = chart.data.labels.indexOf(name);
  if (index < 0) return;
  const { x, y, startAngle, endAngle, innerRadius, outerRadius } = chart.getDatasetMeta(0).data[index];
  const midpoint = (startAngle + endAngle) / 2;
  const cx = x + Math.cos(midpoint) * offset;
  const cy = y + Math.sin(midpoint) * offset;
  const scenes = categorySnapshot.scenes_by_category[name];
  const ctx = chart.ctx;
  ctx.save();
  fillCategoryArc(
    ctx,
    cx,
    cy,
    innerRadius,
    outerRadius,
    startAngle,
    endAngle,
    categoryColors[index % categoryColors.length]
  );
  const reveal = startAngle + (endAngle - startAngle) * split;
  const background = getComputedStyle(chart.canvas).getPropertyValue('--card-bg').trim();
  for (const [i, [start, end]] of categorySceneSegments(startAngle, endAngle, scenes).entries()) {
    if (start >= reveal) break;
    fillCategoryArc(ctx, cx, cy, innerRadius, outerRadius, start, Math.min(end, reveal), sceneColor(i));
    if (i > 0) {
      ctx.beginPath();
      ctx.moveTo(cx + Math.cos(start) * innerRadius, cy + Math.sin(start) * innerRadius);
      ctx.lineTo(cx + Math.cos(start) * outerRadius, cy + Math.sin(start) * outerRadius);
      ctx.strokeStyle = background;
      ctx.lineWidth = 1.5;
      ctx.stroke();
    }
  }
  ctx.restore();
}

function updateCategoryLegend() {
  const buttons = $('category-legend').querySelectorAll('button');
  buttons.forEach((button) =>
    button.setAttribute('aria-expanded', String(button.dataset.category === categorySelection?.name))
  );
}

function closeCategoryDetails() {
  if (categorySelection?.frame) cancelAnimationFrame(categorySelection.frame);
  categorySelection = undefined;
  $('category-details').hidden = true;
  updateCategoryLegend();
  categoryChart?.update('none');
}

function openCategoryDetails(category) {
  if (categorySelection?.name === category) {
    closeCategoryDetails();
    return;
  }
  const total = categorySnapshot.categories[category];
  const scenes = categorySnapshot.scenes_by_category?.[category];
  if (!total || !scenes?.length) return;
  if (categorySelection?.frame) cancelAnimationFrame(categorySelection.frame);
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const selection = {
    name: category,
    offset: reducedMotion ? 8 : 0,
    split: reducedMotion ? 1 : 0,
    frame: undefined,
  };
  categorySelection = selection;
  renderCategoryDetails(
    category,
    total,
    scenes,
    scenes.map((_, index) => sceneColor(index))
  );
  $('category-details').hidden = false;
  updateCategoryLegend();
  categoryChart?.update('none');
  if (reducedMotion || !categoryChart) return;

  const started = performance.now();
  const ease = (progress) => 1 - (1 - Math.max(0, Math.min(1, progress))) ** 3;
  const tick = (timestamp) => {
    const elapsed = timestamp - started;
    selection.offset = 8 * ease(elapsed / 230);
    selection.split = ease((elapsed - 230) / 430);
    categoryChart.draw();
    selection.frame = elapsed < 660 ? requestAnimationFrame(tick) : undefined;
  };
  selection.frame = requestAnimationFrame(tick);
}

const categoryColors = palette;
let categorySnapshot, categorySelection;
let allCategories = false;

function initCategoryChart() {
  categoryChart = new Chart($('chart-categories'), {
    type: 'doughnut',
    data: {
      labels: [],
      datasets: [
        {
          data: [],
          cutout: '70%',
          borderRadius: 3,
          borderWidth: 2,
          backgroundColor: (ctx) =>
            categoryArcColor(ctx, categoryColors[ctx.dataIndex % categoryColors.length]),
          borderColor: (ctx) => categoryArcColor(ctx, css('card-bg')),
        },
      ],
    },
    options: {
      layout: { padding: 10 },
      onClick: (_, items, chart) => {
        if (items.length) openCategoryDetails(chart.data.labels[items[0].index]);
      },
      plugins: {
        tooltip: { callbacks: { title: () => '', label: (ctx) => ctx.label + '  ' + fmtDuration(ctx.raw) } },
      },
    },
    plugins: [{ id: 'inlineCategoryScenes', afterDatasetsDraw: drawCategoryScenes }],
  });
}
function toggleCategories() {
  allCategories = !allCategories;
  renderCategoryLegend();
}
function renderCategoryLegend() {
  const categories = categorySnapshot.categories;
  const labels = Object.keys(categories);
  const sum = Object.values(categories).reduce((a, b) => a + b, 0);
  const toggle = $('expand-categories');
  toggle.hidden = labels.length <= 5;
  toggle.textContent = allCategories ? '收起' : '全部分类';
  toggle.setAttribute('aria-expanded', String(allCategories));
  $('category-count').innerHTML = `<b>${labels.length}</b>个分类`;
  const list = $('category-legend');
  if (!sum) {
    set('category-legend', '暂无分类记录');
    return;
  }
  const focus = list.contains(document.activeElement) ? document.activeElement.dataset.category : null;
  const buttons = labels.map((name, i) => {
    const b = document.createElement('button');
    b.dataset.category = name;
    b.hidden = i >= 5 && !allCategories && name !== categorySelection?.name;
    b.setAttribute('aria-controls', 'category-details');
    b.title = name + ' · ' + fmtDuration(categories[name]);
    b.disabled = !categorySnapshot.scenes_by_category?.[name]?.length;
    b.innerHTML = `<span class="category-swatch" style="background:${palette[i % palette.length]}"></span>${escapeHtml(name)}
      <span class="percent">${((100 * categories[name]) / sum).toFixed(1)}%</span>`;
    b.addEventListener('click', () => openCategoryDetails(name));
    return b;
  });
  list.replaceChildren(...buttons);
  updateCategoryLegend();
  buttons.find((b) => b.dataset.category === focus)?.focus({ preventScroll: true });
}
function loadCategories() {
  return read('分类占比', '/stats/categories?date=' + selectedDate, (data) => {
    categorySnapshot = data;
    if (categoryChart) {
      categoryChart.data.labels = Object.keys(data.categories);
      categoryChart.data.datasets[0].data = Object.values(data.categories);
    }
    if (categorySelection) {
      const name = categorySelection.name;
      const scenes = data.scenes_by_category?.[name];
      if (scenes?.length)
        renderCategoryDetails(
          name,
          data.categories[name],
          scenes,
          scenes.map((_, i) => sceneColor(i))
        );
      else closeCategoryDetails();
    }
    renderCategoryLegend();
    categoryChart?.update('none');
  });
}
