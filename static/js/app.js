(function () {
  const api = window.CampusApi;
  const { state, escapeHtml, formatRelativeTime, statusBadge, showToast } = window.CampusState;
  const ui = window.CampusComponents;

  let searchTimer = null;

  async function init() {
    bindStaticEvents();
    await refreshBootstrap();
    await loadFeed();
  }

  async function refreshBootstrap() {
    try {
      const data = await api.get('/api/bootstrap');
      state.config = data.config;
      state.user = data.user;
      state.stats = data.stats;
      state.unreadNotifications = data.unread_notifications || 0;
      applyBrandingAndConfig();
      renderHeaderUser();
      renderStats();
    } catch (err) {
      showToast(err.message, 'error');
    }
  }

  function applyBrandingAndConfig() {
    const cfg = state.config;
    document.title = `${cfg.college_short_name} — ${cfg.tagline}`;
    document.getElementById('navCollegeName').textContent = cfg.college_name;
    document.getElementById('navTagline').textContent = cfg.tagline;
    document.getElementById('heroSecurityBanner').textContent = `${cfg.security_desk_location} · ${cfg.security_desk_phone}`;
    document.getElementById('footerCollegeName').textContent = cfg.college_name;
    document.getElementById('footerDeskInfo').textContent = cfg.security_desk_location;
    document.getElementById('footerDeskPhone').textContent = cfg.security_desk_phone;

    const catSel = document.getElementById('categoryFilter');
    const prevCat = state.filters.category;
    catSel.innerHTML = '<option value="all">All Categories</option>' +
      (cfg.categories || []).map((c) => `<option value="${escapeHtml(c)}">${escapeHtml(c)}</option>`).join('');
    catSel.value = prevCat;

    const bldSel = document.getElementById('buildingFilter');
    const prevBld = state.filters.building;
    bldSel.innerHTML = '<option value="all">All Campus Buildings</option>' +
      (cfg.buildings || []).map((b) => `<option value="${escapeHtml(b)}">${escapeHtml(b)}</option>`).join('');
    bldSel.value = prevBld;

    renderBuildingChips();
  }

  function renderBuildingChips() {
    const wrap = document.getElementById('buildingQuickChips');
    const buildings = ['all', ...(state.config.buildings || []).slice(0, 7)];
    wrap.innerHTML = buildings.map((b) => {
      const active = state.filters.building === b ? 'active' : '';
      const label = b === 'all' ? 'All Campus' : b;
      return `<button type="button" class="bld-chip ${active}" data-quick-building="${escapeHtml(b)}">${escapeHtml(label)}</button>`;
    }).join('');
  }

  function renderStats() {
    document.getElementById('statActiveLost').textContent = state.stats.active_lost ?? 0;
    document.getElementById('statActiveFound').textContent = state.stats.active_found ?? 0;
    document.getElementById('statResolved').textContent = state.stats.resolved ?? 0;
    document.getElementById('statOpenClaims').textContent = state.stats.pending_claims ?? 0;

    const adminBadge = document.getElementById('navAdminBadge');
    const adminPending = (state.stats.pending_review || 0) + (state.stats.pending_claims || 0);
    if (state.user && state.user.role === 'admin' && adminPending > 0) {
      adminBadge.textContent = adminPending;
      adminBadge.classList.remove('hidden');
    } else {
      adminBadge.classList.add('hidden');
    }
  }

  function renderHeaderUser() {
    const slot = document.getElementById('authHeaderSlot');
    const notifWrap = document.getElementById('notifWrap');
    const notifDot = document.getElementById('notifDot');
    const adminBtn = document.getElementById('navAdminBtn');
    const dashBadge = document.getElementById('navDashBadge');

    if (!state.user) {
      notifWrap.classList.add('hidden');
      adminBtn.classList.add('hidden');
      dashBadge.classList.add('hidden');
      slot.innerHTML = '<button class="btn btn-ghost btn-sm" id="openAuthBtn">Student Sign In</button>';
      document.getElementById('openAuthBtn').addEventListener('click', () => openAuthModal('login'));
      if (state.view === 'admin' || state.view === 'dashboard') {
        switchView('feed');
      }
      return;
    }

    notifWrap.classList.remove('hidden');
    if (state.unreadNotifications > 0) {
      notifDot.textContent = state.unreadNotifications;
      notifDot.classList.remove('hidden');
      dashBadge.textContent = state.unreadNotifications;
      dashBadge.classList.remove('hidden');
    } else {
      notifDot.classList.add('hidden');
      dashBadge.classList.add('hidden');
    }

    if (state.user.role === 'admin') {
      adminBtn.classList.remove('hidden');
    } else {
      adminBtn.classList.add('hidden');
      if (state.view === 'admin') switchView('feed');
    }

    const initials = state.user.name
      .split(/\s+/)
      .slice(0, 2)
      .map((s) => s[0]?.toUpperCase() || '')
      .join('');

    slot.innerHTML = `
      <div class="user-menu-wrap">
        <button class="user-chip" id="userChipBtn" type="button">
          <span class="user-avatar">${escapeHtml(initials)}</span>
          <span>${escapeHtml(state.user.name.split(' ')[0])}</span>
        </button>
        <div class="user-dropdown hidden" id="userDropdown">
          <div class="dropdown-head">
            <div style="font-weight:700;font-size:0.9rem;">${escapeHtml(state.user.name)}</div>
            <div class="muted" style="font-size:0.78rem;">${escapeHtml(state.user.email)}</div>
            <div style="margin-top:4px;"><span class="badge badge-subtle">${state.user.role === 'admin' ? 'Campus Security Admin' : escapeHtml(state.user.student_id)}</span></div>
          </div>
          <button class="dropdown-item" id="dropDashBtn">My Dashboard</button>
          ${state.user.role === 'admin' ? '<button class="dropdown-item" id="dropAdminBtn">Security Desk Admin</button>' : ''}
          <button class="dropdown-item" id="dropLogoutBtn" style="color:var(--lost);">Sign Out</button>
        </div>
      </div>
    `;

    document.getElementById('userChipBtn').addEventListener('click', (e) => {
      e.stopPropagation();
      document.getElementById('userDropdown').classList.toggle('hidden');
      document.getElementById('notifPopover').classList.add('hidden');
    });
    document.getElementById('dropDashBtn').addEventListener('click', () => {
      document.getElementById('userDropdown').classList.add('hidden');
      switchView('dashboard');
    });
    const dropAdmin = document.getElementById('dropAdminBtn');
    if (dropAdmin) {
      dropAdmin.addEventListener('click', () => {
        document.getElementById('userDropdown').classList.add('hidden');
        switchView('admin');
      });
    }
    document.getElementById('dropLogoutBtn').addEventListener('click', handleLogout);
  }

  async function handleLogout() {
    try {
      await api.post('/api/auth/logout');
      state.user = null;
      state.unreadNotifications = 0;
      renderHeaderUser();
      renderStats();
      await loadFeed();
      showToast('Signed out.', 'info');
    } catch (err) {
      showToast(err.message, 'error');
    }
  }

  function bindStaticEvents() {
    document.querySelectorAll('.nav-tab').forEach((btn) => {
      btn.addEventListener('click', () => switchView(btn.dataset.view));
    });

    document.getElementById('brandLink').addEventListener('click', (e) => {
      e.preventDefault();
      switchView('feed');
    });

    document.getElementById('quickLostBtn').addEventListener('click', () => openReportFlow('lost'));
    document.getElementById('quickFoundBtn').addEventListener('click', () => openReportFlow('found'));
    document.getElementById('heroReportLostBtn').addEventListener('click', () => openReportFlow('lost'));
    document.getElementById('heroReportFoundBtn').addEventListener('click', () => openReportFlow('found'));
    document.getElementById('dashNewPostBtn').addEventListener('click', () => openReportFlow('lost'));
    document.getElementById('heroDeskInfoBtn').addEventListener('click', () => {
      openModal(ui.renderDeskInfoModal(state.config));
    });

    // Feed filter bindings
    document.querySelectorAll('.type-pills .type-pill').forEach((pill) => {
      pill.addEventListener('click', () => {
        document.querySelectorAll('.type-pills .type-pill').forEach((p) => p.classList.remove('active'));
        pill.classList.add('active');
        state.filters.type = pill.dataset.type;
        state.filters.status = pill.dataset.status;
        loadFeed();
      });
    });

    document.getElementById('searchInput').addEventListener('input', (e) => {
      state.filters.q = e.target.value.trim();
      clearTimeout(searchTimer);
      searchTimer = setTimeout(loadFeed, 220);
    });

    document.getElementById('categoryFilter').addEventListener('change', (e) => {
      state.filters.category = e.target.value;
      loadFeed();
    });

    document.getElementById('buildingFilter').addEventListener('change', (e) => {
      state.filters.building = e.target.value;
      renderBuildingChips();
      loadFeed();
    });

    document.getElementById('sortFilter').addEventListener('change', (e) => {
      state.filters.sort = e.target.value;
      loadFeed();
    });

    document.getElementById('heldDeskToggle').addEventListener('change', (e) => {
      state.filters.heldAtDesk = e.target.checked;
      loadFeed();
    });

    document.getElementById('clearFiltersBtn').addEventListener('click', () => {
      state.filters = {
        type: 'all',
        status: 'open',
        category: 'all',
        building: 'all',
        sort: 'newest',
        heldAtDesk: false,
        q: '',
      };
      document.querySelectorAll('.type-pills .type-pill').forEach((p, idx) => {
        p.classList.toggle('active', idx === 0);
      });
      document.getElementById('searchInput').value = '';
      document.getElementById('categoryFilter').value = 'all';
      document.getElementById('buildingFilter').value = 'all';
      document.getElementById('sortFilter').value = 'newest';
      document.getElementById('heldDeskToggle').checked = false;
      renderBuildingChips();
      loadFeed();
    });

    document.getElementById('buildingQuickChips').addEventListener('click', (e) => {
      const btn = e.target.closest('[data-quick-building]');
      if (!btn) return;
      state.filters.building = btn.dataset.quickBuilding;
      document.getElementById('buildingFilter').value = state.filters.building;
      renderBuildingChips();
      loadFeed();
    });

    document.getElementById('itemsGrid').addEventListener('click', (e) => {
      const card = e.target.closest('[data-item-id]');
      if (card) openItemDetail(Number(card.dataset.itemId));
    });
    document.getElementById('itemsGrid').addEventListener('keydown', (e) => {
      if (e.key !== 'Enter' && e.key !== ' ') return;
      const card = e.target.closest('[data-item-id]');
      if (card) {
        e.preventDefault();
        openItemDetail(Number(card.dataset.itemId));
      }
    });

    // Dashboard & Admin subtabs
    document.getElementById('dashSubtabs').addEventListener('click', (e) => {
      const tab = e.target.closest('[data-dashtab]');
      if (!tab) return;
      state.dashTab = tab.dataset.dashtab;
      document.querySelectorAll('#dashSubtabs .subtab').forEach((t) => t.classList.toggle('active', t === tab));
      renderDashboardTab();
    });

    document.getElementById('adminSubtabs').addEventListener('click', (e) => {
      const tab = e.target.closest('[data-admintab]');
      if (!tab) return;
      state.adminTab = tab.dataset.admintab;
      document.querySelectorAll('#adminSubtabs .subtab').forEach((t) => t.classList.toggle('active', t === tab));
      renderAdminTab();
    });

    document.getElementById('refreshAdminBtn').addEventListener('click', loadAdminOverview);

    // Notifications popover
    document.getElementById('notifToggleBtn').addEventListener('click', async (e) => {
      e.stopPropagation();
      const pop = document.getElementById('notifPopover');
      const dropdown = document.getElementById('userDropdown');
      if (dropdown) dropdown.classList.add('hidden');
      pop.classList.toggle('hidden');
      if (!pop.classList.contains('hidden')) {
        await loadNotificationsPopover();
      }
    });

    document.getElementById('markAllReadBtn').addEventListener('click', async () => {
      await api.post('/api/notifications/read', {});
      state.unreadNotifications = 0;
      renderHeaderUser();
      await loadNotificationsPopover();
    });

    // Modal controls
    document.getElementById('modalCloseBtn').addEventListener('click', closeModal);
    document.getElementById('modalBackdrop').addEventListener('click', (e) => {
      if (e.target.id === 'modalBackdrop') closeModal();
    });

    document.addEventListener('click', (e) => {
      const pop = document.getElementById('notifPopover');
      if (pop && !e.target.closest('#notifWrap')) pop.classList.add('hidden');
      const drop = document.getElementById('userDropdown');
      if (drop && !e.target.closest('.user-menu-wrap')) drop.classList.add('hidden');
    });

    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') closeModal();
    });
  }

  function switchView(viewName) {
    if ((viewName === 'dashboard' || viewName === 'admin') && !state.user) {
      openAuthModal('login');
      return;
    }
    if (viewName === 'admin' && state.user.role !== 'admin') {
      showToast('Campus Security / Admin privileges required.', 'error');
      return;
    }

    state.view = viewName;
    document.querySelectorAll('.nav-tab').forEach((t) => t.classList.toggle('active', t.dataset.view === viewName));
    document.getElementById('viewFeed').classList.toggle('hidden', viewName !== 'feed');
    document.getElementById('viewDashboard').classList.toggle('hidden', viewName !== 'dashboard');
    document.getElementById('viewAdmin').classList.toggle('hidden', viewName !== 'admin');

    if (viewName === 'feed') loadFeed();
    if (viewName === 'dashboard') loadDashboard();
    if (viewName === 'admin') loadAdminOverview();
  }

  async function loadFeed() {
    const f = state.filters;
    const params = new URLSearchParams();
    params.set('type', f.type);
    params.set('status', f.status);
    params.set('category', f.category);
    params.set('building', f.building);
    params.set('sort', f.sort);
    if (f.heldAtDesk) params.set('held_at_desk', '1');
    if (f.q) params.set('q', f.q);

    const hasActiveFilter = f.type !== 'all' || f.status !== 'open' || f.category !== 'all' || f.building !== 'all' || f.heldAtDesk || f.q;
    document.getElementById('clearFiltersBtn').classList.toggle('hidden', !hasActiveFilter);

    try {
      const data = await api.get(`/api/items?${params.toString()}`);
      state.items = data.items || [];
      state.stats = data.stats || state.stats;
      renderStats();

      document.getElementById('feedResultsCount').textContent =
        `Showing ${state.items.length} report${state.items.length === 1 ? '' : 's'}`;

      const grid = document.getElementById('itemsGrid');
      if (state.items.length === 0) {
        grid.innerHTML = `
          <div class="empty-state">
            <h3 style="margin:0 0 6px;color:var(--text);">No matching campus reports found</h3>
            <p style="margin:0 0 14px;">Try widening your search keywords or building filter, or post a new Lost/Found report.</p>
            <button class="btn btn-primary btn-sm" id="emptyPostLostBtn">Report Lost Item</button>
          </div>
        `;
        document.getElementById('emptyPostLostBtn').addEventListener('click', () => openReportFlow('lost'));
        return;
      }
      grid.innerHTML = state.items.map(ui.renderItemCard).join('');
    } catch (err) {
      showToast(err.message, 'error');
    }
  }

  // ---- Modals ----
  function openModal(html) {
    document.getElementById('modalBody').innerHTML = html;
    document.getElementById('modalBackdrop').classList.remove('hidden');
  }

  function closeModal() {
    document.getElementById('modalBackdrop').classList.add('hidden');
    document.getElementById('modalBody').innerHTML = '';
  }

  function openAuthModal(mode = 'login') {
    openModal(ui.renderAuthModal(mode, state.config));

    document.querySelectorAll('[data-auth-mode]').forEach((tab) => {
      tab.addEventListener('click', () => openAuthModal(tab.dataset.authMode));
    });

    document.querySelectorAll('[data-demo-email]').forEach((btn) => {
      btn.addEventListener('click', () => {
        document.getElementById('loginEmail').value = btn.dataset.demoEmail;
        document.getElementById('loginPassword').value = btn.dataset.demoPass;
        document.getElementById('loginForm').requestSubmit();
      });
    });

    const loginForm = document.getElementById('loginForm');
    if (loginForm) {
      loginForm.addEventListener('submit', async (e) => {
        e.preventDefault();
        try {
          const res = await api.post('/api/auth/login', {
            email: document.getElementById('loginEmail').value.trim(),
            password: document.getElementById('loginPassword').value,
          });
          state.user = res.user;
          closeModal();
          await refreshBootstrap();
          await loadFeed();
          showToast(`Welcome back, ${res.user.name}!`, 'success');
        } catch (err) {
          showToast(err.message, 'error');
        }
      });
    }

    const signupForm = document.getElementById('signupForm');
    if (signupForm) {
      signupForm.addEventListener('submit', async (e) => {
        e.preventDefault();
        try {
          const res = await api.post('/api/auth/register', {
            name: document.getElementById('regName').value.trim(),
            student_id: document.getElementById('regStudentId').value.trim(),
            email: document.getElementById('regEmail').value.trim(),
            password: document.getElementById('regPassword').value,
          });
          state.user = res.user;
          closeModal();
          await refreshBootstrap();
          await loadFeed();
          showToast(`Account created! Welcome, ${res.user.name}.`, 'success');
        } catch (err) {
          showToast(err.message, 'error');
        }
      });
    }
  }

  function openReportFlow(defaultType = 'lost', existingItem = null) {
    if (!state.user) {
      showToast('Please sign in with your college account to post a report.', 'info');
      openAuthModal('login');
      return;
    }

    openModal(ui.renderReportModal(defaultType, existingItem, state.config, state.user));

    document.querySelectorAll('[data-report-type]').forEach((btn) => {
      btn.addEventListener('click', () => {
        if (btn.disabled) return;
        document.querySelectorAll('[data-report-type]').forEach((b) => b.classList.remove('active'));
        btn.classList.add('active');
        document.getElementById('repType').value = btn.dataset.reportType;
      });
    });

    const uploadZone = document.getElementById('repUploadZone');
    const fileInput = document.getElementById('repFileInput');
    const preview = document.getElementById('repImagePreview');
    const urlInput = document.getElementById('repImageUrl');
    const statusSpan = document.getElementById('repUploadStatus');
    const clearBtn = document.getElementById('repClearImgBtn');

    async function processUpload(file) {
      if (!file) return;
      statusSpan.textContent = 'Uploading image...';
      try {
        const uploadedUrl = await api.uploadImageFile(file);
        urlInput.value = uploadedUrl;
        preview.src = uploadedUrl;
        preview.classList.remove('hidden');
        clearBtn.classList.remove('hidden');
        statusSpan.textContent = `Uploaded: ${file.name}`;
      } catch (err) {
        statusSpan.textContent = 'Upload failed.';
        showToast(err.message, 'error');
      }
    }

    uploadZone.addEventListener('click', () => fileInput.click());
    fileInput.addEventListener('change', () => processUpload(fileInput.files[0]));
    uploadZone.addEventListener('dragover', (e) => {
      e.preventDefault();
      uploadZone.classList.add('dragover');
    });
    uploadZone.addEventListener('dragleave', () => uploadZone.classList.remove('dragover'));
    uploadZone.addEventListener('drop', (e) => {
      e.preventDefault();
      uploadZone.classList.remove('dragover');
      if (e.dataTransfer.files[0]) processUpload(e.dataTransfer.files[0]);
    });

    clearBtn.addEventListener('click', () => {
      urlInput.value = '';
      preview.src = '';
      preview.classList.add('hidden');
      clearBtn.classList.add('hidden');
      fileInput.value = '';
      statusSpan.textContent = 'Photo removed.';
    });

    document.getElementById('reportForm').addEventListener('submit', async (e) => {
      e.preventDefault();
      const editId = e.target.dataset.editId;
      const heldCheckbox = document.getElementById('repHeldDesk');
      const payload = {
        type: document.getElementById('repType').value,
        title: document.getElementById('repTitle').value.trim(),
        category: document.getElementById('repCategory').value,
        event_date: document.getElementById('repDate').value,
        building: document.getElementById('repBuilding').value,
        location_detail: document.getElementById('repLocationDetail').value.trim(),
        description: document.getElementById('repDescription').value.trim(),
        image_url: urlInput.value.trim(),
        verification_question: document.getElementById('repVerQuestion').value.trim(),
        verification_answer: document.getElementById('repVerAnswer').value.trim(),
        tags: document.getElementById('repTags').value.trim(),
        contact_note: document.getElementById('repContactNote').value.trim(),
      };
      if (heldCheckbox) {
        payload.held_at_desk = heldCheckbox.checked;
      }

      try {
        if (editId) {
          await api.patch(`/api/items/${editId}`, payload);
          showToast('Report updated.', 'success');
          await openItemDetail(Number(editId));
        } else {
          const created = await api.post('/api/items', payload);
          const msg = created.item.status === 'pending_review'
            ? 'Submitted for Campus Security review!'
            : 'Report published to CampusTrace!';
          showToast(msg, 'success');
          if (created.matches && created.matches.length > 0 && created.item.status === 'active') {
            showToast(`Found ${created.matches.length} potential match(es) on campus!`, 'info');
            await openItemDetail(created.item.id);
          } else {
            closeModal();
          }
        }
        await loadFeed();
        if (state.view === 'dashboard') await loadDashboard();
        if (state.view === 'admin') await loadAdminOverview();
      } catch (err) {
        showToast(err.message, 'error');
      }
    });
  }

  async function openItemDetail(itemId) {
    try {
      const detail = await api.get(`/api/items/${itemId}`);
      openModal(ui.renderItemDetailModal(detail, state.config, state.user));

      const signInBtn = document.getElementById('detailSignInBtn');
      if (signInBtn) {
        signInBtn.addEventListener('click', () => openAuthModal('login'));
      }

      document.querySelectorAll('[data-open-item]').forEach((el) => {
        el.addEventListener('click', () => openItemDetail(Number(el.dataset.openItem)));
      });

      const proofInput = document.getElementById('claimProofInput');
      if (proofInput) {
        proofInput.addEventListener('change', async () => {
          const file = proofInput.files[0];
          if (!file) return;
          const st = document.getElementById('claimProofStatus');
          st.textContent = 'Uploading proof image...';
          try {
            const url = await api.uploadImageFile(file);
            document.getElementById('claimProofUrl').value = url;
            st.textContent = `Attached: ${file.name}`;
          } catch (err) {
            st.textContent = 'Upload failed.';
            showToast(err.message, 'error');
          }
        });
      }

      const claimForm = document.getElementById('claimForm');
      if (claimForm) {
        claimForm.addEventListener('submit', async (e) => {
          e.preventDefault();
          try {
            await api.post(`/api/items/${itemId}/claims`, {
              claim_type: claimForm.dataset.claimType,
              verification_response: document.getElementById('claimAnswer').value.trim(),
              message: document.getElementById('claimMessage').value.trim(),
              proof_image_url: document.getElementById('claimProofUrl').value.trim(),
            });
            showToast('Verification claim submitted! The poster has been notified.', 'success');
            await openItemDetail(itemId);
            await refreshBootstrap();
          } catch (err) {
            showToast(err.message, 'error');
          }
        });
      }

      document.querySelectorAll('[data-claim-decision]').forEach((btn) => {
        btn.addEventListener('click', async () => {
          const action = btn.dataset.claimDecision;
          const claimId = Number(btn.dataset.claimId);
          const resolveItem = btn.dataset.resolve === '1';
          const note = action === 'reject' ? (window.prompt('Optional note for claimant:', 'Details did not match item.') || '') : '';
          try {
            await api.post(`/api/claims/${claimId}/decision`, {
              action,
              reviewer_note: note,
              resolve_item: resolveItem,
            });
            showToast(action === 'approve' ? 'Claim approved! Contact info unlocked.' : 'Claim rejected.', 'success');
            await openItemDetail(itemId);
            await loadFeed();
          } catch (err) {
            showToast(err.message, 'error');
          }
        });
      });

      document.querySelectorAll('[data-item-action]').forEach((btn) => {
        btn.addEventListener('click', async () => {
          const action = btn.dataset.itemAction;
          try {
            if (action === 'edit') {
              openReportFlow(detail.item.type, detail.item);
              return;
            }
            if (action === 'delete') {
              if (!window.confirm('Delete this report permanently?')) return;
              await api.del(`/api/items/${itemId}`);
              closeModal();
              showToast('Report deleted.', 'info');
            } else if (action === 'resolve') {
              await api.patch(`/api/items/${itemId}`, { status: 'resolved' });
              showToast('Marked as Reunited / Resolved!', 'success');
              await openItemDetail(itemId);
            } else if (action === 'reopen') {
              await api.patch(`/api/items/${itemId}`, { status: 'active' });
              showToast('Report reopened.', 'info');
              await openItemDetail(itemId);
            } else if (action === 'approve-post') {
              await api.patch(`/api/items/${itemId}`, { status: 'active' });
              showToast('Report approved and published.', 'success');
              await openItemDetail(itemId);
            } else if (action === 'toggle-desk') {
              const held = btn.dataset.held === '1';
              await api.patch(`/api/items/${itemId}`, { held_at_desk: !held });
              showToast(!held ? 'Marked as held at Campus Security Desk.' : 'Security Desk flag removed.', 'info');
              await openItemDetail(itemId);
            }
            await loadFeed();
            if (state.view === 'dashboard') await loadDashboard();
            if (state.view === 'admin') await loadAdminOverview();
          } catch (err) {
            showToast(err.message, 'error');
          }
        });
      });
    } catch (err) {
      showToast(err.message, 'error');
    }
  }

  // ---- Notifications Popover ----
  async function loadNotificationsPopover() {
    const list = document.getElementById('notifList');
    try {
      const dash = await api.get('/api/dashboard');
      const notifs = dash.notifications || [];
      if (notifs.length === 0) {
        list.innerHTML = '<div style="padding:16px;" class="muted">No notifications yet.</div>';
        return;
      }
      list.innerHTML = notifs.map((n) => `
        <div class="notif-item ${n.is_read ? '' : 'unread'}" data-notif-id="${n.id}" data-notif-item="${n.item_id || ''}">
          <div class="notif-title">${escapeHtml(n.title)}</div>
          <div class="notif-msg">${escapeHtml(n.message)}</div>
          <div class="muted" style="font-size:0.72rem;margin-top:4px;">${escapeHtml(formatRelativeTime(n.created_at))}</div>
        </div>
      `).join('');

      list.querySelectorAll('[data-notif-id]').forEach((el) => {
        el.addEventListener('click', async () => {
          await api.post('/api/notifications/read', { id: Number(el.dataset.notifId) });
          await refreshBootstrap();
          document.getElementById('notifPopover').classList.add('hidden');
          if (el.dataset.notifItem) {
            openItemDetail(Number(el.dataset.notifItem));
          }
        });
      });
    } catch (err) {
      list.innerHTML = `<div style="padding:14px;" class="muted">${escapeHtml(err.message)}</div>`;
    }
  }

  // ---- Student Dashboard ----
  async function loadDashboard() {
    try {
      const data = await api.get('/api/dashboard');
      state.dashboard = data;
      const pendingIncoming = data.incoming_claims.filter((c) => c.status === 'pending').length;

      document.getElementById('dashUserSubtitle').textContent =
        `${state.user.name} (${state.user.student_id}) · ${state.user.email}`;
      document.getElementById('dashIncomingCount').textContent = pendingIncoming;
      document.getElementById('dashPostsCount').textContent = data.my_items.length;
      document.getElementById('dashSubmittedCount').textContent = data.my_claims.length;

      document.getElementById('dashKpiRow').innerHTML = `
        <div class="stat-tile found"><span class="stat-label">My Reports</span><strong class="stat-value">${data.my_items.length}</strong></div>
        <div class="stat-tile claims"><span class="stat-label">Incoming Pending</span><strong class="stat-value">${pendingIncoming}</strong></div>
        <div class="stat-tile resolved"><span class="stat-label">Claims Submitted</span><strong class="stat-value">${data.my_claims.length}</strong></div>
        <div class="stat-tile lost"><span class="stat-label">Unread Alerts</span><strong class="stat-value">${data.notifications.filter((n) => !n.is_read).length}</strong></div>
      `;

      renderDashboardTab();
    } catch (err) {
      showToast(err.message, 'error');
    }
  }

  function renderDashboardTab() {
    const data = state.dashboard;
    if (!data) return;
    const container = document.getElementById('dashTabContent');

    if (state.dashTab === 'incoming') {
      if (data.incoming_claims.length === 0) {
        container.innerHTML = '<div class="empty-state">No incoming claims on your reports yet.</div>';
        return;
      }
      container.innerHTML = data.incoming_claims.map((c) => `
        <div class="claim-card">
          <div class="claim-head">
            <div>
              <strong>${escapeHtml(c.claimant_name)}</strong> <span class="muted mono">(${escapeHtml(c.claimant_student_id)} · ${escapeHtml(c.claimant_email)})</span>
              <div class="muted" style="font-size:0.82rem;">On: <a href="#" data-dash-item="${c.item_id}" style="color:var(--cyan);">${escapeHtml(c.item_title)}</a> · ${escapeHtml(formatRelativeTime(c.created_at))}</div>
            </div>
            <span class="badge ${c.status === 'approved' ? 'badge-found' : c.status === 'rejected' ? 'badge-lost' : 'badge-pending_review'}">${escapeHtml(c.status)}</span>
          </div>
          <div class="qa-box">
            ${c.verification_question ? `<div><strong>Question:</strong> ${escapeHtml(c.verification_question)}</div>` : ''}
            ${c.verification_answer ? `<div><strong>Your Expected Answer:</strong> <span class="mono">${escapeHtml(c.verification_answer)}</span></div>` : ''}
            <div><strong>Claimant Answer:</strong> ${escapeHtml(c.verification_response)}</div>
            ${c.message ? `<div><strong>Message:</strong> ${escapeHtml(c.message)}</div>` : ''}
          </div>
          ${c.status === 'pending' ? `
            <div style="display:flex;gap:8px;flex-wrap:wrap;">
              <button class="btn btn-found btn-sm" data-dash-decision="approve" data-claim-id="${c.id}" data-resolve="1">Approve &amp; Mark Reunited</button>
              <button class="btn btn-secondary btn-sm" data-dash-decision="approve" data-claim-id="${c.id}" data-resolve="0">Approve Only</button>
              <button class="btn btn-danger btn-sm" data-dash-decision="reject" data-claim-id="${c.id}">Reject</button>
            </div>
          ` : ''}
        </div>
      `).join('');
    } else if (state.dashTab === 'posts') {
      if (data.my_items.length === 0) {
        container.innerHTML = '<div class="empty-state">You have not posted any lost or found items yet.</div>';
        return;
      }
      container.innerHTML = `<div class="items-grid">${data.my_items.map(ui.renderItemCard).join('')}</div>`;
      container.querySelectorAll('[data-item-id]').forEach((card) => {
        card.addEventListener('click', () => openItemDetail(Number(card.dataset.itemId)));
      });
    } else if (state.dashTab === 'submitted') {
      if (data.my_claims.length === 0) {
        container.innerHTML = '<div class="empty-state">You have not submitted any claims or found-reports yet.</div>';
        return;
      }
      container.innerHTML = data.my_claims.map((c) => `
        <div class="claim-card">
          <div class="claim-head">
            <div>
              <strong><a href="#" data-dash-item="${c.item_id}" style="color:var(--text);text-decoration:none;">${escapeHtml(c.item_title)}</a></strong>
              <div class="muted" style="font-size:0.8rem;">${escapeHtml(c.item_building)} · Posted by ${escapeHtml(c.poster_name)} · ${escapeHtml(formatRelativeTime(c.created_at))}</div>
            </div>
            <span class="badge ${c.status === 'approved' ? 'badge-found' : c.status === 'rejected' ? 'badge-lost' : 'badge-pending_review'}">${escapeHtml(c.status)}</span>
          </div>
          <div class="qa-box">
            <div><strong>Your Verification Response:</strong> ${escapeHtml(c.verification_response)}</div>
            ${c.reviewer_note ? `<div><strong>Reviewer Note:</strong> ${escapeHtml(c.reviewer_note)}</div>` : ''}
          </div>
          ${c.unlocked_contact ? `
            <div class="alert-box success">
              <strong>Handoff Contact Unlocked:</strong> <span class="mono">${escapeHtml(c.unlocked_contact.email)}</span> (${escapeHtml(c.unlocked_contact.student_id)})
              ${c.unlocked_contact.contact_note ? ` · ${escapeHtml(c.unlocked_contact.contact_note)}` : ''}
            </div>
          ` : ''}
        </div>
      `).join('');
    } else {
      container.innerHTML = data.notifications.length === 0
        ? '<div class="empty-state">No notifications yet.</div>'
        : data.notifications.map((n) => `
          <div class="panel-card" style="display:flex;justify-content:space-between;align-items:center;gap:12px;">
            <div>
              <strong>${escapeHtml(n.title)}</strong>
              <div class="muted" style="font-size:0.84rem;">${escapeHtml(n.message)}</div>
              <div class="muted" style="font-size:0.75rem;margin-top:4px;">${escapeHtml(formatRelativeTime(n.created_at))}</div>
            </div>
            ${n.item_id ? `<button class="btn btn-secondary btn-sm" data-dash-item="${n.item_id}">Open</button>` : ''}
          </div>
        `).join('');
    }

    container.querySelectorAll('[data-dash-item]').forEach((el) => {
      el.addEventListener('click', (e) => {
        e.preventDefault();
        openItemDetail(Number(el.dataset.dashItem));
      });
    });

    container.querySelectorAll('[data-dash-decision]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const action = btn.dataset.dashDecision;
        const claimId = Number(btn.dataset.claimId);
        const resolveItem = btn.dataset.resolve === '1';
        const note = action === 'reject' ? (window.prompt('Optional note for claimant:', 'Details did not match.') || '') : '';
        try {
          await api.post(`/api/claims/${claimId}/decision`, { action, reviewer_note: note, resolve_item: resolveItem });
          showToast(action === 'approve' ? 'Claim approved!' : 'Claim rejected.', 'success');
          await loadDashboard();
          await refreshBootstrap();
        } catch (err) {
          showToast(err.message, 'error');
        }
      });
    });
  }

  // ---- Admin / Campus Security Desk ----
  async function loadAdminOverview() {
    try {
      const data = await api.get('/api/admin/overview');
      state.adminOverview = data;
      const st = data.stats;

      document.getElementById('adminClaimsCount').textContent = data.claims.filter((c) => c.status === 'pending').length;
      document.getElementById('adminItemsCount').textContent = data.items.length;
      document.getElementById('adminUsersCount').textContent = data.users.length;

      document.getElementById('adminKpiRow').innerHTML = `
        <div class="stat-tile lost"><span class="stat-label">Total Reports</span><strong class="stat-value">${st.total_items}</strong></div>
        <div class="stat-tile claims"><span class="stat-label">Pending Claims</span><strong class="stat-value">${st.pending_claims}</strong></div>
        <div class="stat-tile found"><span class="stat-label">Held at Desk</span><strong class="stat-value">${st.held_at_desk}</strong></div>
        <div class="stat-tile resolved"><span class="stat-label">Resolution Rate</span><strong class="stat-value">${st.resolution_rate}%</strong></div>
      `;

      const maxBld = Math.max(1, ...(data.building_breakdown || []).map((b) => b.count));
      const maxCat = Math.max(1, ...(data.category_breakdown || []).map((c) => c.count));

      document.getElementById('adminAnalyticsGrid').innerHTML = `
        <div class="panel-card" style="margin:0;">
          <strong style="display:block;margin-bottom:12px;">Campus Building Hotspots</strong>
          ${(data.building_breakdown || []).slice(0, 6).map((b) => `
            <div class="bar-row">
              <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${escapeHtml(b.building)}</span>
              <div class="bar-track"><div class="bar-fill" style="width:${Math.round((b.count / maxBld) * 100)}%"></div></div>
              <span class="muted">${b.count}</span>
            </div>
          `).join('')}
        </div>
        <div class="panel-card" style="margin:0;">
          <strong style="display:block;margin-bottom:12px;">Reports by Category</strong>
          ${(data.category_breakdown || []).slice(0, 6).map((c) => `
            <div class="bar-row">
              <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${escapeHtml(c.category)}</span>
              <div class="bar-track"><div class="bar-fill" style="width:${Math.round((c.count / maxCat) * 100)}%"></div></div>
              <span class="muted">${c.count}</span>
            </div>
          `).join('')}
        </div>
      `;

      renderAdminTab();
    } catch (err) {
      showToast(err.message, 'error');
    }
  }

  function renderAdminTab() {
    const data = state.adminOverview;
    if (!data) return;
    const container = document.getElementById('adminTabContent');

    if (state.adminTab === 'claims') {
      const pendingItems = data.items.filter((i) => i.status === 'pending_review');
      const pendingHtml = pendingItems.length ? `
        <div class="panel-card">
          <strong style="display:block;margin-bottom:10px;">Pending Moderation Queue (${pendingItems.length})</strong>
          ${pendingItems.map((i) => `
            <div style="display:flex;justify-content:space-between;align-items:center;gap:12px;padding:10px 0;border-bottom:1px solid var(--border);">
              <div>
                <strong>${escapeHtml(i.title)}</strong> <span class="muted">(${escapeHtml(i.type)} · ${escapeHtml(i.building)})</span>
                <div class="muted" style="font-size:0.8rem;">By ${escapeHtml(i.poster_name)}</div>
              </div>
              <div style="display:flex;gap:8px;">
                <button class="btn btn-found btn-sm" data-admin-approve-item="${i.id}">Publish</button>
                <button class="btn btn-secondary btn-sm" data-admin-open-item="${i.id}">Inspect</button>
              </div>
            </div>
          `).join('')}
        </div>
      ` : '';

      const claimsHtml = data.claims.length === 0
        ? '<div class="empty-state">No claims in system.</div>'
        : data.claims.map((c) => `
          <div class="claim-card">
            <div class="claim-head">
              <div>
                <strong>${escapeHtml(c.item_title)}</strong> ${c.held_at_desk ? '<span class="badge badge-desk">Desk Item</span>' : ''}
                <div class="muted" style="font-size:0.8rem;">
                  Claimant: ${escapeHtml(c.claimant_name)} (${escapeHtml(c.claimant_student_id)}) · Owner/Finder: ${escapeHtml(c.owner_name)}
                </div>
              </div>
              <span class="badge ${c.status === 'approved' ? 'badge-found' : c.status === 'rejected' ? 'badge-lost' : 'badge-pending_review'}">${escapeHtml(c.status)}</span>
            </div>
            <div class="qa-box">
              ${c.verification_question ? `<div><strong>Question:</strong> ${escapeHtml(c.verification_question)}</div>` : ''}
              ${c.verification_answer ? `<div><strong>Expected Answer:</strong> <span class="mono">${escapeHtml(c.verification_answer)}</span></div>` : ''}
              <div><strong>Claimant Response:</strong> ${escapeHtml(c.verification_response)}</div>
            </div>
            <div style="display:flex;gap:8px;flex-wrap:wrap;">
              <button class="btn btn-secondary btn-sm" data-admin-open-item="${c.item_id}">View Item</button>
              ${c.status === 'pending' ? `
                <button class="btn btn-found btn-sm" data-admin-claim-decision="approve" data-claim-id="${c.id}">Approve &amp; Resolve</button>
                <button class="btn btn-danger btn-sm" data-admin-claim-decision="reject" data-claim-id="${c.id}">Reject</button>
              ` : ''}
            </div>
          </div>
        `).join('');

      container.innerHTML = pendingHtml + claimsHtml;
    } else if (state.adminTab === 'items') {
      container.innerHTML = `
        <div class="table-wrap">
          <table class="data-table">
            <thead>
              <tr>
                <th>Item</th>
                <th>Type</th>
                <th>Building</th>
                <th>Reporter</th>
                <th>Status</th>
                <th>Security Desk</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              ${data.items.map((i) => `
                <tr>
                  <td><strong>${escapeHtml(i.title)}</strong><div class="muted" style="font-size:0.76rem;">${escapeHtml(i.category)} · ${escapeHtml(i.event_date)}</div></td>
                  <td>${escapeHtml(i.type.toUpperCase())}</td>
                  <td>${escapeHtml(i.building)}</td>
                  <td>${escapeHtml(i.poster_name)}</td>
                  <td>${statusBadge(i)}</td>
                  <td>
                    <button class="btn btn-ghost btn-sm" data-admin-toggle-desk="${i.id}" data-held="${i.held_at_desk ? '1' : '0'}">${i.held_at_desk ? 'At Desk' : 'Mark At Desk'}</button>
                  </td>
                  <td>
                    <div style="display:flex;gap:6px;">
                      <button class="btn btn-secondary btn-sm" data-admin-open-item="${i.id}">Inspect</button>
                      ${i.status !== 'resolved' ? `<button class="btn btn-found btn-sm" data-admin-resolve="${i.id}">Resolve</button>` : ''}
                    </div>
                  </td>
                </tr>
              `).join('')}
            </tbody>
          </table>
        </div>
      `;
    } else if (state.adminTab === 'users') {
      container.innerHTML = `
        <div class="table-wrap">
          <table class="data-table">
            <thead>
              <tr>
                <th>Name</th>
                <th>Email</th>
                <th>Campus ID</th>
                <th>Role</th>
                <th>Activity</th>
                <th>Status</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              ${data.users.map((u) => `
                <tr>
                  <td><strong>${escapeHtml(u.name)}</strong></td>
                  <td class="mono">${escapeHtml(u.email)}</td>
                  <td class="mono">${escapeHtml(u.student_id)}</td>
                  <td><span class="badge badge-subtle">${escapeHtml(u.role)}</span></td>
                  <td class="muted">${u.items_count} posts · ${u.claims_count} claims</td>
                  <td>${u.is_active ? '<span class="badge badge-found">Active</span>' : '<span class="badge badge-lost">Suspended</span>'}</td>
                  <td>
                    ${u.id === state.user.id ? '<span class="muted">You</span>' : `
                      <div style="display:flex;gap:6px;">
                        <button class="btn btn-ghost btn-sm" data-admin-toggle-active="${u.id}" data-active="${u.is_active ? '1' : '0'}">${u.is_active ? 'Suspend' : 'Activate'}</button>
                        <button class="btn btn-secondary btn-sm" data-admin-toggle-role="${u.id}" data-role="${escapeHtml(u.role)}">${u.role === 'admin' ? 'Make Student' : 'Make Admin'}</button>
                      </div>
                    `}
                  </td>
                </tr>
              `).join('')}
            </tbody>
          </table>
        </div>
      `;
    } else {
      const s = data.settings;
      container.innerHTML = `
        <form id="adminSettingsForm" class="panel-card form-grid">
          <div class="form-group">
            <label class="form-label" for="setCollegeName">College Name</label>
            <input class="form-control" id="setCollegeName" required value="${escapeHtml(s.college_name)}" />
          </div>
          <div class="form-group">
            <label class="form-label" for="setShortName">Portal Brand Name</label>
            <input class="form-control" id="setShortName" required value="${escapeHtml(s.college_short_name)}" />
          </div>
          <div class="form-group full">
            <label class="form-label" for="setTagline">Portal Tagline</label>
            <input class="form-control" id="setTagline" value="${escapeHtml(s.tagline)}" />
          </div>
          <div class="form-group">
            <label class="form-label" for="setDeskLoc">Security Desk Location</label>
            <input class="form-control" id="setDeskLoc" value="${escapeHtml(s.security_desk_location)}" />
          </div>
          <div class="form-group">
            <label class="form-label" for="setDeskPhone">Security Desk Phone</label>
            <input class="form-control" id="setDeskPhone" value="${escapeHtml(s.security_desk_phone)}" />
          </div>
          <div class="form-group full">
            <label class="form-label" for="setDomains">Allowed College Email Domains (comma separated)</label>
            <input class="form-control mono" id="setDomains" value="${escapeHtml((s.allowed_email_domains || []).join(', '))}" />
          </div>
          <div class="form-group full">
            <label class="toggle-chip" for="setEnforceEmail">
              <input type="checkbox" id="setEnforceEmail" ${s.enforce_college_email ? 'checked' : ''} />
              <span>Require college email domains on student signup</span>
            </label>
          </div>
          <div class="form-group full">
            <label class="toggle-chip" for="setRequireApproval">
              <input type="checkbox" id="setRequireApproval" ${s.require_admin_approval ? 'checked' : ''} />
              <span>Require Campus Security approval before new student posts appear publicly</span>
            </label>
          </div>
          <div class="form-group full" style="display:flex;justify-content:flex-end;">
            <button type="submit" class="btn btn-primary">Save Portal Settings</button>
          </div>
        </form>
      `;

      document.getElementById('adminSettingsForm').addEventListener('submit', async (e) => {
        e.preventDefault();
        try {
          await api.patch('/api/admin/settings', {
            college_name: document.getElementById('setCollegeName').value.trim(),
            college_short_name: document.getElementById('setShortName').value.trim(),
            tagline: document.getElementById('setTagline').value.trim(),
            security_desk_location: document.getElementById('setDeskLoc').value.trim(),
            security_desk_phone: document.getElementById('setDeskPhone').value.trim(),
            allowed_email_domains: document.getElementById('setDomains').value,
            enforce_college_email: document.getElementById('setEnforceEmail').checked,
            require_admin_approval: document.getElementById('setRequireApproval').checked,
          });
          showToast('Portal settings updated!', 'success');
          await refreshBootstrap();
          await loadAdminOverview();
        } catch (err) {
          showToast(err.message, 'error');
        }
      });
    }

    // Bind dynamic admin actions
    async function runAdminAction(fn) {
      try {
        await fn();
      } catch (err) {
        showToast(err.message, 'error');
      }
    }

    container.querySelectorAll('[data-admin-open-item]').forEach((btn) => {
      btn.addEventListener('click', () => openItemDetail(Number(btn.dataset.adminOpenItem)));
    });
    container.querySelectorAll('[data-admin-approve-item]').forEach((btn) => {
      btn.addEventListener('click', () => runAdminAction(async () => {
        await api.patch(`/api/items/${btn.dataset.adminApproveItem}`, { status: 'active' });
        showToast('Report published!', 'success');
        await loadAdminOverview();
      }));
    });
    container.querySelectorAll('[data-admin-resolve]').forEach((btn) => {
      btn.addEventListener('click', () => runAdminAction(async () => {
        await api.patch(`/api/items/${btn.dataset.adminResolve}`, { status: 'resolved' });
        showToast('Item marked resolved.', 'success');
        await loadAdminOverview();
      }));
    });
    container.querySelectorAll('[data-admin-toggle-desk]').forEach((btn) => {
      btn.addEventListener('click', () => runAdminAction(async () => {
        const held = btn.dataset.held === '1';
        await api.patch(`/api/items/${btn.dataset.adminToggleDesk}`, { held_at_desk: !held });
        await loadAdminOverview();
      }));
    });
    container.querySelectorAll('[data-admin-claim-decision]').forEach((btn) => {
      btn.addEventListener('click', () => runAdminAction(async () => {
        const action = btn.dataset.adminClaimDecision;
        const note = action === 'reject'
          ? (window.prompt('Note for claimant:', 'Unable to verify ownership.') || '')
          : 'Verified by Campus Security';
        await api.post(`/api/claims/${btn.dataset.claimId}/decision`, {
          action,
          reviewer_note: note,
          resolve_item: action === 'approve',
        });
        showToast(action === 'approve' ? 'Claim approved.' : 'Claim rejected.', 'success');
        await loadAdminOverview();
        await refreshBootstrap();
      }));
    });
    container.querySelectorAll('[data-admin-toggle-active]').forEach((btn) => {
      btn.addEventListener('click', () => runAdminAction(async () => {
        const active = btn.dataset.active === '1';
        await api.patch(`/api/admin/users/${btn.dataset.adminToggleActive}`, { is_active: !active });
        showToast(active ? 'Account suspended.' : 'Account activated.', 'info');
        await loadAdminOverview();
      }));
    });
    container.querySelectorAll('[data-admin-toggle-role]').forEach((btn) => {
      btn.addEventListener('click', () => runAdminAction(async () => {
        const nextRole = btn.dataset.role === 'admin' ? 'student' : 'admin';
        await api.patch(`/api/admin/users/${btn.dataset.adminToggleRole}`, { role: nextRole });
        showToast(`Updated role to ${nextRole}.`, 'info');
        await loadAdminOverview();
      }));
    });
  }

  window.addEventListener('DOMContentLoaded', init);
})();
