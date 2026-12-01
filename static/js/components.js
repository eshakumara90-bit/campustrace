(function () {
  const { escapeHtml, safeImageUrl, formatRelativeTime, statusBadge } = window.CampusState;

  function renderItemCard(item) {
    const img = safeImageUrl(item.image_url, item.category);
    const deskBadge = item.held_at_desk
      ? '<span class="badge badge-desk">At Security Desk</span>'
      : '';
    const roleTag = item.poster_role === 'admin' ? 'Campus Security' : 'Verified Student';
    const claimsText = item.pending_claims_count > 0
      ? `${item.pending_claims_count} pending claim${item.pending_claims_count > 1 ? 's' : ''}`
      : 'Open';

    return `
      <article class="item-card" data-item-id="${item.id}" tabindex="0">
        <div class="card-media">
          <img src="${escapeHtml(img)}" alt="${escapeHtml(item.title)}" loading="lazy" />
          <div class="card-badges">
            ${statusBadge(item)}
            ${deskBadge}
          </div>
        </div>
        <div class="card-body">
          <div class="card-meta-top">
            <span class="badge badge-subtle">${escapeHtml(item.category)}</span>
            <span>${escapeHtml(formatRelativeTime(item.created_at))}</span>
          </div>
          <h3 class="card-title">${escapeHtml(item.title)}</h3>
          <p class="card-desc">${escapeHtml(item.description)}</p>
          <div class="card-loc">
            <div><strong>Location:</strong> ${escapeHtml(item.building)}${item.location_detail ? ` · ${escapeHtml(item.location_detail)}` : ''}</div>
            <div><strong>Date:</strong> ${escapeHtml(item.event_date)}</div>
          </div>
          <div class="card-footer">
            <span>${escapeHtml(item.poster_name)} · ${roleTag}</span>
            <span>${escapeHtml(claimsText)}</span>
          </div>
        </div>
      </article>
    `;
  }

  function renderAuthModal(mode, config) {
    const domains = (config.allowed_email_domains || ['.edu']).join(', ');
    const emailHint = config.enforce_college_email
      ? `Requires college email (${escapeHtml(domains)})`
      : 'Any valid email accepted';

    return `
      <div style="margin-bottom:16px;">
        <h2 style="margin:0 0 4px;">${mode === 'signup' ? 'Create Student Account' : 'Sign In to ' + escapeHtml(config.college_short_name)}</h2>
        <p class="muted" style="margin:0;font-size:0.88rem;">Post lost or found items, submit verification claims, and unlock handoff details.</p>
      </div>

      <div class="subtabs" style="margin-bottom:16px;">
        <button class="subtab ${mode === 'login' ? 'active' : ''}" data-auth-mode="login">Sign In</button>
        <button class="subtab ${mode === 'signup' ? 'active' : ''}" data-auth-mode="signup">Student Sign Up</button>
      </div>

      ${mode === 'login' ? `
        <form id="loginForm" class="form-grid">
          <div class="form-group full">
            <label class="form-label" for="loginEmail">College Email</label>
            <input class="form-control" id="loginEmail" type="email" required placeholder="maya.lin@campus.edu" />
          </div>
          <div class="form-group full">
            <label class="form-label" for="loginPassword">Password</label>
            <input class="form-control" id="loginPassword" type="password" required placeholder="••••••••" />
          </div>
          <div class="form-group full">
            <button type="submit" class="btn btn-primary">Sign In</button>
          </div>
        </form>

        <div class="demo-strip">
          <div style="font-size:0.82rem;font-weight:700;">Quick Demo Accounts (1-Click Sign In)</div>
          <div class="muted" style="font-size:0.78rem;margin-top:2px;">Explore both the Student workflow and Campus Security Admin Desk immediately:</div>
          <div class="demo-btn-row">
            <button class="btn btn-secondary btn-sm" data-demo-email="maya.lin@campus.edu" data-demo-pass="Student123!">Student: Maya Lin</button>
            <button class="btn btn-secondary btn-sm" data-demo-email="jordan.patel@campus.edu" data-demo-pass="Student123!">Student: Jordan Patel</button>
            <button class="btn btn-found btn-sm" data-demo-email="security@campus.edu" data-demo-pass="Admin123!">Security Admin: Officer Vance</button>
          </div>
        </div>
      ` : `
        <form id="signupForm" class="form-grid">
          <div class="form-group">
            <label class="form-label" for="regName">Full Name</label>
            <input class="form-control" id="regName" type="text" required minlength="2" placeholder="Alex Morgan" />
          </div>
          <div class="form-group">
            <label class="form-label" for="regStudentId">Student / Campus ID</label>
            <input class="form-control" id="regStudentId" type="text" required minlength="3" placeholder="STU-2026-1042" />
          </div>
          <div class="form-group full">
            <label class="form-label" for="regEmail">College Email <span class="muted">(${emailHint})</span></label>
            <input class="form-control" id="regEmail" type="email" required placeholder="alex.morgan@campus.edu" />
          </div>
          <div class="form-group full">
            <label class="form-label" for="regPassword">Password (min 6 characters)</label>
            <input class="form-control" id="regPassword" type="password" required minlength="6" placeholder="Create a secure password" />
          </div>
          <div class="form-group full">
            <button type="submit" class="btn btn-primary">Create Account &amp; Sign In</button>
          </div>
        </form>
      `}
    `;
  }

  function renderReportModal(defaultType, item, config, user) {
    const isEdit = Boolean(item);
    const typeVal = isEdit ? item.type : (defaultType || 'lost');
    const todayStr = new Date().toISOString().slice(0, 10);
    const categoriesOpts = (config.categories || []).map(
      (c) => `<option value="${escapeHtml(c)}" ${isEdit && item.category === c ? 'selected' : ''}>${escapeHtml(c)}</option>`
    ).join('');
    const buildingOpts = (config.buildings || []).map(
      (b) => `<option value="${escapeHtml(b)}" ${isEdit && item.building === b ? 'selected' : ''}>${escapeHtml(b)}</option>`
    ).join('');
    const currentImage = isEdit ? item.image_url : '';

    return `
      <div style="margin-bottom:16px;">
        <h2 style="margin:0 0 4px;">${isEdit ? 'Edit Campus Report' : 'Post Lost or Found Item'}</h2>
        <p class="muted" style="margin:0;font-size:0.86rem;">Clear location details and a private verification check prevent false claims.</p>
      </div>

      <form id="reportForm" class="form-grid" data-edit-id="${isEdit ? item.id : ''}">
        <div class="form-group full">
          <span class="form-label">Report Type</span>
          <div class="type-pills" style="width:fit-content;">
            <button type="button" class="type-pill ${typeVal === 'lost' ? 'active' : ''}" data-report-type="lost" ${isEdit ? 'disabled' : ''}>I Lost Something</button>
            <button type="button" class="type-pill ${typeVal === 'found' ? 'active' : ''}" data-report-type="found" ${isEdit ? 'disabled' : ''}>I Found Something</button>
          </div>
          <input type="hidden" id="repType" value="${escapeHtml(typeVal)}" />
        </div>

        <div class="form-group full">
          <label class="form-label" for="repTitle">Item Name / Title</label>
          <input class="form-control" id="repTitle" required minlength="3" maxlength="120"
            value="${isEdit ? escapeHtml(item.title) : ''}"
            placeholder="e.g., Silver MacBook Air 13-inch or Blue Hydro Flask" />
        </div>

        <div class="form-group">
          <label class="form-label" for="repCategory">Category</label>
          <select class="form-control" id="repCategory" required>${categoriesOpts}</select>
        </div>

        <div class="form-group">
          <label class="form-label" for="repDate">Date Lost / Found</label>
          <input class="form-control" id="repDate" type="date" required value="${isEdit ? escapeHtml(item.event_date) : todayStr}" />
        </div>

        <div class="form-group">
          <label class="form-label" for="repBuilding">Campus Building / Zone</label>
          <select class="form-control" id="repBuilding" required>${buildingOpts}</select>
        </div>

        <div class="form-group">
          <label class="form-label" for="repLocationDetail">Exact Room / Spot</label>
          <input class="form-control" id="repLocationDetail" maxlength="140"
            value="${isEdit ? escapeHtml(item.location_detail) : ''}"
            placeholder="e.g., 2nd Floor Study Table near Window" />
        </div>

        <div class="form-group full">
          <label class="form-label" for="repDescription">Description &amp; Visible Details</label>
          <textarea class="form-control" id="repDescription" required minlength="10" maxlength="1200"
            placeholder="Describe color, brand, case, scratches, or context without giving away your secret verification detail...">${isEdit ? escapeHtml(item.description) : ''}</textarea>
        </div>

        <div class="form-group full">
          <label class="form-label">Photo Upload (optional, up to ${config.max_upload_mb || 5} MB · PNG, JPG, WebP, GIF)</label>
          <div class="upload-zone" id="repUploadZone">
            <input type="file" id="repFileInput" accept="image/png,image/jpeg,image/webp,image/gif" class="hidden" />
            <div id="repUploadLabel">${currentImage ? 'Click or drop a new photo to replace current image' : 'Click to browse or drag &amp; drop a photo here'}</div>
            <img id="repImagePreview" class="upload-preview ${currentImage ? '' : 'hidden'}" src="${escapeHtml(currentImage)}" alt="Preview" />
          </div>
          <div style="display:flex;justify-content:space-between;align-items:center;margin-top:4px;">
            <input type="hidden" id="repImageUrl" value="${escapeHtml(currentImage)}" />
            <span class="muted" style="font-size:0.78rem;" id="repUploadStatus">${currentImage ? 'Photo attached' : 'If no photo is uploaded, a clean category icon is shown.'}</span>
            <button type="button" class="text-btn ${currentImage ? '' : 'hidden'}" id="repClearImgBtn">Remove photo</button>
          </div>
        </div>

        <div class="form-group full">
          <div class="panel-card" style="margin:0;background:rgba(99,102,241,0.07);border-color:rgba(99,102,241,0.25);">
            <div style="font-weight:700;font-size:0.9rem;margin-bottom:8px;">Ownership Verification Guard (Recommended)</div>
            <div class="form-grid">
              <div class="form-group full">
                <label class="form-label" for="repVerQuestion">Hidden Verification Question (shown to claimants)</label>
                <input class="form-control" id="repVerQuestion" maxlength="200"
                  value="${isEdit ? escapeHtml(item.verification_question) : ''}"
                  placeholder="e.g., What lockscreen image or sticker is inside the sleeve?" />
              </div>
              <div class="form-group full">
                <label class="form-label" for="repVerAnswer">Expected Private Answer (hidden — only visible to you &amp; Campus Security)</label>
                <input class="form-control" id="repVerAnswer" maxlength="200"
                  value="${isEdit && item.verification_answer ? escapeHtml(item.verification_answer) : ''}"
                  placeholder="e.g., Orange astronaut cat sticker" />
              </div>
            </div>
          </div>
        </div>

        <div class="form-group">
          <label class="form-label" for="repTags">Search Tags (comma separated)</label>
          <input class="form-control" id="repTags" maxlength="160"
            value="${isEdit ? escapeHtml(item.tags) : ''}"
            placeholder="e.g., apple, charger, library, stem" />
        </div>

        <div class="form-group">
          <label class="form-label" for="repContactNote">Pickup / Handoff Note</label>
          <input class="form-control" id="repContactNote" maxlength="240"
            value="${isEdit ? escapeHtml(item.contact_note) : ''}"
            placeholder="e.g., Turned in at Union Security Desk" />
        </div>

        ${(typeVal === 'found' || (user && user.role === 'admin')) ? `
          <div class="form-group full">
            <label class="toggle-chip" for="repHeldDesk">
              <input type="checkbox" id="repHeldDesk" ${isEdit && item.held_at_desk ? 'checked' : ''} />
              <span>Item is physically turned in / held at Campus Security Desk</span>
            </label>
          </div>
        ` : ''}

        <div class="form-group full" style="display:flex;justify-content:flex-end;gap:10px;">
          <button type="submit" class="btn btn-primary" id="repSubmitBtn">${isEdit ? 'Save Changes' : 'Publish Report'}</button>
        </div>
      </form>
    `;
  }

  function renderItemDetailModal(detail, config, user) {
    const item = detail.item;
    const matches = detail.matches || [];
    const claims = detail.claims || [];
    const myClaim = detail.my_claim;
    const img = safeImageUrl(item.image_url, item.category);
    const isAdmin = Boolean(user && user.role === 'admin');
    const canManage = Boolean(item.is_owner || isAdmin);

    const matchHtml = matches.length ? `
      <div style="margin-top:18px;">
        <div style="font-weight:700;font-size:0.9rem;">Potential Campus Matches (${matches.length})</div>
        <div class="muted" style="font-size:0.8rem;">Opposite-type reports with similar category, building, or keywords:</div>
        <div class="match-strip">
          ${matches.map((m) => `
            <div class="match-mini" data-open-item="${m.id}">
              <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:4px;">
                ${statusBadge(m)}
                <span class="muted" style="font-size:0.75rem;">${escapeHtml(m.event_date)}</span>
              </div>
              <div style="font-weight:700;font-size:0.85rem;">${escapeHtml(m.title)}</div>
              <div class="muted" style="font-size:0.76rem;">${escapeHtml(m.building)}</div>
            </div>
          `).join('')}
        </div>
      </div>
    ` : '';

    let ownerPanelHtml = '';
    if (canManage) {
      const pendingBtn = item.status === 'pending_review' && isAdmin
        ? `<button class="btn btn-found btn-sm" data-item-action="approve-post" data-id="${item.id}">Approve &amp; Publish</button>`
        : '';
      const resolveBtn = item.status !== 'resolved'
        ? `<button class="btn btn-primary btn-sm" data-item-action="resolve" data-id="${item.id}">Mark Reunited / Resolved</button>`
        : `<button class="btn btn-secondary btn-sm" data-item-action="reopen" data-id="${item.id}">Reopen Report</button>`;
      const deskBtn = isAdmin || item.type === 'found'
        ? `<button class="btn btn-ghost btn-sm" data-item-action="toggle-desk" data-held="${item.held_at_desk ? '1' : '0'}" data-id="${item.id}">${item.held_at_desk ? 'Remove Desk Flag' : 'Mark Held at Desk'}</button>`
        : '';

      ownerPanelHtml = `
        <div class="panel-card" style="margin-top:18px;">
          <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;margin-bottom:12px;">
            <strong>${isAdmin && !item.is_owner ? 'Campus Security Moderation Controls' : 'Manage Your Report'}</strong>
            <div style="display:flex;flex-wrap:wrap;gap:8px;">
              ${pendingBtn}
              ${resolveBtn}
              ${deskBtn}
              <button class="btn btn-secondary btn-sm" data-item-action="edit" data-id="${item.id}">Edit</button>
              <button class="btn btn-danger btn-sm" data-item-action="delete" data-id="${item.id}">Delete</button>
            </div>
          </div>

          ${item.verification_question ? `
            <div class="qa-box" style="margin-bottom:12px;">
              <div><strong>Verification Question:</strong> ${escapeHtml(item.verification_question)}</div>
              <div><strong>Expected Private Answer:</strong> <span class="mono">${escapeHtml(item.verification_answer || '(none set)')}</span></div>
            </div>
          ` : ''}

          <div style="font-weight:700;font-size:0.9rem;margin-bottom:8px;">Submitted Claims &amp; Found Reports (${claims.length})</div>
          ${claims.length === 0 ? '<div class="muted" style="font-size:0.85rem;">No verification requests submitted yet.</div>' : claims.map((c) => `
            <div class="claim-card" style="margin-bottom:10px;">
              <div class="claim-head">
                <div>
                  <strong>${escapeHtml(c.claimant_name)}</strong>
                  <span class="muted mono"> (${escapeHtml(c.claimant_student_id)} · ${escapeHtml(c.claimant_email)})</span>
                  <div class="muted" style="font-size:0.77rem;">${c.claim_type === 'found_report' ? 'Found Report' : 'Ownership Claim'} · ${escapeHtml(formatRelativeTime(c.created_at))}</div>
                </div>
                <span class="badge ${c.status === 'approved' ? 'badge-found' : c.status === 'rejected' ? 'badge-lost' : 'badge-pending_review'}">${escapeHtml(c.status)}</span>
              </div>
              <div class="qa-box">
                <div><strong>Claimant Response:</strong> ${escapeHtml(c.verification_response)}</div>
                ${c.message ? `<div><strong>Message:</strong> ${escapeHtml(c.message)}</div>` : ''}
                ${c.proof_image_url ? `<div><a href="${escapeHtml(c.proof_image_url)}" target="_blank" rel="noopener noreferrer" style="color:var(--cyan);">View attached proof photo</a></div>` : ''}
              </div>
              ${c.status === 'pending' ? `
                <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;">
                  <button class="btn btn-found btn-sm" data-claim-decision="approve" data-claim-id="${c.id}" data-item-id="${item.id}" data-resolve="1">Approve &amp; Mark Reunited</button>
                  <button class="btn btn-secondary btn-sm" data-claim-decision="approve" data-claim-id="${c.id}" data-item-id="${item.id}" data-resolve="0">Approve (Keep Claimed)</button>
                  <button class="btn btn-danger btn-sm" data-claim-decision="reject" data-claim-id="${c.id}" data-item-id="${item.id}">Reject</button>
                </div>
              ` : (c.reviewer_note ? `<div class="muted" style="font-size:0.8rem;">Note: ${escapeHtml(c.reviewer_note)}</div>` : '')}
            </div>
          `).join('')}
        </div>
      `;
    }

    let claimantPanelHtml = '';
    if (!item.is_owner) {
      if (item.poster_contact && myClaim && myClaim.status === 'approved') {
        claimantPanelHtml = `
          <div class="alert-box success" style="margin-top:16px;">
            <strong>Verification Approved — Contact &amp; Handoff Details Unlocked</strong>
            <div style="margin-top:6px;">
              <div><strong>Poster:</strong> ${escapeHtml(item.poster_contact.name)} (${escapeHtml(item.poster_contact.student_id)})</div>
              <div><strong>Email:</strong> <span class="mono">${escapeHtml(item.poster_contact.email)}</span></div>
              ${item.poster_contact.contact_note ? `<div><strong>Pickup Note:</strong> ${escapeHtml(item.poster_contact.contact_note)}</div>` : ''}
              ${item.held_at_desk ? `<div><strong>Security Desk:</strong> ${escapeHtml(config.security_desk_location)} (${escapeHtml(config.security_desk_phone)})</div>` : ''}
            </div>
          </div>
        `;
      } else if (myClaim) {
        claimantPanelHtml = `
          <div class="alert-box ${myClaim.status === 'rejected' ? 'warn' : 'info'}" style="margin-top:16px;">
            <strong>Your Claim Status: ${escapeHtml(myClaim.status.toUpperCase())}</strong>
            <div style="margin-top:4px;">Your response: "${escapeHtml(myClaim.verification_response)}"</div>
            ${myClaim.reviewer_note ? `<div style="margin-top:4px;">Reviewer note: ${escapeHtml(myClaim.reviewer_note)}</div>` : ''}
          </div>
        `;
      } else if (item.status === 'resolved') {
        claimantPanelHtml = `
          <div class="alert-box info" style="margin-top:16px;">
            This item has already been reunited and marked resolved.
          </div>
        `;
      } else if (!user) {
        claimantPanelHtml = `
          <div class="panel-card" style="margin-top:16px;display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap;">
            <div>
              <strong>${item.type === 'found' ? 'Is this your item?' : 'Did you find this item?'}</strong>
              <div class="muted" style="font-size:0.84rem;">Sign in with your college account to answer the verification check safely.</div>
            </div>
            <button class="btn btn-primary btn-sm" id="detailSignInBtn">Sign In to Respond</button>
          </div>
        `;
      } else {
        const isLost = item.type === 'lost';
        const qLabel = item.verification_question
          ? escapeHtml(item.verification_question)
          : (isLost ? 'Describe where you found it or where it can be picked up:' : 'Provide a unique detail proving ownership (stickers, contents, serial last-4, etc.):');

        claimantPanelHtml = `
          <form id="claimForm" class="panel-card" style="margin-top:16px;" data-item-id="${item.id}" data-claim-type="${isLost ? 'found_report' : 'claim'}">
            <h3 style="margin:0 0 8px;font-size:1rem;">${isLost ? 'Report Finding This Item' : 'Claim &amp; Verify Ownership'}</h3>
            <div class="form-group" style="margin-bottom:10px;">
              <label class="form-label" for="claimAnswer">${qLabel}</label>
              <textarea class="form-control" id="claimAnswer" required minlength="3" maxlength="500"
                placeholder="${isLost ? 'e.g., Found near Science Center desk and dropped at Campus Security...' : 'Enter your verification answer...'}"></textarea>
            </div>
            <div class="form-group" style="margin-bottom:10px;">
              <label class="form-label" for="claimMessage">Optional Pickup / Contact Message</label>
              <input class="form-control" id="claimMessage" maxlength="600" placeholder="e.g., Free between classes after 2 PM today" />
            </div>
            <div class="form-group" style="margin-bottom:12px;">
              <label class="form-label" for="claimProofInput">Optional Proof Photo (e.g., purchase receipt or earlier photo)</label>
              <input type="file" id="claimProofInput" accept="image/png,image/jpeg,image/webp,image/gif" class="form-control" />
              <input type="hidden" id="claimProofUrl" value="" />
              <span class="muted" id="claimProofStatus" style="font-size:0.76rem;"></span>
            </div>
            <button type="submit" class="btn btn-primary">${isLost ? 'Submit Found Report' : 'Submit Verification Claim'}</button>
          </form>
        `;
      }
    }

    return `
      <div class="detail-layout">
        <img class="detail-photo" src="${escapeHtml(img)}" alt="${escapeHtml(item.title)}" />
        <div>
          <div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-bottom:10px;">
            ${statusBadge(item)}
            ${item.held_at_desk ? '<span class="badge badge-desk">Held at Security Desk</span>' : ''}
            <span class="badge badge-subtle">${escapeHtml(item.category)}</span>
          </div>
          <h2 style="margin:0 0 8px;font-size:1.4rem;">${escapeHtml(item.title)}</h2>
          <p style="margin:0 0 14px;color:var(--text-muted);">${escapeHtml(item.description)}</p>
          <div class="qa-box">
            <div><strong>Campus Location:</strong> ${escapeHtml(item.building)}${item.location_detail ? ` · ${escapeHtml(item.location_detail)}` : ''}</div>
            <div><strong>Event Date:</strong> ${escapeHtml(item.event_date)} · <strong>Posted:</strong> ${escapeHtml(formatRelativeTime(item.created_at))}</div>
            <div><strong>Posted By:</strong> ${escapeHtml(item.poster_name)} (${item.poster_role === 'admin' ? 'Campus Security' : 'Student'})</div>
            ${item.contact_note ? `<div><strong>Handoff Note:</strong> ${escapeHtml(item.contact_note)}</div>` : ''}
            ${item.held_at_desk ? `<div><strong>Security Desk:</strong> ${escapeHtml(config.security_desk_location)} · ${escapeHtml(config.security_desk_phone)}</div>` : ''}
          </div>
        </div>
      </div>
      ${matchHtml}
      ${claimantPanelHtml}
      ${ownerPanelHtml}
    `;
  }

  function renderDeskInfoModal(config) {
    return `
      <h2 style="margin:0 0 6px;">Campus Security Lost &amp; Found Desk</h2>
      <p class="muted" style="margin:0 0 16px;">Turn in high-value items (IDs, wallets, laptops, keys) directly to Campus Safety for 24/7 secure custody.</p>
      <div class="qa-box" style="gap:10px;">
        <div><strong>Desk Location:</strong> ${escapeHtml(config.security_desk_location)}</div>
        <div><strong>24/7 Phone:</strong> ${escapeHtml(config.security_desk_phone)}</div>
        <div><strong>Verification Policy:</strong> Claimants must verify ownership details online and bring a valid Student ID at pickup.</div>
        <div><strong>Accepted College Emails:</strong> <span class="mono">${escapeHtml((config.allowed_email_domains || []).join(', '))}</span></div>
      </div>
    `;
  }

  window.CampusComponents = {
    renderItemCard,
    renderAuthModal,
    renderReportModal,
    renderItemDetailModal,
    renderDeskInfoModal,
  };
})();
