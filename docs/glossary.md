# QVM Technical Glossary

Living glossary maintained under Teaching Mode in [AGENTS.md](../AGENTS.md). **Rules:** update existing entries in place; never duplicate terms; tag every entry under either **Quantum / Numerical** or **Software Engineering / Security**.

---

## Quantum / Numerical

### 1. Calibration Drift & Two-Level System (TLS) Spikes
- **Domain:** Quantum / Numerical
- **Plain-English Definition:** Slow hardware error-rate wandering over time (`σ√Δt`) combined with sudden localized jumps in two-qubit gate error on specific links caused by atomic-scale defects (TLS). The drift-aware router plans against the pessimistic value `μ + κσ√Δt`, and a TLS link has spiked with chance `p·min(1, Δt)`; the Pre-Flight drift scrubber draws both on the coupling map.
- **Where in QVM:** `src/qvm/noise.py` (`DeviceBackend`, `sample_drifted_noise_model`), `src/qvm/architecture.py` (`effective_edge_error`), `src/qvm/preflight.py`, `web/js/topology-svg.js` (`effectiveEdgeError`, `tlsSpikeChance`), `api/app.py` (`/api/devices`: `edge_error_stds`, `tls_profiles`)
- **Related Terms:** Qubit Routing (`SABRE` & `Risk-FSABRE`), Estimated Success Probability (ESP)
- **Reference:** [IBM Quantum Noise & Calibration Overview](https://quantum.cloud.ibm.com/docs/guides/build-noise-models)

### 2. Density Matrix & Kraus Operators
- **Domain:** Quantum / Numerical
- **Plain-English Definition:** Representing a noisy quantum state as an $N \times N$ statistical mixture matrix ($\rho$) rather than a single pure vector ($|\psi\rangle$), and evolving it through noisy gates using trace-preserving Kraus sum matrices ($\sum_k E_k^\dagger E_k = I$).
- **Where in QVM:** `src/qvm/simulator.py` (`DensityMatrixSimulator`), `src/qvm/noise.py` (`NoiseChannel.superoperator`)
- **Related Terms:** Statevector Simulation, Unitary Gate Folding
- **Reference:** [Qiskit Aer Noise Models & Kraus Channels](https://qiskit.github.io/qiskit-aer/tutorials/3_building_noise_models.html)

### 3. Matrix Product State (MPS)
- **Domain:** Quantum / Numerical
- **Plain-English Definition:** Factorizing a huge $2^N$-amplitude statevector into a 1D chain of small per-qubit tensors compressed by Singular Value Decomposition (SVD) up to a maximum bond dimension, scaling well for low-entanglement circuits.
- **Where in QVM:** `src/qvm/mps_simulator.py` (`MPSSimulator`)
- **Related Terms:** Statevector Simulation
- **Reference:** [Qiskit Aer Matrix Product State Method](https://qiskit.github.io/qiskit-aer/tutorials/7_matrix_product_state_method.html)

### 4. OLS Variance Amplification & Estimated Success Probability (ESP)
- **Domain:** Quantum / Numerical
- **Plain-English Definition:** ESP estimates circuit reliability by multiplying gate/readout survival probabilities under a noise model (ideal, noiseless runs report no ESP: the UI shows "N/A · ideal"); OLS variance amplification ($\Gamma = \sum w_j^2$) measures how much extrapolation magnifies finite-shot noise variance at zero noise, revealing when ZNE helps versus harms accuracy.
- **Where in QVM:** `src/qvm/mitigation.py` (`ols_extrapolation_weights`, `variance_amplification`, `neyman_shot_allocation`), `src/qvm/preflight.py` (`estimate_esp`, `evaluate_zne_help_vs_harm`)
- **Related Terms:** Zero-Noise Extrapolation (ZNE), Calibration Drift
- **Reference:** [Mitiq Zero-Noise Extrapolation Guide](https://mitiq.readthedocs.io/en/stable/guide/zne.html)

### 5. Qubit Routing (`SABRE` & `Risk-FSABRE`)
- **Domain:** Quantum / Numerical
- **Plain-English Definition:** Mapping logical circuit qubits onto limited physical hardware couplings and inserting SWAP gates cleanly; `Risk-FSABRE` routes using risk-adjusted edge error rates ($\mu + \kappa\sigma\sqrt{\Delta t}$) rather than hop count alone. A route is scored by summing $-\ln(1-\varepsilon)$ over its two-qubit gates, with each SWAP counted as three CX.
- **Where in QVM:** `src/qvm/transpiler.py` (`Transpiler`), `src/qvm/architecture.py` (`TargetArchitecture.effective_edge_error`), `web/docs-content/400_Transpilation_and_Routing.md`
- **Related Terms:** Intermediate Representation (IR), Calibration Drift & TLS Spikes
- **Reference:** [Li et al., *Tackling the Qubit Mapping Problem for NISQ-Era Quantum Devices* (SABRE, ASPLOS 2019)](https://arxiv.org/abs/1809.02573)

### 6. Readout Error Mitigation (REM / Confusion-Matrix Inversion)
- **Domain:** Quantum / Numerical
- **Plain-English Definition:** Modeling classical measurement bit-flip errors (`P(0|1)`, `P(1|0)`) as a stochastic confusion matrix per qubit and multiplying outcome probabilities by its inverse before computing expectations.
- **Where in QVM:** `src/qvm/mitigation.py` (`ReadoutMitigator`), `src/qvm/noise.py` (`NoiseModel`)
- **Related Terms:** Zero-Noise Extrapolation (ZNE), Density Matrix & Kraus Operators
- **Reference:** [Qiskit Measurement Error Mitigation Textbook](https://github.com/Qiskit/textbook/blob/main/notebooks/quantum-hardware-pulses/measurement-error-mitigation.ipynb)

### 7. Statevector Simulation
- **Domain:** Quantum / Numerical
- **Plain-English Definition:** Simulating an ideal pure $N$-qubit circuit by tracking all $2^N$ complex probability amplitudes explicitly in memory.
- **Where in QVM:** `src/qvm/simulator.py` (`Simulator`)
- **Related Terms:** Matrix Product State (MPS), Density Matrix & Kraus Operators
- **Reference:** [IBM Quantum Computing Basics — Single & Multi-Qubit States](https://quantum.cloud.ibm.com/learning/en/courses/basics-of-quantum-information)

### 8. Zero-Noise Extrapolation (ZNE) & Unitary Gate Folding
- **Domain:** Quantum / Numerical
- **Plain-English Definition:** Intentionally amplifying circuit noise by inserting redundant inverse-gate pairs ($U \to U U^\dagger U$) at multiple scale factors and fitting a curve back to the zero-noise intercept ($\lambda = 0$). `ZNEResult.fit_model` / `fit_params` return the fitted curve itself, so the Workbench chart draws the model that produced the estimate rather than straight lines between the points.
- **Where in QVM:** `src/qvm/mitigation.py` (`fold_circuit_local`, `fold_circuit_global`, `apply_zne`, `ZNEResult.fit_params`), `web/js/charts-svg.js` (`renderZneCurveSvg`, `zneModelValue`)
- **Related Terms:** OLS Variance Amplification, Readout Error Mitigation (REM)
- **Reference:** [Giurgica-Tiron et al., *Digital Zero Noise Extrapolation for Quantum Error Mitigation* (IEEE QCE 2020)](https://arxiv.org/abs/2005.10921)

### 9. MPS Mixed-Canonical Form & Autoregressive Sampling
- **Domain:** Quantum / Numerical
- **Plain-English Definition:** Factorizing an MPS chain via QR sweeps so all tensors left of site $q$ are left-isometric and all tensors right of site $q$ are right-isometric, making local measurement norms exact and enabling $O(N \chi^2)$ per-shot sampling without building a $2^N$ statevector.
- **Where in QVM:** `src/qvm/mps_simulator.py` (`_canonicalize_to`, `_measure_qubit`, `_sample_right_canonical_once`)
- **Related Terms:** Matrix Product State (MPS), Statevector Simulation
- **Reference:** [Schollwöck, *The density-matrix renormalization group in the age of matrix product states* (Annals of Physics 2011)](https://arxiv.org/abs/1008.3477)

### 10. Cloud QPU Billing Models (Task+Shot, HQC, AQT, Runtime Seconds)
- **Domain:** Quantum / Numerical
- **Plain-English Definition:** Distinct vendor pricing units for cloud quantum hardware: AWS Braket bills per-task + per-shot (with Program Sets batching), Azure Quantinuum bills Hardware Quantum Credits (`HQC`) weighted by 1Q/2Q/SPAM ops, Azure IonQ bills gate-shots (`AQT`) with floors, and IBM Quantum bills active QPU execution seconds.
- **Where in QVM:** `src/qvm/cost.py`, `src/qvm/pricing_catalog.json`, `web/js/shot-slider.js` (`estimateRunCost`, a browser port checked against `cost.py` for every vendor)
- **Related Terms:** OLS Variance Amplification & ESP, Qubit Routing (`SABRE` & `Risk-FSABRE`)
- **Reference:** [AWS Braket Pricing](https://aws.amazon.com/braket/pricing/)

### 11. Logical-Register Marginalization (Physical → Logical Probabilities & Counts)
- **Domain:** Quantum / Numerical
- **Plain-English Definition:** After routing, a circuit's qubits live on arbitrary device qubits (e.g. logical `q1` on physical `P2`) and extra device qubits are idle. Marginalizing sums the $2^{N_{phys}}$ physical probabilities—and projects unmeasured physical bitstring counts—onto the $2^{N_{log}}$ logical outcomes using the final layout (logical → physical), tracing out unused qubits so a routed Bell State still reads 50% |00⟩ / 50% |11⟩.
- **Where in QVM:** `api/app.py` (`_marginalize_to_logical`, `_marginalize_counts_to_logical`, `RunResponse.logical_probabilities`, `RunResponse.logical_counts`), `web/js/charts-svg.js` (Logical / Physical register toggle), `src/qvm/transpiler.py` (`last_final_layout`)
- **Related Terms:** Qubit Routing (`SABRE` & `Risk-FSABRE`), Statevector Simulation, Density Matrix & Kraus Operators
- **Reference:** [Nielsen & Chuang, Quantum Computation and Quantum Information, §2.4.3 (Reduced density operator / partial trace)](https://doi.org/10.1017/CBO9780511976667)

### 12. Bootstrap Confidence Interval (Non-Parametric Resampling)
- **Domain:** Quantum / Numerical
- **Plain-English Definition:** Repeatedly resampling a finite set of Monte Carlo drift fidelity draws with replacement (e.g., 400 resamples) to compute an empirical 95% confidence interval around a tail quantile like $p_5$ without assuming a Gaussian distribution.
- **Where in QVM:** `src/qvm/preflight.py` (`_bootstrap_percentile_ci`, `drift_risk_p5_ci`), `web/js/cost-panel.js`
- **Related Terms:** Calibration Drift & TLS Spikes, OLS Variance Amplification & ESP
- **Reference:** [Efron & Tibshirani, *An Introduction to the Bootstrap* (Stanford Statistics)](https://en.wikipedia.org/wiki/Bootstrapping_(statistics))

### 13. Monte Carlo Trajectory Averaging (Dynamic Circuits)
- **Domain:** Quantum / Numerical
- **Plain-English Definition:** When a circuit measures mid-way and branches on the result, each run ends in a different state, so one statevector is not *the* answer. Averaging the probabilities of many independent runs (each a stochastic Kraus trajectory when noise is on) gives an unbiased estimate of the diagonal of the final density matrix; the error shrinks as 1/√runs.
- **Where in QVM:** `src/qvm/simulator.py` (`Simulator.trajectory_probabilities`, `default_trajectory_count`), `api/app.py` (`/run` dynamic branch, `probability_trajectories`), `web/js/app.js` (`renderNoiseMode` "N-run average" label)
- **Related Terms:** Logical-Register Marginalization, Kraus Channels, Mid-Circuit Measurement
- **Reference:** [Dalibard, Castin & Mølmer (1992) — Wave-function approach to dissipative processes, PRL 68, 580](https://doi.org/10.1103/PhysRevLett.68.580)

### 14. Bit-String Display Order (Little-Endian Labels)
- **Domain:** Quantum / Numerical
- **Plain-English Definition:** A measured outcome over qubits q[0]…q[n-1] is written with the highest-numbered qubit first, so the rightmost character is q[0] (|01⟩ means q[1]=0, q[0]=1). Probabilities and sampled counts must use the same order, or the same outcome changes name when switching views. Sampled counts are keyed by *classical bits* (character i = c[i] in the API, shown rightmost-first in the chart). That differs from the sorted-physical-qubit order the samplers emit whenever routing or a `c[0] = measure q[1]` statement permutes them, so the API re-keys counts using the circuit's measure operations. MPS counts are converted from their highest-qubit-first keys too.
- **Where in QVM:** `web/js/charts-svg.js` (`renderDistributionChart`), `api/app.py` (`_classical_bit_order`, `_marginalize_counts_to_logical`), `src/qvm/simulator.py` (`sample`), `src/qvm/mps_simulator.py` (`sample`)
- **Related Terms:** Logical-Register Marginalization
- **Reference:** [Qiskit documentation — Bit-ordering in the Qiskit SDK](https://docs.quantum.ibm.com/guides/bit-ordering)

### 15. Statistical Tie (Overlapping Confidence Intervals)
- **Domain:** Quantum / Numerical
- **Plain-English Definition:** When two estimates' confidence ranges overlap, the data cannot say which is truly better; reporting one as "best" overstates the evidence. Pre-Flight marks chips whose 95% bootstrap range on p5 fidelity overlaps the winner's as a tie.
- **Where in QVM:** `web/js/cost-panel.js` (`classifyTopologies`), `src/qvm/preflight.py` (`_bootstrap_percentile_ci`)
- **Related Terms:** Bootstrap Confidence Interval, Calibration Drift
- **Reference:** [Cumming & Finch (2005) — Inference by Eye: Confidence Intervals and How to Read Pictures of Data](https://doi.org/10.1037/0003-066X.60.2.170)

### 16. Paired Comparison (Common Random Numbers)
- **Domain:** Quantum / Numerical
- **Plain-English Definition:** Scoring two options on the *same* random scenarios and analysing the per-scenario differences, instead of giving each option its own random draws. Shared draws cancel most of the scenario-to-scenario luck, so a real difference shows up with far fewer samples. Router A/B Compare scores both routed circuits on each drifted calibration and bootstraps the differences (resampling draws jointly).
- **Where in QVM:** `src/qvm/preflight.py` (`compare_routers`), `api/app.py` (`/compare-routing`), `web/js/compare-panel.js`
- **Related Terms:** Statistical Tie (Overlapping Confidence Intervals), Bootstrap Confidence Interval
- **Reference:** [Law & Kelton — Simulation Modeling and Analysis, §11.2 Common Random Numbers](https://www.mheducation.com/highered/product/simulation-modeling-analysis-law/M9780073401324.html)

### 17. Win Rate vs. Tail Risk
- **Domain:** Quantum / Numerical
- **Plain-English Definition:** How often one option beats another (win rate, typical performance) and how badly it does on its worst days (tail, here the 5th-percentile fidelity) can disagree. A router that wins 181 of 200 drift draws by a hair can still lose the worst case by 14 points if it depends on a link that occasionally fails. Pre-Flight verdicts are about the tail, so Router A/B Compare leads with the worst case and reports the win rate beside it.
- **Where in QVM:** `src/qvm/preflight.py` (`compare_routers`: `verdict`, `verdict_typical`), `web/docs-content/040_PreFlight_Checks.md`
- **Related Terms:** Paired Comparison, Calibration Drift, Risk-FSABRE
- **Reference:** [Rockafellar & Uryasev (2000) — Optimization of Conditional Value-at-Risk, Journal of Risk 2(3)](https://doi.org/10.21314/JOR.2000.038)

### 18. Variational Quantum Eigensolver (VQE) & the Variational Principle
- **Domain:** Quantum / Numerical
- **Plain-English Definition:** A hybrid loop in which a quantum circuit with tunable angles prepares trial states and a classical optimiser adjusts the angles to minimise the measured energy ⟨H⟩. The variational principle guarantees no trial state goes below the true ground-state energy, so lower is always closer.
- **Where in QVM:** `src/qvm/vqe.py`, `src/qvm/observable.py` (`Hamiltonian`), `web/docs-content/750_Tutorial_VQE_Ground_State.md`
- **Related Terms:** Zero-Noise Extrapolation (ZNE) & Unitary Gate Folding, Density Matrix & Kraus Operators
- **Reference:** [Peruzzo et al. (2014) — A variational eigenvalue solver on a photonic quantum processor, Nature Communications 5, 4213](https://doi.org/10.1038/ncomms5213)

### 19. Amplitude Amplification (Grover's Algorithm)
- **Domain:** Quantum / Numerical
- **Plain-English Definition:** Repeating an oracle (flip the sign of the marked answer) and a diffusion step (reflect about the average amplitude) rotates the state towards the marked answer by a fixed angle θ with sin θ = 1/√N; after k rounds its probability is sin²((2k+1)θ). About (π/4)√N rounds is optimal, and more rounds overshoot.
- **Where in QVM:** `web/js/presets.js` (`grover3`), `web/docs-content/730_Tutorial_Grovers_Algorithm.md`, `tests/test_docs_tutorials.py`
- **Related Terms:** Statevector Simulation
- **Reference:** [Grover (1996) — A fast quantum mechanical algorithm for database search, STOC '96](https://doi.org/10.1145/237814.237866)

### 20. Dynamic Circuits (Mid-Circuit Measurement & Classical Feed-Forward)
- **Domain:** Quantum / Numerical
- **Plain-English Definition:** Circuits that measure some qubits part-way through and choose later gates from those results (`if (c[1] == 1) { x q[2]; }`). Each run can follow a different path, so one statevector is not the answer; results are run averages or shot counts. Teleportation is the textbook example.
- **Where in QVM:** `src/qvm/qasm3_parser.py`, `src/qvm/simulator.py` (`_is_dynamic`, `sample_with_collapse`, `trajectory_probabilities`), `web/docs-content/740_Tutorial_Quantum_Teleportation.md`
- **Related Terms:** Monte Carlo Trajectory Averaging (Dynamic Circuits), Bit-String Display Order (Little-Endian Labels)
- **Reference:** [Córcoles et al. (2021) — Exploiting dynamic quantum circuits in a quantum algorithm with superconducting qubits, PRL 127, 100501](https://doi.org/10.1103/PhysRevLett.127.100501)

### 21. Toffoli Decomposition (CCX → 6 CX)
- **Domain:** Quantum / Numerical
- **Plain-English Definition:** Hardware and QVM's noise models only act on one- and two-qubit gates, so a three-qubit Toffoli is rewritten as an exact network of six CX gates plus single-qubit rotations (equal to CCX up to a global phase) before routing or any noisy simulation. Without it, a Toffoli would run noise-free and Toffoli-heavy circuits would look far better than real hardware.
- **Where in QVM:** `src/qvm/decomposer.py` (`decompose_three_qubit_gates`), `src/qvm/transpiler.py` (`Transpiler.transpile`), `api/app.py` (`/run`)
- **Related Terms:** Qubit Routing (`SABRE` & `Risk-FSABRE`), Density Matrix & Kraus Operators, Amplitude Amplification (Grover's Algorithm)
- **Reference:** [Nielsen & Chuang — Quantum Computation and Quantum Information, §4.3, Fig. 4.9 (Toffoli from CNOT, H and T)](https://doi.org/10.1017/CBO9780511976667)

### 22. Bias–Variance Decomposition & ZNE Break-Even Shots
- **Domain:** Quantum / Numerical
- **Plain-English Definition:** The expected error of an estimate splits into a systematic part and a random part: $\mathrm{RMSE}(n) = \sqrt{\text{bias}^2 + m\,\sigma^2/n}$ for $n$ shots, single-shot variance $\sigma^2$ and a variance multiplier $m$ ($m = 1$ for plain sampling; ZNE pays its variance amplification). ZNE shrinks the bias but raises $m$, so it only wins above the shot count where the two curves cross, $n^* = \lceil (m-1)\,\sigma^2 / (\text{bias}_{\text{raw}}^2 - \text{bias}_{\text{ZNE}}^2) \rceil$. The Pre-Flight shot slider draws both curves.
- **Where in QVM:** `src/qvm/preflight.py` (`evaluate_zne_help_vs_harm`: `single_shot_variance`, `eff_var_mult_eq`, `eff_var_mult_neyman`), `web/js/shot-slider.js` (`zneRmseAt`, `renderShotExplorer`)
- **Related Terms:** OLS Variance Amplification & ESP, Zero-Noise Extrapolation (ZNE) & Unitary Gate Folding, Cloud QPU Billing Models
- **Reference:** [Cai et al., *Quantum Error Mitigation*, Rev. Mod. Phys. 95, 045005 (2023), §II.B (bias and variance of mitigated estimators)](https://arxiv.org/abs/2210.00921)

### 23. Bloch Vector & Reduced Density Matrix
- **Domain:** Quantum / Numerical
- **Plain-English Definition:** Any single-qubit state can be drawn as a point in a ball: $\rho = \tfrac{1}{2}(I + xX + yY + zZ)$, with $|0\rangle$ at the north pole, $|1\rangle$ at the south pole and equal mixes on the equator. For one qubit inside a larger state, trace out the others to get its *reduced density matrix*; its Bloch vector has length 1 only if the qubit has a state of its own, and is shorter when it is entangled (0 for each half of a Bell pair). The step-through inspector draws one per qubit after every circuit column.
- **Where in QVM:** `src/qvm/stepper.py` (`bloch_vectors`, `step_through`), `src/qvm/simulator.py` (`Simulator.simulate(on_step=...)`), `api/app.py` (`POST /inspect`), `web/js/inspector.js` (`blochSvg`, `mountInspector`)
- **Related Terms:** Density Matrix & Kraus Operators, Statevector Simulation, Logical-Register Marginalization
- **Reference:** [Nielsen & Chuang — Quantum Computation and Quantum Information, §2.4.2 (reduced density operator) and §4.2 (Bloch sphere)](https://doi.org/10.1017/CBO9780511976667)

---

## Software Engineering / Security

### 24. Cross-Origin Resource Sharing (CORS)
- **Domain:** Software Engineering / Security
- **Plain-English Definition:** HTTP response headers telling browsers which frontend web origins are allowed to read responses from an API server; combining wildcard `*` origins with `allow_credentials=True` weakens origin isolation.
- **Where in QVM:** `api/app.py` (`CORSMiddleware`)
- **Related Terms:** Row-Level Security (RLS), Twelve-Factor Configuration
- **Reference:** [MDN Web Docs — Cross-Origin Resource Sharing (CORS)](https://developer.mozilla.org/en-US/docs/Web/HTTP/CORS)

### 25. Domain Exception Hierarchy
- **Domain:** Software Engineering / Security
- **Plain-English Definition:** Defining project-specific error classes inheriting from one common root (`QVMError`) so callers can distinguish validation, resource-budget, and missing-backend errors instead of catching bare `Exception`.
- **Where in QVM:** `src/qvm/exceptions.py` (`QVMError`, `QVMResourceLimitError`, `MissingBackendError`)
- **Related Terms:** Schema Input Validation (Pydantic)
- **Reference:** [Python Official Docs — User-defined Exceptions](https://docs.python.org/3/tutorial/errors.html#user-defined-exceptions)

### 26. Intermediate Representation (IR)
- **Domain:** Software Engineering / Security
- **Plain-English Definition:** A single canonical in-memory data model (`QuantumCircuit`) sitting between parsers/frontends and transpilers/backends so $N$ input formats connect to $M$ execution engines with $N + M$ converters instead of $N \times M$.
- **Where in QVM:** `src/qvm/ir.py` (`QuantumCircuit`, `GATE_SPEC`)
- **Related Terms:** LALR(1) Grammar & Parser, Qubit Routing
- **Reference:** [LLVM Architecture Overview — Intermediate Representation](https://www.aosabook.org/en/v1/llvm.html)

### 27. LALR(1) Grammar & Parser
- **Domain:** Software Engineering / Security
- **Plain-English Definition:** A formal context-free grammar combined with a fast deterministic Look-Ahead LR shift-reduce parser that converts structured source code (OpenQASM 3.0 control flow and expressions) into an Abstract Syntax Tree cleanly.
- **Where in QVM:** `src/qvm/qasm3.lark`, `src/qvm/qasm3_parser.py` (`OpenQASM3Parser`)
- **Related Terms:** Intermediate Representation (IR)
- **Reference:** [Lark Parsing Toolkit Documentation](https://lark-parser.readthedocs.io/en/latest/)

### 28. Regression Test
- **Domain:** Software Engineering / Security
- **Plain-English Definition:** An automated test written right after fixing a bug (or locking down a critical invariant) to guarantee the exact same failure mode can never silently return later.
- **Where in QVM:** `tests/test_mitigation.py`, `tests/test_preflight.py`, `tests/test_transpiler.py`, `tests/test_api.py`
- **Related Terms:** Domain Exception Hierarchy
- **Reference:** [pytest Documentation — Getting Started](https://docs.pytest.org/en/stable/getting-started.html)

### 29. Row-Level Security (RLS)
- **Domain:** Software Engineering / Security
- **Plain-English Definition:** Database-enforced access policies evaluated on every SQL query so users can only read or modify rows belonging to them or their tenant, even if an application endpoint forgets a `WHERE` filter.
- **Where in QVM:** `api/app.py` (planned before public multi-user deployment of Supabase tables `circuit_library` and `simulation_runs`; tracked in [docs/backlog.md](backlog.md))
- **Related Terms:** Cross-Origin Resource Sharing (CORS), Twelve-Factor Configuration
- **Reference:** [Supabase Docs — Row Level Security](https://supabase.com/docs/guides/database/postgres/row-level-security)

### 30. Schema Input Validation (Pydantic)
- **Domain:** Software Engineering / Security
- **Plain-English Definition:** Declaratively checking incoming API JSON types, required fields, numeric bounds, and array shapes before any simulator or database code executes, failing fast with structured HTTP 422 errors.
- **Where in QVM:** `api/app.py` (`RunRequest`, `PreFlightRequest`, `RunResponse`)
- **Related Terms:** Domain Exception Hierarchy, Cross-Origin Resource Sharing (CORS)
- **Reference:** [FastAPI Docs — Request Body & Pydantic Validation](https://fastapi.tiangolo.com/tutorial/body/)

### 31. Twelve-Factor Configuration
- **Domain:** Software Engineering / Security
- **Plain-English Definition:** Storing environment-specific settings and credentials (API URLs, Supabase keys, allowed CORS origins) strictly in environment variables or untracked `.env` files rather than hardcoding them in source control.
- **Where in QVM:** `api/app.py` (`os.environ`), `.gitignore`
- **Related Terms:** Cross-Origin Resource Sharing (CORS), Row-Level Security (RLS)
- **Reference:** [The Twelve-Factor App — III. Config](https://12factor.net/config)

### 32. Path Traversal (`CWE-22`) & Allowlist Resolution
- **Domain:** Software Engineering / Security
- **Plain-English Definition:** A vulnerability where user-controlled URL segments (`../`) escape an intended directory when joined to a filesystem path; prevented by strict regex slug allowlisting plus verifying `Path.resolve().is_relative_to(base_dir)`.
- **Where in QVM:** `api/app.py` (`get_doc`, `_DOC_SLUG_RE`)
- **Related Terms:** Schema Input Validation (Pydantic)
- **Reference:** [OWASP Path Traversal](https://owasp.org/www-community/attacks/Path_Traversal)

### 33. Zero-Build ES Modules (ESM) & Design System Specification (`DESIGN.md`)
- **Domain:** Software Engineering / Security
- **Plain-English Definition:** Shipping modular browser-native JavaScript (`<script type="module">`) alongside normative design tokens (`PRODUCT.md`, `DESIGN.md`, `.impeccable/design.json`, and CSS variables `--bg-surface`, `--accent`, `--text-xs`) with zero npm bundler or external CDN, enabling instant offline execution and verifiable visual consistency.
- **Where in QVM:** `PRODUCT.md`, `DESIGN.md`, `.impeccable/design.json`, `web/index.html`, `web/styles/tokens.css`, `web/js/*.js`
- **Related Terms:** ARIA Live Regions & Reflow (WCAG 2.2)
- **Reference:** [MDN Web Docs — JavaScript Modules](https://developer.mozilla.org/en-US/docs/Web/JavaScript/Guide/Modules)

### 34. ARIA Live Regions, Programmatic Labeling & Reflow (WCAG 2.2)
- **Domain:** Software Engineering / Security
- **Plain-English Definition:** Web accessibility standards ensuring assistive technologies announce async results (`aria-live="polite"`), pair every input with `<label for>`, preserve visible `:focus-visible` outlines, and reflow cleanly across desktop and tablet viewports without clipping.
- **Where in QVM:** `web/index.html`, `web/styles/layout.css`, `docs/ui-checklist.md`
- **Related Terms:** Zero-Build ES Modules & CSS Design Tokens
- **Reference:** [W3C WCAG 2.2 Quick Reference](https://www.w3.org/WAI/WCAG22/quickref/)

### 35. `AbortController` & In-Flight Request Cancellation
- **Domain:** Software Engineering / Security
- **Plain-English Definition:** Standard browser API pairing an `AbortController` with `fetch(..., { signal })` so slow or superseded HTTP requests can be cancelled immediately without updating stale UI state or flashing false errors.
- **Where in QVM:** `web/js/api.js` (`requestJson`), `web/js/app.js` (`handleRun`, `handlePreflight`)
- **Related Terms:** ARIA Live Regions & Reflow (WCAG 2.2)
- **Reference:** [MDN Web Docs — AbortController](https://developer.mozilla.org/en-US/docs/Web/API/AbortController)

### 36. Parser Position Propagation (`propagate_positions`)
- **Domain:** Software Engineering / Security
- **Plain-English Definition:** Attaching source `(line, column)` spans to Abstract Syntax Tree nodes during grammar parsing so semantic and IR validation errors (such as unknown gates or out-of-range qubits) point to exact editor lines rather than failing without context.
- **Where in QVM:** `src/qvm/qasm3_parser.py` (`_CACHED_PARSER`, `_node_pos`), `src/qvm/parser.py`, `src/qvm/exceptions.py` (`QVMParseError`), `api/app.py` (`_raise_parse_http_error`)
- **Related Terms:** LALR(1) Grammar & Parser, Domain Exception Hierarchy
- **Reference:** [Lark Parsing Toolkit — Tree Meta & Position Propagation](https://lark-parser.readthedocs.io/en/latest/classes.html#meta)

### 37. Fail-Closed Auth Gate & Sanitized Error Handling (`HTTP 401` / `503`)
- **Domain:** Software Engineering / Security
- **Plain-English Definition:** Denying access by default unless credentials are explicitly verified (`hmac.compare_digest`), and converting internal upstream errors (such as DNS or database failures) into generic client-safe `503 Service Unavailable` messages while logging full diagnostics server-side.
- **Where in QVM:** `api/app.py` (`_is_remote_persistence_enabled`, `_require_persistence_auth`, `/circuits`, `/history`)
- **Related Terms:** Row-Level Security (RLS), Twelve-Factor Configuration
- **Reference:** [OWASP API Security Top 10 — Broken Access Control & Improper Error Handling](https://owasp.org/API-Security/)

### 38. Cache-Busting (`Cache-Control: no-store`)
- **Domain:** Software Engineering / Security
- **Plain-English Definition:** Instructing browsers and intermediary proxies never to store or reuse HTTP responses (`Cache-Control: no-store` server-side and `fetch(..., { cache: "no-store" })` client-side) so live health probes cannot collide with cached non-CORS tab navigations or transient gateway errors (`502`/`503`).
- **Where in QVM:** `api/app.py` (`health`), `web/js/api.js` (`api.health`, `api.pricing`)
- **Related Terms:** Cross-Origin Resource Sharing (CORS)
- **Reference:** [MDN Web Docs — HTTP Caching (`Cache-Control: no-store`)](https://developer.mozilla.org/en-US/docs/Web/HTTP/Headers/Cache-Control#no-store)

### 39. Self-Healing Connectivity State & Fallback Probing
- **Domain:** Software Engineering / Security
- **Plain-English Definition:** Treating any verified HTTP response from the backend as authoritative proof of liveness and keeping a lightweight secondary probe (`/api/pricing`) behind `/health` so a single blocked or transiently failing endpoint never leaves the UI stuck in a false offline state.
- **Where in QVM:** `web/js/api.js` (`setOnBackendAlive`), `web/js/app.js` (`markBackendOnline`, `connectBackend`)
- **Related Terms:** Cache-Busting (`Cache-Control: no-store`), `AbortController` & In-Flight Request Cancellation
- **Reference:** [Kubernetes / Web Client Patterns — Liveness Probes & Graceful Degradation](https://web.dev/articles/reliable-http-requests)

### 40. Compute Budgets & Cooperative Cancellation (OWASP API4)
- **Domain:** Software Engineering / Security
- **Plain-English Definition:** Bounding how much CPU one request may consume: validate expensive parameters up front (`422`), allow a fixed number of heavy jobs at once (`429` + `Retry-After`), stop at a wall-clock budget (`503`), and have the worker check a shared cancel flag between units of work so a client that disconnects actually stops the computation.
- **Where in QVM:** `api/app.py` (`MAX_DM_DRIFT_DRAWS`, `_PREFLIGHT_SLOTS`, `QVM_PREFLIGHT_BUDGET_S`, `_make_preflight_checkpoint`, `_watch_disconnect`), `src/qvm/preflight.py` (`run_preflight_advisor(checkpoint=...)`)
- **Related Terms:** `AbortController` & In-Flight Request Cancellation, Twelve-Factor Configuration
- **Reference:** [OWASP API Security Top 10 (2023) — API4: Unrestricted Resource Consumption](https://owasp.org/API-Security/editions/2023/en/0xa4-unrestricted-resource-consumption/)

### 41. Docs Information Architecture & Front Matter
- **Domain:** Software Engineering / Security
- **Plain-English Definition:** Organising documentation around what readers want to do (Start here → Use the Workbench → Tutorials → Concepts → Reference) rather than around the code's module layout, with each page declaring its `title`, `group`, `order` and `status` in a small `key: value` header (front matter) that the server reads to build the sidebar.
- **Where in QVM:** `api/app.py` (`DOC_GROUPS`, `_parse_doc`, `/api/docs`), `web/js/app.js` (`renderDocsNav`, `renderDocExtras`), `web/docs-content/*.md`
- **Related Terms:** Executable Documentation, Build-Time Diagram Rendering
- **Reference:** [Diátaxis — a systematic approach to technical documentation](https://diataxis.fr/)

### 42. Build-Time Diagram Rendering (Graphviz → Themed Inline SVG)
- **Domain:** Software Engineering / Security
- **Plain-English Definition:** Drawing diagrams once, when the docs are written, instead of in every visitor's browser: Graphviz turns a `.dot` text file into SVG, colour placeholders become CSS `var(--token)` references, and the Workbench inlines the SVG so it follows the light/dark theme with zero runtime libraries. A source hash in the SVG lets tests catch a stale build.
- **Where in QVM:** `scripts/build_doc_diagrams.py`, `web/docs-content/diagrams/`, `web/js/docs-history.js` (`hydrateDiagrams`)
- **Related Terms:** Zero-Build ES Modules, Docs Information Architecture & Front Matter
- **Reference:** [Graphviz — DOT language](https://graphviz.org/doc/info/lang.html)

### 43. Executable Documentation (Docs-as-Tests)
- **Domain:** Software Engineering / Security
- **Plain-English Definition:** Treating the examples and numbers in documentation as test cases: every runnable code block is executed and every quoted result is recomputed in CI, so the docs fail the build instead of silently going out of date.
- **Where in QVM:** `tests/test_docs_content.py`, `tests/test_docs_tutorials.py`, `tests/test_docs_concepts.py` (also checks every API route and request field is documented)
- **Related Terms:** Scientific Integrity (zero fabricated metrics), Docs Information Architecture & Front Matter
- **Reference:** [Python docs — doctest: test interactive examples](https://docs.python.org/3/library/doctest.html)

### 44. Content Security Policy (CSP), Security Headers & API-Origin Allowlist
- **Domain:** Software Engineering / Security
- **Plain-English Definition:** HTTP response headers that tell the browser what a page may do. The Workbench's CSP allows scripts only from its own origin and network calls only to its own server, a local dev server or the hosted API. `nosniff`, `Referrer-Policy`, `X-Frame-Options` and `Permissions-Policy` close common side doors. The `?api=` override accepts only loopback or same-origin hosts, so a crafted link cannot send a user's circuits elsewhere.
- **Where in QVM:** `api/app.py` (`WORKBENCH_CSP`, `_security_headers`), `web/vercel.json` (`headers`), `web/js/api.js` (`isAllowedApiOverride`), `tests/test_web_js.py`
- **Related Terms:** Cross-Origin Resource Sharing (CORS), Fail-Closed Auth Gate & Sanitized Error Handling
- **Reference:** [OWASP Secure Headers Project](https://owasp.org/www-project-secure-headers/)

### 45. Stale-Response Race & Latest-Wins Guard
- **Domain:** Software Engineering / Security
- **Plain-English Definition:** When a view starts a network request and the user navigates away before it returns, the late response can overwrite whatever is now on screen. A latest-wins guard gives each render a token and, after every `await`, drops the result unless it is still the newest render and the view is still the one the user wants.
- **Where in QVM:** `web/js/docs-history.js` (`renderHistoryView`, `historyRenderToken`), `web/js/app.js` (`historyTabIsOpen`)
- **Related Terms:** `AbortController` & In-Flight Request Cancellation, Self-Healing Connectivity State & Fallback Probing
- **Reference:** [MDN: AbortController and avoiding race conditions with fetch](https://developer.mozilla.org/en-US/docs/Web/API/AbortController)

### 46. Cross-Language Parity Test
- **Domain:** Software Engineering / Security
- **Plain-English Definition:** When the browser re-implements a server formula so a control can respond instantly (here: error curves and vendor prices under a slider), a test runs both implementations on the same inputs and requires identical answers. Without it, the slider and the server-side table could quietly disagree after either side changes.
- **Where in QVM:** `tests/test_web_js.py` (`test_shot_explorer_rmse_matches_python_at_every_shot_count`, `test_shot_explorer_price_matches_the_cost_engine_for_every_vendor`), `web/js/shot-slider.js`
- **Related Terms:** Regression Test, Executable Documentation (Docs-as-Tests)
- **Reference:** [Martin Fowler — Contract Test](https://martinfowler.com/bliki/ContractTest.html)

### 47. URL-Fragment Sharing & Allowlisted Deserialization
- **Domain:** Software Engineering / Security
- **Plain-English Definition:** A share link stores the circuit and settings after the `#` (the *fragment*), which browsers never send to a server, so sharing needs no database and leaks nothing to logs. Because anyone can craft such a link, opening it treats the content as untrusted: only allowlisted settings with in-range values are applied, select values must match an existing option, and the decompressed size is capped so a tiny link cannot expand into megabytes (a *decompression bomb*).
- **Where in QVM:** `web/js/share.js` (`encodeShare`, `decodeShare`, `sanitizeSettings`, `SHARE_SETTINGS`), `web/js/app.js` (`loadSharedLink`, `captureStudioSettings`)
- **Related Terms:** Content Security Policy (CSP), Security Headers & API-Origin Allowlist, Schema Input Validation (Pydantic)
- **Reference:** [OWASP Cheat Sheet: Deserialization](https://cheatsheetseries.owasp.org/cheatsheets/Deserialization_Cheat_Sheet.html)

### 48. SABRE Active-Gate Locality, Per-Qubit Decay & Stagnation Guard
- **Domain:** Quantum / Numerical
- **Plain-English Definition:** Three termination invariants for heuristic SWAP routing: (1) consider only SWAP couplers touching the active front-layer two-qubit gate so idle low-error links cannot trap the search, (2) multiply candidate costs by per-qubit decay weights that rise on each SWAP and reset when a gate executes, and (3) fall back to direct shortest-path routing after `4 × N_phys` SWAPs without progress.
- **Where in QVM:** `src/qvm/transpiler.py` (`_transpile_sabre`, `_transpile_fidelity`)
- **Related Terms:** Qubit Routing (`SABRE` & `Risk-FSABRE`)
- **Reference:** [Li et al., *Tackling the Qubit Mapping Problem for NISQ-Era Quantum Devices* (ASPLOS 2019)](https://arxiv.org/abs/1809.02573)

### 49. Thermal Relaxation Channel ($T_1 / T_2$ Residual Dephasing)
- **Domain:** Quantum / Numerical
- **Plain-English Definition:** Combining amplitude damping ($\gamma_{\text{ad}} = 1 - e^{-t/T_1}$) with phase damping requires residual pure dephasing $\gamma_{\text{pd}} = 1 - (1 - p_{\text{phase}})^2 / (1 - p_{\text{amplitude}})$ so off-diagonal coherence $\rho_{01}$ decays strictly as $e^{-t/T_2}$ (reducing to pure amplitude damping at $T_2 = 2T_1$).
- **Where in QVM:** `src/qvm/noise.py` (`NoiseChannel.thermal_relaxation`)
- **Related Terms:** Density Matrix & Kraus Operators
- **Reference:** [Nielsen & Chuang, Quantum Computation and Quantum Information, §8.3.5 (Amplitude and phase damping)](https://doi.org/10.1017/CBO9780511976667)

### 50. Little-Endian Pauli String Convention
- **Domain:** Quantum / Numerical
- **Plain-English Definition:** In QVM's tensor-product ordering, character index `i` of an `n`-qubit Pauli string acts on logical qubit `n - 1 - i` (so qubit `0` is the rightmost character, e.g. `"IZZ"` $= Z_1 \otimes Z_0$). Constructors (`pauli_z`, `pauli_x`, `zz_interaction`, `QAOA.maxcut_hamiltonian`) and circuit builders (`QAOA._apply_cost_term`) must agree on this indexing or asymmetric Hamiltonians yield flat or inverted landscapes.
- **Where in QVM:** `src/qvm/observable.py`, `src/qvm/qaoa.py`
- **Related Terms:** Bit-String Display Order (Little-Endian Labels)
- **Reference:** [Qiskit documentation — Bit-ordering in the Qiskit SDK](https://docs.quantum.ibm.com/guides/bit-ordering)

### 51. Defense-in-Depth Compute Envelope (OWASP API4)
- **Domain:** Software Engineering / Security
- **Plain-English Definition:** Enforcing resource ceilings at every layer of an exponential-cost simulation pipeline: Pydantic payload bounds (`max_length`), parse-time register and `for`-loop unroll caps, per-engine qubit limits, concurrency semaphores held until worker threads exit, wall-clock timeouts, and sanitized error responses.
- **Where in QVM:** `src/qvm/qasm3_parser.py`, `src/qvm/parser.py`, `src/qvm/preflight.py`, `api/app.py` (`_RUN_SLOTS`, `_PREFLIGHT_SLOTS`, `_run_guarded_execute`)
- **Related Terms:** Compute Budgets & Cooperative Cancellation (OWASP API4)
- **Reference:** [OWASP API Security Top 10 (2023) — API4: Unrestricted Resource Consumption](https://owasp.org/API-Security/editions/2023/en/0xa4-unrestricted-resource-consumption/)

### 52. WAI-ARIA Tablist Pattern & Dual-Theme Contrast Parity
- **Domain:** Software Engineering / Security
- **Plain-English Definition:** Accessible tabbed dialogs pair `role="tablist"` containers with `role="tab"` triggers toggling `aria-selected="true|false"` and a `role="tabpanel"` target, while maintaining ≥ 4.5:1 text contrast (WCAG 2.2 SC 1.4.3) across both Dark Instrument and Swiss Lab Light themes.
- **Where in QVM:** `web/index.html`, `web/js/app.js`, `web/styles/tokens.css`, `web/js/topology-svg.js`
- **Related Terms:** WCAG 2.2 AA
- **Reference:** [W3C WAI-ARIA APG — Tabs Pattern](https://www.w3.org/WAI/ARIA/apg/patterns/tabs/)
