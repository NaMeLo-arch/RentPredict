// 吐司訊息
function showToast(message) {
  const container = document.getElementById("toast-container");
  const toast = document.createElement("div");
  toast.className = "toast-message";
  toast.textContent = message;

  container.appendChild(toast);

  // 動畫結束後自動移除 DOM 節點，避免累積過多標籤
  setTimeout(() => {
    toast.remove();
  }, 2500);
}

const canvas = document.getElementById('bgCanvas');
const ctx = canvas?.getContext('2d');
const canvasMotionQuery = window.matchMedia("(prefers-reduced-motion: reduce)");
let width = 0;
let height = 0;
let isNight = false;
let objects = []; // 存放雲朵或星星的陣列
let currentParticleColor = '255, 255, 255';
let canvasAnimationFrameId = null;
let canvasResizeTimerId = null;
let canvasAnimationRunning = false;
let canvasLifecycleInitialized = false;

// 定義一個統一的切換函數，讓 Canvas 知道現在要畫什麼
function updateCanvasTheme() {
  isNight = document.body.classList.contains("dark-mode");
    
  // 在切換時才去抓一次 CSS 顏色，不要放在 draw 裡
  const rootStyle = getComputedStyle(document.body);
  currentParticleColor = rootStyle.getPropertyValue('--canvas-particle-color').trim() || '255, 255, 255';

  if (width > 0 && height > 0) initObjects();
  if (!canvasAnimationRunning && !document.hidden) renderCanvasFrame(false);
}

// 初始化畫布大小
function resize() {
  if (!canvas || !ctx) return;
  width = window.innerWidth;
  height = window.innerHeight;
  const pixelRatio = Math.min(window.devicePixelRatio || 1, 1.5);
  canvas.width = Math.round(width * pixelRatio);
  canvas.height = Math.round(height * pixelRatio);
  ctx.setTransform(pixelRatio, 0, 0, pixelRatio, 0, 0);
  initObjects();
  if (!canvasAnimationRunning && !document.hidden) renderCanvasFrame(false);
}

// 根據主題初始化「分身」
function initObjects() {
  objects = [];
  const count = isNight ? 175 : 12; // 星星要多，雲朵要少
  
  for (let i = 0; i < count; i++) {
    if (!isNight) {
      let cloud = {
        x: Math.random() * width * 1.5,
        y: Math.random() * height * 0.9,
        speed: Math.random() * 0.2 + 0.1,
        scale: Math.random() * 0.8 + 0.6,
        opacity: Math.random() * 0.4 + 0.4,
        parts: []
      };
      // 雲由 4~9 個圓組成
      let partsCount = Math.floor(Math.random() * 6) + 4;
      for(let j = 0; j < partsCount; j++){
        cloud.parts.push({
          offsetX: j * (Math.random() * 25 + 20),
          offsetY: Math.random() * 40 - 20,
          size: Math.random() * 60 + 30
        });
      }
      objects.push(cloud);
    } else {
      objects.push({
        x: Math.random() * width * 1.4,
        y: Math.random() * height * 0.9, // 只出現在上半部
        size: Math.random() * 2 + 1, // 星星小，雲朵大
        speed: 0.1, // 移動速度
        opacity: Math.random()
      });
    }
  }
}

function renderCanvasFrame(shouldAnimate) {
  if (!ctx) return;
  ctx.clearRect(0, 0, width, height);

  objects.forEach(obj => {
    ctx.fillStyle = `rgba(${currentParticleColor}, ${isNight ? obj.opacity : 0.8})`;

    if (isNight) {
      ctx.beginPath();
      ctx.arc(obj.x, obj.y, obj.size, 0, Math.PI * 2);
      ctx.fill();
      if (shouldAnimate) {
        obj.opacity = Math.min(1, Math.max(0.2, obj.opacity + (Math.random() - 0.5) * 0.05));
      }
    } else {
      ctx.globalAlpha = obj.opacity;
      obj.parts.forEach(part => {
        ctx.beginPath();
        ctx.arc(
          obj.x + part.offsetX * obj.scale,
          obj.y + part.offsetY * obj.scale,
          part.size * obj.scale,
          0,
          Math.PI * 2
        );
        ctx.fill();
      });
      ctx.globalAlpha = 1;
    }

    if (shouldAnimate) {
      obj.x -= obj.speed;
      if (obj.x < -200) obj.x = width + 180;
    }
  });
}

function draw() {
  if (!canvasAnimationRunning) return;
  renderCanvasFrame(true);
  canvasAnimationFrameId = requestAnimationFrame(draw);
}

function stopCanvasAnimation() {
  canvasAnimationRunning = false;
  if (canvasAnimationFrameId !== null) cancelAnimationFrame(canvasAnimationFrameId);
  canvasAnimationFrameId = null;
}

function startCanvasAnimation() {
  if (!ctx || canvasAnimationRunning || document.hidden || canvasMotionQuery.matches) return;
  canvasAnimationRunning = true;
  draw();
}

function syncCanvasMotion() {
  if (document.hidden || canvasMotionQuery.matches) {
    stopCanvasAnimation();
    if (!document.hidden) renderCanvasFrame(false);
    return;
  }
  startCanvasAnimation();
}

function scheduleCanvasResize() {
  if (canvasResizeTimerId !== null) clearTimeout(canvasResizeTimerId);
  canvasResizeTimerId = setTimeout(() => {
    canvasResizeTimerId = null;
    resize();
  }, 160);
}

function initCanvasBackground() {
  if (!canvas || !ctx || canvasLifecycleInitialized) return;
  canvasLifecycleInitialized = true;
  updateCanvasTheme();
  resize();
  syncCanvasMotion();

  window.addEventListener("resize", scheduleCanvasResize, { passive: true });
  document.addEventListener("visibilitychange", syncCanvasMotion);
  if (typeof canvasMotionQuery.addEventListener === "function") {
    canvasMotionQuery.addEventListener("change", syncCanvasMotion);
  } else {
    canvasMotionQuery.addListener(syncCanvasMotion);
  }
}
