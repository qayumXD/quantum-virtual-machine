---
title: Pre-Flight checks
group: Use the Workbench
order: 30
summary: How Pre-Flight tests a circuit on simulated chips, what GO, CAUTION and BLOCK mean, how to compare two routers, and how to read the cost table.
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

The verdict compares the worst case's *point value* with the 75% and 70% lines. When its 95% confidence range crosses one of those lines, the card adds **Borderline** and the table shows a **borderline** marker: the data cannot rule out the neighbouring verdict, so add drift draws or turn on Deep 7Q DM Drift before relying on it.

## The coupling map

**Interactive Hardware Coupling Map** draws the chip selected in Studio's **Device Profile** (or `fake_5q_drifting` as a preview when Studio is set to Ideal). Circles are qubits, lines are the links between them, and badges show where your qubits were placed.

Each link's label is its two-qubit error **as the drift-aware router sees it**: the calibrated error $\mu$ plus a safety margin that grows with the time since calibration, $\mu + \kappa\sigma\sqrt{\Delta t}$, where $\sigma$ is how much that link drifts and $\kappa$ is Studio's **Drift Risk κ**. Line colours follow the label: green up to 1.5%, amber from 1.5% to 5%, red above 5%.

**Time since calibration Δt**, under the map, is the same setting as Studio's **Calibration Age**. Drag it to watch the chip age. On `fake_5q_drifting` with κ = 2, link P0–P1 reads **1.85%** right after calibration, **9.95%** after one hour and **21.69%** after six, while its well-behaved neighbours only reach 1.78%. These are the same figures as the table in [Routing and SWAPs](/docs/400_Transpilation_and_Routing).

Dashed links can develop a *TLS defect* (see [Noise and hardware profiles](/docs/600_Noise_and_Hardware_Profiles)). Their **spike** figure is the chance the defect has appeared by now, $p \cdot \min(1, \Delta t)$: on P0–P1 it is 0% right after calibration and **10%** from one hour on. Hover over a link, or Tab to it, for its calibrated error and the size of a spike. Pre-Flight uses the same Δt, so re-run it after moving the slider.

**Click a link to break it on purpose.** This injects a *TLS fault*, a sudden defect that real chips occasionally develop, using the error rate set in Studio's **Fault 2Q Error %** (14% by default). Re-run Pre-Flight to see whether routing can avoid it; the affected chip is marked **FAULT** in the table. Click the link again to clear it.

## Tables and panels

**Multi-Topology Drift Tail Comparison** has one row per chip:

| Column | Meaning |
| --- | --- |
| **CX (Hop → Risk)** | Two-qubit gates after routing with SABRE → with Risk-FSABRE. |
| **Hop p5 Tail** | Worst-case fidelity with SABRE routing. |
| **Risk p5 Tail** | Worst-case fidelity with Risk-FSABRE, the gain over SABRE in brackets, and its 95% confidence range. |
| **Verification** | **DM** means the fidelity was checked with an exact density-matrix simulation; **cal-ESP** means drift draws used a fast estimate calibrated against that exact check; **ESP** means the fast estimate only. |
| **Verdict** | GO, CAUTION or BLOCK for that chip, with **Best** on the winner, **Tie** on chips that are statistically level with it, and **borderline** when the confidence range crosses a verdict line. |

**ZNE Help-vs-Harm & Neyman Shot Budget** answers *should I use zero-noise extrapolation?* ZNE removes some of the noise bias but makes results jumpier, so it only pays off with enough shots. The panel compares the expected error with and without ZNE at your shot count, shows the **break-even** shot count above which ZNE wins, and how to split shots across noise levels (*Neyman* allocation) to waste as few as possible.

Under that panel, the **Shot budget** slider (50 to 100,000 shots, on a log scale) redraws the expected error with and without ZNE at any shot count, without running the check again:

- The two curves cross at the **break-even** shot count. The shaded band shows where the crossing moves if the bias ZNE leaves behind is 25% smaller or larger.
- Dotted lines show the error each approach is left with even with unlimited shots: plain shots never get below their bias, ZNE gets close to its much smaller leftover bias.
- The line under the chart prices one run at that budget on the vendor picked in Studio, with and without ZNE. ZNE costs more even for the same total shots, because it runs every circuit once per noise level and the folded circuits have more gates.
- **Use in Studio** copies the shot count into Studio. Re-run Pre-Flight to update the verdict and the cost table.

At the shot count the check used, the slider's errors match the panel above it and its plain price matches the **Single Run** column of the cost table.

**Cloud QPU Cost-Savings Gatekeeper** prices one run on six cloud QPUs:

| Column | Meaning |
| --- | --- |
| **Cloud QPU & Topology** | Vendor, device and whether it is a planar superconducting chip (needs SWAP routing) or an all-to-all trapped-ion machine (any qubit can talk to any other). |
| **Single Run & Basis** | Price of one run. **Exact Formula** means the vendor publishes an exact per-task / per-shot formula; **Est. Runtime** means the vendor bills by time, so QVM shows an estimated range. |
| **ZNE / Neyman Delta** | Money saved by Neyman shot allocation when ZNE is used. |
| **Est. Offload** | Money saved by debugging locally instead of on the QPU, for the number of runs set in **VQA/Debug Evals** (1 by default, so 0 saved). |

The **Catalog verified** date above the table says when the price list was last checked.

## Compare two routers

The table above summarises every chip. **Router A/B Compare** zooms in on one chip and answers a sharper question: *how much does the choice of router matter here?*

1. Put a circuit in the editor, for example the QAOA preset below.
2. In Pre-Flight mode, pick a **Chip**, a **Router A** and a **Router B** (SABRE and Risk-FSABRE by default), and how many **Drift draws** to use (200 by default).
3. Press **Compare**.

```qasm device=fake_5q_drifting engine=density_matrix
OPENQASM 3.0;
include "stdgates.inc";
qubit[4] q;
bit[4] c;

// 4-Qubit Ring MaxCut QAOA (p=1, γ=pi/4, β=pi/4)
h q[0]; h q[1]; h q[2]; h q[3];

cx q[0], q[1]; rz(pi/4) q[1]; cx q[0], q[1];
cx q[1], q[2]; rz(pi/4) q[2]; cx q[1], q[2];
cx q[2], q[3]; rz(pi/4) q[3]; cx q[2], q[3];
cx q[3], q[0]; rz(pi/4) q[0]; cx q[3], q[0];

rx(pi/4) q[0]; rx(pi/4) q[1]; rx(pi/4) q[2]; rx(pi/4) q[3];
```

Both routed circuits are scored on the **same** randomly drifted calibrations, one draw at a time. Comparing them draw by draw (a *paired comparison*) cancels most of the luck of the draw, so even small differences show up clearly.

The result has three parts:

- **The verdict.** The first line compares the **worst case** (p5 fidelity), because that is what Pre-Flight's GO / CAUTION / BLOCK verdict is about. It only names a winner when the 95% confidence range of the difference stays on one side of zero; otherwise it says **no clear difference**. The second line reports the **typical draw**: how many draws each router won and the average gap.
- **The dot chart.** One dot per drift draw, placed by how much higher router B's fidelity was than router A's on that draw. Dots right of the zero line favour B.
- **Two columns**, one per router: SWAPs inserted, CX gates, depth, ESP, exact fidelity where it can be computed, worst-case and typical fidelity, price per run, and the routed circuit with its SWAPs in amber.

For the QAOA circuit on `fake_5q_drifting` with 200 draws, the verdict reads **"Worst case: Risk-FSABRE is better by 13.7 points"**, yet SABRE wins **181 of the 200** individual draws. Both are true. SABRE sends two CX gates through link P0–P1, which on this chip has roughly a 1-in-10 chance of a defect spike to about 14% error. On most draws that link is fine and SABRE's shorter circuit is very slightly better; on the bad draws it fails hard. Risk-FSABRE spends one extra SWAP to avoid P0–P1 entirely: a small, steady cost that buys protection against the bad days. That trade-off is exactly what "drift-aware" means.

> [!NOTE]
> On most superconducting vendors the price per run is the same for both routers, because they bill per task and per shot, not per gate. Routing changes the quality of what you get for your money, not the bill. The panel says so when the prices match.

Use more draws when the verdict says *no clear difference* and the gap looks large: the worst case rests on only about 1 in 20 draws, so 50 draws gives a rough answer and 400 a precise one.

## Limits on the shared server

To keep the hosted demo usable for everyone:

- **Deep 7Q DM Drift** runs at most 30 exact drift draws.
- One Pre-Flight check or router comparison runs at a time per server. If someone else's is running you will see *Another Pre-Flight check is still running*; retry after a few seconds.
- A check that runs longer than the server's time budget (3 minutes by default) is stopped with a message suggesting you turn off Deep 7Q DM Drift or use fewer draws.

None of these limits apply to the numbers themselves: a check either finishes with full results or stops and says why.
