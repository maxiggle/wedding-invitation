import { ringsEmblem } from "./icons";

/** Rings emblem + thin progress bar driven by real loading progress. */
export class Loader {
  private el = document.getElementById("loader")!;
  private bar = this.el.querySelector(".bar i") as HTMLElement;
  private done = 0;
  private total = 0;

  constructor() {
    this.el.querySelector(".emblem")!.innerHTML = ringsEmblem;
  }

  /** Register `n` more units of work. */
  add(n: number) { this.total += n; this.render(); }
  tick(n = 1) { this.done = Math.min(this.total, this.done + n); this.render(); }
  /** Wrap a promise so it counts as one unit. */
  track<T>(p: Promise<T>): Promise<T> {
    this.add(1);
    return p.finally(() => this.tick());
  }
  get fraction() { return this.total ? this.done / this.total : 0; }

  private render() {
    this.bar.style.transform = `scaleX(${this.fraction.toFixed(3)})`;
    this.el.setAttribute("aria-valuenow", String(Math.round(this.fraction * 100)));
  }

  showError(title: string, problems: string[]) {
    this.el.classList.add("has-error");
    const box = this.el.querySelector(".error") as HTMLElement;
    box.hidden = false;
    box.innerHTML = `<h2></h2><ul></ul><p style="margin:10px 0 0;opacity:.8">If you're the couple or their planner: fix <code>config.json</code> and reload.</p>`;
    box.querySelector("h2")!.textContent = title;
    const ul = box.querySelector("ul")!;
    for (const p of problems) { const li = document.createElement("li"); li.textContent = p; ul.appendChild(li); }
  }
}
