/**
 * Genealogy front-end: interactive binary tree + sponsor lineage, with
 * search and re-rooting via the JSON APIs.
 */
(function () {
  'use strict';

  var treeEl = document.getElementById('genealogy-tree');
  var searchResultsEl = document.getElementById('search-results');
  var searchInput = document.getElementById('genealogy-search');
  var searchBtn = document.getElementById('search-btn');
  var btnUp = document.getElementById('btn-up');
  var btnReset = document.getElementById('btn-reset');
  var tabTree = document.getElementById('tab-tree');
  var tabLineage = document.getElementById('tab-lineage');

  var currentRoot = window.__rootMemberId;
  var stack = [];
  var mode = 'tree';

  var API_TREE = window.__apiTree;
  var API_LINEAGE = window.__apiLineage;
  var API_SEARCH = window.__apiSearch;
  var REGISTER_BASE = window.__registerBase;

  function inviteUrl(code, leg) {
    return REGISTER_BASE + '?sponsor=' + encodeURIComponent(code) + '&leg=' + leg;
  }

  function copyText(text) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(function () {
        window.alert('Invite link copied: ' + text);
      });
    } else {
      window.alert('Invite link: ' + text);
    }
  }

  function emptySlot(parent, leg) {
    return (
      '<div class="tree-empty">' +
      '<button class="btn btn-sm btn-outline" data-code="' + parent.member_code +
      '" data-leg="' + leg + '">+ Copy invite</button>' +
      '</div>'
    );
  }

  function nodeHTML(node) {
    if (!node) return '<div class="tree-empty">&#8212;</div>';
    var cls = node.is_active ? 'active' : 'inactive';
    var html = '<div class="tree-node">';
    html +=
      '<div class="tree-box ' + cls + '" data-id="' + node.id + '" title="' +
      (node.name || '') + '">';
    html += '<div class="tree-code">' + node.member_code + '</div>';
    html += '<div class="tree-rank">' + node.rank + '</div>';
    html += '<div class="tree-bv">L ' + node.left_bv + ' &middot; R ' + node.right_bv + '</div>';
    html += '</div>';
    html += '<div class="tree-children">';
    html += '<div class="tree-col">' + (node.left ? nodeHTML(node.left) : emptySlot(node, 'LEFT')) + '</div>';
    html += '<div class="tree-col">' + (node.right ? nodeHTML(node.right) : emptySlot(node, 'RIGHT')) + '</div>';
    html += '</div>';
    html += '</div>';
    return html;
  }

  function renderTree(data) {
    treeEl.innerHTML = nodeHTML(data);
    searchResultsEl.style.display = 'none';
  }

  function lineageHTML(generations) {
    if (!generations.length) return '<p class="muted">No personally sponsored recruits.</p>';
    var html = '';
    for (var g = 0; g < generations.length; g++) {
      if (!generations[g].length) continue;
      html += '<div class="gen"><h3>Generation ' + (g + 1) + '</h3><ul class="gen-list">';
      for (var i = 0; i < generations[g].length; i++) {
        var m = generations[g][i];
        var cls = m.is_active ? 'active' : 'inactive';
        html += '<li class="' + cls + '"><span class="code">' + m.member_code + '</span> ' +
          (m.name || '') + ' &middot; ' + m.rank + '</li>';
      }
      html += '</ul></div>';
    }
    return html;
  }

  function renderLineage(data) {
    treeEl.innerHTML = lineageHTML(data);
    searchResultsEl.style.display = 'none';
  }

  function loadTree(id) {
    fetch(API_TREE + '?member_id=' + id)
      .then(function (r) { return r.json(); })
      .then(function (res) { renderTree(res.tree); })
      .catch(function () { window.alert('Failed to load tree'); });
  }

  function loadLineage(id) {
    fetch(API_LINEAGE + '?member_id=' + id)
      .then(function (r) { return r.json(); })
      .then(function (res) { renderLineage(res.lineage); })
      .catch(function () { window.alert('Failed to load lineage'); });
  }

  function doSearch(q) {
    if (!q) { searchResultsEl.style.display = 'none'; return; }
    fetch(API_SEARCH + '?q=' + encodeURIComponent(q))
      .then(function (r) { return r.json(); })
      .then(function (res) {
        var rows = res.results || [];
        var html = '<h3>Results</h3><ul class="gen-list">';
        for (var i = 0; i < rows.length; i++) {
          var r = rows[i];
          html += '<li><a href="#" data-jump="' + r.id + '">' + r.member_code + ' &middot; ' +
            (r.name || '') + '</a> <span class="muted">(' + r.rank + ')</span></li>';
        }
        html += '</ul>';
        searchResultsEl.innerHTML = html;
        searchResultsEl.style.display = 'block';
      });
  }

  // --- events ---
  treeEl.addEventListener('click', function (e) {
    var box = e.target.closest('.tree-box');
    if (box && box.dataset.id) {
      stack.push(currentRoot);
      currentRoot = parseInt(box.dataset.id, 10);
      loadTree(currentRoot);
      return;
    }
    var btn = e.target.closest('button[data-code]');
    if (btn) {
      copyText(inviteUrl(btn.dataset.code, btn.dataset.leg));
    }
  });

  searchResultsEl.addEventListener('click', function (e) {
    var a = e.target.closest('a[data-jump]');
    if (a) {
      e.preventDefault();
      stack.push(currentRoot);
      currentRoot = parseInt(a.dataset.jump, 10);
      searchResultsEl.style.display = 'none';
      loadTree(currentRoot);
    }
  });

  btnUp.addEventListener('click', function () {
    if (stack.length) {
      currentRoot = stack.pop();
      loadTree(currentRoot);
    }
  });

  btnReset.addEventListener('click', function () {
    stack = [];
    currentRoot = window.__rootMemberId;
    loadTree(currentRoot);
  });

  searchBtn.addEventListener('click', function () { doSearch(searchInput.value.trim()); });
  searchInput.addEventListener('keydown', function (e) {
    if (e.key === 'Enter') { e.preventDefault(); doSearch(searchInput.value.trim()); }
  });

  tabTree.addEventListener('click', function () {
    mode = 'tree';
    tabTree.classList.add('active');
    tabLineage.classList.remove('active');
    loadTree(currentRoot);
  });

  tabLineage.addEventListener('click', function () {
    mode = 'lineage';
    tabLineage.classList.add('active');
    tabTree.classList.remove('active');
    loadLineage(currentRoot);
  });

  // initial render
  renderTree(window.__treeData);
})();
