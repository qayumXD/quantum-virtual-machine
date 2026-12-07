---
title: How QVM works
group: Concepts
order: 10
summary: The path from pressing Run to seeing results - parsing, routing, noise, simulation and the API behind the Workbench.
---
# How QVM works

This page follows one run from the moment you press **Run Simulation** to the moment the chart appears. Each step links to the page that explains it in depth.

![The QVM pipeline: the Workbench sends your circuit to the API, which parses it, breaks big gates down, routes it onto a chip, attaches noise, simulates it and returns the results.](diagram:qvm-pipeline)

## The pieces

| Piece | What it is | Where it lives |
| --- | --- | --- |
| **Workbench** | The web page you are using: plain HTML, CSS and JavaScript, with no build step, that works offline. | `web/` |
| **API** | A small web server that does all the computing. The Workbench talks to it over HTTP. | `api/app.py` |
| **Core library** | The simulator itself, written in Python with NumPy and SciPy. You can use it without the Workbench. | `src/qvm/` |

## One run, step by step

1. **Parse.** Your OpenQASM 2, OpenQASM 3 or JSON text becomes QVM's own circuit format, a list of operations with their qubits, angles and conditions. Mistakes are reported with the exact line and column. → [From text to circuit](/docs/200_OpenQASM3_Parsing_and_AST)
2. **Lower.** Shorthand gates such as multi-controlled `mcx` are expanded, and every three-qubit Toffoli (`ccx`) is broken into six CX gates plus single-qubit gates. Real chips only run one- and two-qubit gates, so this has to happen before routing.
3. **Route** (only when a chip is selected). Your qubits are placed on the chip's qubits, and SWAP gates are added wherever two qubits that must interact are not connected. → [Routing and SWAPs](/docs/400_Transpilation_and_Routing)
4. **Add noise.** The chip's error rates become a *noise model*: an error after every gate and on every readout. Without a chip, you can still add your own noise channels. → [Noise, drift and chip profiles](/docs/600_Noise_and_Hardware_Profiles)
5. **Simulate.** One of three engines computes the result: exact statevector, noisy density matrix, or the approximate MPS engine for bigger circuits. → [Simulators](/docs/500_Exact_Statevector_Simulation)
6. **Report.** QVM sends back:
   - the probabilities and shot counts, translated back to your own qubit names;
   - the expectation value of your observable, plus a ZNE estimate if you switched it on;
   - the circuit's estimated success probability (ESP);
   - the price per run on cloud QPUs. → [Error mitigation](/docs/650_Error_Mitigation) · [The cost engine](/docs/680_Cost_Engine)

**Pre-Flight** runs steps 2–5 many times: on every built-in chip, with two routers, and across many randomly drifted calibrations. **Router A/B Compare** does the same on a single chip. Both are described in [Pre-Flight checks](/docs/040_PreFlight_Checks).

## What QVM guarantees

- **No silent changes.** A gate or feature QVM cannot handle raises a clear error; it is never quietly dropped.
- **Honest numbers.** Results that are estimates say so: run averages, ESP, runtime-billed prices and confidence ranges are all labelled. Every number quoted in these docs is recomputed by the test suite.
- **Limits that protect the shared server.** Circuits are capped at 24 qubits, and each engine has its own limit. Pre-Flight and router comparisons run one at a time with a time budget, and they stop as soon as you press Cancel.

## Talking to other tools

The core library can convert circuits to and from **Qiskit** and **Cirq** when those optional packages are installed. It can also export routed circuits as **OpenQASM 2.0**, which is the **Export** window in Studio. Dynamic circuits (with `if` statements) cannot be written as OpenQASM 2.0; QVM then says so instead of exporting something wrong.

## Run it yourself

Everything the Workbench does is available from Python or over HTTP. [Run QVM on your computer](/docs/800_Run_QVM_Locally) shows how to start the server, and [REST API](/docs/810_REST_API_Reference) lists every endpoint.
