"""Unit & benchmark tests for core_engine (Parser, Anomaly Detector, WTC-IPRCR, Safe Remediation, LangGraph)."""

from pathlib import Path

from core_engine.anomaly_detector import detect_anomalies
from core_engine.evaluator import LabeledScenario, evaluate_scenarios
from core_engine.log_parser import parse_log_batch, parse_log_line
from core_engine.multi_agent_graph import run_multi_agent_pipeline
from core_engine.prioritization_rca import compute_incident_priority, rank_root_causes
from core_engine.safe_remediation import execute_safe_remediation, is_action_allowed


def test_log_parser_text_and_json():
    evt = parse_log_line("2026-12-03T09:02:08Z ERROR [db-proxy] Connection failed to 10.0.4.12:5432 for req_1044")
    assert evt is not None
    assert evt.level == "ERROR"
    assert evt.service_name == "db-proxy"
    assert "<IP>" in evt.template
    assert "<ID>" in evt.template

    json_evt = parse_log_line('{"timestamp":"2026-12-03T09:05:00Z","level":"CRIT","service":"auth","message":"Token expired"}')
    assert json_evt is not None
    assert json_evt.level == "CRITICAL"
    assert json_evt.service_name == "auth"


def test_anomaly_detection_and_wtc_iprcr_ranking():
    sample_file = Path(__file__).resolve().parent.parent / "sample_data" / "ecommerce_checkout_outage.log"
    events = parse_log_batch(sample_file.read_text(encoding="utf-8").splitlines())
    det = detect_anomalies(events)
    assert det["summary"]["anomalous_windows"] >= 1

    prio = compute_incident_priority(events, recurrence_count=2, total_monitored_services=3)
    assert prio.priority_score >= 60.0
    assert prio.severity_label in {"HIGH", "CRITICAL"}

    cands = rank_root_causes(events, top_k=3)
    assert len(cands) >= 1
    assert cands[0].service_name == "db-proxy"  # Upstream root cause outranks downstream api-gateway


def test_safe_remediation_blocks_dangerous_actions():
    allowed_bad, _ = is_action_allowed("DROP_DATABASE", "drop table users;")
    assert allowed_bad is False

    allowed_good, _ = is_action_allowed("RECYCLE_DB_CONN_POOL")
    assert allowed_good is True

    res = execute_safe_remediation("RECYCLE_DB_CONN_POOL", "ecommerce-checkout-api", "sentinel_admin")
    assert res["success"] is True
    assert res["verified"] is True


def test_langgraph_7_agent_pipeline():
    sample_file = Path(__file__).resolve().parent.parent / "sample_data" / "payment_gateway_latency.log"
    events = parse_log_batch(sample_file.read_text(encoding="utf-8").splitlines())
    state = run_multi_agent_pipeline("payment-settlement-worker", events)
    assert state["incident_detected"] is True
    assert len(state["agent_traces"]) == 7
    assert state["validation_passed"] is True
    assert len(state["recommendations"]) >= 1


def test_evaluation_benchmark():
    base_dir = Path(__file__).resolve().parent.parent / "sample_data"
    scenarios = [
        LabeledScenario(
            name="Healthy Baseline",
            log_lines=[
                "2026-12-03T08:00:01Z INFO [api-gateway] Request req_1 status=200",
                "2026-12-03T08:01:01Z INFO [api-gateway] Request req_2 status=200",
                "2026-12-03T08:02:01Z INFO [api-gateway] Request req_3 status=200",
                "2026-12-03T08:03:01Z INFO [api-gateway] Request req_4 status=200",
            ],
            expected_incident=False,
            ground_truth_root_template_substring="",
        ),
        LabeledScenario(
            name="Checkout DB Pool Exhaustion",
            log_lines=(base_dir / "ecommerce_checkout_outage.log").read_text(encoding="utf-8").splitlines(),
            expected_incident=True,
            ground_truth_root_template_substring="connection pool",
        ),
        LabeledScenario(
            name="Auth Brute Force",
            log_lines=(base_dir / "auth_service_bruteforce.log").read_text(encoding="utf-8").splitlines(),
            expected_incident=True,
            ground_truth_root_template_substring="invalid credentials",
        ),
        LabeledScenario(
            name="Payment Gateway Timeout",
            log_lines=(base_dir / "payment_gateway_latency.log").read_text(encoding="utf-8").splitlines(),
            expected_incident=True,
            ground_truth_root_template_substring="latency elevated",
        ),
    ]
    report = evaluate_scenarios(scenarios)
    assert report["hybrid_detector"]["f1_score"] >= 0.8
    assert report["rca_ranking"]["wtc_iprcr_top3_acc"] >= 0.66
