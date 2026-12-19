/**
 * Cosmic constellation background.
 * Drifting star particles that link into constellation lines, with a soft
 * "nebula" glow, twinkling, and a gentle gravitational pull toward the cursor.
 */
(function () {
  'use strict';

  var canvas = document.getElementById('constellation');
  if (!canvas) return;

  var ctx = canvas.getContext('2d');
  var particles = [];
  var width = 0;
  var height = 0;
  var reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  // Tunables
  var MAX_PARTICLES = 200;
  var DENSITY = 0.00011;          // particles per pixel, capped by MAX_PARTICLES
  var LINK_DIST = 150;            // px between connected particles
  var BASE_SPEED = 0.22;
  var MOUSE_RADIUS = 180;         // cursor link / attraction radius

  var mouse = { x: -9999, y: -9999, active: false };

  function makeParticle() {
    return {
      x: Math.random() * width,
      y: Math.random() * height,
      vx: (Math.random() - 0.5) * BASE_SPEED,
      vy: (Math.random() - 0.5) * BASE_SPEED,
      r: Math.random() * 1.7 + 0.4,
      phase: Math.random() * Math.PI * 2,
      twinkle: Math.random() * 0.035 + 0.012
    };
  }

  function buildParticles() {
    var target = Math.min(MAX_PARTICLES, Math.floor(width * height * DENSITY));
    particles = [];
    for (var i = 0; i < target; i++) {
      particles.push(makeParticle());
    }
  }

  function resize() {
    width = canvas.width = window.innerWidth;
    height = canvas.height = window.innerHeight;
    buildParticles();
  }

  function draw() {
    ctx.clearRect(0, 0, width, height);

    var i, j, p, q;

    // Update and draw each particle (with twinkle).
    for (i = 0; i < particles.length; i++) {
      p = particles[i];

      p.x += p.vx;
      p.y += p.vy;
      p.phase += p.twinkle;

      // Gentle attraction toward the cursor.
      if (mouse.active) {
        var dxm = mouse.x - p.x;
        var dym = mouse.y - p.y;
        var dm = dxm * dxm + dym * dym;
        if (dm < MOUSE_RADIUS * MOUSE_RADIUS && dm > 1) {
          var dist = Math.sqrt(dm);
          var force = (MOUSE_RADIUS - dist) / MOUSE_RADIUS;
          p.vx += (dxm / dist) * force * 0.02;
          p.vy += (dym / dist) * force * 0.02;
        }
      }

      // Clamp speed so particles don't run away.
      var sp = Math.sqrt(p.vx * p.vx + p.vy * p.vy);
      var maxSp = BASE_SPEED * 2.2;
      if (sp > maxSp) {
        p.vx = (p.vx / sp) * maxSp;
        p.vy = (p.vy / sp) * maxSp;
      }

      // Wrap around edges.
      if (p.x < 0) p.x = width;
      if (p.x > width) p.x = 0;
      if (p.y < 0) p.y = height;
      if (p.y > height) p.y = 0;

      var alpha = 0.35 + 0.55 * (0.5 + 0.5 * Math.sin(p.phase));
      ctx.beginPath();
      ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2);
      ctx.fillStyle = 'rgba(255,255,255,' + alpha.toFixed(3) + ')';
      ctx.fill();
    }

    // Draw constellation links between nearby particles.
    for (i = 0; i < particles.length; i++) {
      p = particles[i];
      for (j = i + 1; j < particles.length; j++) {
        q = particles[j];
        var dx = p.x - q.x;
        var dy = p.y - q.y;
        var d2 = dx * dx + dy * dy;
        if (d2 < LINK_DIST * LINK_DIST) {
          var dist = Math.sqrt(d2);
          var opacity = (1 - dist / LINK_DIST) * 0.32;
          ctx.beginPath();
          ctx.moveTo(p.x, p.y);
          ctx.lineTo(q.x, q.y);
          ctx.strokeStyle = 'rgba(147,197,253,' + opacity.toFixed(3) + ')';
          ctx.lineWidth = 0.6;
          ctx.stroke();
        }
      }

      // Link particles near the cursor to the cursor itself.
      if (mouse.active) {
        var mx = mouse.x - p.x;
        var my = mouse.y - p.y;
        var md = mx * mx + my * my;
        if (md < MOUSE_RADIUS * MOUSE_RADIUS) {
          var mdist = Math.sqrt(md);
          var mop = (1 - mdist / MOUSE_RADIUS) * 0.55;
          ctx.beginPath();
          ctx.moveTo(p.x, p.y);
          ctx.lineTo(mouse.x, mouse.y);
          ctx.strokeStyle = 'rgba(186,217,255,' + mop.toFixed(3) + ')';
          ctx.lineWidth = 0.7;
          ctx.stroke();
        }
      }
    }
  }

  function frame() {
    draw();
    requestAnimationFrame(frame);
  }

  window.addEventListener('resize', resize);
  window.addEventListener('mousemove', function (e) {
    mouse.x = e.clientX;
    mouse.y = e.clientY;
    mouse.active = true;
  });
  window.addEventListener('mouseout', function () {
    mouse.active = false;
    mouse.x = -9999;
    mouse.y = -9999;
  });

  resize();

  if (reducedMotion) {
    // Draw a single static starfield instead of animating.
    draw();
  } else {
    requestAnimationFrame(frame);
  }
})();
