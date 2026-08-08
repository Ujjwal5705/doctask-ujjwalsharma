import axios from "axios";

const api = axios.create({ baseURL: import.meta.env.VITE_API_BASE });

export const listVendors = () => api.get("/vendors").then(r => r.data);
export const getRegister = (vendorId) => api.get(`/vendors/${vendorId}/register`).then(r => r.data);
export const listPendingReviews = (runId) => api.get(`/runs/${runId}/review-items?status=pending`).then(r => r.data);
export const approveItem = (itemId, decidedBy) => api.post(`/review-items/${itemId}/approve`, { decided_by: decidedBy }).then(r => r.data);
export const rejectItem = (itemId, decidedBy) => api.post(`/review-items/${itemId}/reject`, { decided_by: decidedBy }).then(r => r.data);
export const getRunCost = (runId) => api.get(`/runs/${runId}/cost`).then(r => r.data);
export const getRunEvents = (runId) => api.get(`/runs/${runId}/events`).then(r => r.data);
export const getLatestRun = () => api.get("/runs/latest").then(r => r.data);
export const uploadDocument = (file) => {
  const form = new FormData();
  form.append("file", file);
  return api.post("/upload", form, { headers: { "Content-Type": "multipart/form-data" } }).then(r => r.data);
};

export default api;