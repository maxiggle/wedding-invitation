import {
  BoxGeometry, Color, Group, Mesh, MeshBasicMaterial, MeshStandardMaterial, PCFShadowMap, PerspectiveCamera,
  PlaneGeometry, Scene, SRGBColorSpace, Vector3, WebGLRenderer, NoToneMapping, type Texture,
} from "three";
import type { CoupleConfig } from "./config/schema";
import { guestGreeting, resolveAsset } from "./config/load";
import { Director } from "./camera/director";
import { buildShots, moveOpts, type SceneData, type Shots } from "./camera/shots";
import { Post } from "./post/composer";
import { FrameMonitor, initialTier, TIERS, type Tier, type TierName } from "./post/tiers";
import { Butterfly } from "./scene/butterfly";
import { CoupleBillboard } from "./scene/couple";
import { PhotoFlowers } from "./scene/photoFlowers";
import { Doors } from "./scene/doors";
import { buildGraybox, buildGrayboxLights } from "./scene/graybox";
import { hideBakedGraybox, loadBakedStage, updateFloretScale, type BakedStage } from "./scene/stage";
import { GradeEffect, loadGradeLUT, type GradeMeta } from "./post/grade";
import { longDate, makeCardTexture, makeNamesTexture, NAMES_ASPECT, timeText } from "./scene/textures";
import { icons } from "./ui/icons";
import { Sheets, type SheetName } from "./ui/sheets";

export type State = "loading" | "doors" | "opening" | "flyback" | "stage" | "toInvite" | "invite" | "hold" | "toStage";

const params = new URLSearchParams(location.search);
const v3 = (a: number[]) => new Vector3(a[0], a[1], a[2]);

export class App {
  readonly renderer: WebGLRenderer;
  readonly scene = new Scene();
  readonly camera = new PerspectiveCamera(40, 1, 0.03, 60);
  readonly director: Director;
  readonly shots: Shots;
  readonly post: Post;
  readonly doors: Doors;
  couple!: CoupleBillboard;
  photoFlowers: PhotoFlowers | null = null;
  readonly butterfly: Butterfly;
  readonly sheets: Sheets;
  private card = new Group();
  private names!: Mesh;
  private cardText!: Texture;
  private baked: BakedStage | null = null;
  state: State = "loading";
  tier: Tier;
  private monitor: FrameMonitor;
  readonly reducedMotion: boolean;
  private seq = 0;
  private time = 0;
  private last = performance.now();
  private flybackStarted = false;
  private pendingFade: (() => void) | null = null;
  private stageReady: Promise<void>;
  private isStageReady = false;
  private audio: HTMLAudioElement | null = null;
  readonly manual = params.has("qa");
  readonly trace: { t: number; x: number; y: number; z: number; tx: number; ty: number; tz: number; shot: string; ca: number; state: string }[] = [];
  private el = {
    seal: document.getElementById("seal-btn") as HTMLButtonElement,
    label: document.getElementById("door-label") as HTMLElement,
    view: document.getElementById("view-invite") as HTMLButtonElement,
    hold: document.getElementById("card-hold") as HTMLButtonElement,
    fade: document.getElementById("fade") as HTMLCanvasElement,
    music: document.getElementById("music-toggle") as HTMLButtonElement,
  };

  constructor(
    private canvas: HTMLCanvasElement,
    readonly cfg: CoupleConfig,
    readonly baseUrl: string,
    readonly data: SceneData,
    coupleTex: Texture,
  ) {
    this.reducedMotion = matchMedia("(prefers-reduced-motion: reduce)").matches || params.get("motion") === "reduced";
    this.renderer = new WebGLRenderer({ canvas, antialias: false, powerPreference: "high-performance", stencil: false });
    this.renderer.outputColorSpace = SRGBColorSpace;
    this.renderer.toneMapping = NoToneMapping;
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = PCFShadowMap;
    this.renderer.info.autoReset = false;
    this.tier = initialTier(this.renderer.getContext(), params.get("tier"));
    this.monitor = new FrameMonitor(this.tier, (t) => this.setTier(t));
    canvas.addEventListener("webglcontextlost", (e) => { e.preventDefault(); document.body.dataset.state = "loading"; });

    this.applyTheme();
    this.shots = buildShots(data);
    this.director = new Director(this.shots.s0);
    this.director.motion = this.reducedMotion ? 0 : 1;
    this.director.parallaxDeg = data.shots.pointerParallaxDeg ?? 1.5;
    this.scene.background = new Color("#2a1f1a");
    this.scene.add(this.camera);

    // Doors hang from the camera.
    this.doors = new Doors(cfg);
    this.camera.add(this.doors.group);

    this.butterfly = new Butterfly(data.anchors.butterflyBox);
    this.scene.add(this.butterfly.group);
    this.buildCoupleAndProps(coupleTex);

    this.post = new Post(this.renderer, this.scene, this.camera, this.tier);
    this.sheets = new Sheets(cfg, baseUrl, guestGreeting());
    this.sheets.onChange = (open) => { if (!open && this.state === "invite") this.el.hold.focus({ preventScroll: true }); };
    this.stageReady = Promise.resolve();

    this.wireUI();
    this.writeSummary();
    this.resize();
    addEventListener("resize", () => this.resize());
    requestAnimationFrame(this.loop);
  }

  /**
   * Build the static room: the baked glTF (unlit, lighting from Cycles) with
   * Blender's grade. While bakes are still landing, graybox stand-ins fill in
   * for any group not baked yet; `?graybox=1` forces the M1 graybox.
   */
  async loadStage(onProgress: () => void): Promise<void> {
    const slow = Number(params.get("slow") ?? 0);
    this.stageReady = (async () => {
      if (slow) await new Promise((r) => setTimeout(r, slow));
      const graybox = buildGraybox(this.data.graybox);
      // Lights only matter for lit objects: the doors, seal and butterfly (and graybox stand-ins).
      const lights = buildGrayboxLights(v3(this.data.anchors.keyLightDir));
      this.scene.add(lights);
      const baked = params.has("graybox") ? null : await loadBakedStage("/scene/stage.glb", this.cardText, this.tier);
      if (baked) {
        this.baked = baked;
        hideBakedGraybox(graybox, baked.tasks);
        this.scene.add(baked.group);
        if (baked.card) this.card.visible = false;     // the baked card replaces the graybox card
        this.renderer.shadowMap.enabled = false;      // baked shadows; the couple brings its own
        lights.traverse((o) => { o.castShadow = false; });
        await this.installGrade().catch((e) => console.warn("grade LUT unavailable", e));
      }
      this.scene.add(graybox);
      this.photoFlowers = await PhotoFlowers.load(this.data.graybox).catch((e) => { console.warn("flower photos unavailable", e); return null; });
      if (this.photoFlowers) this.scene.add(this.photoFlowers.group);
      onProgress();
      this.isStageReady = true;
      this.resize();
    })();
    return this.stageReady;
  }

  private async installGrade() {
    const meta = await fetch("/scene/stage.json").then((r) => r.json()) as { grade?: GradeMeta };
    if (!meta.grade) return;
    const lut = await loadGradeLUT("/scene/grade.png", meta.grade);
    this.post.setGrade(new GradeEffect(lut, meta.grade));
  }

  private applyTheme() {
    const s = document.documentElement.style;
    s.setProperty("--accent", this.cfg.theme.accent);
    s.setProperty("--gold", this.cfg.theme.gold);
    s.setProperty("--velvet", this.cfg.theme.doorVelvet);
    document.querySelector('meta[name="theme-color"]')?.setAttribute("content", this.cfg.theme.doorVelvet);
    document.title = `${this.cfg.partner1} & ${this.cfg.partner2} — Wedding Invitation`;
  }

  private buildCoupleAndProps(coupleTex: Texture) {
    const A = this.data.anchors;
    this.couple = new CoupleBillboard(coupleTex, this.cfg, v3(this.data.couple.pos), v3(A.keyLightDir).normalize());
    this.scene.add(this.couple.group);

    // Names in the room (runtime texture → gets DOF and the grade).
    const nw = 1.7;
    this.names = new Mesh(
      new PlaneGeometry(nw, nw / NAMES_ASPECT),
      new MeshBasicMaterial({ map: makeNamesTexture(this.cfg), transparent: true, alphaTest: 0.2, depthWrite: true }),
    );
    this.names.position.copy(v3(A.names));
    this.scene.add(this.names);

    // Invitation card on a small stand (graybox card body; face text is runtime).
    const { width: cw, height: ch } = this.data.card;
    const faceTex = makeCardTexture(this.cfg, true);
    this.cardText = makeCardTexture(this.cfg, false);   // text only, laid over the baked card
    const paper = new MeshStandardMaterial({ color: "#f4eee2", roughness: 0.85 });
    const face = new MeshBasicMaterial({ map: faceTex });
    const body = new Mesh(new BoxGeometry(cw, ch, 0.003), [paper, paper, paper, paper, face, paper]);
    body.castShadow = true;
    this.card.add(body);
    const stand = new Mesh(new BoxGeometry(0.012, ch * 0.7, 0.004), new MeshStandardMaterial({ color: "#a98d63", roughness: 0.5, metalness: 0.4 }));
    stand.position.set(0, -ch * 0.12, -0.03);
    stand.rotation.x = -0.35;
    this.card.add(stand);
    this.card.position.copy(v3(A.card));
    this.card.lookAt(v3(A.card).add(v3(A.cardNormal).normalize()));
    this.scene.add(this.card);
  }

  // ---------------------------------------------------------------- UI wiring
  private wireUI() {
    document.querySelectorAll<HTMLElement>("[data-icon]").forEach((el) => {
      el.innerHTML = icons[el.dataset.icon as keyof typeof icons] ?? "";
    });
    const greet = guestGreeting();
    this.el.label.querySelector(".greet")!.textContent = greet;
    if (matchMedia("(pointer: coarse)").matches) this.el.label.querySelector(".cta")!.textContent = "Tap to Open Invitation";
    this.el.seal.setAttribute("aria-label", `${greet} Open the invitation from ${this.cfg.partner1} and ${this.cfg.partner2}`);

    this.el.seal.addEventListener("click", () => this.open());
    this.el.seal.addEventListener("pointerenter", () => this.doors.setHover(true));
    this.el.seal.addEventListener("pointerleave", () => this.doors.setHover(false));
    this.el.seal.addEventListener("focus", () => this.doors.setHover(true));
    this.el.seal.addEventListener("blur", () => this.doors.setHover(false));
    this.el.view.addEventListener("click", () => this.viewInvite());
    document.getElementById("close-invite")!.addEventListener("click", () => this.closeInvite());
    document.getElementById("more-info")!.addEventListener("click", () => this.sheets.open("info"));
    document.querySelectorAll<HTMLButtonElement>("[data-sheet]").forEach((b) =>
      b.addEventListener("click", () => this.sheets.open(b.dataset.sheet as SheetName)));

    // Press-and-hold the card (pointer, touch, keyboard).
    const hold = this.el.hold;
    hold.addEventListener("pointerdown", (e) => { e.preventDefault(); hold.setPointerCapture?.(e.pointerId); this.holdStart(); });
    const release = () => this.holdEnd();
    hold.addEventListener("pointerup", release);
    hold.addEventListener("pointercancel", release);
    hold.addEventListener("lostpointercapture", release);
    hold.addEventListener("contextmenu", (e) => e.preventDefault());
    hold.addEventListener("keydown", (e) => { if ((e.key === " " || e.key === "Enter") && !e.repeat) { e.preventDefault(); this.holdStart(); } });
    hold.addEventListener("keyup", (e) => { if (e.key === " " || e.key === "Enter") { e.preventDefault(); this.holdEnd(); } });
    hold.addEventListener("click", (e) => e.preventDefault());

    addEventListener("keydown", (e) => {
      if (e.key === "Escape" && !this.sheets.isOpen && (this.state === "invite" || this.state === "hold" || this.state === "toInvite")) this.closeInvite();
    });
    addEventListener("pointermove", (e) => {
      if (e.pointerType === "touch") return;
      this.director.pointer.x = (e.clientX / innerWidth) * 2 - 1;
      this.director.pointer.y = -((e.clientY / innerHeight) * 2 - 1);
    });
    document.addEventListener("pointerleave", () => { this.director.pointer.x = 0; this.director.pointer.y = 0; });

    if (this.cfg.music) {
      this.el.music.hidden = false;
      this.el.music.addEventListener("click", () => {
        if (!this.audio) return;
        const on = this.audio.paused;
        if (on) this.audio.play().catch(() => {}); else this.audio.pause();
        this.el.music.setAttribute("aria-pressed", String(on));
        this.el.music.querySelector(".disc")!.innerHTML = on ? icons.musicOn : icons.musicOff;
      });
    }
  }

  private writeSummary() {
    const c = this.cfg;
    document.getElementById("summary")!.textContent =
      `Wedding invitation. ${c.partner1} and ${c.partner2} kindly invite you to their wedding on ${longDate(c)} at ${timeText(c)}. ` +
      (c.ceremony.name ? `Ceremony: ${c.ceremony.name}, ${c.ceremony.area}. ` : "") +
      (c.reception.name ? `Reception: ${c.reception.name}, ${c.reception.area}. ` : "") +
      `The scene shows the couple standing on a stage of white flowers and draped curtains.`;
  }

  // ---------------------------------------------------------------- states
  private setState(s: State) {
    this.state = s;
    document.body.dataset.state = s;
    // Only the active layer can take focus or pointer input.
    const active: Record<string, State[]> = { "doors-ui": ["doors"], "stage-ui": ["stage"], "invite-ui": ["invite", "hold"] };
    for (const [id, states] of Object.entries(active)) document.getElementById(id)!.inert = !states.includes(s);
    this.updateAnchors();
  }

  showDoors() {
    this.setState("doors");
    setTimeout(() => { if (this.state === "doors" && !matchMedia("(pointer: coarse)").matches) this.el.seal.focus({ preventScroll: true }); }, 700);
  }

  async open() {
    if (this.state !== "doors" || this.doors.opening) return;
    if (!this.isStageReady) {
      document.body.classList.add("preparing");
      this.doors.setPulsing(true);
      await this.stageReady;
      document.body.classList.remove("preparing");
      this.doors.setPulsing(false);
    }
    this.startMusic();
    this.flybackStarted = false;
    this.setState("opening");
    if (this.reducedMotion) {
      this.crossfade(() => {
        this.doors.group.visible = false;
        this.doors.openT = 1;
        this.director.cut(this.shots.s2);
        this.setState("stage");
      });
      return;
    }
    void this.doors.open(false);
  }

  private startFlyback() {
    this.flybackStarted = true;
    this.setState("flyback");
    const S1 = this.data.shots.S1;
    const id = ++this.seq;
    this.director.go(this.shots.s2, moveOpts(S1))
      .then(() => { if (id === this.seq) this.setState("stage"); });
  }

  viewInvite() {
    if (!(this.state === "stage" || this.state === "toStage" || this.state === "flyback")) return;
    const S3 = this.data.shots.S3;
    this.setState("toInvite");
    if (this.reducedMotion) return this.crossfade(() => { this.director.cut(this.shots.s3); this.setState("invite"); });
    const id = ++this.seq;
    this.director.go(this.shots.s3, moveOpts(S3))
      .then(() => { if (id === this.seq) { this.setState("invite"); this.el.hold.focus({ preventScroll: true }); } });
  }

  closeInvite() {
    if (!(this.state === "invite" || this.state === "hold" || this.state === "toInvite")) return;
    this.sheets.close(false);
    const S5 = this.data.shots.S5;
    this.setState("toStage");
    if (this.reducedMotion) return this.crossfade(() => { this.director.cut(this.shots.s2); this.setState("stage"); });
    const id = ++this.seq;
    this.director.go(this.shots.s2, moveOpts(S5))
      .then(() => { if (id === this.seq) { this.setState("stage"); this.el.view.focus({ preventScroll: true }); } });
  }

  holdStart() {
    if (this.state !== "invite" || this.sheets.isOpen) return;
    this.setState("hold");
    const S4 = this.data.shots.S4;
    if (this.reducedMotion) return this.crossfade(() => this.director.cut(this.shots.s4));
    ++this.seq;
    void this.director.go(this.shots.s4, { duration: S4.in, ease: S4.ease });
  }

  holdEnd() {
    if (this.state !== "hold") return;
    const S4 = this.data.shots.S4;
    this.setState("invite");
    if (this.reducedMotion) return this.crossfade(() => this.director.cut(this.shots.s3));
    ++this.seq;
    void this.director.go(this.shots.s3, { duration: S4.out, ease: S4.ease });
  }

  private startMusic() {
    if (!this.cfg.music || this.audio) return;
    this.audio = new Audio(resolveAsset(this.baseUrl, this.cfg.music));
    this.audio.loop = true;
    this.audio.volume = 0.6;
    this.audio.play().catch(() => {
      this.el.music.setAttribute("aria-pressed", "false");
      this.el.music.querySelector(".disc")!.innerHTML = icons.musicOff;
    });
  }

  /** Reduced motion: 300 ms cross-fade from the current frame to the new shot. */
  private crossfade(fn: () => void) { this.pendingFade = fn; }

  // ---------------------------------------------------------------- frame
  private loop = (now: number) => {
    requestAnimationFrame(this.loop);
    const dt = Math.min(0.1, Math.max(0, (now - this.last) / 1000));
    this.last = now;
    if (this.manual) return;
    this.step(dt);
    this.render(dt);
    if (this.state !== "loading") this.monitor.sample(dt);
  };

  step(dt: number) {
    this.time += dt;
    this.director.aspect = this.camera.aspect;
    this.director.update(dt);
    this.director.apply(this.camera);
    this.doors.update(dt, this.time);
    if (this.state === "opening" && !this.flybackStarted && !this.reducedMotion && this.doors.slideTime >= 0.3) this.startFlyback();
    this.butterfly.update(this.time);
    this.post.applyLens(this.director.out);
    this.camera.updateMatrixWorld();
    this.photoFlowers?.update(this.camera.position);
    this.updateAnchors();
    const p = this.camera.position, t = this.director.out.target;
    if (this.manual) {
      const ca = this.toScreen(this.couple.group.position.clone().setY(1)).visible ? this.couple.viewAngle(p) : -1;
      this.trace.push({ t: this.time, x: p.x, y: p.y, z: p.z, tx: t.x, ty: t.y, tz: t.z, shot: this.director.shotName, ca, state: this.state });
    }
  }

  render(dt: number) {
    this.renderer.info.reset();
    if (this.baked) updateFloretScale(this.baked.group, this.renderer.domElement.height, this.camera.fov);
    this.post.render(dt);
    if (this.pendingFade) {
      const f = this.el.fade;
      f.width = this.canvas.width; f.height = this.canvas.height;
      f.getContext("2d")!.drawImage(this.canvas, 0, 0);
      f.classList.add("instant");
      f.style.opacity = "1";
      void f.offsetWidth;
      f.classList.remove("instant");
      f.style.opacity = "0";
      const fn = this.pendingFade;
      this.pendingFade = null;
      fn();
    }
  }

  private proj = new Vector3();
  private toScreen(p: Vector3): { x: number; y: number; visible: boolean } {
    const v = this.proj.copy(p).project(this.camera);
    return { x: (v.x * 0.5 + 0.5) * innerWidth, y: (-v.y * 0.5 + 0.5) * innerHeight, visible: v.z < 1 && Math.abs(v.x) < 1.1 && Math.abs(v.y) < 1.1 };
  }

  private updateAnchors() {
    if (this.state === "doors" || this.state === "opening") {
      const s = this.toScreen(this.doors.sealWorld(new Vector3()));
      this.el.seal.style.transform = `translate(${s.x}px, ${s.y}px)`;
      const rPx = (this.doors.sealRadius / this.doors.halfHeight) * innerHeight * 0.5 / 1.12;
      const size = Math.max(64, rPx * 2.2);
      this.el.seal.style.width = this.el.seal.style.height = `${size}px`;
      this.el.seal.style.margin = `${-size / 2}px 0 0 ${-size / 2}px`;
      const portrait = innerWidth < innerHeight * 0.9;
      const lw = this.el.label.offsetWidth, lh = this.el.label.offsetHeight;
      const lx = portrait ? s.x - lw / 2 : s.x + rPx + 26;
      const ly = portrait ? s.y + rPx + 22 : s.y - lh / 2;
      this.el.label.style.transform = `translate(${lx}px, ${ly}px)`;
      this.el.label.style.textAlign = portrait ? "center" : "left";
      this.el.label.style.alignItems = portrait ? "center" : "flex-start";
    }
    if (this.state === "stage") {
      const s = this.toScreen(v3(this.data.anchors.viewInvite));
      this.el.view.style.transform = `translate(${s.x}px, ${Math.min(s.y, innerHeight - 130)}px)`;
      this.el.view.style.visibility = s.visible ? "" : "hidden";
    }
    if (this.state === "invite" || this.state === "hold") {
      const { width: w, height: h } = this.data.card;
      let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
      for (const [cx, cy] of [[-1, -1], [1, -1], [1, 1], [-1, 1]]) {
        const s = this.toScreen(this.card.localToWorld(new Vector3((cx * w) / 2, (cy * h) / 2, 0)));
        x0 = Math.min(x0, s.x); x1 = Math.max(x1, s.x); y0 = Math.min(y0, s.y); y1 = Math.max(y1, s.y);
      }
      const pad = 12;
      Object.assign(this.el.hold.style, {
        transform: `translate(${x0 - pad}px, ${y0 - pad}px)`,
        width: `${x1 - x0 + pad * 2}px`, height: `${y1 - y0 + pad * 2}px`,
      });
    }
  }

  resize() {
    const w = innerWidth, h = innerHeight;
    this.renderer.setPixelRatio(Math.min(devicePixelRatio, this.tier.pixelRatioCap));
    this.renderer.setSize(w, h, false);
    this.post.setSize(w, h);
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
    this.doors.fit(this.camera);
  }

  setTier(t: Tier | TierName) {
    this.tier = typeof t === "string" ? TIERS[t] : t;
    this.post.setTier(this.tier);
    this.baked?.rug?.setCount(this.tier.rugShells);
    this.resize();
    console.info("[quality] tier →", this.tier.name);
  }

  /** Read-only snapshot for QA. */
  info() {
    const o = this.director.out;
    const p = this.camera.position;
    const frustumHasCouple = this.toScreen(new Vector3(0, 1, -1.2)).visible;
    return {
      state: this.state, shot: this.director.shotName, tier: this.tier.name,
      cam: [p.x, p.y, p.z].map((n) => +n.toFixed(3)), fov: +this.camera.fov.toFixed(2),
      focus: +o.focus.toFixed(3), bokeh: +o.bokeh.toFixed(2),
      coupleAngle: frustumHasCouple ? +this.couple.viewAngle(p).toFixed(1) : null,
      drawCalls: this.renderer.info.render.calls,
    };
  }
}
