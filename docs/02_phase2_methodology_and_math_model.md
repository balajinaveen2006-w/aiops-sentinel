# Phase 2: Existing System, Research Gap, Proposed Methodology & Mathematical Model

## 2.1 Existing System & Limitations
1. **Static Threshold & Regex Monitors:** Trigger alerts whenever error counts exceed fixed thresholds, causing alert floods during cascading outages and missing low-frequency critical failures.
2. **Single-LLM Raw Log Prompts:** Feeding unparsed raw logs to an LLM causes token bloat, inconsistent JSON outputs, and unverified remediation commands.
3. **Lack of Safe Governance:** Automated remediation scripts risk executing destructive shell commands without human review or post-action verification.

## 2.2 Explicit Research Gap
Current AIOps systems rarely combine (a) zero-RAG deterministic structural log parsing, (b) hybrid statistical + Isolation Forest anomaly scoring, (c) multi-factor mathematical root-cause & priority ranking grounded in temporal precedence, (d) stateful 7-agent cross-validation (LangGraph), and (e) strict allowlisted human-approved remediation in a single lightweight Django/FastAPI platform.

## 2.3 Proposed System & Mathematical Model (WTC-IPRCR)

### A. Incident Prioritization Model
For an incident window $I$, AIOps Sentinel computes a bounded priority score $P(I) \in [0, 100]$:

$$P(I) = 100 \times \left( w_f F_{\text{norm}} + w_s S_{\text{norm}} + w_r R_{\text{norm}} + w_n N_{\text{norm}} + w_t T_{\text{decay}} + w_h (1 - H_{\text{success}}) \right)$$

Where:
- $F_{\text{norm}} = \min\left(1, \frac{\ln(1 + f)}{\ln(1 + 50)}\right)$: log-scaled failure frequency.
- $S_{\text{norm}} = 0.70 \cdot \max(s_i) + 0.30 \cdot \bar{s}$: peak-weighted severity score ($\text{DEBUG}=0.05, \text{INFO}=0.10, \text{WARNING}=0.40, \text{ERROR}=0.78, \text{CRITICAL}=1.00$).
- $R_{\text{norm}}$: recurrence across anomalous windows.
- $N_{\text{norm}} = \min(1, |S_{\text{affected}}| / |S_{\text{total}}|)$: cross-service blast radius.
- $T_{\text{decay}} = e^{-0.03 \cdot \Delta t_{\text{age}}}$: temporal recency decay.
- $H_{\text{success}}$: historical resolution success rate for the application.
- Weights: $w_f=0.22, w_s=0.25, w_r=0.14, w_n=0.18, w_t=0.12, w_h=0.09$ ($\sum w = 1.0$).

### B. Root-Cause Candidate Confidence Ranking
For each distinct `(template_id, service_name)` candidate $e_k$:

$$C(e_k \mid I) = \alpha \cdot \text{Precedence}(e_k) + \beta \cdot \text{SeverityShare}(e_k) + \gamma \cdot \text{FanOut}(e_k) + \delta \cdot \text{HistMatch}(e_k)$$

Where $\alpha=0.34, \beta=0.26, \gamma=0.24, \delta=0.16$.
- **Temporal Precedence:** $\text{Precedence}(e_k) = 1 - \frac{t_{\text{first}}(e_k) - t_{\min}}{t_{\max} - t_{\min}}$ rewards upstream faults that appear *before* downstream cascading errors.
- **Downstream Fan-Out:** Fraction of other distinct services failing within 120 seconds *after* $t_{\text{first}}(e_k)$.

### C. Algorithmic Complexity
- **Log Parsing:** $\mathcal{O}(L)$ for $L$ log lines via compiled regex + SHA-1 template hashing.
- **Hybrid Anomaly Detection:** $\mathcal{O}(W \log W)$ for $W$ time windows via Isolation Forest (`n_estimators=100`).
- **WTC-IPRCR Ranking:** $\mathcal{O}(L \log L + K \log K)$ where $K$ is the number of unique failing templates ($K \ll L$).
