const API_BASE = '';

async function _handleResponse(res) {
  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    try {
      const text = await res.text();
      if (text) {
        try {
          const parsed = JSON.parse(text);
          msg = parsed.detail || text;
        } catch {
          msg = text;
        }
      }
    } catch {
      // keep default status message
    }
    throw new Error(msg);
  }
  return res.json();
}

export async function apiGet(path) {
  return _handleResponse(await fetch(`${API_BASE}${path}`));
}

export async function apiPost(path, body) {
  return _handleResponse(
    await fetch(`${API_BASE}${path}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    })
  );
}

export async function apiPut(path, body) {
  return _handleResponse(
    await fetch(`${API_BASE}${path}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    })
  );
}

export async function apiPatch(path, body) {
  return _handleResponse(
    await fetch(`${API_BASE}${path}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    })
  );
}

export async function apiDelete(path) {
  return _handleResponse(await fetch(`${API_BASE}${path}`, { method: 'DELETE' }));
}

export async function apiUploadForm(path, formData) {
  return _handleResponse(
    await fetch(`${API_BASE}${path}`, {
      method: 'POST',
      body: formData,
    })
  );
}

// Auto-reconnecting WebSocket client with exponential backoff.
export function createLiveSocket(onMessage) {
  const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  const url = `${proto}//${window.location.host}/ws/live`;

  let closedByUser = false;
  let ws = null;
  let pingTimer = null;
  let reconnectTimer = null;
  let retryDelayMs = 1500;

  const cleanupTimers = () => {
    if (pingTimer) {
      clearInterval(pingTimer);
      pingTimer = null;
    }
    if (reconnectTimer) {
      clearTimeout(reconnectTimer);
      reconnectTimer = null;
    }
  };

  const connect = () => {
    if (closedByUser) return;
    ws = new WebSocket(url);

    ws.onopen = () => {
      retryDelayMs = 1500;
      if (pingTimer) clearInterval(pingTimer);
      pingTimer = setInterval(() => {
        if (ws && ws.readyState === WebSocket.OPEN) {
          ws.send('ping');
        }
      }, 15000);
    };

    ws.onmessage = (evt) => {
      try {
        onMessage(JSON.parse(evt.data));
      } catch {
        // ignore malformed frames
      }
    };

    ws.onclose = () => {
      if (pingTimer) {
        clearInterval(pingTimer);
        pingTimer = null;
      }
      if (!closedByUser) {
        reconnectTimer = setTimeout(connect, retryDelayMs);
        retryDelayMs = Math.min(15000, Math.round(retryDelayMs * 1.6));
      }
    };

    ws.onerror = () => {
      if (ws && ws.readyState === WebSocket.OPEN) {
        ws.close();
      }
    };
  };

  connect();

  return {
    close() {
      closedByUser = true;
      cleanupTimers();
      if (ws) ws.close();
    },
  };
}
