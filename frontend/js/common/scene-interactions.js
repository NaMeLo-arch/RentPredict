// 桌面側邊窗景、盆栽／小貓與預測成功搬家車彩蛋
const plantFlowers = ["🌼", "🌸", "🌻", "🌷", "🌺", "🪻"];

let plantInteractionCount = 0;
let lastPlantFlowerIndex = -1;
let truckStartTimer = null;

function replaySceneReaction(button) {
  if (!button) return;
  button.classList.remove("is-reacting");
  void button.offsetWidth;
  button.classList.add("is-reacting");
  setTimeout(() => button.classList.remove("is-reacting"), 680);
}

function playMovingTruck() {
  const truck = document.getElementById("moving-truck");
  if (!truck || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;

  truck.classList.remove("is-driving");
  void truck.offsetWidth;
  truck.classList.add("is-driving");
  truck.addEventListener("animationend", () => {
    truck.classList.remove("is-driving");
  }, { once: true });
}

function initSceneInteractions() {
  const plantButton = document.getElementById("plant-interaction");
  const plantSpot = plantButton?.closest(".plant-spot");
  const plantBloom = document.getElementById("plant-bloom");
  plantButton?.addEventListener("click", () => {
    plantInteractionCount += 1;
    replaySceneReaction(plantButton);

    if (plantInteractionCount % 3 === 0 && plantSpot && plantBloom) {
      let flowerIndex = Math.floor(Math.random() * plantFlowers.length);
      if (plantFlowers.length > 1 && flowerIndex === lastPlantFlowerIndex) {
        flowerIndex = (flowerIndex + 1 + Math.floor(Math.random() * (plantFlowers.length - 1))) % plantFlowers.length;
      }
      lastPlantFlowerIndex = flowerIndex;
      plantBloom.textContent = plantFlowers[flowerIndex];
      plantSpot.classList.remove("is-blooming");
      void plantSpot.offsetWidth;
      plantSpot.classList.add("is-blooming");
      setTimeout(() => plantSpot.classList.remove("is-blooming"), 2500);
    }
  });

  const catButton = document.getElementById("cat-interaction");
  const catSpot = catButton?.closest(".cat-spot");
  catButton?.addEventListener("click", () => {
    replaySceneReaction(catButton);
    if (!catSpot) return;
    catSpot.classList.remove("is-petting");
    void catSpot.offsetWidth;
    catSpot.classList.add("is-petting");
    setTimeout(() => catSpot.classList.remove("is-petting"), 1000);
  });
  catButton?.addEventListener("pointermove", event => {
    const bounds = catButton.getBoundingClientRect();
    const horizontalRatio = Math.min(
      1,
      Math.max(0, (event.clientX - bounds.left) / Math.max(bounds.width, 1))
    );
    const tilt = (horizontalRatio - 0.5) * 10;
    catButton.style.setProperty("--character-tilt", `${tilt.toFixed(1)}deg`);
  });
  catButton?.addEventListener("pointerleave", () => {
    catButton.style.setProperty("--character-tilt", "0deg");
  });

  document.addEventListener("rentPrediction:success", () => {
    if (truckStartTimer !== null) clearTimeout(truckStartTimer);
    truckStartTimer = setTimeout(() => {
      truckStartTimer = null;
      playMovingTruck();
    }, 900);
  });
}
