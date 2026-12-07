---
title: Welcome to QVM
group: Start here
order: 10
summary: What QVM is, what you can do with it, and where to start reading.
---
# Welcome to QVM

QVM (Quantum Virtual Machine) is a quantum circuit simulator that runs in your browser. It answers two questions every quantum programmer eventually asks: **what does my circuit actually do**, and **is it ready for real quantum hardware?**

You write a circuit, see its exact answer, add the kind of noise a real chip has, and then let **Pre-Flight** test the circuit on several simulated chips before you spend money on a cloud quantum computer (a *QPU*, quantum processing unit).

![The QVM workflow: write a circuit, run it ideally, add realistic noise, run a Pre-Flight check, and read the verdict.](diagram:workbench-flow)

## What you can do here

- **Write and run circuits** in OpenQASM 2, OpenQASM 3 or JSON, and see the result as a probability chart and a circuit diagram.
- **Compare ideal and noisy results.** Every circuit first runs on a perfect, noiseless simulator; one click adds the noise of a simulated chip so you can see what hardware errors cost you.
- **See how a circuit fits a chip.** Real chips only connect some qubits to each other, so QVM places your qubits on the chip and adds SWAP gates where needed. You can view the result in your own qubit names (*logical*) or the chip's (*physical*).
- **Run a Pre-Flight check** to get a GO, CAUTION or BLOCK verdict, advice on whether error mitigation (ZNE) is worth it, and an estimated price on six cloud QPUs. Sliders let you age the chip's calibration and change the shot budget without re-running.
- **Step through a circuit** column by column to watch the amplitudes and each qubit's Bloch vector change.
- **Share** a circuit as a link, or a Pre-Flight result as a Markdown report.
- **Learn by doing.** Code examples in these docs have an **Open in Studio & run** button that loads the circuit and runs it for you.

## The three modes

The tabs at the top of the page switch between three modes:

| Mode | Use it to |
| --- | --- |
| **Studio** | Write or load a circuit, run it, and read the results. |
| **Pre-Flight & QPU Cost** | Check a circuit against simulated chips and see what it would cost on real ones. |
| **Docs & History** | Read these guides, and look back at the runs you made in this browser. |

## Where to start

1. **New to QVM?** Take the five-minute tour in [Getting started](/docs/010_Getting_Started).
2. **Want to understand every panel?** Read [Studio](/docs/020_Using_Studio), then [Reading your results](/docs/030_Reading_Results).
3. **Planning a run on real hardware?** Go to [Pre-Flight checks](/docs/040_PreFlight_Checks).
4. **Learning quantum computing?** Work through the seven tutorials, from [Circuit basics](/docs/710_Tutorial_Quantum_Circuit_Basics) to [Should I use ZNE?](/docs/770_Tutorial_Should_I_Use_ZNE). Each one runs in the Workbench, with a short Python version at the end.

> [!NOTE]
> The chips you can pick, such as `fake_5q_drifting`, are simulated models with realistic error rates, not real devices. Prices come from the cloud vendors' published pricing formulas; the cost table shows the date the price list was last checked. Treat every price as an estimate.

## Words you will see often

- **Qubit:** the quantum version of a bit. Written `q[0]`, `q[1]`, … in your circuit.
- **Shot:** one run of the circuit ending in a measurement. Real hardware is run for many shots and the results are counted.
- **Noise:** errors a real chip adds to every gate and measurement.
- **Logical vs. physical qubit:** your qubit `q[1]` (logical) may end up on the chip's qubit `P3` (physical).
- **Fidelity:** how close a noisy result is to the ideal one, from 0% to 100%.
