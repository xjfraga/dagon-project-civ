/* 3D Polymer Claymation Animated World Engine (HTML5 Canvas 2D, Zero WebGL).
 * - 6 pixel-locked 3D claymation diorama backdrops (0/20/40/60/80/100%)
 * - 3 sculpted 3D-shaded polymer clay characters with era-changing outfits & tools
 * - Autonomous desktop-icon prey hunting + interactive drag/wiggle whiff & head-scratching search
 * - Joyful evolution burst & celebratory jump when user confirms progress
 */

import { CLAY_ERAS, CLAY_BACKDROPS } from "./clay_assets.js";

const WORLD_W = 1280;
const WORLD_H = 720;

function clamp(v, lo, hi) { return Math.max(lo, Math.min(hi, v)); }
function lerp(a, b, t) { return a + (b - a) * t; }
function rand(a, b) { return a + Math.random() * (b - a); }

const TRIO_CONFIG = [
  {
    id: 0, name: "阿石", role: "领头",
    skin: "#e5ac84", skinDark: "#b5744e", hair: "#4a2e1e", hairStyle: "spiky",
    scale: 1.06, home: { x: 0.34, y: 0.72 },
    outfits: {
      0: { body: "#b57e46", accent: "#7d532b", hat: null, tool: "club" },
      20: { body: "#c4843d", accent: "#7c6858", hat: "band", tool: "spear" },
      40: { body: "#9c7e52", accent: "#6d5232", hat: "straw", tool: "hoe" },
      60: { body: "#7f5b42", accent: "#c79a5e", hat: "beret", tool: "hammer" },
      80: { body: "#4b6982", accent: "#9e6638", hat: "cap", tool: "wrench" },
      100: { body: "#d97a54", accent: "#f2e5d2", hat: "headphones", tool: "coffee" },
    },
  },
  {
    id: 1, name: "阿禾", role: "匠人",
    skin: "#ebb691", skinDark: "#bd7e58", hair: "#3a2419", hairStyle: "bun",
    scale: 1.0, home: { x: 0.44, y: 0.76 },
    outfits: {
      0: { body: "#a66d48", accent: "#70452b", hat: null, tool: "branch" },
      20: { body: "#b06548", accent: "#8c7560", hat: "pin", tool: "waterskin" },
      40: { body: "#7c8d62", accent: "#c7a368", hat: "kerchief", tool: "basket" },
      60: { body: "#627366", accent: "#d4b077", hat: "kerchief", tool: "scroll" },
      80: { body: "#6a5a4d", accent: "#d69d52", hat: "goggles", tool: "lantern" },
      100: { body: "#729b82", accent: "#f5efe2", hat: null, tool: "laptop" },
    },
  },
  {
    id: 2, name: "阿芽", role: "探路",
    skin: "#f0be9a", skinDark: "#c48761", hair: "#4f3222", hairStyle: "tuft",
    scale: 0.84, home: { x: 0.28, y: 0.78 },
    outfits: {
      0: { body: "#bfa06c", accent: "#876c42", hat: null, tool: "pebble" },
      20: { body: "#c49b60", accent: "#826b55", hat: null, tool: "torch" },
      40: { body: "#c48d56", accent: "#6d7d52", hat: "straw", tool: "basket" },
      60: { body: "#b56a52", accent: "#e0c28c", hat: "cap", tool: "hammer" },
      80: { body: "#5d7c8a", accent: "#d99f4c", hat: "goggles", tool: "wrench" },
      100: { body: "#e8b85c", accent: "#3f5366", hat: "cap", tool: "coffee" },
    },
  },
];

export class ClayCivWorld {
  constructor(canvas, container, onStatus) {
    this.canvas = canvas;
    this.container = container;
    this.ctx = canvas.getContext("2d");
    this.onStatus = onStatus;

    this.bgImages = {};
    for (const [key, src] of Object.entries(CLAY_BACKDROPS)) {
      const img = new Image();
      img.src = src;
      this.bgImages[key] = img;
    }

    this.displayPercent = 0;
    this.prevPercent = 0;
    this.bgFade = 1;
    this.eraBurst = 0;
    this.confetti = [];
    this.sparks = [];
    this.dust = [];

    // 3 sculpted clay characters
    this.hunters = TRIO_CONFIG.map(cfg => ({
      ...cfg,
      x: cfg.home.x * WORLD_W,
      y: cfg.home.y * WORLD_H,
      tx: cfg.home.x * WORLD_W,
      ty: cfg.home.y * WORLD_H,
      vx: 0,
      vy: 0,
      facing: 1,
      pose: "idle", // idle | walk | hunt | carry | confused | cheer | eat | sleep
      walkPhase: rand(0, Math.PI * 2),
      blinkTimer: rand(1.5, 4.5),
      blinking: false,
      speech: "",
      speechTimer: 0,
      confusedTimer: 0,
      cheerTimer: 0,
      jumpY: 0,
    }));

    // Desktop icon prey replicas roaming the open clearing (100% read-only copies!)
    this.iconPool = [];
    this.iconImageCache = new Map();
    this.prey = [];
    this.activeTarget = null;
    this.huntPhase = "roam"; // roam | stalk | catch | carry | feast | search | celebrate | ask
    this.phaseTimer = 0;

    // Interactive mouse/touch teasing state
    this.draggedPrey = null;
    this.dragHistory = [];
    this.lastWiggleSpeak = 0;
    this.promptActive = false;

    this.width = 1280;
    this.height = 720;
    this.dpr = 1;
    this.lastFrame = 0;
    this.raf = null;

    this._bindPointer();
    this.onResize = () => this.resize();
    window.addEventListener("resize", this.onResize);
    if (window.ResizeObserver) {
      this.ro = new ResizeObserver(this.onResize);
      this.ro.observe(container);
    }
    this.resize();
    this.start();
  }

  resize() {
    const rect = this.container.getBoundingClientRect();
    this.width = Math.max(1, Math.round(rect.width));
    this.height = Math.max(1, Math.round(rect.height));
    this.dpr = Math.min(window.devicePixelRatio || 1, 1.75);
    this.canvas.width = Math.round(this.width * this.dpr);
    this.canvas.height = Math.round(this.height * this.dpr);
    this.ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
  }

  /* Cover-fit transform between 1280x720 diorama space and current viewport */
  viewTransform() {
    const scale = Math.max(this.width / WORLD_W, this.height / WORLD_H);
    const ox = (this.width - WORLD_W * scale) * 0.5;
    const oy = (this.height - WORLD_H * scale) * 0.54;
    return { scale, ox, oy };
  }

  screenToWorld(clientX, clientY) {
    const rect = this.canvas.getBoundingClientRect();
    const sx = clientX - rect.left;
    const sy = clientY - rect.top;
    const { scale, ox, oy } = this.viewTransform();
    return { x: (sx - ox) / scale, y: (sy - oy) / scale };
  }

  worldToScreen(wx, wy) {
    const { scale, ox, oy } = this.viewTransform();
    return { x: wx * scale + ox, y: wy * scale + oy };
  }

  setDisplayEra(percent, celebrate = false) {
    const valid = CLAY_ERAS[percent] ? percent : 0;
    if (valid !== this.displayPercent) {
      this.prevPercent = this.displayPercent;
      this.displayPercent = valid;
      this.bgFade = 0;
    }
    if (celebrate) {
      this.triggerEvolutionBurst(valid);
    }
  }

  setPromptActive(active, milestone) {
    const was = this.promptActive;
    this.promptActive = Boolean(active);
    if (this.promptActive && !was) {
      this.huntPhase = "ask";
      this.phaseTimer = 0;
      this.say(0, `「今天干了好多活！是不是到 ${milestone}% 啦？」`, 5.5);
      this.say(2, "「快点确定，我们要盖新房子啦！」", 4.5);
      this.reportStatus("进度询问", `检测到项目文件明显增加，三人跑来问你进度是否达到 ${milestone}%`);
    } else if (!this.promptActive && was && this.huntPhase === "ask") {
      // The hunting loop has no transition out of "roam". Resume the current hunt.
      this.say(0, "", 0);
      this.say(2, "", 0);
      this.huntPhase = "stalk";
      this.phaseTimer = 0;
      this.reportStatus("继续围猎", "三人回到营地，继续寻找猎物");
    }
  }

  setDesktopIcons(icons) {
    if (!icons || !icons.length) return;
    this.iconPool = icons;
    for (const ic of icons) {
      if (ic.icon_uri && !this.iconImageCache.has(ic.id)) {
        const img = new Image();
        img.src = ic.icon_uri;
        this.iconImageCache.set(ic.id, img);
      }
    }
    if (!this.prey.length) {
      this.spawnInitialPrey();
    }
  }

  spawnInitialPrey() {
    const slots = [
      { x: 0.64 * WORLD_W, y: 0.72 * WORLD_H },
      { x: 0.74 * WORLD_W, y: 0.65 * WORLD_H },
      { x: 0.56 * WORLD_W, y: 0.80 * WORLD_H },
    ];
    this.prey = slots.map((pos, idx) => {
      const src = this.iconPool[idx % Math.max(1, this.iconPool.length)] || {
        id: `fb-${idx}`, name: ["Code", "项目资料", "浏览器"][idx], color: "#589ce6", glyph: "APP",
      };
      return {
        uid: `prey-${idx}-${Date.now()}`,
        iconId: src.id,
        name: src.name,
        color: src.color || "#6f9fd8",
        glyph: src.glyph || "APP",
        x: pos.x,
        y: pos.y,
        tx: pos.x,
        ty: pos.y,
        hopPhase: rand(0, Math.PI * 2),
        caught: false,
        heldByUser: false,
        scale: 1,
      };
    });
    this.activeTarget = this.prey[0];
    this.huntPhase = "stalk";
    this.phaseTimer = 0;
  }

  /* Triggered either by dragging prey inside the window OR real Windows desktop icon displacement! */
  triggerIconEscaped(reason = "moved") {
    this.huntPhase = "search";
    this.phaseTimer = 0;
    for (const h of this.hunters) {
      h.confusedTimer = 4.2;
      h.pose = "confused";
    }
    if (reason === "wiggle") {
      this.say(0, "「别晃啦！图标跑太快，头都晕了！」", 3.4);
      this.say(2, "「？？它一会儿左一会儿右！」", 3.2);
      this.reportStatus("逗猎互动", "你按住图标左右晃动，三个软陶小人晕头转向跟着追");
    } else {
      this.say(0, "「咦？！刚才还在这儿的图标跑哪去了？」", 3.8);
      this.say(1, "「扑空了！快四处找找！」", 3.4);
      this.say(2, "「？？？飞走啦？」", 3.2);
      this.reportStatus("扑空寻找", "你把猎物图标移开了！三个人原地扑空、挠头四处寻找");
    }
  }

  triggerEvolutionBurst(percent) {
    this.eraBurst = 1.0;
    this.huntPhase = "celebrate";
    this.phaseTimer = 0;
    const eraName = (CLAY_ERAS[percent] || CLAY_ERAS[0]).name;
    for (const h of this.hunters) {
      h.cheerTimer = 4.8;
      h.pose = "cheer";
    }
    this.say(0, percent === 100 ? "「项目交工啦！我们住进现代城咯！」" : `「进化成功！营地升级成「${eraName}」啦！」`, 4.6);
    this.say(1, percent === 100 ? "「泡杯热咖啡，从此自在过日子！」" : "「新衣服和新工具都换上啦！」", 4.2);
    this.reportStatus("文明进化", `营地进化至 ${percent}% · ${eraName}！三个软陶小人换上新时代装束欢呼庆祝`);

    const colors = ["#f5c156", "#ef7a5c", "#7ed19a", "#78c4eb", "#f7ecd7"];
    for (let i = 0; i < 65; i++) {
      this.confetti.push({
        x: WORLD_W * rand(0.18, 0.82),
        y: WORLD_H * rand(0.28, 0.62),
        vx: rand(-180, 180),
        vy: rand(-260, -70),
        size: rand(5, 10),
        rot: rand(0, Math.PI * 2),
        vr: rand(-6, 6),
        color: colors[i % colors.length],
        life: rand(1.4, 2.4),
      });
    }
  }

  say(hunterIdx, text, duration = 3.5) {
    const h = this.hunters[hunterIdx];
    if (!h) return;
    h.speech = text;
    h.speechTimer = duration;
  }

  reportStatus(tag, text) {
    if (this.onStatus) this.onStatus(tag, text);
  }

  _bindPointer() {
    const onDown = ev => {
      const pt = this.screenToWorld(ev.clientX, ev.clientY);
      // Find closest prey icon within grab radius (generous 46px in world coords)
      let hit = null;
      let bestDist = 52;
      for (const p of this.prey) {
        const d = Math.hypot(p.x - pt.x, p.y - pt.y);
        if (d < bestDist) {
          bestDist = d;
          hit = p;
        }
      }
      if (hit) {
        this.draggedPrey = hit;
        hit.heldByUser = true;
        hit.caught = false;
        this.dragHistory = [{ x: pt.x, y: pt.y, t: performance.now() }];
        this.canvas.style.cursor = "grabbing";
        try { this.canvas.setPointerCapture(ev.pointerId); } catch {}
      }
    };

    const onMove = ev => {
      const pt = this.screenToWorld(ev.clientX, ev.clientY);
      if (this.draggedPrey) {
        const p = this.draggedPrey;
        p.x = clamp(pt.x, 80, WORLD_W - 80);
        p.y = clamp(pt.y, 260, WORLD_H - 95);
        p.tx = p.x;
        p.ty = p.y;
        const now = performance.now();
        this.dragHistory.push({ x: p.x, y: p.y, t: now });
        this.dragHistory = this.dragHistory.filter(h => now - h.t < 700);

        // Detect rapid left-right wiggling while held!
        if (this.dragHistory.length >= 6) {
          let flips = 0;
          let prevDir = 0;
          for (let i = 1; i < this.dragHistory.length; i++) {
            const dx = this.dragHistory[i].x - this.dragHistory[i - 1].x;
            if (Math.abs(dx) > 5) {
              const dir = dx > 0 ? 1 : -1;
              if (prevDir && dir !== prevDir) flips++;
              prevDir = dir;
            }
          }
          if (flips >= 2 && now - this.lastWiggleSpeak > 2400) {
            this.lastWiggleSpeak = now;
            this.activeTarget = p;
            this.triggerIconEscaped("wiggle");
          }
        }
        // Make hunters turn their heads & scramble after the held prey in real time!
        for (const h of this.hunters) {
          h.facing = p.x >= h.x ? 1 : -1;
          h.tx = clamp(p.x + (h.id - 1) * 65, 120, WORLD_W - 120);
          h.ty = clamp(p.y + (h.id === 1 ? 26 : -10), 420, WORLD_H - 85);
        }
        return;
      }
      // Hover cursor hint over prey icons
      const hovering = this.prey.some(p => Math.hypot(p.x - pt.x, p.y - pt.y) < 46);
      this.canvas.style.cursor = hovering ? "grab" : "default";
    };

    const onUp = () => {
      if (!this.draggedPrey) return;
      const p = this.draggedPrey;
      p.heldByUser = false;
      this.draggedPrey = null;
      this.canvas.style.cursor = "default";
      // Check if user moved the icon away meaningfully -> whiff + scratch head + search!
      if (this.dragHistory.length >= 2) {
        const first = this.dragHistory[0];
        const moved = Math.hypot(p.x - first.x, p.y - first.y);
        if (moved > 55) {
          this.activeTarget = p;
          this.triggerIconEscaped("moved");
        }
      }
      this.dragHistory = [];
    };

    this.canvas.addEventListener("pointerdown", onDown);
    this.canvas.addEventListener("pointermove", onMove);
    this.canvas.addEventListener("pointerup", onUp);
    this.canvas.addEventListener("pointercancel", onUp);
  }

  start() {
    const loop = now => {
      this.raf = requestAnimationFrame(loop);
      if (document.hidden) return;
      const dt = Math.min(0.05, this.lastFrame ? (now - this.lastFrame) / 1000 : 0.033);
      this.lastFrame = now;
      this.update(dt, now * 0.001);
      this.render(now * 0.001);
    };
    this.raf = requestAnimationFrame(loop);
  }

  update(dt, t) {
    if (this.bgFade < 1) this.bgFade = Math.min(1, this.bgFade + dt * 1.4);
    if (this.eraBurst > 0) this.eraBurst = Math.max(0, this.eraBurst - dt * 0.9);
    this.phaseTimer += dt;

    // Update confetti & dust
    this.confetti = this.confetti.filter(c => {
      c.x += c.vx * dt;
      c.y += c.vy * dt;
      c.vy += 380 * dt;
      c.rot += c.vr * dt;
      c.life -= dt;
      return c.life > 0;
    });
    this.dust = this.dust.filter(d => {
      d.x += d.vx * dt;
      d.y += d.vy * dt;
      d.r += 8 * dt;
      d.life -= dt * 2.1;
      return d.life > 0;
    });

    // Update prey icons gently hopping in the open clearing
    for (const p of this.prey) {
      if (p.heldByUser || p.caught) continue;
      p.hopPhase += dt * 4.4;
      const dx = p.tx - p.x;
      const dy = p.ty - p.y;
      const dist = Math.hypot(dx, dy);
      if (dist > 4) {
        const spd = 38;
        p.x += (dx / dist) * Math.min(dist, spd * dt);
        p.y += (dy / dist) * Math.min(dist, spd * dt);
      } else if (Math.random() < dt * 0.45) {
        p.tx = WORLD_W * rand(0.46, 0.78);
        p.ty = WORLD_H * rand(0.58, 0.84);
      }
    }

    // Main trio state machine
    this.updateTrioAI(dt, t);

    // Move & animate each clay hunter
    for (const h of this.hunters) {
      h.blinkTimer -= dt;
      if (h.blinkTimer <= 0) {
        h.blinking = !h.blinking;
        h.blinkTimer = h.blinking ? 0.13 : rand(2.2, 4.8);
      }
      if (h.speechTimer > 0) {
        h.speechTimer -= dt;
        if (h.speechTimer <= 0) h.speech = "";
      }
      if (h.confusedTimer > 0) h.confusedTimer = Math.max(0, h.confusedTimer - dt);
      if (h.cheerTimer > 0) h.cheerTimer = Math.max(0, h.cheerTimer - dt);

      if (h.pose === "cheer") {
        h.jumpY = Math.abs(Math.sin(t * 7.5 + h.id * 1.1)) * 22;
        continue;
      }
      h.jumpY = 0;

      if (h.pose === "confused") {
        // Look left and right searching for escaped icon!
        h.facing = Math.sin(t * 4.2 + h.id * 1.4) >= 0 ? 1 : -1;
        continue;
      }

      const dx = h.tx - h.x;
      const dy = h.ty - h.y;
      const dist = Math.hypot(dx, dy);
      const speed = this.huntPhase === "stalk" ? 112 : 84;
      if (dist > 5) {
        const step = Math.min(dist, speed * dt);
        h.x += (dx / dist) * step;
        h.y += (dy / dist) * step;
        if (Math.abs(dx) > 2) h.facing = dx >= 0 ? 1 : -1;
        h.pose = this.huntPhase === "carry" ? "carry" : "walk";
        h.walkPhase += dt * (speed / 10);
        if (Math.random() < dt * 3.5) {
          this.dust.push({ x: h.x, y: h.y + 4, vx: rand(-10, 10), vy: rand(-12, -3), r: rand(3, 6), life: 1 });
        }
      } else {
        h.x = h.tx;
        h.y = h.ty;
        if (this.huntPhase === "feast") h.pose = "eat";
        else if (this.huntPhase === "ask") h.pose = "idle";
        else if (this.huntPhase === "roam") h.pose = "idle";
      }
    }
  }

  updateTrioAI(dt, t) {
    if (this.draggedPrey) return;

    if (this.huntPhase === "celebrate") {
      if (this.phaseTimer > 4.6) {
        this.huntPhase = "stalk";
        this.phaseTimer = 0;
        this.activeTarget = this.prey[0] || null;
      }
      return;
    }

    if (this.huntPhase === "search") {
      if (this.phaseTimer > 3.6) {
        // Spotted the icon at its new spot — re-engage chase!
        this.huntPhase = "stalk";
        this.phaseTimer = 0;
        if (!this.activeTarget && this.prey.length) this.activeTarget = this.prey[0];
        this.say(0, "「找到了！它在那边，快包抄！」", 2.8);
        this.reportStatus("再次围猎", "三人重新发现图标猎物的新位置，展开围猎");
      }
      return;
    }

    if (this.huntPhase === "ask") {
      // Gather near front-center looking up at the user while waiting for confirm/cancel
      const spots = [
        { x: 0.42 * WORLD_W, y: 0.72 * WORLD_H },
        { x: 0.50 * WORLD_W, y: 0.74 * WORLD_H },
        { x: 0.58 * WORLD_W, y: 0.72 * WORLD_H },
      ];
      this.hunters.forEach((h, i) => {
        h.tx = spots[i].x;
        h.ty = spots[i].y;
        h.facing = i === 2 ? -1 : 1;
      });
      return;
    }

    if (!this.prey.length) return;
    if (!this.activeTarget) this.activeTarget = this.prey[0];

    if (this.huntPhase === "stalk") {
      const p = this.activeTarget;
      const offsets = [{ x: -46, y: 8 }, { x: 46, y: 12 }, { x: 0, y: -32 }];
      let allClose = true;
      this.hunters.forEach((h, i) => {
        h.tx = clamp(p.x + offsets[i].x, 90, WORLD_W - 90);
        h.ty = clamp(p.y + offsets[i].y, 410, WORLD_H - 80);
        if (Math.hypot(h.x - h.tx, h.y - h.ty) > 22) allClose = false;
      });
      if (this.phaseTimer < 0.25) {
        this.say(0, `「发现桌面猎物「${p.name}」，三人包抄！」`, 3.2);
        this.reportStatus("围猎图标", `三人正冲向桌面图标副本「${p.name}」（鼠标拖开或左右晃可逗他们！）`);
      }
      if (allClose && this.phaseTimer > 1.8) {
        p.caught = true;
        this.huntPhase = "carry";
        this.phaseTimer = 0;
        this.say(0, `「抓到「${p.name}」啦！抬回营地分食！」`, 3.2);
        this.reportStatus("搬运回营", `捕获桌面图标副本「${p.name}」，三人一起抬回营地`);
      }
      return;
    }

    if (this.huntPhase === "carry") {
      const campX = 0.36 * WORLD_W;
      const campY = 0.70 * WORLD_H;
      const offsets = [{ x: -34, y: 8 }, { x: 34, y: 12 }, { x: 0, y: 26 }];
      let arrived = true;
      this.hunters.forEach((h, i) => {
        h.tx = campX + offsets[i].x;
        h.ty = campY + offsets[i].y;
        if (Math.hypot(h.x - h.tx, h.y - h.ty) > 16) arrived = false;
      });
      if (this.activeTarget) {
        this.activeTarget.x = this.hunters[0].x + 22;
        this.activeTarget.y = this.hunters[0].y - 54;
      }
      if (arrived) {
        this.huntPhase = "feast";
        this.phaseTimer = 0;
        this.say(1, this.displayPercent >= 100
          ? "「现代生活真舒坦，趁热喝杯咖啡聊聊！」"
          : "「大丰收！围坐一起吃顿好的再接着建设！」", 3.8);
        this.reportStatus("营地分食", "三人把猎物带回营地围坐分食、交谈休息");
      }
      return;
    }

    if (this.huntPhase === "feast") {
      if (this.activeTarget) {
        this.activeTarget.x = 0.38 * WORLD_W;
        this.activeTarget.y = 0.73 * WORLD_H;
      }
      if (this.phaseTimer > 5.5) {
        // Respawn caught prey cleanly on the right clearing using next icon from desktop pool
        if (this.activeTarget) {
          const nextIdx = (this.prey.indexOf(this.activeTarget) + 1) % this.prey.length;
          const nextPool = this.iconPool[Math.floor(Math.random() * Math.max(1, this.iconPool.length))];
          if (nextPool) {
            this.activeTarget.iconId = nextPool.id;
            this.activeTarget.name = nextPool.name;
            this.activeTarget.color = nextPool.color || "#6f9fd8";
            this.activeTarget.glyph = nextPool.glyph || "APP";
          }
          this.activeTarget.caught = false;
          this.activeTarget.x = WORLD_W * rand(0.60, 0.78);
          this.activeTarget.y = WORLD_H * rand(0.60, 0.80);
          this.activeTarget.tx = this.activeTarget.x;
          this.activeTarget.ty = this.activeTarget.y;
          this.activeTarget = this.prey[nextIdx];
        }
        this.huntPhase = "stalk";
        this.phaseTimer = 0;
      }
    }
  }

  render(t) {
    const ctx = this.ctx;
    ctx.clearRect(0, 0, this.width, this.height);
    const { scale, ox, oy } = this.viewTransform();

    ctx.save();
    ctx.translate(ox, oy);
    ctx.scale(scale, scale);

    // 1. Pixel-locked 3D polymer clay diorama backdrop with smooth crossfade
    const prevKey = (CLAY_ERAS[this.prevPercent] || CLAY_ERAS[0]).id;
    const currKey = (CLAY_ERAS[this.displayPercent] || CLAY_ERAS[0]).id;
    const prevImg = this.bgImages[prevKey];
    const currImg = this.bgImages[currKey];
    if (this.bgFade < 1 && prevImg && prevImg.complete && prevImg.naturalWidth) {
      ctx.drawImage(prevImg, 0, 0, WORLD_W, WORLD_H);
    }
    if (currImg && currImg.complete && currImg.naturalWidth) {
      ctx.save();
      ctx.globalAlpha = this.bgFade;
      ctx.drawImage(currImg, 0, 0, WORLD_W, WORLD_H);
      ctx.restore();
    }

    // Subtle live campfire flames on Stage 0% & 20%
    if (this.displayPercent <= 20) {
      this.drawClayCampfire(ctx, t);
    }

    // Footstep clay dust puffs
    for (const d of this.dust) {
      ctx.fillStyle = `rgba(218, 194, 158, ${d.life * 0.42})`;
      ctx.beginPath();
      ctx.arc(d.x, d.y, d.r, 0, Math.PI * 2);
      ctx.fill();
    }

    // 2. Depth-sorted clay hunters + uncaught desktop icon prey
    const entities = [];
    for (const h of this.hunters) {
      entities.push({ y: h.y, draw: () => this.drawClayCharacter(ctx, h, t) });
    }
    for (const p of this.prey) {
      if (!p.caught && !p.heldByUser) {
        entities.push({ y: p.y, draw: () => this.drawPreyIcon(ctx, p, t) });
      }
    }
    entities.sort((a, b) => a.y - b.y);
    for (const e of entities) e.draw();

    // Caught or user-dragged icon draws cleanly on top so you never lose sight of it!
    for (const p of this.prey) {
      if (p.caught || p.heldByUser) {
        this.drawPreyIcon(ctx, p, t);
      }
    }

    // 3. Evolution sparkle burst & confetti
    if (this.eraBurst > 0) {
      const grad = ctx.createRadialGradient(WORLD_W * 0.45, WORLD_H * 0.55, 20, WORLD_W * 0.45, WORLD_H * 0.55, 580);
      grad.addColorStop(0, `rgba(255, 232, 156, ${this.eraBurst * 0.45})`);
      grad.addColorStop(1, "rgba(255, 210, 110, 0)");
      ctx.fillStyle = grad;
      ctx.fillRect(0, 0, WORLD_W, WORLD_H);
    }
    for (const c of this.confetti) {
      ctx.save();
      ctx.translate(c.x, c.y);
      ctx.rotate(c.rot);
      ctx.fillStyle = c.color;
      ctx.globalAlpha = clamp(c.life, 0, 1);
      ctx.fillRect(-c.size / 2, -c.size / 3, c.size, c.size * 0.65);
      ctx.restore();
    }

    ctx.restore();

    // 4. Screen-space name pills, "?" marks, and crisp speech bubbles (never clipped on mini windows!)
    for (const h of this.hunters) {
      this.drawNameTag(ctx, h);
      if (h.pose === "confused") this.drawQuestionMarks(ctx, h, t);
    }
    for (const h of this.hunters) {
      if (h.speech) this.drawSpeechBubble(ctx, h);
    }
  }

  drawClayCampfire(ctx, t) {
    const fx = 0.345 * WORLD_W;
    const fy = 0.635 * WORLD_H;
    const sway = Math.sin(t * 6.4) * 3.5;
    ctx.save();
    const glow = ctx.createRadialGradient(fx, fy, 4, fx, fy, 92);
    glow.addColorStop(0, "rgba(255, 185, 76, 0.34)");
    glow.addColorStop(1, "rgba(255, 120, 36, 0)");
    ctx.globalCompositeOperation = "screen";
    ctx.fillStyle = glow;
    ctx.beginPath();
    ctx.arc(fx, fy, 92, 0, Math.PI * 2);
    ctx.fill();
    ctx.globalCompositeOperation = "source-over";
    ctx.fillStyle = "rgba(244, 126, 42, 0.88)";
    ctx.beginPath();
    ctx.moveTo(fx - 14, fy + 2);
    ctx.quadraticCurveTo(fx - 8, fy - 24, fx + sway, fy - 38 - Math.sin(t * 9) * 4);
    ctx.quadraticCurveTo(fx + 10, fy - 22, fx + 14, fy + 2);
    ctx.closePath();
    ctx.fill();
    ctx.fillStyle = "rgba(255, 232, 148, 0.92)";
    ctx.beginPath();
    ctx.moveTo(fx - 7, fy + 1);
    ctx.quadraticCurveTo(fx - 3, fy - 14, fx + sway * 0.6, fy - 23);
    ctx.quadraticCurveTo(fx + 5, fy - 13, fx + 7, fy + 1);
    ctx.closePath();
    ctx.fill();
    ctx.restore();
  }

  /* 3D Polymer Clay Shaded Character Renderer (soft studio specular gradients + matte clay forms!) */
  drawClayCharacter(ctx, h, t) {
    const outfit = h.outfits[this.displayPercent] || h.outfits[0];
    const depth = (0.86 + (h.y / WORLD_H) * 0.28) * h.scale;
    const walking = h.pose === "walk" || h.pose === "carry";
    const eating = h.pose === "eat";
    const confused = h.pose === "confused";
    const cheer = h.pose === "cheer";
    const stride = walking ? Math.sin(h.walkPhase) : 0;
    const bob = walking ? Math.abs(Math.cos(h.walkPhase)) * -5 : Math.sin(t * 2.4 + h.id) * 1.4;

    ctx.save();
    ctx.translate(h.x, h.y);
    ctx.scale(depth, depth);

    // Soft studio ambient-occlusion ground shadow
    ctx.fillStyle = "rgba(24, 18, 12, 0.34)";
    ctx.beginPath();
    ctx.ellipse(0, 3, 24 - h.jumpY * 0.25, 8.5, 0, 0, Math.PI * 2);
    ctx.fill();

    ctx.translate(0, -h.jumpY + bob);
    ctx.scale(h.facing, 1);

    // Helper for 3D sculpted clay capsule
    const clayCapsule = (x1, y1, x2, y2, radius, cLight, cDark) => {
      const grad = ctx.createLinearGradient(x1 - radius, y1, x2 + radius, y2);
      grad.addColorStop(0, cLight);
      grad.addColorStop(1, cDark);
      ctx.strokeStyle = grad;
      ctx.lineWidth = radius * 2;
      ctx.lineCap = "round";
      ctx.beginPath();
      ctx.moveTo(x1, y1);
      ctx.lineTo(x2, y2);
      ctx.stroke();
    };

    const hipY = -26;
    const shoulderY = -56;

    // 1. Clay Legs (plump rounded stop-motion limbs)
    if (eating) {
      clayCapsule(-6, hipY + 8, 10, hipY + 20, 6.2, outfit.accent, "#3d2b1d");
      clayCapsule(6, hipY + 8, 17, hipY + 18, 6.4, h.skin, h.skinDark);
    } else {
      clayCapsule(-6, hipY, -6 - stride * 13, -3 + Math.max(0, stride) * -4, 6.2, outfit.accent, "#3d2b1d");
      clayCapsule(6, hipY, 6 + stride * 13, -3 + Math.max(0, -stride) * -4, 6.4, h.skin, h.skinDark);
    }

    // 2. Sculpted 3D Clay Torso / Era Outfit
    const torsoY = eating ? hipY + 8 : hipY;
    const bodyGrad = ctx.createRadialGradient(-6, torsoY - 22, 4, 0, torsoY - 14, 28);
    bodyGrad.addColorStop(0, outfit.body);
    bodyGrad.addColorStop(1, outfit.accent);
    ctx.fillStyle = bodyGrad;
    ctx.beginPath();
    ctx.ellipse(0, torsoY - 16, 17.5, 20.5, 0, 0, Math.PI * 2);
    ctx.fill();

    // Soft clay rim highlight on shoulder
    ctx.fillStyle = "rgba(255, 248, 232, 0.22)";
    ctx.beginPath();
    ctx.ellipse(-6, torsoY - 27, 7, 4, -0.3, 0, Math.PI * 2);
    ctx.fill();

    // Era fur trim (Stone Age) or suspenders/collar (Industrial/Modern)
    if (this.displayPercent <= 20) {
      ctx.fillStyle = "#8a7562";
      ctx.beginPath();
      ctx.ellipse(0, torsoY - 31, 16, 6.5, 0, 0, Math.PI * 2);
      ctx.fill();
    } else if (this.displayPercent === 80) {
      ctx.strokeStyle = "#354a5c";
      ctx.lineWidth = 3.2;
      ctx.beginPath();
      ctx.moveTo(-7, torsoY - 32); ctx.lineTo(-7, torsoY - 6);
      ctx.moveTo(7, torsoY - 32); ctx.lineTo(7, torsoY - 6);
      ctx.stroke();
    } else if (this.displayPercent === 100) {
      // Cozy hoodie drawstring / collar
      ctx.fillStyle = outfit.accent;
      ctx.beginPath();
      ctx.ellipse(0, torsoY - 31, 12, 4.5, 0, 0, Math.PI * 2);
      ctx.fill();
    }

    // 3. Back Arm
    const baY = cheer ? torsoY - 46 : h.pose === "carry" ? torsoY - 40 : torsoY - 10;
    const baX = cheer ? -18 : h.pose === "carry" ? 12 : -11 + stride * 9;
    clayCapsule(-11, torsoY - 26, baX, baY, 5.2, h.skinDark, "#8a5638");

    // 4. Sculpted 3D Clay Head (big, warm, tactile, glossy bead eyes!)
    const headY = torsoY - 47;
    const headTilt = confused ? Math.sin(t * 7 + h.id) * 0.14 : cheer ? -0.1 : 0;
    ctx.save();
    ctx.translate(1, headY);
    ctx.rotate(headTilt);

    // Subtle neck shadow
    ctx.fillStyle = "rgba(74, 42, 24, 0.28)";
    ctx.beginPath();
    ctx.ellipse(0, 14, 9, 4, 0, 0, Math.PI * 2);
    ctx.fill();

    // Back hair bun if any
    if (h.hairStyle === "bun") {
      const bunGrad = ctx.createRadialGradient(-15, -10, 2, -13, -7, 10);
      bunGrad.addColorStop(0, "#63402c");
      bunGrad.addColorStop(1, h.hair);
      ctx.fillStyle = bunGrad;
      ctx.beginPath();
      ctx.arc(-14, -8, 8.5, 0, Math.PI * 2);
      ctx.fill();
    }

    // 3D clay sphere-oval head with soft studio light
    const headGrad = ctx.createRadialGradient(-5, -6, 3, 1, 1, 22);
    headGrad.addColorStop(0, "#f7caa8");
    headGrad.addColorStop(0.55, h.skin);
    headGrad.addColorStop(1, h.skinDark);
    ctx.fillStyle = headGrad;
    ctx.beginPath();
    ctx.ellipse(0, 0, 17.5, 16.5, 0, 0, Math.PI * 2);
    ctx.fill();

    // Cute sculpted round clay nose
    ctx.fillStyle = h.skinDark;
    ctx.beginPath();
    ctx.ellipse(5.5, 2.2, 2.6, 2.0, 0, 0, Math.PI * 2);
    ctx.fill();

    // Rosy matte clay cheeks
    ctx.fillStyle = "rgba(224, 108, 86, 0.34)";
    ctx.beginPath();
    ctx.ellipse(-2.5, 5.2, 3.8, 2.3, 0, 0, Math.PI * 2);
    ctx.ellipse(10.5, 5.0, 3.4, 2.1, 0, 0, Math.PI * 2);
    ctx.fill();

    // Glossy black-bead clay eyes with crisp white catchlights
    if (h.blinking) {
      ctx.strokeStyle = "#3a2216";
      ctx.lineWidth = 2.2;
      ctx.lineCap = "round";
      ctx.beginPath();
      ctx.moveTo(-2.5, -1); ctx.lineTo(2.5, -1);
      ctx.moveTo(7.5, -1); ctx.lineTo(12.2, -1);
      ctx.stroke();
    } else {
      for (const ex of [0.2, 9.6]) {
        ctx.fillStyle = "#1f140f";
        ctx.beginPath();
        ctx.ellipse(ex, -1.5, 2.7, 3.1, 0, 0, Math.PI * 2);
        ctx.fill();
        ctx.fillStyle = "#ffffff";
        ctx.beginPath();
        ctx.arc(ex - 0.8, -2.6, 1.05, 0, Math.PI * 2);
        ctx.fill();
      }
    }

    // Expressive sculpted clay eyebrows
    ctx.strokeStyle = h.hair;
    ctx.lineWidth = 2.4;
    ctx.lineCap = "round";
    if (confused) {
      ctx.beginPath();
      ctx.moveTo(-3.2, -6.8); ctx.lineTo(2.6, -8.5);
      ctx.moveTo(7.0, -5.8); ctx.lineTo(12.6, -7.2);
      ctx.stroke();
    } else {
      ctx.beginPath();
      ctx.moveTo(-3.0, -6.8); ctx.lineTo(2.6, -7.2);
      ctx.moveTo(6.8, -7.2); ctx.lineTo(12.4, -6.8);
      ctx.stroke();
    }

    // Mouth (O-mouth when confused, wide cheer, talking, or warm clay smile!)
    ctx.strokeStyle = "#5c2e1f";
    ctx.fillStyle = "#7a3928";
    ctx.lineWidth = 2;
    if (confused) {
      ctx.beginPath();
      ctx.arc(5.2, 8.2, 2.6, 0, Math.PI * 2);
      ctx.fill();
    } else if (cheer || (h.speech && Math.sin(t * 14 + h.id) > 0)) {
      ctx.beginPath();
      ctx.ellipse(5.2, 7.6, 3.8, 2.9, 0, 0, Math.PI * 2);
      ctx.fill();
    } else {
      ctx.beginPath();
      ctx.moveTo(1.8, 7.0);
      ctx.quadraticCurveTo(5.2, 10.2, 8.8, 6.8);
      ctx.stroke();
    }

    // Sculpted clay hair crown
    const hairGrad = ctx.createRadialGradient(-4, -14, 2, 0, -10, 20);
    hairGrad.addColorStop(0, "#6b452f");
    hairGrad.addColorStop(1, h.hair);
    ctx.fillStyle = hairGrad;
    ctx.beginPath();
    ctx.moveTo(-17, -2);
    ctx.quadraticCurveTo(-18, -19, 0, -19);
    ctx.quadraticCurveTo(17, -19, 17, -5);
    ctx.quadraticCurveTo(9, -11, 1, -9);
    ctx.quadraticCurveTo(-8, -9, -17, -2);
    ctx.closePath();
    ctx.fill();

    // Era Hat / Headgear!
    if (outfit.hat === "straw") {
      ctx.fillStyle = "#e3be68";
      ctx.beginPath();
      ctx.ellipse(0, -14, 22, 6, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.beginPath();
      ctx.arc(0, -16, 12, Math.PI, 0);
      ctx.fill();
    } else if (outfit.hat === "cap") {
      ctx.fillStyle = outfit.body;
      ctx.beginPath();
      ctx.arc(0, -13, 14, Math.PI, 0);
      ctx.fill();
      ctx.fillRect(4, -15, 16, 4.5);
    } else if (outfit.hat === "goggles") {
      ctx.fillStyle = "#d99d4a";
      ctx.beginPath();
      ctx.arc(-1, -11, 4.5, 0, Math.PI * 2);
      ctx.arc(9, -11, 4.5, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = "#b5e0f0";
      ctx.beginPath();
      ctx.arc(-1, -11, 2.7, 0, Math.PI * 2);
      ctx.arc(9, -11, 2.7, 0, Math.PI * 2);
      ctx.fill();
    } else if (outfit.hat === "headphones") {
      ctx.strokeStyle = "#3b424c";
      ctx.lineWidth = 3.5;
      ctx.beginPath();
      ctx.arc(0, -6, 17, Math.PI * 1.05, Math.PI * -0.05);
      ctx.stroke();
      ctx.fillStyle = "#e8925a";
      ctx.beginPath();
      ctx.ellipse(-16, -2, 4, 6.5, 0, 0, Math.PI * 2);
      ctx.fill();
    }

    ctx.restore(); // end head

    // 5. Front Arm (scratching head when confused! waving when cheering! holding era tool!)
    let fx = 12 - stride * 10;
    let fy = torsoY - 8;
    if (confused) {
      // Classic hand scratching top of head!
      fx = 8 + Math.sin(t * 10 + h.id) * 2.5;
      fy = torsoY - 60 + Math.cos(t * 10 + h.id) * 2;
    } else if (cheer) {
      fx = 18;
      fy = torsoY - 50;
    } else if (h.pose === "carry") {
      fx = 16;
      fy = torsoY - 42;
    } else if (eating) {
      const chew = 0.5 + 0.5 * Math.sin(t * 4.5 + h.id);
      fx = lerp(14, 10, chew);
      fy = lerp(torsoY - 12, torsoY - 36, chew);
    }
    clayCapsule(10, torsoY - 26, fx, fy, 5.4, "#f2c29d", h.skinDark);

    // Era tool / food prop
    if (!confused && h.pose !== "carry") {
      this.drawEraTool(ctx, eating ? "food" : outfit.tool, fx, fy);
    }

    ctx.restore();
  }

  drawEraTool(ctx, tool, x, y) {
    ctx.save();
    ctx.translate(x, y);
    if (tool === "food") {
      ctx.fillStyle = "#b8552d";
      ctx.beginPath();
      ctx.ellipse(5, -3, 6.5, 4.5, -0.3, 0, Math.PI * 2);
      ctx.fill();
    } else if (tool === "club" || tool === "branch") {
      ctx.strokeStyle = "#6e4728";
      ctx.lineWidth = 4.5;
      ctx.lineCap = "round";
      ctx.beginPath();
      ctx.moveTo(-2, 4); ctx.lineTo(14, -14);
      ctx.stroke();
    } else if (tool === "spear" || tool === "hoe") {
      ctx.strokeStyle = "#70492b";
      ctx.lineWidth = 3.2;
      ctx.beginPath();
      ctx.moveTo(-10, 18); ctx.lineTo(16, -26);
      ctx.stroke();
      ctx.fillStyle = "#b9bfc4";
      ctx.beginPath();
      ctx.moveTo(16, -26); ctx.lineTo(21, -35); ctx.lineTo(12, -29);
      ctx.closePath();
      ctx.fill();
    } else if (tool === "hammer" || tool === "wrench") {
      ctx.strokeStyle = "#755132";
      ctx.lineWidth = 3.2;
      ctx.beginPath();
      ctx.moveTo(0, 6); ctx.lineTo(10, -12);
      ctx.stroke();
      ctx.fillStyle = "#7a8591";
      ctx.beginPath();
      ctx.roundRect(5, -17, 11, 6, 2);
      ctx.fill();
    } else if (tool === "coffee") {
      ctx.fillStyle = "#f5efe2";
      ctx.beginPath();
      ctx.roundRect(-2, -10, 9, 11, 2);
      ctx.fill();
      ctx.fillStyle = "#c9874c";
      ctx.fillRect(-2, -6, 9, 3.5);
    } else if (tool === "laptop") {
      ctx.fillStyle = "#c4cdd6";
      ctx.beginPath();
      ctx.roundRect(0, -10, 14, 9, 2);
      ctx.fill();
      ctx.fillStyle = "#6cb5e6";
      ctx.fillRect(2, -8, 10, 5);
    }
    ctx.restore();
  }

  /* Draw a charming read-only desktop icon replica as bouncy prey! */
  drawPreyIcon(ctx, p, t) {
    const hop = p.heldByUser ? 14 : p.caught ? 0 : Math.abs(Math.sin(p.hopPhase)) * 8;
    const tilt = p.heldByUser ? Math.sin(t * 14) * 0.16 : Math.sin(p.hopPhase) * 0.08;
    const isTarget = p === this.activeTarget;

    ctx.save();
    ctx.translate(p.x, p.y);

    // Ground shadow
    if (!p.caught) {
      ctx.fillStyle = "rgba(18, 14, 10, 0.34)";
      ctx.beginPath();
      ctx.ellipse(0, 16, p.heldByUser ? 16 : 20, 6.5, 0, 0, Math.PI * 2);
      ctx.fill();
    }

    ctx.translate(0, -hop);
    ctx.rotate(tilt);

    // Tactile clay-badge frame around the desktop icon replica (signals grabbable!)
    const size = p.heldByUser ? 44 : 38;
    ctx.fillStyle = p.heldByUser ? "rgba(255, 244, 214, 0.96)" : "rgba(250, 242, 224, 0.9)";
    ctx.strokeStyle = p.heldByUser ? "#f0b254" : isTarget ? "rgba(240, 178, 84, 0.9)" : "rgba(70, 54, 40, 0.45)";
    ctx.lineWidth = p.heldByUser ? 3 : 2;
    ctx.beginPath();
    ctx.roundRect(-size / 2, -size / 2, size, size, 10);
    ctx.fill();
    ctx.stroke();

    const img = this.iconImageCache.get(p.iconId);
    if (img && img.complete && img.naturalWidth) {
      ctx.drawImage(img, -size * 0.38, -size * 0.38, size * 0.76, size * 0.76);
    } else {
      ctx.fillStyle = p.color;
      ctx.beginPath();
      ctx.roundRect(-size * 0.34, -size * 0.34, size * 0.68, size * 0.68, 6);
      ctx.fill();
      ctx.fillStyle = "#fff";
      ctx.font = "700 10px sans-serif";
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(p.glyph, 0, 1);
    }

    // Crisp miniature desktop icon label underneath
    ctx.rotate(-tilt);
    ctx.font = '600 11px "Microsoft YaHei UI", sans-serif';
    const tw = ctx.measureText(p.name).width;
    ctx.fillStyle = "rgba(20, 16, 13, 0.74)";
    ctx.beginPath();
    ctx.roundRect(-tw / 2 - 6, size / 2 + 4, tw + 12, 16, 999);
    ctx.fill();
    ctx.fillStyle = "#faf1de";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(p.name, 0, size / 2 + 12.5);
    ctx.restore();
  }

  drawNameTag(ctx, h) {
    const pos = this.worldToScreen(h.x, h.y + 10);
    if (pos.x < 18 || pos.x > this.width - 18 || pos.y < 42 || pos.y > this.height - 62) return;
    ctx.save();
    ctx.font = '600 11px "Microsoft YaHei UI", sans-serif';
    const tw = ctx.measureText(h.name).width;
    ctx.fillStyle = "rgba(22, 18, 15, 0.72)";
    ctx.strokeStyle = "rgba(240, 198, 132, 0.45)";
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.roundRect(pos.x - tw / 2 - 7, pos.y, tw + 14, 17, 999);
    ctx.fill();
    ctx.stroke();
    ctx.fillStyle = "#f9edd7";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(h.name, pos.x, pos.y + 9);
    ctx.restore();
  }

  drawQuestionMarks(ctx, h, t) {
    const pos = this.worldToScreen(h.x, h.y - 108 * h.scale);
    ctx.save();
    ctx.font = "800 22px Georgia, serif";
    ctx.fillStyle = "#ffe07d";
    ctx.strokeStyle = "#3a2210";
    ctx.lineWidth = 3.5;
    const bounce = Math.sin(t * 9 + h.id) * 4;
    ctx.strokeText("?", pos.x - 6, pos.y + bounce);
    ctx.fillText("?", pos.x - 6, pos.y + bounce);
    ctx.restore();
  }

  drawSpeechBubble(ctx, h) {
    const pos = this.worldToScreen(h.x, h.y - 118 * h.scale - h.jumpY);
    const text = h.speech;
    ctx.save();
    const compact = this.width < 520;
    const fontSize = compact ? 12.5 : 14;
    ctx.font = `600 ${fontSize}px "Noto Serif SC", "Microsoft YaHei UI", serif`;
    const maxW = Math.min(compact ? this.width - 24 : 290, this.width - 24);
    const padX = 11;
    const lines = [];
    let cur = "";
    const noStart = new Set(["。", "，", "、", "！", "？", "」", "…"]);
    for (let i = 0; i < text.length; i++) {
      const ch = text[i];
      const next = text[i + 1];
      if (ctx.measureText(cur + ch).width > maxW - padX * 2 && cur) {
        if (noStart.has(ch)) { lines.push(cur + ch); cur = ""; continue; }
        lines.push(cur);
        cur = ch;
      } else {
        cur += ch;
        if (next && noStart.has(next) && ctx.measureText(cur + next).width > maxW - padX * 2 && cur.length > 2) {
          lines.push(cur.slice(0, -1));
          cur = cur.slice(-1);
        }
      }
    }
    if (cur) lines.push(cur);

    const lineH = compact ? 18 : 20;
    const textW = Math.max(...lines.map(l => ctx.measureText(l).width));
    const boxW = Math.min(maxW, textW + padX * 2);
    const boxH = lines.length * lineH + 12;
    const bx = clamp(pos.x - boxW / 2, 12, this.width - boxW - 12);
    const by = clamp(pos.y - boxH, 52, this.height - boxH - 86);

    ctx.fillStyle = "rgba(26, 21, 17, 0.9)";
    ctx.strokeStyle = "rgba(240, 178, 84, 0.72)";
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    ctx.roundRect(bx, by, boxW, boxH, 10);
    ctx.fill();
    ctx.stroke();

    const tx = clamp(pos.x, bx + 14, bx + boxW - 14);
    ctx.beginPath();
    ctx.moveTo(tx - 6, by + boxH - 1);
    ctx.lineTo(tx, by + boxH + 7);
    ctx.lineTo(tx + 6, by + boxH - 1);
    ctx.closePath();
    ctx.fill();

    ctx.fillStyle = "#fdf4e3";
    ctx.textBaseline = "top";
    lines.forEach((line, idx) => ctx.fillText(line, bx + padX, by + 6 + idx * lineH));
    ctx.restore();
  }
}
