---
title: Pre-Flight checks
group: Use the Workbench
order: 30
summary: How Pre-Flight tests a circuit on simulated chips, what GO, CAUTION and BLOCK mean, and how to read the cost table.
---
# Pre-Flight checks

Running on a real quantum computer costs money and queue time, and a circuit that works perfectly in an ideal simulator can fall apart on hardware. **Pre-Flight** tests your circuit on several simulated chips first and tells you, in one verdict, whether it is worth sending.

## Running a check

- From **Studio**, click **Pre-Flight & Cost Check** under the editor. QVM switches to the **Pre-Flight & QPU Cost** mode and starts.
- In Pre-Flight mode, use **Run Pre-Flight Check** (or **Re-run Pre-Flight**) in the verdict card.

A progress line shows the elapsed time, and **Cancel** stops the check, both in your browser and on the server. Small circuits finish in about a second on a laptop; the shared hosted demo is slower.

```qasm
OPENQASM 3.0;
qubit[5] q;
bit[5] c;

// 5-qubit GHZ state: a good first Pre-Flight test
h q[0];
cx q[0], q[1];
cx q[1], q[2];
cx q[2], q[3];
cx q[3], q[4];
```

## What Pre-Flight does

![Pre-Flight pipeline: route the circuit on every chip two ways, verify fidelity exactly, replay calibration drift, take the worst-case tail and give a verdict.](diagram:preflight-pipeline)

1. **Pick candidate chips.** Every built-in chip with enough qubits: `fake_5q`, `fake_5q_drifting`, `fake_4q_ring` and `fake_7q_hetero`. Circuits with more than seven qubits also get a larger chip that is checked with the fast estimate only.
2. **Route two ways.** Once with plain SABRE, which only minimises the number of SWAPs, and once with drift-aware **Risk-FSABRE**, which also steers away from unreliable links.
3. **Check fidelity exactly.** For chips with up to seven qubits, an exact density-matrix simulation measures how close the noisy result is to the ideal one.
4. **Replay calibration drift.** A chip's error rates change between calibrations. Pre-Flight draws 25 random "what the chip might look like by the time your job runs" versions (30 exact ones with **Deep 7Q DM Drift**) and measures fidelity on each.
5. **Take the worst case.** It reports the **p5 fidelity**: in 95% of the drifted versions, fidelity was at least this high. A 95% confidence range shows how precise that number is.

## The verdict card

The coloured card at the top summarises the best chip:

| Verdict | Worst-case fidelity (p5) | What to do |
| --- | --- | --- |
| **GO · QPU Ready** | 75% or more | The circuit is likely to give useful results on hardware like this. |
| **CAUTION · Marginal** | 70% to 75% | Results will be noisy. Consider mitigation, fewer gates or a better chip. |
| **BLOCK · Debug Locally** | below 70% | Do not pay for hardware yet. Simplify the circuit or fix the routing first. |

The line underneath says whether to use error mitigation and what one run would cost on the vendor picked in Studio. **Apply Recommended Config** copies the best chip, Risk-FSABRE routing and the mitigation advice back into Studio and re-runs there.

When two chips' confidence ranges overlap, the difference between them is within measurement noise. The card and the table say **tie** instead of pretending one chip is clearly better.

## The coupling map

**Interactive Hardware Coupling Map** draws the chip selected in Studio's **Device Profile** (or `fake_5q_drifting` as a preview when Studio is set to Ideal). Circles are qubits, lines are the links between them, and badges show where your qubits were placed.

Line colours show each link's two-qubit error rate: green up to 1.5%, amber from 1.5% to 5%, red above 5%.

**Click a link to break it on purpose.** This injects a *TLS fault*, a sudden defect that real chips occasionally develop, using the error rate set in Studio's **Fault 2Q Error %** (14% by default). Re-run Pre-Flight to see whether routing can avoid it; the affected chip is marked **FAULT** in the table. Click the link again to clear it.

## Tables and panels

**Multi-Topology Drift Tail Comparison** has one row per chip:

| Column | Meaning |
| --- | --- |
| **CX (Hop → Risk)** | Two-qubit gates after routing with SABRE → with Risk-FSABRE. |
| **Hop p5 Tail** | Worst-case fidelity with SABRE routing. |
| **Risk p5 Tail** | Worst-case fidelity with Risk-FSABRE, the gain over SABRE in brackets, and its 95% confidence range. |
| **Verification** | **DM** means the fidelity was checked with an exact density-matrix simulation; **cal-ESP** means drift draws used a fast estimate calibrated against that exact check; **ESP** means the fast estimate only. |
| **Verdict** | GO, CAUTION or BLOCK for that chip, with **Best** on the winner and **Tie** on chips that are statistically level with it. |

**ZNE Help-vs-Harm & Neyman Shot Budget** answers *should I use zero-noise extrapolation?* ZNE removes some of the noise bias but makes results jumpier, so it only pays off with enough shots. The panel compares the expected error with and without ZNE at your shot count, shows the **break-even** shot count above which ZNE wins, and how to split shots across noise levels (*Neyman* allocation) to waste as few as possible.

**Cloud QPU Cost-Savings Gatekeeper** prices one run on six cloud QPUs:

| Column | Meaning |
| --- | --- |
| **Cloud QPU & Topology** | Vendor, device and whether it is a planar superconducting chip (needs SWAP routing) or an all-to-all trapped-ion machine (any qubit can talk to any other). |
| **Single Run & Basis** | Price of one run. **Exact Formula** means the vendor publishes an exact per-task / per-shot formula; **Est. Runtime** means the vendor bills by time, so QVM shows an estimated range. |
| **ZNE / Neyman Delta** | Money saved by Neyman shot allocation when ZNE is used. |
| **Est. Offload** | Money saved by debugging locally instead of on the QPU, for the number of runs set in **VQA/Debug Evals** (1 by default, so 0 saved). |

The **Catalog verified** date above the table says when the price list was last checked.

## Limits on the shared server

To keep the hosted demo usable for everyone:

- **Deep 7Q DM Drift** runs at most 30 exact drift draws.
- One Pre-Flight check runs at a time per server. If someone else's is running you will see *Another Pre-Flight check is still running*; retry after a few seconds.
- A check that runs longer than the server's time budget (3 minutes by default) is stopped with a message suggesting you turn off Deep 7Q DM Drift.

None of these limits apply to the numbers themselves: a check either finishes with full results or stops and says why.
