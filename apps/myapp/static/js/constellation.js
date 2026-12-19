/**
 * Cosmic constellation background.
 * Drifting, twinkling star particles linked by constellation lines.
 * The cursor repels nearby stars (they get pushed out of the way) and
 * draws constellation lines toward itself. Occasional shooting stars.
 */
(function () {
  'use strict';

  var canvas = document.getElementById('constellation');
  if (!canvas) return;

  var ctx = canvas.getContext('2d');
  var particles = [];
  var shootingStars = [];
  var width = 0;
  var height = 0;

  // Tunables
  var MAX_PARTICLES = 220;
  var DENSITY = 0.00013;        // particles per pixel (capped by MAX_PARTICLES)
  var LINK_DIST = 150;          // px between connected particles
  var BASE_SPEED = 0.45;        // visible drift
  var MOUSE_RADIUS = 170;       // cursor repel / link radius
  var REPEL = 3.5;              // px/frame push at the very center of the cursor

  var mouse = { x: -9999, y: -9999, active: false };

  function makeParticle() {
    return {
      x: Math.random() * width,
      y: Math.random() * height,
      vx: (Math.random() - 0.5) * BASE_SPEED,
      vy: (Math.random() - 0.5) * BASE_SPEED,
      r: Math.random() * 1.8 + 0.5,
      phase: Math.random() * Math.PI * 2,
      twinkle: Math.random() * 0.06 + 0.02
    };
  }

  function buildParticles() {
    particles = [];
    var target = Math.min(MAX_PARTICLES, Math.floor(width * height * DENSITY));
    for (var i = 0; i < target; i++) {
      particles.push(makeParticle());
    }
  }

  function resize() {
    width = canvas.width = window.innerWidth;
    height = canvas.height = window.innerHeight;
    buildParticles();
  }

  function spawnShootingStar() {
    var fromLeft = Math.random() < 0.5;
    shootingStars.push({
      x: fromLeft ? Math.random() * width * 0.4 : Math.random() * width * 0.6 + width * 0.4,
      y: Math.random() * height * 0.4,
      vx: (fromLeft ? 1 : -1) * (Math.random() * 5 + 4),
      vy: Math.random() * 2.5 + 1.5,
      life: 1
    });
  }

  function draw() {
    ctx.clearRect(0, 0, width, height);

    var i, p, q;

    // --- Particles: drift, repel from cursor, twinkle, draw ---
    for (i = 0; i < particles.length; i++) {
      p = particles[i];

      p.x += p.vx;
      p.y += p.vy;
      p.phase += p.twinkle;

      // Push stars away from the cursor (position-based, smooth).
      if (mouse.active) {
        var dx = p.x - mouse.x;
        var dy = p.y - mouse.y;
        var d2 = dx * dx + dy * dy;
        if (d2 < MOUSE_RADIUS * MOUSE_RADIUS && d2 > 0.01) {
          var d = Math.sqrt(d2);
          var force = (MOUSE_RADIUS - d) / MOUSE_RADIUS; // 1 center -> 0 edge
          p.x += (dx / d) * force * REPEL;
          p.y += (dy / d) * force * REPEL;
        }
      }

      // Wrap around the edges.
      if (p.x < 0) p.x = width;
      else if (p.x > width) p.x = 0;
      if (p.y < 0) p.y = height;
      else if (p.y > height) p.y = 0;

      var alpha = 0.4 + 0.6 * (0.5 + 0.5 * Math.sin(p.phase));
      ctx.beginPath();
      ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2);
      ctx.fillStyle = 'rgba(255,255,255,' + alpha.toFixed(3) + ')';
      ctx.fill();
    }

    // --- Links: between nearby particles, and toward the cursor ---
    for (i = 0; i < particles.length; i++) {
      p = particles[i];

      for (var j = i + 1; j < particles.length; j++) {
        q = particles[j];
        var ldx = p.x - q.x;
        var ldy = p.y - q.y;
        var ld2 = ldx * ldx + ldy * ldy;
        if (ld2 < LINK_DIST * LINK_DIST) {
          var ldist = Math.sqrt(ld2);
          var lop = (1 - ldist / LINK_DIST) * 0.32;
          ctx.beginPath();
          ctx.moveTo(p.x, p.y);
          ctx.lineTo(q.x, q.y);
          ctx.strokeStyle = 'rgba(147,197,253,' + lop.toFixed(3) + ')';
          ctx.lineWidth = 0.6;
          ctx.stroke();
        }
      }

      // Lines from nearby stars to the cursor.
      if (mouse.active) {
        var mx = mouse.x - p.x;
        var my = mouse.y - p.y;
        var md2 = mx * mx + my * my;
        if (md2 < MOUSE_RADIUS * MOUSE_RADIUS) {
          var mdist = Math.sqrt(md2);
          var mop = (1 - mdist / MOUSE_RADIUS) * 0.6;
          ctx.beginPath();
          ctx.moveTo(p.x, p.y);
          ctx.lineTo(mouse.x, mouse.y);
          ctx.strokeStyle = 'rgba(186,217,255,' + mop.toFixed(3) + ')';
          ctx.lineWidth = 0.7;
          ctx.stroke();
        }
      }
    }

    // --- Shooting stars ---
    if (Math.random() < 0.006) spawnShootingStar();

    for (i = shootingStars.length - 1; i >= 0; i--) {
      var s = shootingStars[i];
      s.x += s.vx;
      s.y += s.vy;
      s.life -= 0.015;

      if (s.life <= 0) {
        shootingStars.splice(i, 1);
        continue;
      }

      var tail = 9;
      var tx = s.x - s.vx * tail;
      var ty = s.y - s.vy * tail;
      var grad = ctx.createLinearGradient(s.x, s.y, tx, ty);
      grad.addColorStop(0, 'rgba(255,255,255,' + (0.9 * s.life).toFixed(3) + ')');
      grad.addColorStop(1, 'rgba(255,255,255,0)');
      ctx.beginPath();
      ctx.moveTo(s.x, s.y);
      ctx.lineTo(tx, ty);
      ctx.strokeStyle = grad;
      ctx.lineWidth = 1.5;
      ctx.stroke();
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
  });

  // Touch support (mobile / tablet).
  window.addEventListener('touchmove', function (e) {
    if (e.touches.length) {
      mouse.x = e.touches[0].clientX;
      mouse.y = e.touches[0].clientY;
      mouse.active = true;
    }
  }, { passive: true });
  window.addEventListener('touchend', function () {
    mouse.active = false;
  });

  resize();
  requestAnimationFrame(frame);
})();
