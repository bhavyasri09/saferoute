export const API_BASE_URL = (
  import.meta.env.VITE_API_URL || 'https://backend-steel-five-40.vercel.app'
).replace(/\/+$/, '');

export function mediaUrl(path) {
  if (!path) return '';
  if (path.startsWith('http://') || path.startsWith('https://')) return path;
  return `${API_BASE_URL}${path.startsWith('/') ? path : `/${path}`}`;
}

async function j(res) {
  if (!res.ok) {
    let msg = res.statusText;
    try {
      const b = await res.json();
      msg = typeof b.detail === 'string'
        ? b.detail
        : JSON.stringify(b.detail);
    } catch {}
    throw new Error(msg);
  }
  return res.json();
}

export const api = {
  config: () => fetch(`${API_BASE_URL}/api/config`).then(j),

  reports: () => fetch(`${API_BASE_URL}/api/reports?limit=1000`).then(j),

  heatmap: () => fetch(`${API_BASE_URL}/api/heatmap`).then(j),

  dashboard: () => fetch(`${API_BASE_URL}/api/dashboard`).then(j),

  detect: (file) => {
    const fd = new FormData();
    fd.append('image', file);
    return fetch(`${API_BASE_URL}/api/detect`, {
      method: 'POST',
      body: fd,
    }).then(j);
  },

  createReport: ({ file, lat, lng, hazard_type, severity, description }) => {
    const fd = new FormData();
    if (file) fd.append('image', file);
    fd.append('lat', lat);
    fd.append('lng', lng);
    if (hazard_type) fd.append('hazard_type', hazard_type);
    if (severity) fd.append('severity', severity);
    if (description) fd.append('description', description);

    return fetch(`${API_BASE_URL}/api/reports`, {
      method: 'POST',
      body: fd,
    }).then(j);
  },

  setStatus: (id, status) =>
    fetch(`${API_BASE_URL}/api/reports/${id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ status }),
    }).then(j),

  route: (start, end, profile) =>
    fetch(`${API_BASE_URL}/api/route`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ start, end, profile }),
    }).then(j),
};

export const TYPE_META = {
  pothole: { label: 'Pothole', color: '#F4A261' },
  broken_footpath: { label: 'Broken footpath', color: '#E76F51' },
  open_drain: { label: 'Open drain', color: '#2A6FDB' },
  streetlight_issue: { label: 'Streetlight issue', color: '#8E44AD' },
  obstruction: { label: 'Obstruction', color: '#C9A227' },
};

export const PROFILE_LABEL = {
  default: 'Standard',
  wheelchair: 'Wheelchair user',
  elderly: 'Elderly pedestrian',
  night: 'Walking at night',
};
