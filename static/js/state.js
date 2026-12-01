(function () {
  const CATEGORY_FALLBACKS = {
    Electronics: '/static/samples/laptop.svg',
    'ID & Cards': '/static/samples/keys_id.svg',
    Keys: '/static/samples/keys_id.svg',
    'Bags & Wallets': '/static/samples/backpack.svg',
    'Books & Study': '/static/samples/calculator.svg',
    Apparel: '/static/samples/apparel.svg',
    Accessories: '/static/samples/bottle.svg',
    Other: '/static/samples/other.svg',
  };

  const state = {
    config: {
      college_name: 'CampusTrace University',
      college_short_name: 'CampusTrace',
      tagline: 'Official College Lost & Found Hub',
      security_desk_location: 'Student Union, Room 104',
      security_desk_phone: '(555) 014-8800',
      allowed_email_domains: ['.edu'],
      enforce_college_email: true,
      require_admin_approval: false,
      max_upload_mb: 5,
      buildings: [],
      categories: [],
    },
    user: null,
    stats: {
      active_lost: 0,
      active_found: 0,
      resolved: 0,
      pending_claims: 0,
      pending_review: 0,
    },
    unreadNotifications: 0,
    view: 'feed',
    dashTab: 'incoming',
    adminTab: 'claims',
    filters: {
      type: 'all',
      status: 'open',
      category: 'all',
      building: 'all',
      sort: 'newest',
      heldAtDesk: false,
      q: '',
    },
    items: [],
    dashboard: null,
    adminOverview: null,
  };

  function escapeHtml(input) {
    if (input === null || input === undefined) return '';
    return String(input)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function safeImageUrl(url, category) {
    if (typeof url === 'string') {
      const trimmed = url.trim();
      if (/^\/uploads\/[a-f0-9]{16,64}\.(png|jpg|jpeg|webp|gif)$/i.test(trimmed)) {
        return trimmed;
      }
      if (/^\/static\/samples\/[a-z0-9_-]+\.(svg|png|jpg|webp)$/i.test(trimmed)) {
        return trimmed;
      }
    }
    return CATEGORY_FALLBACKS[category] || '/static/samples/other.svg';
  }

  function formatRelativeTime(isoStr) {
    if (!isoStr) return '';
    const dt = new Date(isoStr);
    if (Number.isNaN(dt.getTime())) return isoStr;
    const diffSec = Math.max(0, Math.floor((Date.now() - dt.getTime()) / 1000));
    if (diffSec < 60) return 'Just now';
    const diffMin = Math.floor(diffSec / 60);
    if (diffMin < 60) return `${diffMin}m ago`;
    const diffHr = Math.floor(diffMin / 60);
    if (diffHr < 24) return `${diffHr}h ago`;
    const diffDays = Math.floor(diffHr / 24);
    if (diffDays < 14) return `${diffDays}d ago`;
    return dt.toLocaleDateString();
  }

  function statusBadge(item) {
    if (item.status === 'pending_review') {
      return '<span class="badge badge-pending_review">Pending Review</span>';
    }
    if (item.status === 'resolved') {
      return '<span class="badge badge-resolved">Reunited</span>';
    }
    if (item.status === 'claimed') {
      return '<span class="badge badge-claimed">Claimed</span>';
    }
    if (item.type === 'lost') {
      return '<span class="badge badge-lost">Lost</span>';
    }
    return '<span class="badge badge-found">Found</span>';
  }

  function showToast(message, variant = 'info') {
    const stack = document.getElementById('toastStack');
    if (!stack) return;
    const toast = document.createElement('div');
    toast.className = `toast ${variant}`;
    toast.textContent = message;
    stack.appendChild(toast);
    setTimeout(() => {
      toast.remove();
    }, 4200);
  }

  window.CampusState = {
    state,
    escapeHtml,
    safeImageUrl,
    formatRelativeTime,
    statusBadge,
    showToast,
  };
})();
