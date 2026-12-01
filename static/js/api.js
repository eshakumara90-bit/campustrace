(function () {
  async function apiRequest(method, url, body) {
    const opts = {
      method,
      credentials: 'same-origin',
      headers: {},
    };
    if (body !== undefined) {
      opts.headers['Content-Type'] = 'application/json';
      opts.body = JSON.stringify(body);
    }
    const res = await fetch(url, opts);
    let data = {};
    const ctype = res.headers.get('content-type') || '';
    if (ctype.includes('application/json')) {
      data = await res.json();
    }
    if (!res.ok) {
      throw new Error(data.error || `Request failed (${res.status})`);
    }
    return data;
  }

  async function uploadImageFile(file) {
    const res = await fetch('/api/uploads', {
      method: 'POST',
      credentials: 'same-origin',
      headers: {
        'Content-Type': file.type || 'application/octet-stream',
      },
      body: file,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.error || 'Image upload failed.');
    }
    return data.url;
  }

  window.CampusApi = {
    get: (url) => apiRequest('GET', url),
    post: (url, body) => apiRequest('POST', url, body),
    patch: (url, body) => apiRequest('PATCH', url, body),
    del: (url) => apiRequest('DELETE', url),
    uploadImageFile,
  };
})();
