"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Database,
  Download,
  Lock,
  Moon,
  Plus,
  Printer,
  RefreshCw,
  Send,
  ShieldAlert,
  ShieldCheck,
  Sun,
  Terminal,
  TrendingUp,
  X,
} from "lucide-react";

const API_BASE = (
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000"
).replace(/\/$/, "");

interface PriorOrder {
  order_id: string;
  days_ago: number;
  amount_usd: number;
  undisputed: boolean;
  device_fingerprint?: string;
  ip_address?: string;
  email?: string;
}

interface DisputePayload {
  dispute_id: string;
  preset_id: string;
  dispute_number: number;
  amount_usd: number;
  card_network: string;
  reason_code: string;
  issuer_bin: string;
  merchant_id: string;
  order_id: string;
  customer_email: string;
  device_fingerprint: string;
  ip_address: string;
  carrier_tracking_id?: string | null;
  carrier_gps_attached: boolean;
  billing_address: string;
  shipping_address: string;
  prior_orders: PriorOrder[];
  submitted_fields: string[];
  win_prob_estimate: number;
}

interface PresetItem {
  preset_id: string;
  title: string;
  subtitle: string;
  dispute_number: number;
  dispute: DisputePayload;
}

interface WinCurvePoint {
  label: string;
  dispute_number: number;
  win_rate: number;
  tier: string;
}

interface MemoryTraceEntry {
  op: string;
  memory_id: string;
  tier: string;
  latency_ms: number;
  summary: string;
  backend?: string;
}

interface RepeatFraudAlert {
  flagged: boolean;
  window_days: number;
  days_ago: number;
  prior_order_id: string;
  prior_email: string;
  current_email: string;
  shared_device: string;
  shared_ip: string;
  summary: string;
}

interface AuditResponse {
  triage_action: "FIGHT" | "ALERT";
  stateless_baseline: {
    headline: string;
    risk_badge: string;
    narrative: string;
    missed_bin_rule: string;
    missed_ce3_orders: string;
    missed_checks: string[];
  };
  clawback_audit: {
    status_label: string;
    upload_blocked: boolean;
    upload_gate_reason: string;
    ce3_status: {
      qualified: boolean;
      tc40_suppressed: boolean;
      vamp_ceiling: string;
      summary: string;
    };
    checklist: string[];
  };
  missing_fields: string[];
  ce3_prior_orders: PriorOrder[];
  repeat_fraud_alert: RepeatFraudAlert | null;
  cited_memory_ids: string[];
  recall_latency_ms: number;
  win_probability: number;
  memory_tier_used: string;
  memory_trace: MemoryTraceEntry[];
  memory_backend: string;
  llm_backend: string;
  active_policies?: PolicyItem[];
  superseded_policies?: PolicyItem[];
}

interface PolicyItem {
  rule_id: string;
  document_id: string;
  issuer_bin: string;
  reason_code: string;
  rule_key: string;
  version: number;
  text: string;
  status: string;
  superseded_by: string | null;
  created_at: string;
}

interface TraceCall {
  op: string;
  bank_id: string;
  backend: string;
  latency_ms: number;
  memory_ids: string[];
  error: string | null;
  timestamp: string;
}

interface TraceResponse {
  merchant_bank_prefix: string;
  shared_bank_id: string;
  memory_backend: string;
  hindsight_error: string | null;
  calls: TraceCall[];
}

interface CompareArm {
  triage_action: "FIGHT" | "ALERT";
  upload_blocked: boolean;
  missing_fields: string[];
  ce3_qualified: boolean;
  repeat_fraud_flagged: boolean;
  cited_memory_ids: string[];
  rationale: string;
  latency_ms: number;
  llm_backend: string;
  memory_count: number;
  recall_latency_ms?: number;
  valid_citations?: number;
  total_citations?: number;
}

interface CompareResponse {
  dispute_id: string;
  model: string;
  memory_backend: string;
  hindsight_error: string | null;
  memory_off: CompareArm;
  memory_on: CompareArm;
  diff: {
    triage_changed: boolean;
    upload_block_changed: boolean;
    ce3_changed: boolean;
    fraud_changed: boolean;
    citations_added: number;
  };
}

interface SmokeEvalResponse {
  run_id: string;
  timestamp: string;
  memory_backend: string;
  hindsight_reachable: boolean;
  hindsight_error: string | null;
  llm_backends: string[];
  total_latency_ms: number;
  passed_count: number;
  total_cases: number;
  cases: {
    case: string;
    dispute_id: string;
    passed: boolean;
    expected: Record<string, unknown>;
    actual: Record<string, unknown>;
    cited_memory_ids: string[];
    memory_backend: string;
    llm_backend: string;
    latency_ms: number;
    recall_latency_ms: number;
  }[];
}

interface FeedbackResponse {
  status: string;
  updated_bin: string;
  memory_id: string;
  tier: string;
  latency_ms: number;
  backend: string;
  win_curve: WinCurvePoint[];
  trace_entry: MemoryTraceEntry;
}

interface MemoryBankItem {
  id: string;
  tier: string;
  content: string;
  issuer_bin: string;
  reason_code: string;
  created_at: string;
}

interface MemoriesResponse {
  total_count: number;
  store_mode: "hindsight_cloud" | "sqlite_fallback";
  memories: MemoryBankItem[];
  hindsight_error?: string | null;
}

interface HealthResponse {
  status: string;
  memory_backend: "hindsight" | "sqlite";
  hindsight_reachable: boolean;
  hindsight_base_url: string;
  hindsight_key_configured: boolean;
  hindsight_error: string | null;
  last_success_at: string | null;
  llm_backend: string;
  groq_key_configured: boolean;
  bank_id: string;
  timestamp: string;
}

interface PlaybookResponse {
  issuer_bin: string;
  reason_code: string;
  query: string;
  playbook: string | null;
  stored_facts?: { id: string; tier: string; text: string }[];
  cited_memory_ids: string[];
  memory_backend: "hindsight" | "sqlite_fallback";
  source: "hindsight_reflect" | "sqlite_fallback";
  reflect_available: boolean;
  latency_ms: number;
  error: string | null;
}

const TIER_LABELS: Record<string, string> = {
  "World Facts": "Official Visa Rule",
  Experiences: "Past Dispute",
  Observations: "Observed Pattern",
  "Mental Models": "Bank Habit Learned",
};

export default function WorkbenchPage() {
  const [presets, setPresets] = useState<PresetItem[]>([]);
  const [activePresetId, setActivePresetId] = useState<string>("preset_1");
  const [activeDispute, setActiveDispute] = useState<DisputePayload | null>(null);
  const [audit, setAudit] = useState<AuditResponse | null>(null);
  const [winCurve, setWinCurve] = useState<WinCurvePoint[]>([]);
  const [traceLog, setTraceLog] = useState<MemoryTraceEntry[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [analyzing, setAnalyzing] = useState<boolean>(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [decision, setDecision] = useState<"WON" | "LOST">("LOST");
  const [rejectionReason, setRejectionReason] = useState<string>("");
  const [submittingFeedback, setSubmittingFeedback] = useState<boolean>(false);
  const [feedbackNotice, setFeedbackNotice] = useState<string | null>(null);
  const [amountInput, setAmountInput] = useState<string>("125.00");
  const [gpsAttached, setGpsAttached] = useState<boolean>(false);
  const [packetToast, setPacketToast] = useState<string | null>(null);
  const [darkMode, setDarkMode] = useState<boolean>(false);

  const [memoryDrawerOpen, setMemoryDrawerOpen] = useState<boolean>(false);
  const [memoryBank, setMemoryBank] = useState<MemoriesResponse | null>(null);
  const [loadingMemories, setLoadingMemories] = useState<boolean>(false);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [playbook, setPlaybook] = useState<PlaybookResponse | null>(null);
  const [loadingPlaybook, setLoadingPlaybook] = useState<boolean>(false);

  const [policyInput, setPolicyInput] = useState<string>("");
  const [teachingPolicy, setTeachingPolicy] = useState<boolean>(false);
  const [policyNotice, setPolicyNotice] = useState<string | null>(null);
  const [activePolicies, setActivePolicies] = useState<PolicyItem[]>([]);
  const [supersededPolicies, setSupersededPolicies] = useState<PolicyItem[]>([]);

  const [compareOpen, setCompareOpen] = useState<boolean>(false);
  const [compareResult, setCompareResult] = useState<CompareResponse | null>(null);
  const [loadingCompare, setLoadingCompare] = useState<boolean>(false);

  const [traceDrawerOpen, setTraceDrawerOpen] = useState<boolean>(false);
  const [traceData, setTraceData] = useState<TraceResponse | null>(null);
  const [loadingTrace, setLoadingTrace] = useState<boolean>(false);

  const [smokeModalOpen, setSmokeModalOpen] = useState<boolean>(false);
  const [smokeResult, setSmokeResult] = useState<SmokeEvalResponse | null>(null);
  const [loadingSmoke, setLoadingSmoke] = useState<boolean>(false);
  const [smokeError, setSmokeError] = useState<string | null>(null);

  const [customModalOpen, setCustomModalOpen] = useState<boolean>(false);
  const [customDispute, setCustomDispute] = useState<DisputePayload | null>(null);
  const [customForm, setCustomForm] = useState({
    dispute_id: "DSP-CUSTOM-01",
    issuer_bin: "411111",
    reason_code: "10.4" as "10.4" | "4837",
    amount_usd: "125.00",
    device_fingerprint: "fp_custom_8a2f",
    ip_address: "198.51.100.77",
    carrier_tracking_id: "1Z999AA10998877665",
    carrier_gps_attached: false,
  });

  const analyzeSeqRef = useRef<number>(0);
  const auditCacheRef = useRef<Map<string, AuditResponse>>(new Map());
  const abortCtrlRef = useRef<AbortController | null>(null);
  const amountDebounceRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const fetchHealth = useCallback(async () => {
    try {
      const res = await fetch(`${API_BASE}/health`);
      if (!res.ok) return;
      const data: HealthResponse = await res.json();
      setHealth(data);
    } catch {
      setHealth(null);
    }
  }, []);

  const fetchPlaybook = useCallback(
    async (issuerBin: string, reasonCode: string, cardNetwork: string) => {
      setLoadingPlaybook(true);
      try {
        const params = new URLSearchParams({
          bin: issuerBin,
          reason_code: reasonCode,
          card_network: cardNetwork,
        });
        const res = await fetch(`${API_BASE}/playbook?${params.toString()}`);
        if (!res.ok) return;
        const data: PlaybookResponse = await res.json();
        setPlaybook(data);
      } catch {
        // Leave existing playbook state untouched
      } finally {
        setLoadingPlaybook(false);
        void fetchHealth();
      }
    },
    [fetchHealth]
  );

  const fetchTrace = useCallback(async () => {
    setLoadingTrace(true);
    try {
      const res = await fetch(`${API_BASE}/trace`);
      if (!res.ok) return;
      const data: TraceResponse = await res.json();
      setTraceData(data);
    } catch {
      // Keep previous trace snapshot
    } finally {
      setLoadingTrace(false);
    }
  }, []);

  const fetchPolicies = useCallback(async (issuerBin: string, reasonCode: string) => {
    try {
      const params = new URLSearchParams({ bin: issuerBin, reason_code: reasonCode });
      const res = await fetch(`${API_BASE}/policies?${params.toString()}`);
      if (!res.ok) return;
      const data: { active: PolicyItem[]; superseded: PolicyItem[] } = await res.json();
      setActivePolicies(data.active || []);
      setSupersededPolicies(data.superseded || []);
    } catch {
      // Ignore policy fetch errors
    }
  }, []);

  const handleTeachPolicy = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeDispute || !policyInput.trim()) return;
    setTeachingPolicy(true);
    setPolicyNotice(null);
    setErrorMsg(null);
    try {
      const res = await fetch(`${API_BASE}/policies/teach`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          issuer_bin: activeDispute.issuer_bin,
          reason_code: activeDispute.reason_code,
          rule_key: "delivery_proof",
          rule_text: policyInput.trim(),
          merchant_id: activeDispute.merchant_id,
        }),
      });
      if (!res.ok) {
        throw new Error(`Policy update failed (${res.status})`);
      }
      const data = await res.json();
      auditCacheRef.current.clear();
      setActivePolicies(data.active_rule ? [data.active_rule] : []);
      setSupersededPolicies(data.superseded_rules || []);
      setPolicyNotice(
        `Saved to ${data.memory_backend} · doc ${data.document_id} (prior rule marked SUPERSEDED)`
      );
      setPolicyInput("");
      await runAnalyze(activeDispute);
      void fetchMemories();
      void fetchTrace();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to save issuer rule");
    } finally {
      setTeachingPolicy(false);
    }
  };

  const handleRunCompare = async () => {
    if (!activeDispute) return;
    setCompareOpen(true);
    setLoadingCompare(true);
    setCompareResult(null);
    try {
      const res = await fetch(`${API_BASE}/compare`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(activeDispute),
      });
      if (!res.ok) {
        throw new Error(`Compare failed (${res.status})`);
      }
      const data: CompareResponse = await res.json();
      setCompareResult(data);
      void fetchTrace();
      void fetchHealth();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Compare request failed");
    } finally {
      setLoadingCompare(false);
    }
  };

  const handleRunSmokeEval = async () => {
    setSmokeModalOpen(true);
    setLoadingSmoke(true);
    setSmokeError(null);
    try {
      const res = await fetch(`${API_BASE}/eval/smoke`, { method: "POST" });
      if (!res.ok) {
        const body = await res.text();
        throw new Error(`Smoke eval failed (${res.status}): ${body.slice(0, 140)}`);
      }
      const data: SmokeEvalResponse = await res.json();
      setSmokeResult(data);
      void fetchTrace();
      void fetchHealth();
    } catch (err) {
      setSmokeError(err instanceof Error ? err.message : "Smoke eval failed");
    } finally {
      setLoadingSmoke(false);
    }
  };

  const fetchMemories = useCallback(async () => {
    setLoadingMemories(true);
    try {
      const res = await fetch(`${API_BASE}/memories`);
      if (!res.ok) return;
      const data: MemoriesResponse = await res.json();
      setMemoryBank(data);
    } catch {
      // Keep previous count if backend is unreachable
    } finally {
      setLoadingMemories(false);
    }
  }, []);

  useEffect(() => {
    void fetchMemories();
    void fetchHealth();
  }, [fetchMemories, fetchHealth]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setCustomModalOpen(false);
        setMemoryDrawerOpen(false);
        setTraceDrawerOpen(false);
        setSmokeModalOpen(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  useEffect(() => {
    try {
      const saved = window.localStorage.getItem("clawback_theme");
      if (saved === "dark") {
        setDarkMode(true);
      }
    } catch {
      // Ignore storage access errors
    }
  }, []);

  const toggleTheme = () => {
    setDarkMode((prev) => {
      const next = !prev;
      try {
        window.localStorage.setItem("clawback_theme", next ? "dark" : "light");
      } catch {
        // Ignore storage access errors
      }
      return next;
    });
  };

  const getCacheKey = (d: DisputePayload) =>
    `${d.preset_id}:${d.amount_usd}:${d.carrier_gps_attached}:${[...d.submitted_fields].sort().join(",")}`;

  const runAnalyze = useCallback(async (dispute: DisputePayload) => {
    const key = getCacheKey(dispute);
    const cached = auditCacheRef.current.get(key);
    if (cached) {
      abortCtrlRef.current?.abort();
      analyzeSeqRef.current += 1;
      setAudit(cached);
      setTraceLog(cached.memory_trace || []);
      setAnalyzing(false);
      setErrorMsg(null);
      return;
    }

    abortCtrlRef.current?.abort();
    const controller = new AbortController();
    abortCtrlRef.current = controller;

    const seq = ++analyzeSeqRef.current;
    setAnalyzing(true);
    setErrorMsg(null);
    try {
      const res = await fetch(`${API_BASE}/analyze`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(dispute),
        signal: controller.signal,
      });
      if (!res.ok) {
        throw new Error(`Analyze failed (${res.status})`);
      }
      const data: AuditResponse = await res.json();
      auditCacheRef.current.set(key, data);
      if (seq !== analyzeSeqRef.current) return;
      setAudit(data);
      setTraceLog(data.memory_trace || []);
      if (data.active_policies) setActivePolicies(data.active_policies);
      if (data.superseded_policies) setSupersededPolicies(data.superseded_policies);
    } catch (err) {
      if (err instanceof Error && err.name === "AbortError") return;
      if (seq !== analyzeSeqRef.current) return;
      setErrorMsg(
        err instanceof Error ? err.message : "Failed to reach Clawback backend"
      );
    } finally {
      if (seq === analyzeSeqRef.current) {
        setAnalyzing(false);
      }
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    async function bootstrap() {
      setLoading(true);
      try {
        const res = await fetch(`${API_BASE}/presets`);
        if (!res.ok) {
          throw new Error(`Presets request failed (${res.status})`);
        }
        const data: { presets: PresetItem[]; win_curve: WinCurvePoint[] } =
          await res.json();
        if (cancelled) return;
        setPresets(data.presets);
        setWinCurve(data.win_curve);
        if (data.presets.length > 0) {
          const initial = data.presets[0];
          setActivePresetId(initial.preset_id);
          setActiveDispute(initial.dispute);
          setAmountInput(initial.dispute.amount_usd.toFixed(2));
          setGpsAttached(
            initial.dispute.carrier_gps_attached ||
              initial.dispute.submitted_fields.includes("carrier_gps_coordinates")
          );
          await runAnalyze(initial.dispute);
        }
      } catch (err) {
        if (!cancelled) {
          setErrorMsg(
            err instanceof Error
              ? err.message
              : "Unable to connect to backend API"
          );
        }
      } finally {
        if (!cancelled) {
          setLoading(false);
        }
      }
    }
    bootstrap();
    return () => {
      cancelled = true;
    };
  }, [runAnalyze]);

  const handleSelectPreset = async (preset: PresetItem) => {
    if (amountDebounceRef.current) {
      clearTimeout(amountDebounceRef.current);
      amountDebounceRef.current = null;
    }
    setActivePresetId(preset.preset_id);
    setActiveDispute(preset.dispute);
    setAmountInput(preset.dispute.amount_usd.toFixed(2));
    setGpsAttached(
      preset.dispute.carrier_gps_attached ||
        preset.dispute.submitted_fields.includes("carrier_gps_coordinates")
    );
    setFeedbackNotice(null);
    setPacketToast(null);
    await runAnalyze(preset.dispute);
  };

  const handleAmountChange = async (rawValue: string, quickValue?: number) => {
    if (!activeDispute) return;
    if (amountDebounceRef.current) {
      clearTimeout(amountDebounceRef.current);
      amountDebounceRef.current = null;
    }
    if (quickValue !== undefined) {
      setAmountInput(quickValue.toFixed(2));
      const nextDispute: DisputePayload = {
        ...activeDispute,
        amount_usd: quickValue,
      };
      setActiveDispute(nextDispute);
      setPacketToast(null);
      if (audit) {
        const nextTriage: "FIGHT" | "ALERT" =
          quickValue < 35 || nextDispute.win_prob_estimate < 0.25
            ? "ALERT"
            : "FIGHT";
        setAudit({
          ...audit,
          triage_action: nextTriage,
          clawback_audit: {
            ...audit.clawback_audit,
            upload_blocked:
              nextTriage === "ALERT" || audit.missing_fields.length > 0,
            status_label:
              nextTriage === "ALERT"
                ? "ALERT (NEGATIVE ROI)"
                : audit.missing_fields.length > 0
                ? "BLOCKED: UPLOAD SLOT PROTECTED"
                : "READY TO SUBMIT · 1/1 UPLOAD SLOT UNLOCKED",
          },
        });
      }
      await runAnalyze(nextDispute);
      return;
    }

    setAmountInput(rawValue);
    const parsed = Number.parseFloat(rawValue);
    if (!Number.isFinite(parsed) || parsed < 0) return;
    const nextDispute: DisputePayload = {
      ...activeDispute,
      amount_usd: parsed,
    };
    setActiveDispute(nextDispute);
    setPacketToast(null);
    amountDebounceRef.current = setTimeout(() => {
      void runAnalyze(nextDispute);
    }, 160);
  };

  const handleToggleGps = async (checked: boolean) => {
    if (!activeDispute) return;
    setGpsAttached(checked);
    setPacketToast(null);
    const baseFields = activeDispute.submitted_fields.filter(
      (f) => f !== "carrier_gps_coordinates"
    );
    const nextFields = checked
      ? [...baseFields, "carrier_gps_coordinates"]
      : baseFields;
    const nextDispute: DisputePayload = {
      ...activeDispute,
      carrier_gps_attached: checked,
      submitted_fields: nextFields,
    };
    setActiveDispute(nextDispute);
    if (audit) {
      const nextMissing = checked
        ? audit.missing_fields.filter((m) => !m.toLowerCase().includes("gps"))
        : activeDispute.dispute_number >= 5
        ? ["Missing: carrier GPS coordinates"]
        : audit.missing_fields;
      const blocked = audit.triage_action === "ALERT" || nextMissing.length > 0;
      setAudit({
        ...audit,
        missing_fields: nextMissing,
        clawback_audit: {
          ...audit.clawback_audit,
          upload_blocked: blocked,
          status_label:
            audit.triage_action === "ALERT"
              ? "ALERT (NEGATIVE ROI)"
              : nextMissing.length > 0
              ? "BLOCKED: UPLOAD SLOT PROTECTED"
              : "READY TO SUBMIT · 1/1 UPLOAD SLOT UNLOCKED",
        },
      });
    }
    await runAnalyze(nextDispute);
  };

  const handleSubmitPacket = () => {
    if (!activeDispute) return;
    setPacketToast(
      `Packet submitted · ${activeDispute.dispute_id} (${activeDispute.card_network} ${activeDispute.reason_code}, $${activeDispute.amount_usd.toFixed(2)}) · 1/1 upload slot used`
    );
  };

  const handleDownloadJson = () => {
    if (!activeDispute || !audit) return;
    const packet = {
      exported_at: new Date().toISOString(),
      dispute: activeDispute,
      audit,
      verified_evidence: {
        checklist: audit.clawback_audit.checklist,
        ce3_prior_orders: audit.ce3_prior_orders,
        submitted_fields: activeDispute.submitted_fields,
      },
      cited_memory_ids: audit.cited_memory_ids,
    };
    const blob = new Blob([JSON.stringify(packet, null, 2)], {
      type: "application/json",
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `clawback-packet-${activeDispute.dispute_id}.json`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
    setPacketToast(`Exported clawback-packet-${activeDispute.dispute_id}.json`);
  };

  const handlePrintDossier = () => {
    window.print();
  };

  const handleOpenMemoryDrawer = () => {
    setMemoryDrawerOpen(true);
    void fetchMemories();
  };

  const handleCustomSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const parsedAmount = Number.parseFloat(customForm.amount_usd);
    const amountUsd = Number.isFinite(parsedAmount) && parsedAmount >= 0 ? parsedAmount : 125.0;
    const isMastercard = customForm.reason_code === "4837";
    const gpsOn = customForm.carrier_gps_attached;
    const submittedFields = [
      "order_receipt",
      "avs_match",
      "carrier_tracking_id",
      ...(gpsOn ? ["carrier_gps_coordinates"] : []),
    ];
    const nextDispute: DisputePayload = {
      dispute_id: customForm.dispute_id.trim() || "DSP-CUSTOM-01",
      preset_id: "custom",
      dispute_number: 5,
      amount_usd: amountUsd,
      card_network: isMastercard ? "Mastercard" : "Visa",
      reason_code: customForm.reason_code,
      issuer_bin: customForm.issuer_bin.trim() || "411111",
      merchant_id: "MRC-88410",
      order_id: `ORD-${customForm.dispute_id.replace(/\D/g, "") || "99001"}`,
      customer_email: "buyer.custom@example.com",
      device_fingerprint: customForm.device_fingerprint.trim() || "fp_custom_8a2f",
      ip_address: customForm.ip_address.trim() || "198.51.100.77",
      carrier_tracking_id: customForm.carrier_tracking_id.trim() || null,
      carrier_gps_attached: gpsOn,
      billing_address: "500 Howard St, San Francisco, CA 94105",
      shipping_address: "500 Howard St, San Francisco, CA 94105",
      prior_orders: [],
      submitted_fields: submittedFields,
      win_prob_estimate: 0.54,
    };
    setCustomDispute(nextDispute);
    setActivePresetId("custom");
    setActiveDispute(nextDispute);
    setAmountInput(amountUsd.toFixed(2));
    setGpsAttached(gpsOn);
    setFeedbackNotice(null);
    setPacketToast(null);
    setCustomModalOpen(false);
    await runAnalyze(nextDispute);
  };

  const handleLogFeedback = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeDispute) return;
    setSubmittingFeedback(true);
    setFeedbackNotice(null);
    setErrorMsg(null);
    try {
      const payload = {
        dispute_id: activeDispute.dispute_id,
        preset_id: activeDispute.preset_id,
        dispute_number: activeDispute.dispute_number,
        issuer_bin: activeDispute.issuer_bin,
        reason_code: activeDispute.reason_code,
        decision,
        submitted_fields: activeDispute.submitted_fields,
        bank_rejection_reason: rejectionReason.trim() || null,
      };
      const res = await fetch(`${API_BASE}/feedback`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!res.ok) {
        throw new Error(`Feedback failed (${res.status})`);
      }
      const data: FeedbackResponse = await res.json();
      auditCacheRef.current.clear();
      setWinCurve(data.win_curve);
      setTraceLog((prev) => [...prev, data.trace_entry]);
      setFeedbackNotice(
        `Retained ${decision} outcome on BIN ${data.updated_bin} -> ${data.memory_id} (${data.latency_ms} ms)`
      );
      setRejectionReason("");
      void fetchMemories();
      void fetchHealth();
    } catch (err) {
      setErrorMsg(
        err instanceof Error ? err.message : "Failed to log bank decision"
      );
    } finally {
      setSubmittingFeedback(false);
    }
  };

  const recallLatency = audit?.recall_latency_ms ?? 0;
  const uploadBlocked = audit?.clawback_audit?.upload_blocked ?? false;
  const isAlert = audit?.triage_action === "ALERT";
  const isHindsightLive =
    audit?.memory_backend === "hindsight" ||
    (audit === null && health?.hindsight_reachable === true);

  const surfaceCard = darkMode
    ? "bg-[#111A2E] border-[#23304A]"
    : "bg-[#F4F7FA] border-[#E2E8F0]";
  const barPanel = darkMode
    ? "bg-[#111A2E] border-[#23304A]"
    : "bg-[#F8FAFC] border-[#E2E8F0]";
  const innerBox = darkMode
    ? "bg-[#0F172A] border-[#23304A]"
    : "bg-[#FFFFFF] border-[#E2E8F0]";
  const headingInk = darkMode ? "text-[#F1F5F9]" : "text-[#132642]";
  const bodyInk = darkMode ? "text-[#F1F5F9]" : "text-[#0F172A]";
  const mutedInk = darkMode ? "text-[#94A3B8]" : "text-[#64748B]";

  return (
    <div
      className={`min-h-screen flex flex-col transition-colors ${
        darkMode
          ? "bg-[#0B1220] text-[#F1F5F9]"
          : "bg-[#FFFFFF] text-[#0F172A]"
      }`}
    >
      {/* Top Header */}
      <header
        className={`border-b ${
          darkMode
            ? "border-[#23304A] bg-[#0B1220]"
            : "border-[#E2E8F0] bg-[#FFFFFF]"
        }`}
      >
        <div className="max-w-[1440px] mx-auto px-5 py-2 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div
              className={`h-7 w-7 rounded flex items-center justify-center font-mono text-xs font-semibold tracking-tight ${
                darkMode
                  ? "bg-[#1E293B] text-[#F1F5F9] border border-[#23304A]"
                  : "bg-[#132642] text-[#FFFFFF]"
              }`}
            >
              CB
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h1
                  className={`text-[15.5px] font-semibold tracking-tight leading-none ${headingInk}`}
                >
                  Clawback
                </h1>
                <span
                  className={`text-[10.5px] font-mono uppercase tracking-wider px-1.5 py-0.5 rounded border ${
                    darkMode
                      ? "bg-[#111A2E] text-[#94A3B8] border-[#23304A]"
                      : "bg-[#F4F7FA] text-[#475569] border-[#E2E8F0]"
                  }`}
                >
                  Ops Workbench
                </span>
              </div>
              <p
                className={`text-[11.5px] mt-0.5 leading-tight ${
                  darkMode ? "text-[#94A3B8]" : "text-[#475569]"
                }`}
              >
                Chargeback Representment &amp; Persistent Memory Audit
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2 no-print">
            <div
              title={
                isHindsightLive
                  ? `Connected to ${health?.hindsight_base_url || "Hindsight Cloud"}`
                  : health?.hindsight_error ||
                    "Hindsight Cloud unreachable — serving local SQLite fallback"
              }
              className={`inline-flex items-center gap-2 px-2.5 py-1 rounded-md border text-[12px] font-medium ${
                isHindsightLive
                  ? darkMode
                    ? "border-[#065F46] bg-[#064E3B]/40 text-[#6EE7B7]"
                    : "border-[#A7F3D0] bg-[#ECFDF5] text-[#065F46]"
                  : darkMode
                  ? "border-[#78350F] bg-[#451A03]/50 text-[#FCD34D]"
                  : "border-[#FCD34D] bg-[#FFFBEB] text-[#92400E]"
              }`}
            >
              <span
                className={`h-2 w-2 rounded-full ${
                  isHindsightLive ? "bg-[#059669]" : "bg-[#D97706]"
                }`}
              />
              <span>
                {isHindsightLive
                  ? "Hindsight Cloud ● Live"
                  : "Local SQLite Fallback (Hindsight Unreachable)"}
              </span>
            </div>
            <button
              type="button"
              onClick={handleOpenMemoryDrawer}
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md border text-[12px] font-mono font-medium cursor-pointer transition-colors ${
                darkMode
                  ? "border-[#23304A] bg-[#111A2E] text-[#F1F5F9] hover:bg-[#1E293B]"
                  : "border-[#E2E8F0] bg-[#FFFFFF] text-[#132642] hover:bg-[#F4F7FA]"
              }`}
            >
              <Database className="w-3.5 h-3.5 text-[#059669]" />
              <span>Memory Bank ({memoryBank?.total_count ?? "–"})</span>
            </button>
            <button
              type="button"
              onClick={() => {
                setTraceDrawerOpen(true);
                void fetchTrace();
              }}
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md border text-[12px] font-medium cursor-pointer transition-colors ${
                darkMode
                  ? "border-[#23304A] bg-[#111A2E] text-[#F1F5F9] hover:bg-[#1E293B]"
                  : "border-[#E2E8F0] bg-[#FFFFFF] text-[#132642] hover:bg-[#F4F7FA]"
              }`}
            >
              <Terminal className="w-3.5 h-3.5 text-[#059669]" />
              <span>Live Hindsight Trace</span>
            </button>
            <button
              type="button"
              onClick={() => void handleRunSmokeEval()}
              disabled={loadingSmoke}
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md border text-[12px] font-medium cursor-pointer transition-colors disabled:opacity-50 ${
                darkMode
                  ? "border-[#3B82F6]/50 bg-[#1E3A5F] text-[#F1F5F9] hover:bg-[#274B7A]"
                  : "border-[#132642] bg-[#132642] text-[#FFFFFF] hover:bg-[#1E3A5F]"
              }`}
            >
              <ShieldCheck className="w-3.5 h-3.5" />
              <span>{loadingSmoke ? "Verifying..." : "Verify Live Memory"}</span>
            </button>
            <button
              type="button"
              onClick={toggleTheme}
              aria-label={darkMode ? "Switch to Light mode" : "Switch to Dark mode"}
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md border text-[12px] font-medium cursor-pointer transition-colors ${
                darkMode
                  ? "border-[#23304A] bg-[#111A2E] text-[#F1F5F9] hover:bg-[#1E293B]"
                  : "border-[#E2E8F0] bg-[#FFFFFF] text-[#0F172A] hover:bg-[#F4F7FA]"
              }`}
            >
              {darkMode ? (
                <>
                  <Sun className="w-3.5 h-3.5 text-[#FBBF24]" />
                  <span>Light</span>
                </>
              ) : (
                <>
                  <Moon className="w-3.5 h-3.5 text-[#132642]" />
                  <span>Dark</span>
                </>
              )}
            </button>
            <div
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md border text-[12px] font-mono ${
                darkMode
                  ? "border-[#23304A] bg-[#111A2E] text-[#F1F5F9]"
                  : "border-[#E2E8F0] bg-[#F4F7FA] text-[#132642]"
              }`}
            >
              <span>recall()</span>
              <span
                className={`font-semibold ${
                  darkMode ? "text-[#34D399]" : "text-[#059669]"
                }`}
              >
                {analyzing ? "..." : `${recallLatency} ms`}
              </span>
            </div>
          </div>
        </div>
      </header>

      {/* Main Content */}
      <main className="max-w-[1440px] w-full mx-auto px-5 py-2.5 flex-1 flex flex-col gap-2.5">
        {/* Print-only Dossier Header */}
        {activeDispute && audit && (
          <div className="print-only border-b border-[#CBD5E1] pb-3 mb-2">
            <div className="flex items-baseline justify-between">
              <h2 className="text-[18px] font-semibold text-[#0F172A]">
                Clawback Representment Dossier — {activeDispute.dispute_id}
              </h2>
              <span className="text-[11px] font-mono text-[#475569]">
                Triage: {audit.triage_action} · Win Est.: {Math.round(audit.win_probability * 100)}%
              </span>
            </div>
            <p className="text-[12px] font-mono text-[#334155] mt-1">
              {activeDispute.card_network} {activeDispute.reason_code} · BIN {activeDispute.issuer_bin} · ${activeDispute.amount_usd.toFixed(2)} · Order {activeDispute.order_id} · Device {activeDispute.device_fingerprint} · IP {activeDispute.ip_address}
            </p>
          </div>
        )}

        {/* Preset Switcher Bar */}
        <section
          className={`flex flex-wrap items-center justify-between gap-2.5 border rounded-md px-3 py-1.5 no-print ${barPanel}`}
        >
          <div className="flex flex-wrap items-center gap-2">
            <span
              className={`text-[11px] font-mono uppercase tracking-wider mr-1 ${mutedInk}`}
            >
              Scenario:
            </span>
            {presets.map((preset) => {
              const selected = preset.preset_id === activePresetId;
              return (
                <button
                  key={preset.preset_id}
                  type="button"
                  onClick={() => handleSelectPreset(preset)}
                  className={`px-2.5 py-1 rounded text-[12px] font-medium transition-colors cursor-pointer border ${
                    selected
                      ? darkMode
                        ? "bg-[#1E3A5F] text-[#F1F5F9] border-[#3B82F6]/60"
                        : "bg-[#132642] text-[#FFFFFF] border-[#132642]"
                      : darkMode
                      ? "bg-[#0F172A] text-[#F1F5F9] border-[#23304A] hover:bg-[#1E293B]"
                      : "bg-[#FFFFFF] text-[#0F172A] border-[#E2E8F0] hover:bg-[#F4F7FA]"
                  }`}
                >
                  {preset.title}
                </button>
              );
            })}
            {customDispute && activePresetId === "custom" && (
              <span
                className={`px-2.5 py-1 rounded text-[12px] font-medium border ${
                  darkMode
                    ? "bg-[#1E3A5F] text-[#F1F5F9] border-[#3B82F6]/60"
                    : "bg-[#132642] text-[#FFFFFF] border-[#132642]"
                }`}
              >
                Custom Dispute
              </span>
            )}
            <button
              type="button"
              onClick={() => setCustomModalOpen(true)}
              className={`inline-flex items-center gap-1 px-2.5 py-1 rounded text-[12px] font-medium transition-colors cursor-pointer border border-dashed ${
                darkMode
                  ? "bg-[#0F172A] text-[#CBD5E1] border-[#475569] hover:bg-[#1E293B]"
                  : "bg-[#FFFFFF] text-[#132642] border-[#94A3B8] hover:bg-[#F4F7FA]"
              }`}
            >
              <Plus className="w-3.5 h-3.5" />
              <span>Custom Dispute</span>
            </button>
            <button
              type="button"
              onClick={() => void handleRunCompare()}
              disabled={!activeDispute || loadingCompare}
              className={`inline-flex items-center gap-1 px-2.5 py-1 rounded text-[12px] font-medium transition-colors cursor-pointer border disabled:opacity-50 ${
                darkMode
                  ? "bg-[#0F172A] text-[#93C5FD] border-[#2563EB]/50 hover:bg-[#1E293B]"
                  : "bg-[#EFF6FF] text-[#1E3A8A] border-[#BFDBFE] hover:bg-[#DBEAFE]"
              }`}
            >
              <span>
                {loadingCompare ? "Comparing..." : "Compare: Memory OFF vs. ON"}
              </span>
            </button>
          </div>

          {activeDispute && (
            <div
              className={`flex flex-wrap items-center gap-1.5 text-[11px] font-mono ${
                darkMode ? "text-[#CBD5E1]" : "text-[#334155]"
              }`}
            >
              <span className={`px-2 py-0.5 rounded border ${innerBox}`}>
                {activeDispute.dispute_id}
              </span>
              <span className={`px-2 py-0.5 rounded border ${innerBox}`}>
                ${activeDispute.amount_usd.toFixed(2)}
              </span>
              <span className={`px-2 py-0.5 rounded border ${innerBox}`}>
                {activeDispute.card_network} {activeDispute.reason_code}
              </span>
              <span className={`px-2 py-0.5 rounded border ${innerBox}`}>
                BIN {activeDispute.issuer_bin}
              </span>
            </div>
          )}
        </section>

        {/* Plain-English Legend */}
        <p className={`text-[11.5px] px-1 leading-tight -my-0.5 ${mutedInk}`}>
          Visa 10.4: Card-Absent Fraud&nbsp;&nbsp;·&nbsp;&nbsp;TC40: Fraud report counted toward Visa&apos;s 1.50% VAMP fine ceiling&nbsp;&nbsp;·&nbsp;&nbsp;CE 3.0: Prior undisputed orders that suppress TC40
        </p>

        {errorMsg && (
          <div
            className={`border px-3 py-1.5 rounded-md text-[12px] font-mono ${
              darkMode
                ? "border-[#7F1D1D] bg-[#450A0A]/60 text-[#FCA5A5]"
                : "border-[#FECACA] bg-[#FEF2F2] text-[#991B1B]"
            }`}
          >
            Error: {errorMsg}
          </div>
        )}

        {packetToast && (
          <div
            className={`border px-3 py-1.5 rounded-md text-[12px] font-mono flex items-center justify-between gap-2 ${
              darkMode
                ? "border-[#065F46] bg-[#064E3B]/50 text-[#6EE7B7]"
                : "border-[#A7F3D0] bg-[#ECFDF5] text-[#065F46]"
            }`}
          >
            <span className="flex items-center gap-2">
              <CheckCircle2
                className={`w-3.5 h-3.5 shrink-0 ${
                  darkMode ? "text-[#34D399]" : "text-[#059669]"
                }`}
              />
              {packetToast}
            </span>
            <button
              type="button"
              onClick={() => setPacketToast(null)}
              className={`text-[11px] underline cursor-pointer ${
                darkMode ? "text-[#A7F3D0]" : "text-[#047857]"
              }`}
            >
              Dismiss
            </button>
          </div>
        )}

        {/* Split-Screen Core (2 Columns) */}
        <section className="grid grid-cols-1 lg:grid-cols-2 gap-3.5">
          {/* Left Card — Stateless LLM Baseline */}
          <article
            className={`border rounded-md overflow-hidden flex flex-col ${surfaceCard}`}
          >
            <div className="h-1 bg-[#DC2626]" />
            <div className="p-3 flex-1 flex flex-col gap-2">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <span
                    className={`text-[10.5px] font-mono uppercase tracking-wider ${mutedInk}`}
                  >
                    Control · No Memory
                  </span>
                  <h2 className={`text-[14.5px] font-semibold ${headingInk}`}>
                    Stateless LLM Baseline
                  </h2>
                </div>
                <span
                  className={`inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10.5px] font-mono font-semibold border ${
                    darkMode
                      ? "bg-[#450A0A]/70 text-[#FCA5A5] border-[#7F1D1D]"
                      : "bg-[#FEE2E2] text-[#991B1B] border-[#FECACA]"
                  }`}
                >
                  <AlertTriangle className="w-3 h-3" />
                  {audit?.stateless_baseline?.risk_badge ||
                    "HIGH REJECTION RISK (10.7% NET)"}
                </span>
              </div>

              <div className={`border rounded p-2.5 ${innerBox}`}>
                <div
                  className={`text-[10.5px] font-mono uppercase tracking-wider mb-1 ${mutedInk}`}
                >
                  Drafted Narrative
                </div>
                <p
                  className={`text-[12px] leading-snug ${
                    darkMode ? "text-[#CBD5E1]" : "text-[#334155]"
                  }`}
                >
                  {loading || !audit
                    ? "Loading dispute audit..."
                    : audit.stateless_baseline.narrative}
                </p>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                <div className={`border rounded p-2 ${innerBox}`}>
                  <div
                    className={`text-[10px] font-mono uppercase tracking-wider ${mutedInk}`}
                  >
                    Issuer BIN Rule
                  </div>
                  <div
                    className={`text-[11.5px] font-medium mt-0.5 ${
                      darkMode ? "text-[#FCA5A5]" : "text-[#991B1B]"
                    }`}
                  >
                    {audit?.stateless_baseline?.missed_bin_rule ||
                      "No BIN lookup"}
                  </div>
                </div>
                <div className={`border rounded p-2 ${innerBox}`}>
                  <div
                    className={`text-[10px] font-mono uppercase tracking-wider ${mutedInk}`}
                  >
                    CE 3.0 Prior Orders
                  </div>
                  <div
                    className={`text-[11.5px] font-medium mt-0.5 ${
                      darkMode ? "text-[#FCA5A5]" : "text-[#991B1B]"
                    }`}
                  >
                    {audit?.stateless_baseline?.missed_ce3_orders ||
                      "No CE 3.0 prior orders linked"}
                  </div>
                </div>
              </div>

              {/* Live Dispute Simulator */}
              <div
                className={`border rounded p-2.5 no-print ${
                  darkMode
                    ? "bg-[#0F172A] border-[#23304A]"
                    : "bg-[#FFFFFF] border-[#CBD5E1]"
                }`}
              >
                <div className="flex items-center justify-between gap-2 mb-1.5">
                  <span
                    className={`text-[10.5px] font-mono font-semibold uppercase tracking-wider ${headingInk}`}
                  >
                    LIVE DISPUTE SIMULATOR
                  </span>
                  <span className={`text-[10px] font-mono ${mutedInk}`}>
                    POST /analyze live
                  </span>
                </div>
                <div className="flex flex-wrap items-center justify-between gap-2.5">
                  <div className="flex items-center gap-1.5">
                    <label
                      htmlFor="sim-amount"
                      className={`text-[11.5px] font-medium ${
                        darkMode ? "text-[#CBD5E1]" : "text-[#334155]"
                      }`}
                    >
                      Dispute Amount ($)
                    </label>
                    <input
                      id="sim-amount"
                      type="number"
                      min="0"
                      step="1"
                      value={amountInput}
                      onChange={(e) => handleAmountChange(e.target.value)}
                      disabled={!activeDispute}
                      className={`w-20 px-2 py-1 rounded border text-[12px] font-mono focus:outline-none ${
                        darkMode
                          ? "border-[#23304A] bg-[#111A2E] text-[#F1F5F9] focus:border-[#64748B]"
                          : "border-[#CBD5E1] bg-[#F8FAFC] text-[#0F172A] focus:border-[#132642]"
                      }`}
                    />
                    <div className="inline-flex items-center gap-1">
                      <button
                        type="button"
                        onClick={() => handleAmountChange("20.00", 20)}
                        disabled={!activeDispute}
                        className={`px-2 py-1 rounded text-[11px] font-mono font-medium border cursor-pointer ${
                          activeDispute && activeDispute.amount_usd === 20
                            ? darkMode
                              ? "bg-[#1E3A5F] text-[#F1F5F9] border-[#3B82F6]/60"
                              : "bg-[#132642] text-[#FFFFFF] border-[#132642]"
                            : darkMode
                            ? "bg-[#111A2E] text-[#CBD5E1] border-[#23304A] hover:bg-[#1E293B]"
                            : "bg-[#F8FAFC] text-[#334155] border-[#E2E8F0] hover:bg-[#F1F5F9]"
                        }`}
                      >
                        $20
                      </button>
                      <button
                        type="button"
                        onClick={() => handleAmountChange("125.00", 125)}
                        disabled={!activeDispute}
                        className={`px-2 py-1 rounded text-[11px] font-mono font-medium border cursor-pointer ${
                          activeDispute && activeDispute.amount_usd === 125
                            ? darkMode
                              ? "bg-[#1E3A5F] text-[#F1F5F9] border-[#3B82F6]/60"
                              : "bg-[#132642] text-[#FFFFFF] border-[#132642]"
                            : darkMode
                            ? "bg-[#111A2E] text-[#CBD5E1] border-[#23304A] hover:bg-[#1E293B]"
                            : "bg-[#F8FAFC] text-[#334155] border-[#E2E8F0] hover:bg-[#F1F5F9]"
                        }`}
                      >
                        $125
                      </button>
                    </div>
                  </div>

                  <label
                    className={`inline-flex items-center gap-2 text-[11.5px] font-medium cursor-pointer select-none ${bodyInk}`}
                  >
                    <input
                      type="checkbox"
                      checked={gpsAttached}
                      onChange={(e) => handleToggleGps(e.target.checked)}
                      disabled={!activeDispute}
                      className="h-3.5 w-3.5 accent-[#132642] rounded border-[#CBD5E1] cursor-pointer"
                    />
                    <span>Attach Carrier GPS Coordinates</span>
                  </label>
                </div>
              </div>

              <div className={`border rounded p-2.5 mt-auto ${innerBox}`}>
                <div
                  className={`text-[10.5px] font-mono uppercase tracking-wider mb-1 ${mutedInk}`}
                >
                  Missed Operational Checks
                </div>
                <ul className="space-y-0.5">
                  {(audit?.stateless_baseline?.missed_checks || []).map(
                    (item, idx) => (
                      <li
                        key={idx}
                        className={`text-[11.5px] flex items-center gap-1.5 ${
                          darkMode ? "text-[#FCA5A5]" : "text-[#7F1D1D]"
                        }`}
                      >
                        <span className="h-1.5 w-1.5 rounded-full bg-[#DC2626] shrink-0" />
                        <span>{item}</span>
                      </li>
                    )
                  )}
                </ul>
              </div>
            </div>
          </article>

          {/* Right Card — Clawback + Hindsight Workbench */}
          <article
            className={`border rounded-md overflow-hidden flex flex-col ${surfaceCard}`}
          >
            <div
              className={`h-1 ${
                isAlert
                  ? "bg-[#D97706]"
                  : uploadBlocked
                  ? darkMode
                    ? "bg-[#3B82F6]"
                    : "bg-[#132642]"
                  : "bg-[#059669]"
              }`}
            />
            <div className="p-3 flex-1 flex flex-col gap-2">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <span
                    className={`text-[10.5px] font-mono uppercase tracking-wider ${mutedInk}`}
                  >
                    Active Defense ·{" "}
                    {audit?.memory_tier_used || "World Facts"}
                  </span>
                  <h2 className={`text-[14.5px] font-semibold ${headingInk}`}>
                    Clawback + Hindsight Workbench
                  </h2>
                </div>

                <div className="flex flex-wrap items-center gap-1.5">
                  <span
                    className={`inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10.5px] font-mono font-semibold border ${
                      isAlert
                        ? darkMode
                          ? "bg-[#451A03]/70 text-[#FCD34D] border-[#78350F]"
                          : "bg-[#FEF3C7] text-[#92400E] border-[#FDE68A]"
                        : darkMode
                        ? "bg-[#064E3B]/70 text-[#6EE7B7] border-[#065F46]"
                        : "bg-[#ECFDF5] text-[#065F46] border-[#A7F3D0]"
                    }`}
                  >
                    {isAlert ? (
                      <AlertTriangle className="w-3 h-3" />
                    ) : (
                      <ShieldCheck className="w-3 h-3" />
                    )}
                    {isAlert
                      ? "TRIAGE: ALERT (NEGATIVE ROI)"
                      : "TRIAGE: FIGHT"}
                  </span>
                  <span
                    className={`px-2 py-0.5 rounded text-[10.5px] font-mono font-semibold ${
                      darkMode
                        ? "bg-[#0F172A] text-[#F1F5F9] border border-[#23304A]"
                        : "bg-[#132642] text-[#FFFFFF]"
                    }`}
                  >
                    WIN {Math.round((audit?.win_probability ?? 0.28) * 100)}%
                  </span>
                </div>
              </div>

              {/* CE 3.0 TC40 Suppression Status */}
              <div
                className={`rounded border p-2 flex flex-wrap items-center justify-between gap-2 ${
                  audit?.clawback_audit?.ce3_status?.tc40_suppressed
                    ? darkMode
                      ? "bg-[#064E3B]/35 border-[#065F46]"
                      : "bg-[#ECFDF5] border-[#A7F3D0]"
                    : innerBox
                }`}
              >
                <div>
                  <div
                    className={`text-[10px] font-mono uppercase tracking-wider ${
                      darkMode ? "text-[#94A3B8]" : "text-[#475569]"
                    }`}
                  >
                    Visa CE 3.0 · VAMP TC40 Suppression
                  </div>
                  <div className={`text-[12px] font-medium mt-0.5 ${bodyInk}`}>
                    {audit?.clawback_audit?.ce3_status?.summary ||
                      "Checking CE 3.0 prior orders..."}
                  </div>
                </div>
                <span
                  className={`px-2 py-0.5 rounded text-[10.5px] font-mono font-semibold border ${
                    audit?.clawback_audit?.ce3_status?.tc40_suppressed
                      ? "bg-[#059669] text-[#FFFFFF] border-[#059669]"
                      : darkMode
                      ? "bg-[#111A2E] text-[#94A3B8] border-[#23304A]"
                      : "bg-[#F8FAFC] text-[#475569] border-[#E2E8F0]"
                  }`}
                >
                  {audit?.clawback_audit?.ce3_status?.tc40_suppressed
                    ? "TC40 SUPPRESSED (1.50% VAMP)"
                    : "CE 3.0 INACTIVE"}
                </span>
              </div>

              {/* Repeat Fraud Ring Alert (when present) */}
              {audit?.repeat_fraud_alert?.flagged && (
                <div
                  className={`rounded border p-2 flex items-start gap-2 ${
                    darkMode
                      ? "border-[#78350F] bg-[#451A03]/50"
                      : "border-[#FCD34D] bg-[#FFFBEB]"
                  }`}
                >
                  <ShieldAlert
                    className={`w-4 h-4 shrink-0 mt-0.5 ${
                      darkMode ? "text-[#FBBF24]" : "text-[#B45309]"
                    }`}
                  />
                  <div>
                    <div
                      className={`text-[10.5px] font-mono font-semibold uppercase tracking-wider ${
                        darkMode ? "text-[#FCD34D]" : "text-[#92400E]"
                      }`}
                    >
                      60-Day Repeat Fraud Ring Detected
                    </div>
                    <p
                      className={`text-[11.5px] mt-0.5 leading-snug ${
                        darkMode ? "text-[#FDE68A]" : "text-[#78350F]"
                      }`}
                    >
                      {audit.repeat_fraud_alert.summary}
                    </p>
                  </div>
                </div>
              )}

              {/* Upload Gate / Missing Evidence Blocker */}
              {isAlert ? (
                <div
                  className={`rounded border p-2 flex items-center justify-between gap-2 ${
                    darkMode
                      ? "border-[#78350F] bg-[#451A03]/50"
                      : "border-[#FCD34D] bg-[#FFFBEB]"
                  }`}
                >
                  <div className="flex items-start gap-2">
                    <AlertTriangle
                      className={`w-4 h-4 shrink-0 mt-0.5 ${
                        darkMode ? "text-[#FBBF24]" : "text-[#B45309]"
                      }`}
                    />
                    <div>
                      <div
                        className={`text-[10.5px] font-mono font-semibold uppercase tracking-wider ${
                          darkMode ? "text-[#FCD34D]" : "text-[#92400E]"
                        }`}
                      >
                        TRIAGE: ALERT (NEGATIVE ROI)
                      </div>
                      <div
                        className={`text-[11.5px] font-medium mt-0.5 ${
                          darkMode ? "text-[#FDE68A]" : "text-[#78350F]"
                        }`}
                      >
                        {audit?.clawback_audit?.upload_gate_reason}
                      </div>
                    </div>
                  </div>
                  <span
                    className={`px-2 py-0.5 rounded text-[10px] font-mono font-semibold border shrink-0 ${
                      darkMode
                        ? "bg-[#0F172A] text-[#FCD34D] border-[#78350F]"
                        : "bg-[#FFFFFF] text-[#92400E] border-[#FCD34D]"
                    }`}
                  >
                    HOLD · DO NOT FIGHT
                  </span>
                </div>
              ) : audit && audit.missing_fields.length > 0 ? (
                <div
                  className={`rounded border p-2 flex items-start justify-between gap-2 ${
                    darkMode
                      ? "border-[#7F1D1D] bg-[#450A0A]/50"
                      : "border-[#FECACA] bg-[#FEF2F2]"
                  }`}
                >
                  <div className="flex items-start gap-2">
                    <Lock
                      className={`w-4 h-4 shrink-0 mt-0.5 ${
                        darkMode ? "text-[#F87171]" : "text-[#DC2626]"
                      }`}
                    />
                    <div>
                      <div
                        className={`text-[10.5px] font-mono font-semibold uppercase tracking-wider ${
                          darkMode ? "text-[#FCA5A5]" : "text-[#991B1B]"
                        }`}
                      >
                        BLOCKED: UPLOAD SLOT PROTECTED
                      </div>
                      <div
                        className={`text-[11.5px] font-medium mt-0.5 ${
                          darkMode ? "text-[#FECACA]" : "text-[#7F1D1D]"
                        }`}
                      >
                        {audit.missing_fields.join(" · ")}
                      </div>
                    </div>
                  </div>
                  <span
                    className={`px-2 py-0.5 rounded text-[10px] font-mono font-semibold border shrink-0 ${
                      darkMode
                        ? "bg-[#0F172A] text-[#FCA5A5] border-[#7F1D1D]"
                        : "bg-[#FFFFFF] text-[#991B1B] border-[#FECACA]"
                    }`}
                  >
                    UPLOAD LOCKED
                  </span>
                </div>
              ) : (
                audit && (
                  <div
                    className={`rounded border p-2 flex flex-wrap items-center justify-between gap-2 ${
                      darkMode
                        ? "border-[#065F46] bg-[#064E3B]/40"
                        : "border-[#A7F3D0] bg-[#ECFDF5]"
                    }`}
                  >
                    <div className="flex items-start gap-2">
                      <CheckCircle2
                        className={`w-4 h-4 shrink-0 mt-0.5 ${
                          darkMode ? "text-[#34D399]" : "text-[#059669]"
                        }`}
                      />
                      <div>
                        <div
                          className={`text-[10.5px] font-mono font-semibold uppercase tracking-wider ${
                            darkMode ? "text-[#6EE7B7]" : "text-[#065F46]"
                          }`}
                        >
                          READY TO SUBMIT · 1/1 UPLOAD SLOT UNLOCKED
                        </div>
                        <div
                          className={`text-[11.5px] font-medium mt-0.5 ${
                            darkMode ? "text-[#A7F3D0]" : "text-[#047857]"
                          }`}
                        >
                          {audit.clawback_audit.upload_gate_reason}
                        </div>
                      </div>
                    </div>
                    <div className="flex flex-wrap items-center gap-1.5 no-print shrink-0">
                      <button
                        type="button"
                        onClick={handleDownloadJson}
                        className={`inline-flex items-center gap-1 px-2 py-1 rounded border text-[11px] font-medium cursor-pointer ${
                          darkMode
                            ? "bg-[#0F172A] text-[#A7F3D0] border-[#065F46] hover:bg-[#1E293B]"
                            : "bg-[#FFFFFF] text-[#065F46] border-[#A7F3D0] hover:bg-[#F0FDF4]"
                        }`}
                      >
                        <Download className="w-3 h-3" />
                        Download JSON
                      </button>
                      <button
                        type="button"
                        onClick={handlePrintDossier}
                        className={`inline-flex items-center gap-1 px-2 py-1 rounded border text-[11px] font-medium cursor-pointer ${
                          darkMode
                            ? "bg-[#0F172A] text-[#A7F3D0] border-[#065F46] hover:bg-[#1E293B]"
                            : "bg-[#FFFFFF] text-[#065F46] border-[#A7F3D0] hover:bg-[#F0FDF4]"
                        }`}
                      >
                        <Printer className="w-3 h-3" />
                        Print / Save PDF
                      </button>
                      <button
                        type="button"
                        onClick={handleSubmitPacket}
                        className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded bg-[#059669] hover:bg-[#047857] text-[#FFFFFF] text-[11.5px] font-medium cursor-pointer"
                      >
                        <Send className="w-3 h-3" />
                        Submit Packet
                      </button>
                    </div>
                  </div>
                )
              )}

              {/* Evidence Checklist & Cited Memory IDs */}
              <div
                className={`border rounded p-2.5 flex-1 flex flex-col justify-between gap-2 ${innerBox}`}
              >
                <div>
                  <div
                    className={`text-[10.5px] font-mono uppercase tracking-wider mb-1 ${mutedInk}`}
                  >
                    Verified Evidence &amp; Guarded Audit
                  </div>
                  <ul className="space-y-0.5">
                    {(audit?.clawback_audit?.checklist || []).map(
                      (item, idx) => (
                        <li
                          key={idx}
                          className={`text-[11.5px] flex items-start gap-1.5 ${bodyInk}`}
                        >
                          <span
                            className={`h-1.5 w-1.5 rounded-full shrink-0 mt-1.5 ${
                              darkMode ? "bg-[#34D399]" : "bg-[#132642]"
                            }`}
                          />
                          <span>{item}</span>
                        </li>
                      )
                    )}
                  </ul>
                </div>

                <div
                  className={`pt-1.5 border-t flex flex-wrap items-center gap-1.5 ${
                    darkMode ? "border-[#23304A]" : "border-[#E2E8F0]"
                  }`}
                >
                  <span
                    className={`text-[10px] font-mono uppercase tracking-wider mr-1 ${mutedInk}`}
                  >
                    Cited Memories:
                  </span>
                  {(audit?.cited_memory_ids || []).map((memId) => (
                    <span
                      key={memId}
                      className={`px-1.5 py-0.5 rounded border text-[10.5px] font-mono font-medium ${
                        darkMode
                          ? "bg-[#111A2E] border-[#23304A] text-[#CBD5E1]"
                          : "bg-[#F4F7FA] border-[#CBD5E1] text-[#132642]"
                      }`}
                    >
                      {memId}
                    </span>
                  ))}
                </div>
              </div>
            </div>
          </article>
        </section>

        {/* Interactive Closed-Loop Bar */}
        <section className={`border rounded-md px-3.5 py-2 no-print ${barPanel}`}>
          <form
            onSubmit={handleLogFeedback}
            className="flex flex-wrap items-center justify-between gap-2.5"
          >
            <div className="flex flex-wrap items-center gap-2">
              <span
                className={`text-[11px] font-mono uppercase tracking-wider font-semibold ${headingInk}`}
              >
                Log Bank Decision
              </span>

              <div className={`inline-flex rounded border p-0.5 ${innerBox}`}>
                <button
                  type="button"
                  onClick={() => setDecision("WON")}
                  className={`px-2.5 py-0.5 rounded text-[11.5px] font-mono font-medium cursor-pointer ${
                    decision === "WON"
                      ? "bg-[#059669] text-[#FFFFFF]"
                      : darkMode
                      ? "text-[#94A3B8] hover:text-[#F1F5F9]"
                      : "text-[#475569] hover:text-[#0F172A]"
                  }`}
                >
                  WON
                </button>
                <button
                  type="button"
                  onClick={() => setDecision("LOST")}
                  className={`px-2.5 py-0.5 rounded text-[11.5px] font-mono font-medium cursor-pointer ${
                    decision === "LOST"
                      ? "bg-[#DC2626] text-[#FFFFFF]"
                      : darkMode
                      ? "text-[#94A3B8] hover:text-[#F1F5F9]"
                      : "text-[#475569] hover:text-[#0F172A]"
                  }`}
                >
                  LOST
                </button>
              </div>

              <input
                type="text"
                value={rejectionReason}
                onChange={(e) => setRejectionReason(e.target.value)}
                placeholder="Optional note (e.g. Missing carrier GPS)"
                className={`w-72 max-w-full px-2.5 py-1 rounded border text-[12px] placeholder:text-[#94A3B8] focus:outline-none ${
                  darkMode
                    ? "border-[#23304A] bg-[#0F172A] text-[#F1F5F9] focus:border-[#64748B]"
                    : "border-[#CBD5E1] bg-[#FFFFFF] text-[#0F172A] focus:border-[#132642]"
                }`}
              />

              <button
                type="submit"
                disabled={submittingFeedback || !activeDispute}
                className={`px-3 py-1 rounded text-[12px] font-medium disabled:opacity-50 cursor-pointer ${
                  darkMode
                    ? "bg-[#1E3A5F] text-[#F1F5F9] border border-[#3B82F6]/50 hover:bg-[#274B7A]"
                    : "bg-[#132642] text-[#FFFFFF] hover:bg-[#1E3A5F]"
                }`}
              >
                {submittingFeedback ? "Retaining..." : "Retain via POST /feedback"}
              </button>
            </div>

            {feedbackNotice && (
              <span
                className={`text-[11px] font-mono border px-2 py-0.5 rounded ${
                  darkMode
                    ? "text-[#6EE7B7] bg-[#064E3B]/50 border-[#065F46]"
                    : "text-[#065F46] bg-[#ECFDF5] border-[#A7F3D0]"
                }`}
              >
                {feedbackNotice}
              </span>
            )}
          </form>
        </section>

        {/* Bottom Row: Memory Trace Inspector & Win-Rate Learning Curve */}
        <section className="grid grid-cols-1 lg:grid-cols-12 gap-3.5">
          {/* What Hindsight Remembered */}
          <div
            className={`lg:col-span-7 text-[#E2E8F0] border rounded-md p-3 flex flex-col ${
              darkMode
                ? "bg-[#111A2E] border-[#23304A]"
                : "bg-[#0F172A] border-[#1E293B]"
            }`}
          >
            <div
              className={`flex flex-wrap items-center justify-between gap-2 pb-1.5 mb-2 border-b ${
                darkMode ? "border-[#23304A]" : "border-[#1E293B]"
              }`}
            >
              <div className="flex items-center gap-2">
                <Terminal className="w-3.5 h-3.5 text-[#34D399]" />
                <span className="text-[11px] font-mono font-semibold uppercase tracking-wider text-[#F8FAFC]">
                  WHAT HINDSIGHT REMEMBERED
                </span>
              </div>
              <div className="flex items-center gap-1.5 text-[10.5px] font-mono">
                <span
                  className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded border ${
                    darkMode
                      ? "bg-[#0F172A] text-[#CBD5E1] border-[#23304A]"
                      : "bg-[#1E293B] text-[#CBD5E1] border-[#334155]"
                  }`}
                >
                  <Database className="w-3 h-3 text-[#34D399]" />
                  {audit?.memory_backend === "hindsight"
                    ? "Live Cloud"
                    : "Local SQLite Fallback"}
                </span>
                <span
                  className={`px-1.5 py-0.5 rounded border ${
                    darkMode
                      ? "bg-[#0F172A] text-[#CBD5E1] border-[#23304A]"
                      : "bg-[#1E293B] text-[#CBD5E1] border-[#334155]"
                  }`}
                >
                  {audit?.llm_backend && audit.llm_backend !== "deterministic"
                    ? "Groq"
                    : "Rule Fallback"}
                </span>
              </div>
            </div>

            <div className="space-y-1.5 max-h-36 overflow-y-auto overflow-x-hidden pr-1 dark-scrollbar flex-1">
              {traceLog.length === 0 ? (
                <div className="text-[11.5px] text-[#94A3B8] py-2">
                  No memories looked up or saved yet for this dispute.
                </div>
              ) : (
                traceLog.map((entry, idx) => {
                  const isRetain = entry.op === "retain()";
                  const plainTier = TIER_LABELS[entry.tier] || entry.tier;
                  return (
                    <div
                      key={`${entry.memory_id}-${idx}`}
                      className={`rounded border px-2.5 py-1.5 ${
                        darkMode
                          ? "border-[#23304A] bg-[#0F172A]"
                          : "border-[#1E293B] bg-[#131F35]"
                      }`}
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2 mb-1">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span
                            className={`px-1.5 py-0.5 rounded text-[9.5px] font-mono font-semibold tracking-wide border ${
                              isRetain
                                ? "bg-[#1E3A8A]/70 text-[#93C5FD] border-[#2563EB]/50"
                                : "bg-[#064E3B]/70 text-[#6EE7B7] border-[#059669]/50"
                            }`}
                          >
                            {isRetain ? "SAVED LESSON" : "LOOKED UP"}
                          </span>
                          <span
                            title={`Hindsight tier: ${entry.tier}`}
                            className="px-1.5 py-0.5 rounded bg-[#1E293B] text-[#E2E8F0] border border-[#334155] text-[10px] font-medium"
                          >
                            {plainTier}
                          </span>
                        </div>
                        <div className="flex items-center gap-1.5 font-mono text-[10px]">
                          <span className="text-[#6EE7B7] font-medium">
                            {entry.latency_ms} ms
                          </span>
                          <span
                            className={`px-1.5 py-0.5 rounded border text-[#93C5FD] ${
                              darkMode
                                ? "bg-[#111A2E] border-[#23304A]"
                                : "bg-[#0F172A] border-[#1E293B]"
                            }`}
                          >
                            {entry.memory_id}
                          </span>
                        </div>
                      </div>
                      <p className="text-[11.5px] leading-snug text-[#CBD5E1] whitespace-normal">
                        {entry.summary}
                      </p>
                    </div>
                  );
                })
              )}
            </div>

            <div
              className={`pt-1.5 mt-1.5 border-t text-[10.5px] text-[#94A3B8] ${
                darkMode ? "border-[#23304A]" : "border-[#1E293B]"
              }`}
            >
              Every bank decision you log below is saved here and used on future disputes.
            </div>
          </div>

          {/* Win-Rate Learning Curve */}
          <div
            className={`lg:col-span-5 border rounded-md p-3 flex flex-col justify-between ${surfaceCard}`}
          >
            <div className="flex items-center justify-between gap-2 mb-1.5">
              <div className="flex items-center gap-1.5">
                <TrendingUp className={`w-3.5 h-3.5 ${headingInk}`} />
                <span
                  className={`text-[11px] font-mono font-semibold uppercase tracking-wider ${headingInk}`}
                >
                  Win-Rate Learning Curve
                </span>
              </div>
              <span className={`text-[10.5px] font-mono ${mutedInk}`}>
                BIN 411111 · Visa 10.4
              </span>
            </div>

            <div
              className={`border rounded px-3 py-3 flex-1 flex flex-col justify-center ${innerBox}`}
            >
              <div className="grid grid-cols-3 gap-4 items-end">
                {winCurve.map((pt) => {
                  const isActive =
                    activeDispute?.dispute_number === pt.dispute_number;
                  return (
                    <div
                      key={pt.dispute_number}
                      className="flex flex-col items-center justify-end gap-1.5"
                    >
                      <span
                        className={`text-[11.5px] font-mono font-semibold leading-none ${headingInk}`}
                      >
                        {pt.win_rate}%
                      </span>
                      <div
                        className={`w-full max-w-[64px] rounded-t h-20 flex items-end overflow-hidden border ${
                          darkMode
                            ? "bg-[#111A2E] border-[#23304A]"
                            : "bg-[#F1F5F9] border-[#E2E8F0]"
                        }`}
                      >
                        <div
                          className={`w-full transition-all duration-300 ${
                            isActive
                              ? "bg-[#059669]"
                              : darkMode
                              ? "bg-[#3B82F6]"
                              : "bg-[#132642]"
                          }`}
                          style={{ height: `${Math.min(100, pt.win_rate)}%` }}
                        />
                      </div>
                      <div className="text-center leading-tight space-y-0.5">
                        <div
                          className={`text-[11px] font-mono font-medium ${bodyInk}`}
                        >
                          {pt.label}
                        </div>
                        <div className={`text-[10px] ${mutedInk}`}>
                          {pt.tier}
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          </div>
        </section>

        {/* Issuer Defense Playbook (Hindsight reflect()) */}
        <section className={`border rounded-md p-3 ${surfaceCard}`}>
          <div className="flex flex-wrap items-center justify-between gap-2 pb-2 mb-2 border-b border-[#E2E8F0]/60">
            <div className="flex flex-wrap items-center gap-2">
              <span
                className={`text-[11px] font-mono font-semibold uppercase tracking-wider ${headingInk}`}
              >
                Issuer Defense Playbook · reflect()
              </span>
              {playbook && (
                <span
                  className={`px-2 py-0.5 rounded border text-[10px] font-mono font-semibold ${
                    playbook.reflect_available && playbook.memory_backend === "hindsight"
                      ? darkMode
                        ? "bg-[#064E3B]/60 text-[#6EE7B7] border-[#065F46]"
                        : "bg-[#ECFDF5] text-[#065F46] border-[#A7F3D0]"
                      : darkMode
                      ? "bg-[#451A03]/60 text-[#FCD34D] border-[#78350F]"
                      : "bg-[#FFFBEB] text-[#92400E] border-[#FCD34D]"
                  }`}
                >
                  {playbook.reflect_available && playbook.memory_backend === "hindsight"
                    ? `Hindsight reflect() · Live Cloud (${playbook.latency_ms} ms)`
                    : `sqlite_fallback · reflect() Unavailable (${playbook.latency_ms} ms)`}
                </span>
              )}
            </div>
            <button
              type="button"
              disabled={!activeDispute || loadingPlaybook}
              onClick={() => {
                if (!activeDispute) return;
                void fetchPlaybook(
                  activeDispute.issuer_bin,
                  activeDispute.reason_code,
                  activeDispute.card_network
                );
              }}
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded border text-[11.5px] font-medium cursor-pointer disabled:opacity-50 no-print ${
                darkMode
                  ? "bg-[#1E3A5F] text-[#F1F5F9] border-[#3B82F6]/50 hover:bg-[#274B7A]"
                  : "bg-[#132642] text-[#FFFFFF] border-[#132642] hover:bg-[#1E3A5F]"
              }`}
            >
              <RefreshCw className={`w-3 h-3 ${loadingPlaybook ? "animate-spin" : ""}`} />
              <span>{loadingPlaybook ? "Running reflect()..." : playbook ? "Refresh Playbook" : "Generate Playbook"}</span>
            </button>
          </div>

          {!playbook ? (
            <p className={`text-[12px] ${mutedInk}`}>
              Click <strong>Generate Playbook</strong> to call Hindsight{" "}
              <code className="font-mono text-[11px]">reflect()</code> for{" "}
              {activeDispute
                ? `BIN ${activeDispute.issuer_bin} (${activeDispute.card_network} ${activeDispute.reason_code})`
                : "the active issuer BIN"}
              .
            </p>
          ) : playbook.reflect_available && playbook.playbook ? (
            <div className={`rounded border p-2.5 space-y-2 ${innerBox}`}>
              <p className={`text-[12px] leading-relaxed whitespace-pre-wrap ${bodyInk}`}>
                {playbook.playbook}
              </p>
              {playbook.cited_memory_ids.length > 0 && (
                <div className="flex flex-wrap items-center gap-1.5 pt-1.5 border-t border-[#E2E8F0]/50">
                  <span className={`text-[10px] font-mono uppercase tracking-wider ${mutedInk}`}>
                    Cited Memories:
                  </span>
                  {playbook.cited_memory_ids.map((id) => (
                    <span
                      key={id}
                      className={`px-1.5 py-0.5 rounded border text-[10.5px] font-mono ${
                        darkMode
                          ? "bg-[#111A2E] border-[#23304A] text-[#93C5FD]"
                          : "bg-[#F4F7FA] border-[#CBD5E1] text-[#132642]"
                      }`}
                    >
                      {id}
                    </span>
                  ))}
                </div>
              )}
            </div>
          ) : (
            <div className={`rounded border p-2.5 space-y-2 ${innerBox}`}>
              <div
                className={`text-[11.5px] font-medium ${
                  darkMode ? "text-[#FCD34D]" : "text-[#92400E]"
                }`}
              >
                Live <code className="font-mono">reflect()</code> unavailable:{" "}
                <span className="font-mono text-[11px]">
                  {playbook.error || "Hindsight Cloud unreachable"}
                </span>
              </div>
              {playbook.stored_facts && playbook.stored_facts.length > 0 && (
                <div>
                  <div className={`text-[10px] font-mono uppercase tracking-wider mb-1 ${mutedInk}`}>
                    Stored Local SQLite Facts (raw rows, not reflect() synthesis)
                  </div>
                  <ul className="space-y-1">
                    {playbook.stored_facts.map((fact) => (
                      <li key={fact.id} className={`text-[11.5px] flex items-start gap-2 ${bodyInk}`}>
                        <span
                          className={`px-1 py-0.5 rounded border text-[9.5px] font-mono shrink-0 ${
                            darkMode
                              ? "bg-[#111A2E] border-[#23304A] text-[#93C5FD]"
                              : "bg-[#F4F7FA] border-[#CBD5E1] text-[#132642]"
                          }`}
                        >
                          {fact.id}
                        </span>
                        <span>{fact.text}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )}
        </section>

        {/* Teach New Issuer Rule (Policy Supersession) */}
        <section className={`border rounded-md p-3 no-print ${surfaceCard}`}>
          <div className="flex flex-wrap items-center justify-between gap-2 pb-2 mb-2 border-b border-[#E2E8F0]/60">
            <div className="flex flex-wrap items-center gap-2">
              <span
                className={`text-[11px] font-mono font-semibold uppercase tracking-wider ${headingInk}`}
              >
                Teach New Issuer Rule · Policy Supersession
              </span>
              <span className={`text-[10.5px] font-mono ${mutedInk}`}>
                PII scrubbed before shared bank <code className="font-mono">clawback-issuer-intel</code>
              </span>
            </div>
            <button
              type="button"
              onClick={() =>
                setPolicyInput(
                  `BIN ${activeDispute?.issuer_bin || "411111"} Visa ${activeDispute?.reason_code || "10.4"} now requires carrier GPS coordinates within 25m of shipping address plus signed porch photo timestamp.`
                )
              }
              className={`px-2 py-0.5 rounded border text-[11px] font-medium cursor-pointer ${
                darkMode
                  ? "bg-[#0F172A] border-[#23304A] text-[#CBD5E1] hover:bg-[#1E293B]"
                  : "bg-[#FFFFFF] border-[#CBD5E1] text-[#132642] hover:bg-[#F8FAFC]"
              }`}
            >
              1-Click Sample: Tighten GPS Rule
            </button>
          </div>

          <form onSubmit={handleTeachPolicy} className="flex flex-wrap items-center gap-2 mb-2">
            <input
              type="text"
              value={policyInput}
              onChange={(e) => setPolicyInput(e.target.value)}
              placeholder={`Enter updated rule for BIN ${activeDispute?.issuer_bin || "411111"} (e.g. tighten GPS delivery proof)...`}
              className={`flex-1 min-w-[260px] px-2.5 py-1.5 rounded border text-[12px] placeholder:text-[#94A3B8] focus:outline-none ${
                darkMode
                  ? "border-[#23304A] bg-[#0F172A] text-[#F1F5F9] focus:border-[#64748B]"
                  : "border-[#CBD5E1] bg-[#FFFFFF] text-[#0F172A] focus:border-[#132642]"
              }`}
            />
            <button
              type="submit"
              disabled={teachingPolicy || !policyInput.trim() || !activeDispute}
              className={`px-3 py-1.5 rounded text-[12px] font-medium cursor-pointer disabled:opacity-50 ${
                darkMode
                  ? "bg-[#1E3A5F] text-[#F1F5F9] border border-[#3B82F6]/50 hover:bg-[#274B7A]"
                  : "bg-[#132642] text-[#FFFFFF] hover:bg-[#1E3A5F]"
              }`}
            >
              {teachingPolicy ? "Retaining..." : "Save & Supersede"}
            </button>
            <button
              type="button"
              onClick={() => {
                if (!activeDispute) return;
                void fetchPolicies(activeDispute.issuer_bin, activeDispute.reason_code);
              }}
              className={`px-2 py-1.5 rounded border text-[11px] font-mono cursor-pointer ${
                darkMode
                  ? "border-[#23304A] bg-[#0F172A] text-[#94A3B8] hover:text-[#F1F5F9]"
                  : "border-[#E2E8F0] bg-[#FFFFFF] text-[#475569] hover:text-[#0F172A]"
              }`}
            >
              Refresh
            </button>
          </form>

          {policyNotice && (
            <div className="text-[11px] font-mono text-[#065F46] bg-[#ECFDF5] border border-[#A7F3D0] px-2 py-1 rounded mb-2">
              {policyNotice}
            </div>
          )}

          {(activePolicies.length > 0 || supersededPolicies.length > 0) && (
            <div className="space-y-1.5">
              {activePolicies.map((pol) => (
                <div
                  key={pol.rule_id}
                  className={`rounded border px-2.5 py-1.5 flex flex-wrap items-center justify-between gap-2 ${
                    darkMode
                      ? "bg-[#064E3B]/30 border-[#065F46]"
                      : "bg-[#ECFDF5] border-[#A7F3D0]"
                  }`}
                >
                  <div className="flex items-center gap-2">
                    <span className="px-1.5 py-0.5 rounded bg-[#059669] text-[#FFFFFF] text-[9.5px] font-mono font-semibold">
                      ACTIVE v{pol.version}
                    </span>
                    <span className={`text-[11.5px] font-medium ${bodyInk}`}>{pol.text}</span>
                  </div>
                  <span className={`text-[10px] font-mono ${mutedInk}`}>{pol.document_id}</span>
                </div>
              ))}
              {supersededPolicies.map((pol) => (
                <div
                  key={pol.rule_id}
                  className={`rounded border px-2.5 py-1.5 flex flex-wrap items-center justify-between gap-2 opacity-80 ${innerBox}`}
                >
                  <div className="flex items-center gap-2">
                    <span
                      className={`px-1.5 py-0.5 rounded border text-[9.5px] font-mono font-semibold ${
                        darkMode
                          ? "bg-[#451A03]/60 text-[#FCD34D] border-[#78350F]"
                          : "bg-[#FEF3C7] text-[#92400E] border-[#FDE68A]"
                      }`}
                    >
                      SUPERSEDED v{pol.version}
                    </span>
                    <span className={`text-[11.5px] line-through ${mutedInk}`}>{pol.text}</span>
                  </div>
                  <span className={`text-[10px] font-mono ${mutedInk}`}>
                    replaced by {pol.superseded_by || "newer rule"}
                  </span>
                </div>
              ))}
            </div>
          )}
        </section>

        {/* Side-by-Side Same-Model Comparison (Memory OFF vs. ON) */}
        {compareOpen && (
          <section className={`border rounded-md p-3 no-print ${surfaceCard}`}>
            <div className="flex items-center justify-between gap-2 pb-2 mb-2 border-b border-[#E2E8F0]/60">
              <div className="flex flex-wrap items-center gap-2">
                <span className={`text-[11px] font-mono font-semibold uppercase tracking-wider ${headingInk}`}>
                  Same-Model A/B Comparison · Memory OFF vs. ON
                </span>
                {compareResult && (
                  <span className={`px-1.5 py-0.5 rounded border text-[10px] font-mono ${innerBox} ${mutedInk}`}>
                    model: {compareResult.model} · backend: {compareResult.memory_backend}
                  </span>
                )}
              </div>
              <button
                type="button"
                onClick={() => setCompareOpen(false)}
                className={`p-1 rounded border cursor-pointer ${innerBox} ${mutedInk}`}
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
            {loadingCompare ? (
              <p className={`text-[12px] ${mutedInk}`}>
                Running identical Groq prompt with empty memory vs. recalled memory...
              </p>
            ) : compareResult ? (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                <div className={`rounded border p-2.5 space-y-1.5 ${innerBox}`}>
                  <div className="flex items-center justify-between">
                    <span className={`text-[11px] font-mono font-semibold ${mutedInk}`}>
                      MEMORY OFF (0 memories)
                    </span>
                    <span className={`text-[10.5px] font-mono ${mutedInk}`}>
                      {compareResult.memory_off.latency_ms} ms · {compareResult.memory_off.llm_backend}
                    </span>
                  </div>
                  <div className="text-[12px] font-mono font-semibold">
                    Triage: {compareResult.memory_off.triage_action} · Upload Blocked:{" "}
                    {String(compareResult.memory_off.upload_blocked)} · CE 3.0:{" "}
                    {String(compareResult.memory_off.ce3_qualified)} · Fraud:{" "}
                    {String(compareResult.memory_off.repeat_fraud_flagged)}
                  </div>
                  <p className={`text-[11.5px] ${mutedInk}`}>{compareResult.memory_off.rationale}</p>
                  <div className={`text-[10.5px] font-mono ${mutedInk}`}>
                    Citations: {compareResult.memory_off.cited_memory_ids.length || 0}
                  </div>
                </div>
                <div className={`rounded border p-2.5 space-y-1.5 ${innerBox}`}>
                  <div className="flex items-center justify-between">
                    <span className="text-[11px] font-mono font-semibold text-[#059669]">
                      MEMORY ON ({compareResult.memory_on.memory_count} memories · {compareResult.memory_backend})
                    </span>
                    <span className={`text-[10.5px] font-mono ${mutedInk}`}>
                      {compareResult.memory_on.latency_ms} ms · {compareResult.memory_on.llm_backend}
                    </span>
                  </div>
                  <div className="text-[12px] font-mono font-semibold">
                    Triage: {compareResult.memory_on.triage_action} · Upload Blocked:{" "}
                    {String(compareResult.memory_on.upload_blocked)} · CE 3.0:{" "}
                    {String(compareResult.memory_on.ce3_qualified)} · Fraud:{" "}
                    {String(compareResult.memory_on.repeat_fraud_flagged)}
                  </div>
                  <p className={`text-[11.5px] ${bodyInk}`}>{compareResult.memory_on.rationale}</p>
                  <div className={`text-[10.5px] font-mono ${mutedInk}`}>
                    Valid Citations: {compareResult.memory_on.valid_citations}/{compareResult.memory_on.total_citations} (
                    {compareResult.memory_on.cited_memory_ids.join(", ") || "none"})
                  </div>
                </div>
              </div>
            ) : null}
          </section>
        )}
      </main>

      {/* Custom Dispute Modal */}
      {customModalOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-[#0B1220]/60 p-4 no-print"
          onClick={() => setCustomModalOpen(false)}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-label="Custom Dispute"
            onClick={(e) => e.stopPropagation()}
            className={`w-full max-w-lg rounded-md border overflow-hidden ${
              darkMode
                ? "bg-[#111A2E] border-[#23304A] text-[#F1F5F9]"
                : "bg-[#FFFFFF] border-[#CBD5E1] text-[#0F172A]"
            }`}
          >
            <div
              className={`flex items-center justify-between px-4 py-3 border-b ${
                darkMode ? "border-[#23304A]" : "border-[#E2E8F0]"
              }`}
            >
              <div>
                <h3 className={`text-[14.5px] font-semibold ${headingInk}`}>
                  + Custom Dispute
                </h3>
                <p className={`text-[11.5px] ${mutedInk}`}>
                  Test arbitrary dispute fields live against POST /analyze
                </p>
              </div>
              <button
                type="button"
                onClick={() => setCustomModalOpen(false)}
                aria-label="Close modal"
                className={`p-1 rounded border cursor-pointer ${
                  darkMode
                    ? "border-[#23304A] text-[#94A3B8] hover:text-[#F1F5F9]"
                    : "border-[#E2E8F0] text-[#64748B] hover:text-[#0F172A]"
                }`}
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <form onSubmit={handleCustomSubmit} className="p-4 space-y-3">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className={`block text-[11px] font-mono uppercase tracking-wider mb-1 ${mutedInk}`}>
                    Dispute ID
                  </label>
                  <input
                    type="text"
                    required
                    value={customForm.dispute_id}
                    onChange={(e) =>
                      setCustomForm((f) => ({ ...f, dispute_id: e.target.value }))
                    }
                    className={`w-full px-2.5 py-1.5 rounded border text-[12px] font-mono focus:outline-none ${
                      darkMode
                        ? "bg-[#0F172A] border-[#23304A] text-[#F1F5F9] focus:border-[#64748B]"
                        : "bg-[#F8FAFC] border-[#CBD5E1] text-[#0F172A] focus:border-[#132642]"
                    }`}
                  />
                </div>
                <div>
                  <label className={`block text-[11px] font-mono uppercase tracking-wider mb-1 ${mutedInk}`}>
                    Issuer BIN
                  </label>
                  <input
                    type="text"
                    required
                    value={customForm.issuer_bin}
                    onChange={(e) =>
                      setCustomForm((f) => ({ ...f, issuer_bin: e.target.value }))
                    }
                    className={`w-full px-2.5 py-1.5 rounded border text-[12px] font-mono focus:outline-none ${
                      darkMode
                        ? "bg-[#0F172A] border-[#23304A] text-[#F1F5F9] focus:border-[#64748B]"
                        : "bg-[#F8FAFC] border-[#CBD5E1] text-[#0F172A] focus:border-[#132642]"
                    }`}
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className={`block text-[11px] font-mono uppercase tracking-wider mb-1 ${mutedInk}`}>
                    Reason Code
                  </label>
                  <select
                    value={customForm.reason_code}
                    onChange={(e) =>
                      setCustomForm((f) => ({
                        ...f,
                        reason_code: e.target.value === "4837" ? "4837" : "10.4",
                      }))
                    }
                    className={`w-full px-2.5 py-1.5 rounded border text-[12px] focus:outline-none ${
                      darkMode
                        ? "bg-[#0F172A] border-[#23304A] text-[#F1F5F9] focus:border-[#64748B]"
                        : "bg-[#F8FAFC] border-[#CBD5E1] text-[#0F172A] focus:border-[#132642]"
                    }`}
                  >
                    <option value="10.4">10.4 — Visa Card-Absent Fraud</option>
                    <option value="4837">4837 — Mastercard No Cardholder Auth</option>
                  </select>
                </div>
                <div>
                  <label className={`block text-[11px] font-mono uppercase tracking-wider mb-1 ${mutedInk}`}>
                    Amount ($)
                  </label>
                  <input
                    type="number"
                    min="0"
                    step="0.01"
                    required
                    value={customForm.amount_usd}
                    onChange={(e) =>
                      setCustomForm((f) => ({ ...f, amount_usd: e.target.value }))
                    }
                    className={`w-full px-2.5 py-1.5 rounded border text-[12px] font-mono focus:outline-none ${
                      darkMode
                        ? "bg-[#0F172A] border-[#23304A] text-[#F1F5F9] focus:border-[#64748B]"
                        : "bg-[#F8FAFC] border-[#CBD5E1] text-[#0F172A] focus:border-[#132642]"
                    }`}
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className={`block text-[11px] font-mono uppercase tracking-wider mb-1 ${mutedInk}`}>
                    Device Fingerprint
                  </label>
                  <input
                    type="text"
                    required
                    value={customForm.device_fingerprint}
                    onChange={(e) =>
                      setCustomForm((f) => ({
                        ...f,
                        device_fingerprint: e.target.value,
                      }))
                    }
                    className={`w-full px-2.5 py-1.5 rounded border text-[12px] font-mono focus:outline-none ${
                      darkMode
                        ? "bg-[#0F172A] border-[#23304A] text-[#F1F5F9] focus:border-[#64748B]"
                        : "bg-[#F8FAFC] border-[#CBD5E1] text-[#0F172A] focus:border-[#132642]"
                    }`}
                  />
                </div>
                <div>
                  <label className={`block text-[11px] font-mono uppercase tracking-wider mb-1 ${mutedInk}`}>
                    IP Address
                  </label>
                  <input
                    type="text"
                    required
                    value={customForm.ip_address}
                    onChange={(e) =>
                      setCustomForm((f) => ({ ...f, ip_address: e.target.value }))
                    }
                    className={`w-full px-2.5 py-1.5 rounded border text-[12px] font-mono focus:outline-none ${
                      darkMode
                        ? "bg-[#0F172A] border-[#23304A] text-[#F1F5F9] focus:border-[#64748B]"
                        : "bg-[#F8FAFC] border-[#CBD5E1] text-[#0F172A] focus:border-[#132642]"
                    }`}
                  />
                </div>
              </div>

              <div>
                <label className={`block text-[11px] font-mono uppercase tracking-wider mb-1 ${mutedInk}`}>
                  Tracking ID
                </label>
                <input
                  type="text"
                  value={customForm.carrier_tracking_id}
                  onChange={(e) =>
                    setCustomForm((f) => ({
                      ...f,
                      carrier_tracking_id: e.target.value,
                    }))
                  }
                  className={`w-full px-2.5 py-1.5 rounded border text-[12px] font-mono focus:outline-none ${
                    darkMode
                      ? "bg-[#0F172A] border-[#23304A] text-[#F1F5F9] focus:border-[#64748B]"
                      : "bg-[#F8FAFC] border-[#CBD5E1] text-[#0F172A] focus:border-[#132642]"
                  }`}
                />
              </div>

              <label
                className={`inline-flex items-center gap-2 text-[12px] font-medium cursor-pointer select-none ${bodyInk}`}
              >
                <input
                  type="checkbox"
                  checked={customForm.carrier_gps_attached}
                  onChange={(e) =>
                    setCustomForm((f) => ({
                      ...f,
                      carrier_gps_attached: e.target.checked,
                    }))
                  }
                  className="h-3.5 w-3.5 accent-[#132642] rounded cursor-pointer"
                />
                <span>Carrier GPS Coordinates Attached</span>
              </label>

              <div
                className={`pt-3 border-t flex items-center justify-end gap-2 ${
                  darkMode ? "border-[#23304A]" : "border-[#E2E8F0]"
                }`}
              >
                <button
                  type="button"
                  onClick={() => setCustomModalOpen(false)}
                  className={`px-3 py-1.5 rounded border text-[12px] font-medium cursor-pointer ${
                    darkMode
                      ? "border-[#23304A] bg-[#0F172A] text-[#CBD5E1] hover:bg-[#1E293B]"
                      : "border-[#E2E8F0] bg-[#FFFFFF] text-[#334155] hover:bg-[#F8FAFC]"
                  }`}
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  className={`px-3.5 py-1.5 rounded text-[12px] font-medium cursor-pointer ${
                    darkMode
                      ? "bg-[#1E3A5F] text-[#F1F5F9] border border-[#3B82F6]/50 hover:bg-[#274B7A]"
                      : "bg-[#132642] text-[#FFFFFF] hover:bg-[#1E3A5F]"
                  }`}
                >
                  Run Audit
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Memory Bank Drawer */}
      {memoryDrawerOpen && (
        <div
          className="fixed inset-0 z-50 flex justify-end bg-[#0B1220]/60 no-print"
          onClick={() => setMemoryDrawerOpen(false)}
        >
          <aside
            role="dialog"
            aria-modal="true"
            aria-label="Memory Bank"
            onClick={(e) => e.stopPropagation()}
            className={`w-full max-w-md h-full border-l flex flex-col ${
              darkMode
                ? "bg-[#111A2E] border-[#23304A] text-[#F1F5F9]"
                : "bg-[#FFFFFF] border-[#CBD5E1] text-[#0F172A]"
            }`}
          >
            <div
              className={`px-4 py-3 border-b flex items-center justify-between gap-2 ${
                darkMode ? "border-[#23304A]" : "border-[#E2E8F0]"
              }`}
            >
              <div>
                <div className="flex items-center gap-2">
                  <Database className="w-4 h-4 text-[#059669]" />
                  <h3 className={`text-[14.5px] font-semibold ${headingInk}`}>
                    Memory Bank ({memoryBank?.total_count ?? 0})
                  </h3>
                </div>
                <div className="flex items-center gap-1.5 mt-1">
                  <span
                    className={`px-1.5 py-0.5 rounded border text-[10px] font-mono ${
                      memoryBank?.store_mode === "hindsight_cloud"
                        ? darkMode
                          ? "bg-[#064E3B]/60 text-[#6EE7B7] border-[#065F46]"
                          : "bg-[#ECFDF5] text-[#065F46] border-[#A7F3D0]"
                        : darkMode
                        ? "bg-[#0F172A] text-[#94A3B8] border-[#23304A]"
                        : "bg-[#F8FAFC] text-[#475569] border-[#E2E8F0]"
                    }`}
                  >
                    {memoryBank?.store_mode === "hindsight_cloud"
                      ? "hindsight_cloud"
                      : "sqlite_fallback"}
                  </span>
                </div>
              </div>
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => void fetchMemories()}
                  aria-label="Refresh memories"
                  className={`p-1.5 rounded border cursor-pointer ${
                    darkMode
                      ? "border-[#23304A] text-[#CBD5E1] hover:bg-[#1E293B]"
                      : "border-[#E2E8F0] text-[#475569] hover:bg-[#F8FAFC]"
                  }`}
                >
                  <RefreshCw
                    className={`w-3.5 h-3.5 ${loadingMemories ? "animate-spin" : ""}`}
                  />
                </button>
                <button
                  type="button"
                  onClick={() => setMemoryDrawerOpen(false)}
                  aria-label="Close drawer"
                  className={`p-1.5 rounded border cursor-pointer ${
                    darkMode
                      ? "border-[#23304A] text-[#94A3B8] hover:text-[#F1F5F9]"
                      : "border-[#E2E8F0] text-[#64748B] hover:text-[#0F172A]"
                  }`}
                >
                  <X className="w-4 h-4" />
                </button>
              </div>
            </div>

            <div className="flex-1 overflow-y-auto p-3 space-y-2 dark-scrollbar">
              {!memoryBank || memoryBank.memories.length === 0 ? (
                <div className={`text-[12px] py-6 text-center ${mutedInk}`}>
                  {loadingMemories ? "Loading memories..." : "No persisted memories found."}
                </div>
              ) : (
                memoryBank.memories.map((mem) => {
                  const plainTier = TIER_LABELS[mem.tier] || mem.tier;
                  return (
                    <div
                      key={mem.id}
                      className={`rounded border p-2.5 space-y-1 ${innerBox}`}
                    >
                      <div className="flex flex-wrap items-center justify-between gap-1.5">
                        <span
                          title={`Hindsight tier: ${mem.tier}`}
                          className={`px-1.5 py-0.5 rounded border text-[10px] font-medium ${
                            darkMode
                              ? "bg-[#111A2E] text-[#CBD5E1] border-[#23304A]"
                              : "bg-[#F4F7FA] text-[#132642] border-[#CBD5E1]"
                          }`}
                        >
                          {plainTier}
                        </span>
                        <span className={`text-[10px] font-mono ${mutedInk}`}>
                          BIN {mem.issuer_bin} · {mem.reason_code}
                        </span>
                      </div>
                      <p
                        className={`text-[11.5px] leading-snug whitespace-normal ${
                          darkMode ? "text-[#CBD5E1]" : "text-[#334155]"
                        }`}
                      >
                        {mem.content}
                      </p>
                      <div className="flex flex-wrap items-center justify-between gap-1 pt-0.5 font-mono text-[10px]">
                        <span className={darkMode ? "text-[#93C5FD]" : "text-[#132642]"}>
                          {mem.id}
                        </span>
                        <span className={mutedInk}>
                          {new Date(mem.created_at).toLocaleString()}
                        </span>
                      </div>
                    </div>
                  );
                })
              )}
            </div>
          </aside>
        </div>
      )}

      {/* Live Hindsight Trace Drawer */}
      {traceDrawerOpen && (
        <div
          className="fixed inset-0 z-50 flex justify-end bg-[#0B1220]/60 no-print"
          onClick={() => setTraceDrawerOpen(false)}
        >
          <aside
            role="dialog"
            aria-modal="true"
            aria-label="Live Hindsight Trace"
            onClick={(e) => e.stopPropagation()}
            className={`w-full max-w-lg h-full border-l flex flex-col ${
              darkMode
                ? "bg-[#111A2E] border-[#23304A] text-[#F1F5F9]"
                : "bg-[#FFFFFF] border-[#CBD5E1] text-[#0F172A]"
            }`}
          >
            <div
              className={`px-4 py-3 border-b flex items-center justify-between gap-2 ${
                darkMode ? "border-[#23304A]" : "border-[#E2E8F0]"
              }`}
            >
              <div>
                <div className="flex items-center gap-2">
                  <Terminal className="w-4 h-4 text-[#059669]" />
                  <h3 className={`text-[14.5px] font-semibold ${headingInk}`}>
                    Live Hindsight Trace
                  </h3>
                </div>
                <p className={`text-[10.5px] font-mono mt-0.5 ${mutedInk}`}>
                  Banks: {traceData?.merchant_bank_prefix || "clawback-merchant-"}* ·{" "}
                  {traceData?.shared_bank_id || "clawback-issuer-intel"}
                </p>
              </div>
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => void fetchTrace()}
                  className={`p-1.5 rounded border cursor-pointer ${innerBox}`}
                >
                  <RefreshCw className={`w-3.5 h-3.5 ${loadingTrace ? "animate-spin" : ""}`} />
                </button>
                <button
                  type="button"
                  onClick={() => setTraceDrawerOpen(false)}
                  className={`p-1.5 rounded border cursor-pointer ${innerBox}`}
                >
                  <X className="w-4 h-4" />
                </button>
              </div>
            </div>
            <div className="flex-1 overflow-y-auto p-3 space-y-2 dark-scrollbar">
              {!traceData || traceData.calls.length === 0 ? (
                <div className={`text-[12px] py-6 text-center ${mutedInk}`}>
                  No Hindsight calls recorded yet.
                </div>
              ) : (
                traceData.calls.map((c, idx) => (
                  <div key={`${c.timestamp}-${idx}`} className={`rounded border p-2.5 space-y-1 font-mono text-[11px] ${innerBox}`}>
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-1.5">
                        <span className="font-semibold text-[#059669]">{c.op}</span>
                        <span className={`px-1.5 py-0.5 rounded border text-[9.5px] ${surfaceCard}`}>
                          {c.bank_id}
                        </span>
                      </div>
                      <div className="flex items-center gap-1.5 text-[10px]">
                        <span
                          className={`px-1.5 py-0.5 rounded border ${
                            c.backend === "hindsight"
                              ? "bg-[#ECFDF5] text-[#065F46] border-[#A7F3D0]"
                              : "bg-[#FFFBEB] text-[#92400E] border-[#FCD34D]"
                          }`}
                        >
                          {c.backend}
                        </span>
                        <span className={mutedInk}>{c.latency_ms} ms</span>
                      </div>
                    </div>
                    <div className={`text-[10px] ${mutedInk}`}>
                      IDs: {c.memory_ids.length > 0 ? c.memory_ids.join(", ") : "none"}
                    </div>
                    {c.error && (
                      <div className="text-[10px] text-[#B45309] break-words">
                        {c.error}
                      </div>
                    )}
                  </div>
                ))
              )}
            </div>
          </aside>
        </div>
      )}

      {/* Verify Live Memory (POST /eval/smoke) Modal */}
      {smokeModalOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-[#0B1220]/60 p-4 no-print"
          onClick={() => setSmokeModalOpen(false)}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-label="Verify Live Memory"
            onClick={(e) => e.stopPropagation()}
            className={`w-full max-w-2xl rounded-md border overflow-hidden ${
              darkMode
                ? "bg-[#111A2E] border-[#23304A] text-[#F1F5F9]"
                : "bg-[#FFFFFF] border-[#CBD5E1] text-[#0F172A]"
            }`}
          >
            <div className={`flex items-center justify-between px-4 py-3 border-b ${darkMode ? "border-[#23304A]" : "border-[#E2E8F0]"}`}>
              <div>
                <h3 className={`text-[14.5px] font-semibold ${headingInk}`}>
                  Live Memory Verification · POST /eval/smoke
                </h3>
                <p className={`text-[11px] font-mono ${mutedInk}`}>
                  Rate-limited (5 runs / 60s) · Zero hardcoded metrics
                </p>
              </div>
              <button
                type="button"
                onClick={() => setSmokeModalOpen(false)}
                className={`p-1 rounded border cursor-pointer ${innerBox}`}
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <div className="p-4 space-y-3 max-h-[70vh] overflow-y-auto">
              {loadingSmoke && (
                <div className={`text-[12px] ${mutedInk}`}>Running 4 live disputes against backend...</div>
              )}
              {smokeError && (
                <div className="text-[12px] font-mono text-[#991B1B] bg-[#FEF2F2] border border-[#FECACA] rounded p-2">
                  {smokeError}
                </div>
              )}
              {smokeResult && (
                <>
                  <div className={`rounded border p-2.5 flex flex-wrap items-center justify-between gap-2 font-mono text-[11.5px] ${innerBox}`}>
                    <span>
                      Result: <strong>{smokeResult.passed_count}/{smokeResult.total_cases}</strong> passed ·{" "}
                      {smokeResult.total_latency_ms} ms
                    </span>
                    <span
                      className={`px-2 py-0.5 rounded border text-[10.5px] ${
                        smokeResult.memory_backend === "hindsight"
                          ? "bg-[#ECFDF5] text-[#065F46] border-[#A7F3D0]"
                          : "bg-[#FFFBEB] text-[#92400E] border-[#FCD34D]"
                      }`}
                    >
                      {smokeResult.memory_backend} · {smokeResult.llm_backends.join(", ")}
                    </span>
                  </div>
                  {smokeResult.hindsight_error && (
                    <div className="text-[11px] font-mono text-[#92400E] bg-[#FFFBEB] border border-[#FCD34D] rounded p-2 break-words">
                      Hindsight error: {smokeResult.hindsight_error}
                    </div>
                  )}
                  <div className="space-y-1.5">
                    {smokeResult.cases.map((c) => (
                      <div key={c.case} className={`rounded border p-2 font-mono text-[11px] flex flex-wrap items-center justify-between gap-2 ${innerBox}`}>
                        <div className="flex items-center gap-2">
                          <span
                            className={`px-1.5 py-0.5 rounded text-[9.5px] font-semibold ${
                              c.passed ? "bg-[#059669] text-[#FFFFFF]" : "bg-[#DC2626] text-[#FFFFFF]"
                            }`}
                          >
                            {c.passed ? "PASS" : "FAIL"}
                          </span>
                          <span>{c.case}</span>
                          <span className={mutedInk}>({c.dispute_id})</span>
                        </div>
                        <span className={mutedInk}>
                          {c.memory_backend} · {c.llm_backend} · {c.latency_ms} ms
                        </span>
                      </div>
                    ))}
                  </div>
                </>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
