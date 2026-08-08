import { useState, useEffect, useCallback } from "react";
import * as api from "./api";
import "./App.css";

function StageTimeline({ events }) {
  if (!events.length) return null;
  return (
    <div className="timeline">
      <h3>Run stages</h3>
      <ol>
        {events.map((e, i) => (
          <li key={i} className={`stage stage-${e.decision}`}>
            <span className="stage-name">{e.stage}</span>
            <span className="stage-decision">{e.decision}</span>
          </li>
        ))}
      </ol>
    </div>
  );
}

function ReviewItem({ item, onDecide }) {
  return (
    <div className={`review-item review-item-${item.item_type}`}>
      <div className="review-item-header">
        <span className="badge">{item.item_type}</span>
      </div>
      <pre>{JSON.stringify(item.payload, null, 2)}</pre>
      <div className="review-item-actions">
        <button className="approve" onClick={() => onDecide(item.id, "approve")}>Approve</button>
        <button className="reject" onClick={() => onDecide(item.id, "reject")}>Reject</button>
      </div>
    </div>
  );
}

function CostPanel({ cost }) {
  if (!cost) return null;
  return (
    <div className="cost-panel">
      <h3>Run cost</h3>
      <p>Total: ${cost.total_estimated_cost_usd?.toFixed(6)} · {cost.total_tokens} tokens</p>
      <ul>
        {cost.llm_calls?.map((c, i) => (
          <li key={i}>{c.stage}: {c.prompt_tokens}+{c.completion_tokens} tok, {c.latency_ms}ms, ${c.cost_usd.toFixed(6)}</li>
        ))}
      </ul>
    </div>
  );
}

export default function App() {
  const [vendors, setVendors] = useState([]);
  const [selectedVendor, setSelectedVendor] = useState(null);
  const [register, setRegister] = useState(null);
  const [runId, setRunId] = useState("");
  const [pendingItems, setPendingItems] = useState([]);
  const [events, setEvents] = useState([]);
  const [cost, setCost] = useState(null);
  const [uploadFile, setUploadFile] = useState(null);
  const [status, setStatus] = useState("");

  const refreshVendors = useCallback(async () => {
    setVendors(await api.listVendors());
  }, []);

  useEffect(() => { refreshVendors(); }, [refreshVendors]);

  const loadRegister = async (vendorId) => {
    setSelectedVendor(vendorId);
    try {
      setRegister(await api.getRegister(vendorId));
    } catch {
      setRegister(null);
    }
  };

  const loadRun = async (id) => {
    if (!id) return;
    setRunId(id);
    setPendingItems(await api.listPendingReviews(id));
    setEvents(await api.getRunEvents(id));
    setCost(await api.getRunCost(id));
  };

const handleUpload = async () => {
    if (!uploadFile) return;
    setStatus("Uploading and processing...");
    const result = await api.uploadDocument(uploadFile);
    setStatus(`Processed: ${result.filename} (${result.doc_type}) — ${result.route_decision}`);
    await refreshVendors();
    if (result.run_id) {
      setRunId(result.run_id);
      await loadRun(result.run_id);
    }
  };

  const handleDecide = async (itemId, action) => {
    if (action === "approve") await api.approveItem(itemId, "ui-reviewer");
    else await api.rejectItem(itemId, "ui-reviewer");
    setPendingItems(await api.listPendingReviews(runId));
    if (selectedVendor) await loadRegister(selectedVendor);
  };

  return (
    <div className="app">
      <h1>Vendor Contract Register — Review Console</h1>

      <section>
        <h2>Upload a document</h2>
        <input type="file" onChange={e => setUploadFile(e.target.files[0])} />
        <button onClick={handleUpload}>Upload</button>
        <p>{status}</p>
      </section>

      <section>
        <h2>Load a run</h2>
        <input placeholder="run_id" value={runId} onChange={e => setRunId(e.target.value)} />
        <button onClick={() => loadRun(runId)}>Load</button>
        <StageTimeline events={events} />
        <CostPanel cost={cost} />
      </section>

      <section>
        <h2>Pending review items ({pendingItems.length})</h2>
        {pendingItems.map(item => (
          <ReviewItem key={item.id} item={item} onDecide={handleDecide} />
        ))}
        {pendingItems.length === 0 && <p>Nothing pending.</p>}
      </section>

      <section>
        <h2>Vendors</h2>
        <ul className="vendor-list">
          {vendors.map(v => (
            <li key={v.id}>
              <button onClick={() => loadRegister(v.id)}>{v.name}</button>
            </li>
          ))}
        </ul>

        {register && (
          <div className="register">
            <h3>{register.content.vendor_name} — v{register.version}</h3>
            <p className="hash">hash: {register.content_hash.slice(0, 16)}...</p>
            <h4>Terms</h4>
            <pre>{JSON.stringify(register.content.terms, null, 2)}</pre>
            {register.content.unresolved_conflicts.length > 0 && (
              <>
                <h4 className="warning">Unresolved conflicts</h4>
                <ul>
                  {register.content.unresolved_conflicts.map(c => (
                    <li key={c.conflict_id}>{c.description}</li>
                  ))}
                </ul>
              </>
            )}
          </div>
        )}
      </section>
    </div>
  );
}