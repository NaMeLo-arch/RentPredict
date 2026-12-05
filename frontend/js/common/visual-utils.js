// Shared drawing primitives; each page keeps its own data, timing and formatting.
window.RentVisuals = (() => {
  const motion = window.matchMedia("(prefers-reduced-motion: reduce)");

  function svgNode(name, attributes = {}, text = "") {
    const node = document.createElementNS("http://www.w3.org/2000/svg", name);
    Object.entries(attributes).forEach(([key, value]) => node.setAttribute(key, value));
    node.textContent = text;
    return node;
  }

  function linePath(points, x, y, key, transform = Number) {
    return points.map((point, index) => `${index ? "L" : "M"}${x(point, index).toFixed(2)},${y(transform(point[key])).toFixed(2)}`).join(" ");
  }

  function animateValue(element, value, format, startRatio = .9) {
    const target = value === null || value === undefined || value === "" ? NaN : Number(value);
    cancelAnimationFrame(element.countFrame);
    if (!Number.isFinite(target)) {
      delete element.dataset.value;
      element.textContent = format(value);
      return;
    }
    const previous = Number(element.dataset.value);
    const from = Number.isFinite(previous) ? previous : target * startRatio;
    element.dataset.value = String(target);
    if (motion.matches || from === target) {
      element.textContent = format(target);
      return;
    }
    const begin = performance.now();
    const step = now => {
      const progress = Math.min(1, Math.max(0, now - begin) / 800);
      element.textContent = format(from + (target - from) * (1 - (1 - progress) ** 3));
      element.countFrame = progress < 1 ? requestAnimationFrame(step) : null;
    };
    element.countFrame = requestAnimationFrame(step);
  }

  function whenVisible(element, callback) {
    if (!("IntersectionObserver" in window)) { callback(); return null; }
    const observer = new IntersectionObserver(entries => {
      if (!entries.some(entry => entry.isIntersecting)) return;
      observer.disconnect();
      callback();
    }, { threshold: .25 });
    observer.observe(element);
    return observer;
  }

  function setupReveal(selector, staggerContainer) {
    if (motion.matches || !("IntersectionObserver" in window)) return;
    const observer = new IntersectionObserver(entries => {
      entries.forEach(entry => {
        if (!entry.isIntersecting) return;
        entry.target.classList.add("is-visible");
        observer.unobserve(entry.target);
      });
    }, { threshold: .08, rootMargin: "0px 0px -40px 0px" });
    document.querySelectorAll(selector).forEach((element, index) => {
      element.classList.add("reveal");
      if (element.closest(staggerContainer)) element.style.setProperty("--reveal-delay", `${index * .07}s`);
      observer.observe(element);
    });
  }

  function cancelPlotReveal(svg) {
    svg.revealAnimation?.cancel();
    svg.revealObserver?.disconnect();
  }

  function revealPlot(svg, rect, duration) {
    rect.style.transform = "";
    if (motion.matches || typeof rect.animate !== "function") return;
    rect.style.transformOrigin = "0px 0px";
    svg.revealAnimation = rect.animate(
      [{ transform: "scaleX(0)" }, { transform: "scaleX(1)" }],
      { duration, easing: "cubic-bezier(0.333333, 1, 0.666667, 1)" }
    );
  }

  return Object.freeze({ svgNode, linePath, animateValue, whenVisible, setupReveal, cancelPlotReveal, revealPlot });
})();
