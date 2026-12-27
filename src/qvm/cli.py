import argparse
import json
import sys
import numpy as np
from qvm.parser import QASMParser, OpenQASM2Parser
from qvm.qasm3_parser import OpenQASM3Parser
from qvm.simulator import DensityMatrixSimulator, Simulator
from qvm.mps_simulator import MPSSimulator
from qvm.transpiler import Transpiler
from qvm.decomposer import Decomposer
from qvm.architecture import get_linear_architecture
from qvm.noise import NoiseChannel, NoiseModel, DeviceBackend
from qvm.observable import Hamiltonian
from qvm.mitigation import apply_zne
from qvm.preflight import _map_observable_to_physical, estimate_esp, run_preflight_advisor


def _parse_expectation_arg(spec: str) -> Hamiltonian:
    if ":" in spec:
        pauli_dict = {}
        for term in spec.split(","):
            ps, coeff = term.split(":")
            pauli_dict[ps.strip()] = float(coeff.strip())
        return Hamiltonian.from_dict(pauli_dict)
    return Hamiltonian.from_dict({spec.strip(): 1.0})


def _resolve_device(device_name: str, nqubits: int) -> DeviceBackend:
    device_map = {
        "fake_5q": DeviceBackend.fake_5q_device,
        "fake_7q": DeviceBackend.fake_7q_device,
        "fake_5q_bowtie": DeviceBackend.fake_5q_bowtie,
        "fake_5q_drifting": DeviceBackend.fake_5q_drifting,
        "fake_4q_ring": DeviceBackend.fake_4q_ring,
        "fake_7q_hetero": DeviceBackend.fake_7q_heterogeneous,
        "ideal": lambda: DeviceBackend.ideal(nqubits),
    }
    return device_map[device_name]()


def main():
    parser = argparse.ArgumentParser(description="Quantum Virtual Machine (QVM) CLI")
    parser.add_argument("input_file", help="Path to the input JSON or QASM circuit file")
    parser.add_argument("--nqubits", type=int, help="Number of qubits (optional if QASM file)")
    parser.add_argument(
        "--engine",
        choices=["statevector", "density_matrix", "mps"],
        default="statevector",
        help="Simulation engine backend",
    )
    parser.add_argument("--transpile", action="store_true", help="Enable transpilation for target topology")
    parser.add_argument(
        "--routing",
        choices=["greedy", "sabre", "fsabre", "risk_fsabre", "zne_aware"],
        default="greedy",
        help="Routing strategy when --transpile is set",
    )
    parser.add_argument("--no-restore-mapping", dest="restore_mapping", action="store_false",
                        help="Do not swap back to restore logical->physical identity after routing (saves swaps).")
    parser.set_defaults(restore_mapping=True)
    parser.add_argument("--risk-kappa", type=float, default=2.0, help="Drift risk multiplier kappa for risk_fsabre")
    parser.add_argument("--staleness", type=float, default=1.0, help="Calibration staleness (hours) for drift routing")
    parser.add_argument("--visualize", action="store_true", help="Show circuit and probability plots")
    parser.add_argument("--shots", type=int, default=0, help="If >0, draw this many measurement samples")
    parser.add_argument("--seed", type=int, default=None, help="Optional RNG seed for simulation")
    # Noise model options
    parser.add_argument("--noise-depol", type=float, default=0.0, help="Depolarizing noise probability [0,1]")
    parser.add_argument("--noise-amp-damp", type=float, default=0.0, help="Amplitude damping (T1) gamma [0,1]")
    parser.add_argument("--noise-phase-damp", type=float, default=0.0, help="Phase damping (T2) gamma [0,1]")
    parser.add_argument(
        "--device",
        choices=["fake_5q", "fake_7q", "fake_5q_bowtie", "fake_5q_drifting", "fake_4q_ring", "fake_7q_hetero", "ideal"],
        default=None,
        help="Use a predefined device noise profile",
    )
    # Observable / expectation & mitigation
    parser.add_argument("--expectation", type=str, default=None,
                        help="Compute expectation value of a Pauli string (e.g. 'ZZ' or 'ZZ:-1.0,XI:0.5')")
    parser.add_argument("--zne", action="store_true", help="Apply arity-stratified unitary-folding ZNE to expectation value")
    parser.add_argument(
        "--zne-extrapolation",
        choices=["linear", "richardson", "exponential"],
        default="linear",
        help="ZNE extrapolation model",
    )
    parser.add_argument("--no-mitigate-readout", dest="mitigate_readout", action="store_false",
                        help="Disable readout confusion-matrix inversion before ZNE")
    parser.set_defaults(mitigate_readout=True)
    parser.add_argument("--neyman", action="store_true",
                        help="Use OLS Neyman shot allocation across ZNE scale factors")
    parser.add_argument("--preflight", action="store_true",
                        help="Run multi-topology Pre-Flight ESP + Drift + ZNE Help-vs-Harm Advisor")

    args = parser.parse_args()
    
    # 1. Load Circuit
    try:
        if args.input_file.lower().endswith(".qasm"):
            with open(args.input_file, 'r') as f:
                content = f.read()
            
            if "OPENQASM 3" in content.upper():
                print(f"Detected OpenQASM 3.0 in {args.input_file}...")
                parser3 = OpenQASM3Parser()
                qc = parser3.parse(content)
                args.nqubits = qc.num_qubits
            else:
                print(f"Loading OpenQASM 2.0 from {args.input_file}...")
                qc = OpenQASM2Parser.parse(content)
                args.nqubits = qc.num_qubits
        else:
            with open(args.input_file, 'r') as f:
                circuit_data = json.load(f)
            if not args.nqubits:
                print("Error: --nqubits is required for JSON input files.")
                sys.exit(1)
            print(f"Loading circuit from {args.input_file}...")
            qc = QASMParser.parse(circuit_data, args.nqubits)
    except Exception as e:
        print(f"Error reading/parsing input file: {e}")
        sys.exit(1)
    
    # 2. Parse optional observable & run Pre-Flight Advisor if requested
    obs = _parse_expectation_arg(args.expectation) if args.expectation else None
    if args.preflight:
        report = run_preflight_advisor(
            qc,
            observable=obs,
            total_shots=args.shots if args.shots > 0 else 1500,
            risk_kappa=args.risk_kappa,
            staleness_hours=args.staleness,
            seed=args.seed if args.seed is not None else 42,
        )
        print("\n=== Pre-Flight Viability & ZNE Help-vs-Harm Advisor ===")
        print(report["summary"])
        for row in report["topologies"]:
            dm_str = (
                f"DM={row['dm_fidelity_risk_fsabre']*100:5.2f}%"
                if row.get("dm_verified") and row["dm_fidelity_risk_fsabre"] is not None
                else "DM=N/A (ESP)"
            )
            print(
                f"  {row['topology']:18s} | CX {row['cx_hop_sabre']}->{row['cx_risk_fsabre']} | "
                f"{dm_str:12s} | "
                f"Drift p5={row['drift_risk_p5']*100:5.2f}% (Hop p5={row['drift_hop_p5']*100:5.2f}%) | "
                f"ESP={row['esp_risk_fsabre']*100:5.2f}% | {row['verdict']}"
            )
        hvh = report["help_vs_harm"]
        print(
            f"ZNE Help-vs-Harm ({hvh['total_shots']} shots): {hvh['verdict']} | "
            f"std_amp={hvh['std_inflation_per_point']:.2f}x | "
            f"raw_rmse={hvh['predicted_raw_eq_rmse']:.4f} vs zne_rmse={hvh['predicted_zne_rmse']:.4f} | "
            f"min_shots={hvh['min_recommended_shots']} (Neyman: {hvh.get('min_recommended_shots_neyman')})"
        )
        return

    # 3. Decompose (for legacy gates, etc.)
    native_gates = {
        'h', 'x', 'y', 'z', 'rx', 'ry', 'rz', 'cx', 'cz', 'swap', 'id',
        'measure', 'barrier', 'ccx', 'toffoli', 'sx', 'sxdg', 's', 'sdg',
        't', 'tdg', 'p', 'rxx', 'rzz', 'cp', 'delay', 'label', 'jump', 'classical_op',
    }
    decomposer = Decomposer(native_gates)
    try:
        qc = decomposer.decompose_circuit(qc)
    except Exception as e:
        print(f"Error during decomposition: {e}")
        sys.exit(1)

    # 4. Build noise model & device architecture (if requested)
    device = None
    noise_model = None
    if args.device:
        device = _resolve_device(args.device, args.nqubits)
        noise_model = device.to_noise_model()
        print(f"\nUsing device backend: {device}")
        print(noise_model.summary())
    elif args.noise_amp_damp > 0 or args.noise_phase_damp > 0 or args.noise_depol > 0:
        noise_model = NoiseModel()
        all_1q_gates = ["h", "x", "y", "z", "rx", "ry", "rz", "p", "sx", "sxdg", "s", "sdg", "t", "tdg", "id"]
        if args.noise_depol > 0:
            noise_model.add_all_qubit_quantum_error(
                NoiseChannel.depolarizing(args.noise_depol), all_1q_gates)
            noise_model.add_all_qubit_quantum_error(
                NoiseChannel.depolarizing_2q(args.noise_depol), ["cx", "cz", "cp"])
            noise_model.add_all_qubit_quantum_error(
                NoiseChannel.depolarizing_2q(min(1.0, 1.0 - (1.0 - args.noise_depol) ** 2)), ["rzz", "rxx"])
            noise_model.add_all_qubit_quantum_error(
                NoiseChannel.depolarizing_2q(min(1.0, 1.0 - (1.0 - args.noise_depol) ** 3)), ["swap"])
        if args.noise_amp_damp > 0:
            noise_model.add_all_qubit_quantum_error(
                NoiseChannel.amplitude_damping(args.noise_amp_damp), all_1q_gates)
        if args.noise_phase_damp > 0:
            noise_model.add_all_qubit_quantum_error(
                NoiseChannel.phase_damping(args.noise_phase_damp), all_1q_gates)
        print("\nNoise model active:")
        print(noise_model.summary())

    # 5. Transpile (Optional)
    logical_nqubits = qc.num_qubits
    final_layout = {i: i for i in range(logical_nqubits)}
    arch = device.to_target_architecture() if device is not None else get_linear_architecture(args.nqubits)
    if args.transpile:
        print(f"Transpiling for {arch.name} ({args.routing})...")
        try:
            transpiler = Transpiler(
                arch,
                strategy=args.routing,
                restore_mapping=args.restore_mapping,
                noise_model=noise_model,
                risk_kappa=args.risk_kappa,
                staleness_hours=args.staleness,
                optimize_layout=(args.routing in ("fsabre", "risk_fsabre", "zne_aware")),
                observable=obs,
            )
            qc = transpiler.transpile(qc)
            if transpiler.last_final_layout is not None:
                final_layout = dict(transpiler.last_final_layout)
            print("Transpilation complete.")
        except Exception as e:
            print(f"Error during transpilation: {e}")
            sys.exit(1)

    # 6. Simulate
    print(f"Simulating ({args.engine})...")
    sim = Simulator()
    mem = {}
    try:
        if args.engine == "mps":
            mps = MPSSimulator()
            eval_qc = qc if Simulator._is_dynamic(qc) else Simulator._strip_terminal_measures(qc)
            _, mem = mps.simulate(eval_qc, seed=args.seed)
            if qc.num_qubits <= 20:
                probs = np.abs(mps.get_statevector()) ** 2
            else:
                probs = np.array([], dtype=float)
                sample_shots = args.shots if args.shots > 0 else 1024
                print(
                    f"\nMPS has {qc.num_qubits} qubits (>20); skipping dense statevector "
                    f"and sampling {sample_shots} shots:"
                )
                for bitstr, cnt in sorted(
                    mps.sample(qc, shots=sample_shots, seed=args.seed).items(),
                    key=lambda kv: -kv[1],
                )[:16]:
                    print(f"  |{bitstr}>: {cnt} ({100.0 * cnt / sample_shots:.2f}%)")
        elif args.engine == "density_matrix":
            dm = DensityMatrixSimulator(max_qubits=max(8, qc.num_qubits))
            rho = dm.simulate_density_matrix(qc, noise_model=noise_model)
            probs = dm.get_probabilities(rho, noise_model=noise_model, num_qubits=qc.num_qubits)
        else:
            eval_qc = qc if Simulator._is_dynamic(qc) else Simulator._strip_terminal_measures(qc)
            state, mem = sim.simulate(eval_qc, seed=args.seed)
            probs = np.abs(state)**2
        print("Simulation complete.")
    except Exception as e:
        print(f"Error during simulation: {e}")
        sys.exit(1)

    # Output Results
    print("\nResults (Statevector Probabilities):")
    for i, prob in enumerate(probs):
        if prob > 1e-6:
            bin_str = format(i, f'0{qc.num_qubits}b')
            print(f"|{bin_str}>: {prob:.4f}")

    if mem:
        print("\nClassical Memory:")
        for name, values in mem.items():
            print(f"{name}: {values}")

    if noise_model is not None or args.transpile:
        esp = estimate_esp(qc, arch, noise_model)
        print(f"\nEstimated Success Probability (ESP): {esp*100:.2f}%")

    # 7. Shot-based sampling (with noise if configured)
    if args.shots > 0:
        print(f"\nSampling {args.shots} shots...")
        if args.engine == "mps":
            counts = MPSSimulator().sample(qc, shots=args.shots, seed=args.seed)
        elif args.engine == "density_matrix":
            counts = DensityMatrixSimulator(max_qubits=max(8, qc.num_qubits)).sample(
                qc, shots=args.shots, seed=args.seed, noise_model=noise_model
            )
        elif noise_model is not None:
            counts = sim.sample(qc, shots=args.shots, seed=args.seed, noise_model=noise_model)
        else:
            counts = sim.sample(qc, shots=args.shots, seed=args.seed, depol_prob=args.noise_depol)
        print("Measurement counts:")
        for bitstring, count in sorted(counts.items()):
            print(f"  |{bitstring}>: {count}")

    # 8. Expectation value (if requested)
    if obs is not None:
        try:
            phys_obs = (
                _map_observable_to_physical(obs, final_layout, logical_nqubits, qc.num_qubits)
                if args.transpile
                else obs
            )
            ev = sim.expectation_value(
                qc,
                phys_obs,
                seed=args.seed,
                noise_model=noise_model,
                method="density_matrix" if args.engine == "density_matrix" else "auto",
                shots=args.shots if args.shots > 0 else 1024,
                include_readout=bool(noise_model and noise_model._readout_errors),
            )
            print(f"\nExpectation value <{args.expectation}>: {ev:.6f}")
            if args.zne and noise_model is not None and noise_model.has_noise():
                zne_res = apply_zne(
                    qc,
                    phys_obs,
                    sim,
                    noise_model,
                    extrapolation=args.zne_extrapolation,
                    mitigate_readout=args.mitigate_readout,
                    shots=args.shots if args.shots > 0 else 1024,
                    neyman_shots=args.neyman,
                    seed=args.seed,
                    return_details=True,
                )
                print(
                    f"ZNE Mitigated ({args.zne_extrapolation}): {zne_res.mitigated_value:.6f} "
                    f"(scales={[round(x, 3) for x in zne_res.effective_scales]})"
                )
        except Exception as e:
            print(f"Error computing expectation value: {e}")

    # 8. Visualize (Optional)
    if args.visualize:
        print("\nDisplaying visualizations...")
        try:
            import matplotlib.pyplot as plt
            from qvm.visual import plot_circuit, plot_histogram
            plot_circuit(qc, title="Quantum Circuit")
            plot_histogram(probs, title="Statevector Probabilities")
            plt.show()
        except ImportError:
            print("Visualization requires matplotlib: pip install 'quantum-virtual-machine[viz]'")
        except Exception as e:
            print(f"Error visualizing: {e}")

if __name__ == "__main__":
    main()
