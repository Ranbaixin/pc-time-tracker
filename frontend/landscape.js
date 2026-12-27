// A procedural panoramic print. Keep the sun and lighthouse circular at every width.
function paintLandscape() {
  const canvas = $('landscape');
  const rect = canvas.getBoundingClientRect();
  if (!rect.width || !rect.height) return;
  const scale = Math.min(2, window.devicePixelRatio || 1);
  const night = document.documentElement.dataset.theme === 'dark';
  const width = Math.round(rect.width * scale),
    height = Math.round(rect.height * scale);
  const key = [width, height, night].join();
  if (canvas.dataset.size === key) return;
  canvas.dataset.size = key;
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext('2d');
  // Scene coordinates: 800 × 200, with extra breathing space to the left.
  const unit = Math.min(height / 200, width / 780);
  ctx.setTransform(unit, 0, 0, unit, width - 800 * unit, height - 200 * unit);
  let seed = 123;
  const rand = () => (seed = Math.imul(16807, seed) >>> 0) / 4294967296;
  const gradient = (y1, y2, colors) => {
    const g = ctx.createLinearGradient(0, y1, 0, y2);
    colors.forEach((c, i) => g.addColorStop(i / (colors.length - 1), c));
    return g;
  };
  const fill = (color, path) => {
    ctx.fillStyle = color;
    ctx.fill(new Path2D(path));
  };
  const disk = (x, y, r, color) => {
    ctx.beginPath();
    ctx.arc(x, y, r, 0, Math.PI * 2);
    ctx.fillStyle = color;
    ctx.fill();
  };
  const shades = night
    ? ['#62617d', '#515773', '#3b475c', '#303951', '#242b40', '#191e31', '#111a24']
    : ['#ffd49f', '#ffbc82', '#ff9f62', '#f37e47', '#d76033', '#a8442d', '#71302a'];
  const sky = night ? ['#1f273d', '#565570', '#bb7765'] : ['#ffcf9f', '#ffe6bf', '#fff4cd'];
  ctx.fillStyle = gradient(-10, 149, sky);
  ctx.fillRect(-width / unit, 200 - height / unit, 800 + width / unit, height / unit);
  const sunX = 504,
    sunY = 77;
  const glow = ctx.createRadialGradient(sunX, sunY, 32, sunX, sunY, 189);
  glow.addColorStop(0, night ? '#faf5f824' : '#fff7cdbb');
  glow.addColorStop(1, '#fff2ce00');
  disk(sunX, sunY, 189, glow);
  disk(sunX, sunY, 38, night ? '#ffe1b4' : '#fffcdf');
  if (night) {
    for (let i = 0; i < 120; i++) disk(rand() * 800, rand() * 88, rand() * 0.9, '#fff7dbbb');
  }
  // Thin wind-swept clouds
  for (const [x, y, w] of [
    [217, 39, 119],
    [345, 61, 57],
    [562, 45, 90],
    [604, 41, 74],
    [660, 23, 119],
    [382, 88, 140],
    [136, 76, 125],
  ]) {
    ctx.save();
    ctx.translate(x, y);
    ctx.scale(w / 100, 1);
    fill(night ? '#ddd9f01a' : '#fffbe663', 'M0 0Q3 -1 18 -2Q27 -2 33 -4Q43 -7 54 -5Q63 -4 65 -3L100 0Z');
    ctx.restore();
  }
  function pine(x, y, h, color) {
    ctx.fillStyle = color;
    ctx.fillRect(x - h * 0.012, y - h, h * 0.024, h * 1.04);
    ctx.beginPath();
    for (const side of [1, -1]) {
      ctx.moveTo(x, y - h);
      for (let j = 1; j <= 11; j++) {
        const branch = (h * j) / 13;
        ctx.lineTo(x + side * branch * (0.14 + rand() * 0.14), y - h + branch);
        ctx.lineTo(x + side * branch * 0.065, y - h + branch * 0.91);
      }
      ctx.lineTo(x, y - h * 0.1);
    }
    ctx.fill();
  }
  function ridge(points, color, roughness, trees = 0, base = 202) {
    const outline = [];
    function segment(x, y, u, v, r) {
      if (u - x < 1) {
        outline.push([x, y]);
        return;
      }
      const a = (x + u) / 2,
        b = (y + v) / 2 + (rand() - 0.5) * r;
      segment(x, y, a, b, r * 0.64);
      segment(a, b, u, v, r * 0.64);
    }
    for (let i = 1; i < points.length; i++) segment(...points[i - 1], ...points[i], roughness);
    ctx.fillStyle = color;
    ctx.beginPath();
    ctx.moveTo(points[0][0], base);
    for (const [x, y] of outline) ctx.lineTo(x, y);
    ctx.lineTo(points.at(-1)[0], base);
    ctx.fill();
    if (trees) {
      for (const [x, y] of outline) if (rand() < 0.43) pine(x, y + 1, (0.18 + rand() ** 3) * trees, color);
    }
  }
  ridge(
    [
      [-30, 91],
      [89, 63],
      [147, 81],
      [219, 50],
      [274, 79],
      [346, 62],
      [386, 81],
      [423, 74],
      [483, 108],
      [572, 74],
      [597, 80],
      [654, 51],
      [699, 67],
      [733, 39],
      [803, 58],
    ],
    gradient(50, 141, [shades[0], sky[2]]),
    11
  );
  ridge(
    [
      [-30, 115],
      [103, 82],
      [200, 99],
      [277, 76],
      [340, 93],
      [381, 88],
      [451, 112],
      [497, 115],
      [554, 98],
      [601, 89],
      [638, 97],
      [716, 66],
      [795, 54],
      [805, 51],
    ],
    gradient(69, 140, [shades[1], shades[0]]),
    8
  );
  ridge(
    [
      [0, 92],
      [85, 110],
      [159, 87],
      [230, 106],
      [297, 94],
      [374, 119],
      [455, 128],
      [521, 134],
      [583, 115],
      [662, 93],
      [728, 96],
      [805, 79],
    ],
    gradient(92, 143, [shades[2], shades[0]]),
    7,
    3
  );
  ridge(
    [
      [0, 90],
      [99, 108],
      [153, 115],
      [227, 108],
      [318, 132],
      [398, 137],
      [443, 150],
      [508, 153],
      [577, 142],
      [628, 123],
      [690, 112],
      [802, 97],
    ],
    gradient(107, 150, [shades[3], shades[1]]),
    5,
    6
  );
  // Lake and sun path
  ctx.fillStyle = gradient(142, 202, night ? ['#ab796e', '#444462'] : ['#ffedb9', '#ffa85f']);
  ctx.fillRect(0, 142, 800, 61);
  for (let i = 0; i < 840; i++) {
    const x = rand() * 800,
      y = 142 + rand() * 60;
    ctx.fillStyle = rand() > 0.5 ? '#fff6cc6b' : '#9a55361a';
    ctx.fillRect(x, y, rand() * 29 + 0.4, rand() * 1.1 + 0.25);
  }
  for (let i = 0; i < 175; i++) {
    const y = rand() * 60;
    ctx.fillStyle = night ? '#ffdda860' : '#fffed5bb';
    ctx.fillRect(sunX + (rand() - 0.5) * (86 - y) * rand() - 6, y + 142, rand() * 15, rand() * 1.2 + 0.3);
  }
  ridge(
    [
      [0, 115],
      [192, 123],
      [247, 128],
      [322, 145],
      [375, 151],
      [409, 154],
      [415, 154],
    ],
    shades[3],
    3,
    5,
    155
  );
  ridge(
    [
      [0, 108],
      [139, 135],
      [213, 142],
      [274, 158],
      [309, 165],
      [346, 173],
    ],
    shades[4],
    4,
    10,
    174
  );
  ridge(
    [
      [0, 107],
      [110, 126],
      [195, 165],
      [239, 170],
      [294, 184],
      [336, 192],
      [355, 202],
    ],
    shades[5],
    5,
    19
  );
  // The tower stands on a promontory, behind the pines.
  ridge(
    [
      [563, 155],
      [608, 149],
      [637, 135],
      [682, 123],
      [749, 126],
      [802, 110],
    ],
    shades[4],
    4,
    5,
    156
  );
  ctx.save();
  ctx.translate(687, 126);
  const ink = shades[6];
  fill(night ? '#b69a86' : '#fff2c7', 'M-8 0L-4 -42H4L8 0Z');
  fill(shades[5], 'M0 0V-42H4L8 0Z');
  fill(
    ink,
    'M-8 -41H8L5 -38H-5Z M-7 -53L0 -59L7 -53Z M-5 -53H5V-42H-5Z M-1 -58V-63H0V-58Z M-4 -26H-2V-21H-4Z M-5 -11H-2V0H-5Z'
  );
  ctx.fillStyle = '#ffdb86';
  ctx.fillRect(-4, -52, 4, 8);
  ctx.fillRect(1, -52, 3, 8);
  fill(ink, 'M7 -13H21L27 -6H7Z M-31 -5L-25 -12H-11L-7 -5Z');
  ctx.fillStyle = night ? '#9c715c' : '#ffdb9d';
  ctx.fillRect(-29, -5, 20, 6);
  ctx.fillRect(8, -6, 17, 7);
  ctx.restore();
  ridge(
    [
      [575, 172],
      [602, 163],
      [625, 159],
      [651, 138],
      [665, 125],
      [705, 123],
      [737, 115],
      [803, 94],
    ],
    gradient(130, 170, [shades[5], shades[4]]),
    6,
    4,
    173
  );
  ridge(
    [
      [550, 202],
      [609, 183],
      [659, 169],
      [698, 147],
      [742, 126],
      [781, 110],
      [806, 92],
    ],
    shades[5],
    5,
    18
  );
  ridge(
    [
      [628, 202],
      [685, 185],
      [749, 151],
      [802, 137],
    ],
    shades[6],
    7,
    30
  );
  for (const [x, y, h] of [
    [722, 149, 30],
    [735, 140, 52],
    [755, 149, 39],
    [772, 150, 98],
    [797, 148, 72],
    [658, 185, 25],
    [686, 181, 41],
    [713, 185, 55],
    [246, 181, 35],
    [219, 181, 49],
    [195, 186, 60],
  ])
    pine(x, y, h, shades[6]);
  // A small sailboat
  fill(ink, 'M443 169h22l-4 3h-14Z M453 168v-21h.8v21Z');
  fill('#fff5d8', 'M451 167h-8l8-17Z M455 167v-15l7 15Z');
  for (let i = 0; i < 6; i++) {
    ctx.fillStyle = '#7b402438';
    ctx.fillRect(447 + rand() * 7, 173 + i * 1.6, rand() * 11, 0.85);
  }
  for (const [x, y, s] of [
    [403, 42, 1],
    [424, 34, 0.69],
    [418, 53, 0.55],
    [566, 68, 0.7],
    [580, 62, 0.46],
  ]) {
    ctx.save();
    ctx.translate(x, y);
    ctx.scale(s, s);
    fill(ink, 'M-9 -4Q-3 -4 0 0Q3 -3 9 -3Q3 -2 0 2Q-4 -2 -9 -4');
    ctx.restore();
  }
  // Fine print grain, drawn just once per size or theme change.
  const bitmap = ctx.getImageData(0, 0, width, height);
  const pixels = bitmap.data;
  for (let i = 0; i < pixels.length; i += 4) {
    const grain = (rand() - 0.5) * 13;
    for (let j = i; j < i + 3; j++) pixels[j] += grain;
  }
  ctx.putImageData(bitmap, 0, 0);
  if (rect.width > 560) {
    const fade = ctx.createLinearGradient(-32, 0, 222, 0);
    fade.addColorStop(0, '#000');
    fade.addColorStop(0.2, '#000');
    fade.addColorStop(1, '#0000');
    ctx.globalCompositeOperation = 'destination-out';
    ctx.fillStyle = fade;
    ctx.fillRect(-width / unit, 200 - height / unit, width / unit + 224, height / unit);
  }
}
