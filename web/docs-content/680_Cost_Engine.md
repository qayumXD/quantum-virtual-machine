---
title: The cost engine
group: Concepts
order: 68
summary: How QVM prices a run on cloud QPUs - the four billing models, which prices are exact and which are estimates, and what counts as a gate.
---
# The cost engine

Every run and every Pre-Flight check shows what the same job would cost on cloud quantum computers. This page explains where those prices come from and how far you can trust them.

## The price list

Prices live in one file, `src/qvm/pricing_catalog.json`, copied from the vendors' public pricing pages. Each entry lists its source page, and the file as a whole carries the date it was last checked; the Workbench shows that date as **Catalog verified**. Prices change, so treat every figure as an estimate on that date. QVM never charges you anything.

## Four ways vendors bill

| Billing model | Vendors | Price of one run |
| --- | --- | --- |
| **Per task + per shot** | AWS Braket: IQM Garnet, Rigetti Ankaa, IonQ Forte | task fee + shots × shot fee |
| **H-system quantum credits (HQC)** | Azure: Quantinuum H-Series | credits × price per credit |
| **Gate-shots with a minimum** | Azure: IonQ Aria | the larger of a minimum charge and shots × gate charges |
| **Machine time** | IBM Quantum, Azure Rigetti | estimated seconds × price per second |

### Per task + per shot (exact)

| Vendor | Task fee | Per shot |
| --- | --- | --- |
| IQM Garnet | $0.30 | $0.00145 |
| Rigetti Ankaa | $0.30 | $0.000425 |
| IonQ Forte | $0.30 | $0.08 |

So 1,000 shots on IQM Garnet cost $0.30 + 1,000 × $0.00145 = **$1.75**, whatever the circuit. Gates are not billed, which is why better routing changes the *quality* of a run on these machines but not its price.

### Quantinuum HQC (exact formula)

$$\text{HQC} = 5 + \frac{C\,(N_{1q} + 10\,N_{2q} + 5\,N_{m})}{5000}$$

Here $C$ is the number of shots, $N_{1q}$ and $N_{2q}$ are the one- and two-qubit gate counts, and $N_m$ is the number of measurements. QVM prices credits at a nominal **$12.50** each; the real rate depends on your contract.

### IonQ Aria (exact formula)

$$\text{price} = \max(\$12.42,\ C \times (N_{1q} \times \$0.00022 + N_{2q} \times \$0.000975))$$

The minimum charge rises to $97.50 when the vendor's own error mitigation is switched on. Small circuits usually just pay the minimum, which is why Neyman shot savings show as "price unchanged" for Aria.

### Machine time (estimated range)

IBM Quantum ($1.60 per second) and Azure Rigetti ($2.00 per second) bill for the time your job occupies the machine. QVM estimates that time from:
- the gate and measurement durations;
- the pause between shots;
- a per-job overhead.

The pause and overhead vary, so these vendors get a **low–high range** marked **Est. Runtime** rather than a single price.

## What counts as a gate

- **Planar superconducting chips** (IQM, Rigetti, IBM) only connect neighbouring qubits, so QVM counts the gates of the *routed* circuit, SWAPs included (each as three CX).
- **Trapped-ion machines** (IonQ, Quantinuum) connect every qubit to every other, so no SWAPs are needed. QVM counts the gates of *your* circuit and never bills routing overhead to them.

## The savings columns

Pre-Flight's cost table adds two more figures:

- **ZNE / Neyman Delta**: money saved by splitting ZNE shots the Neyman way (see [Error mitigation](/docs/650_Error_Mitigation)), or by not running ZNE when it would hurt.
- **Est. Offload**: money saved by doing repeated runs, such as the many evaluations of a variational algorithm, on the simulator instead of the QPU. Set the number of runs in **VQA/Debug Evals**; with 1 run, nothing is saved.

The Workbench compares six vendors. Azure Rigetti is also in the price list and can be priced through the API (`provider_id: "azure_rigetti_payg"`).
