"""Quantum Approximate Optimization Algorithm (QAOA) implementation.

Imported from qOptiSolve (migration_inbox/qOptiSolve/src/qoptisolve/qaoa.py).

# SIMULATION ONLY — this module uses Qiskit Aer simulator, not real quantum hardware.
"""

from collections.abc import Callable
from typing import TYPE_CHECKING

import numpy as np
from qiskit import QuantumCircuit, transpile
from qiskit.circuit import Parameter
from qiskit_aer import Aer

from .canonical import maxcut_to_qubo, portfolio_to_qubo

# Optimizers location differs across Qiskit versions; provide robust imports with fallbacks
try:  # Qiskit Algorithms as separate package (newer)
    from qiskit_algorithms.optimizers import COBYLA, SPSA  # type: ignore
except Exception:  # Older Qiskit (pre-1.0)
    try:
        from qiskit.algorithms.optimizers import COBYLA, SPSA  # type: ignore
    except Exception:
        try:
            from scipy.optimize import minimize  # type: ignore
        except Exception:  # pragma: no cover
            minimize = None  # type: ignore

        class COBYLA:  # type: ignore
            def __init__(self, maxiter: int = 100):
                self.maxiter = maxiter

            def minimize(self, fun: Callable[[np.ndarray], float], x0: np.ndarray):
                if minimize is None:
                    best_x = np.array(x0, dtype=float)
                    best_val = float(fun(best_x))
                    for _i in range(self.maxiter):
                        candidate = best_x + np.random.uniform(-0.1, 0.1, size=best_x.shape)
                        val = float(fun(candidate))
                        if val < best_val:
                            best_x, best_val = candidate, val
                    return type("Result", (), {"x": best_x, "fun": best_val, "nfev": self.maxiter})
                res = minimize(fun, x0, method="COBYLA", options={"maxiter": self.maxiter})  # type: ignore
                return res

        class SPSA:  # type: ignore
            def __init__(self, maxiter: int = 100):
                self.maxiter = maxiter

            def minimize(self, fun: Callable[[np.ndarray], float], x0: np.ndarray):
                best_x = np.array(x0, dtype=float)
                best_val = float(fun(best_x))
                for _i in range(self.maxiter):
                    step = np.random.uniform(-0.2, 0.2, size=best_x.shape)
                    candidate = best_x + step
                    val = float(fun(candidate))
                    if val < best_val:
                        best_x, best_val = candidate, val
                return type("Result", (), {"x": best_x, "fun": best_val, "nfev": self.maxiter})

if TYPE_CHECKING:
    from .problems import MaxCutProblem, PortfolioProblem




def interpolate_parameters(gammas, betas):
    """INTERP warm start: seed depth p+1 from the optimum found at depth p.

    Zhou et al., "Quantum Approximate Optimization Algorithm: Performance,
    Mechanism, and Implementation on Near-Term Devices" (2020). Optimal QAOA
    parameter schedules vary smoothly with depth, so linear interpolation of
    the depth-p schedule starts depth p+1 far closer than a fresh random draw.
    """
    def _interp(values):
        n = len(values)
        padded = [0.0] + list(values) + [0.0]
        return [((i - 1) / n) * padded[i - 1] + ((n - i + 1) / n) * padded[i]
                for i in range(1, n + 2)]

    return _interp(gammas), _interp(betas)


class QAOA:
    """Quantum Approximate Optimization Algorithm implementation.

    # SIMULATION ONLY — uses Qiskit Aer simulator backend.
    """

    def __init__(self, backend_name: str = 'qasm_simulator', shots: int = 1000,
                 seed: int | None = None):
        """Initialize QAOA solver.

        Args:
            backend_name: Quantum backend to use
            shots: Number of shots for measurement
            seed: Fixes the starting parameters and the sampled shots, so the
                same calls on a new solver give the same result. SPSA draws its
                steps from its own package, which this does not reach.
        """
        self.backend_name = backend_name
        self.shots = shots
        self._rng = np.random.default_rng(seed)
        self.backend = Aer.get_backend(backend_name)

    def _sample(self, circuit: QuantumCircuit) -> dict[str, int]:
        """Run a bound circuit and return how often each outcome was measured."""
        compiled = transpile(circuit, self.backend,
                             seed_transpiler=int(self._rng.integers(2**31)))
        return self.backend.run(
            compiled, shots=self.shots,
            seed_simulator=int(self._rng.integers(2**31))).result().get_counts()

    def create_portfolio_circuit(self, problem: 'PortfolioProblem', p: int = 1,
                                 budget: int = None, risk_aversion: float = 1.0,
                                 penalty: float = None) -> QuantumCircuit:
        """QAOA circuit for binary portfolio selection.

        `budget` is required: it is the number of assets to hold, and without
        it the problem is not the one being solved. The previous version took
        no budget at all, and its cost layer never read `problem.returns` --
        see `_add_cost_hamiltonian` for what it encoded instead.

        The Hamiltonian comes from `portfolio_to_qubo`, so this circuit and
        `solve_portfolio`'s scoring are the same objective by construction.
        """
        if budget is None:
            raise ValueError(
                "budget is required: binary portfolio selection needs the "
                "number of assets to hold, and the budget penalty is part of "
                "the objective the circuit has to encode")

        n_qubits = problem.n_assets

        # No explicit classical register: measure_all() adds its own ("meas").
        # Declaring one here as well produced a circuit with 2n clbits, only n
        # of which were ever written, and a counts key of the form "1000 0000".
        # _bits_from_counts_key strips the space and takes the first n bits of
        # the reversed string -- which was the never-written register. Every
        # outcome decoded to all-zeros. See tests/test_qaoa_oracle.py.
        qc = QuantumCircuit(n_qubits)
        qc.h(range(n_qubits))

        ising = portfolio_to_qubo(problem, budget=budget,
                                  risk_aversion=risk_aversion,
                                  penalty=penalty).to_ising()

        for layer in range(p):
            gamma = Parameter(f'γ_{layer}')
            self._add_cost_hamiltonian(qc, ising, gamma)

            beta = Parameter(f'β_{layer}')
            self._add_mixing_hamiltonian(qc, beta)

        qc.measure_all()

        return qc

    def create_maxcut_circuit(self, problem: 'MaxCutProblem', p: int = 1) -> QuantumCircuit:
        """Create QAOA circuit for Max-Cut problem.

        Args:
            problem: Max-Cut problem instance
            p: QAOA depth parameter

        Returns:
            Quantum circuit implementing QAOA
        """
        n_qubits = problem.n_nodes

        # See create_portfolio_circuit: measure_all() supplies the register.
        qc = QuantumCircuit(n_qubits)
        qc.h(range(n_qubits))

        ising = maxcut_to_qubo(problem).to_ising()

        for layer in range(p):
            gamma = Parameter(f'γ_{layer}')
            self._add_cost_hamiltonian(qc, ising, gamma)

            beta = Parameter(f'β_{layer}')
            self._add_mixing_hamiltonian(qc, beta)

        qc.measure_all()

        return qc

    def _add_cost_hamiltonian(self, qc: QuantumCircuit, ising, gamma: Parameter):
        """exp(-i gamma H_C) for H_C = sum h_i Z_i + sum J_ij Z_i Z_j.

        Driven by the Ising form from src/optimization/canonical.py, so the
        circuit and the objective have a single definition and cannot disagree.

        That is not a tidiness argument. The portfolio cost layer was written
        by hand and encoded something else entirely. It read only
        `covariances` and never `returns`, so expected return -- half the
        objective -- was absent from the circuit. It looped over ordered pairs
        `(i, j)` and `(j, i)`, applying every coupling twice. And it emitted a
        bare `rz` carrying the *pair* coefficient before each CX, adding a
        single-qubit term proportional to the covariance row sum that appears
        in no formulation of the problem. There was no budget constraint at
        all. Meanwhile `solve_portfolio` scored its samples by a Sharpe ratio.
        Circuit and scorer optimised different functions and nothing said so.

        Max-Cut is unaffected by the move: its Ising form has h_i = 0 exactly
        -- the linear and quadratic contributions cancel -- and J_ij = w_ij/2,
        so `rz(2 * J * gamma)` is `rz(w * gamma)`, gate for gate what the
        hand-written version emitted. tests/test_qaoa_oracle.py pins that.
        """
        for i, h in ising.h.items():
            qc.rz(2.0 * h * gamma, i)
        for (i, j), coupling in ising.J.items():
            qc.cx(i, j)
            qc.rz(2.0 * coupling * gamma, j)
            qc.cx(i, j)

    def _add_mixing_hamiltonian(self, qc: QuantumCircuit, beta: Parameter):
        """Add mixing Hamiltonian to circuit."""
        n_qubits = qc.num_qubits
        for i in range(n_qubits):
            qc.rx(2 * beta, i)

    def _bits_from_counts_key(self, key: str, num_qubits: int) -> np.ndarray:
        """Decode a counts key. Delegates to the single shared implementation.

        There were two decoders in this repository and only one was correct.
        `src/optimization/objective.py` holds the canonical one so they cannot
        drift; this wrapper exists only to keep the ndarray return type the
        solvers below already expect.
        """
        from .objective import bits_from_counts_key
        return np.asarray(bits_from_counts_key(key, num_qubits), dtype=int)

    def solve_portfolio(self, problem: 'PortfolioProblem', p: int = 1,
                        budget: int = None, risk_aversion: float = 1.0,
                        penalty: float = None, optimizer: str = 'SPSA',
                        max_iter: int = 100) -> dict:
        """Solve binary portfolio selection with QAOA.

        Both the circuit and the objective being minimised come from the same
        `portfolio_to_qubo`. Previously they did not: the circuit encoded a
        doubled covariance with a spurious linear term and no returns, while
        this method scored samples by -return/risk. Two different functions,
        optimised against each other, reported as one result.
        """
        qubo = portfolio_to_qubo(problem, budget=budget,
                                 risk_aversion=risk_aversion, penalty=penalty)
        qc = self.create_portfolio_circuit(problem, p, budget=budget,
                                           risk_aversion=risk_aversion,
                                           penalty=penalty)
        param_list = list(qc.parameters)

        def _energies(counts):
            for bitstring, count in counts.items():
                bits = self._bits_from_counts_key(bitstring, problem.n_assets)
                yield qubo.energy(bits), count, bits

        def cost_function(params):
            bound_qc = qc.assign_parameters(
                {par: float(val) for par, val in zip(param_list, params, strict=True)},
                inplace=False)
            counts = self._sample(bound_qc)
            total = sum(counts.values())
            return sum(e * c for e, c, _ in _energies(counts)) / total

        if optimizer == 'SPSA':
            opt = SPSA(maxiter=max_iter)
        elif optimizer == 'COBYLA':
            opt = COBYLA(maxiter=max_iter)
        else:
            raise ValueError(f"Unknown optimizer: {optimizer}")

        initial_params = self._rng.uniform(0, 2 * np.pi, 2 * p)
        result = opt.minimize(cost_function, initial_params)

        final_qc = qc.assign_parameters(
            {par: float(val) for par, val in zip(param_list, result.x, strict=True)},
            inplace=False)
        final_counts = self._sample(final_qc)

        best_energy, _, best_allocation = min(_energies(final_counts),
                                              key=lambda t: t[0])

        return {
            'allocation': best_allocation,
            'selected_assets': [int(i) for i, b in enumerate(best_allocation) if b],
            'objective_energy': float(best_energy),
            'budget': budget,
            'optimal_params': result.x,
            'convergence': result.nfev,
            'circuit': final_qc,
            'counts': final_counts,
        }

    def solve_maxcut(self, problem: 'MaxCutProblem', p: int = 1,
                     optimizer: str = 'COBYLA', max_iter: int = 100,
                     restarts: int = 1, warm_start: bool = False) -> dict:
        """Solve Max-Cut with QAOA.

        `warm_start` builds the schedule layer by layer, seeding depth d from
        the interpolated optimum at depth d-1 (see `interpolate_parameters`).
        **It defaults off, because it was measured not to help.**

        That default is worth explaining, because the opposite conclusion was
        reached first and was wrong. A single run showed the approximation
        ratio climbing 0.719 (p=1) -> 0.775 (p=3) and then falling to 0.724 at
        p=4, which looked exactly like an optimiser losing a larger landscape --
        the textbook motivation for INTERP. Repeating it over 4 instances x 2
        initialisations gave:

            p=2   cold 0.759   warm 0.767      (sd ~0.06)
            p=4   cold 0.765   warm 0.738      (sd ~0.05)
            p=6   cold 0.785   warm 0.771      (sd ~0.03)

        Every difference is inside one standard deviation, and warm start is
        behind at p=4 and p=6. The p=4 dip was run-to-run noise, not a
        systematic failure. What does help, modestly and monotonically, is
        depth itself: 0.759 -> 0.765 -> 0.785 from p=2 to p=6.

        The option stays because it is correctly implemented and is standard
        practice at depths beyond what is tested here; it is simply not on by
        default on the strength of evidence that does not exist.

        `restarts` takes the best of N independent initialisations. Both
        settings are reported in the result, so a number can be reproduced.

        The objective minimised is the QUBO energy expectation -- the same
        objective the circuit encodes -- not a separate scoring function.
        """
        qubo = maxcut_to_qubo(problem)

        def expectation(counts) -> float:
            total = sum(counts.values())
            return sum(
                c * qubo.energy(self._bits_from_counts_key(k, problem.n_nodes))
                for k, c in counts.items()) / total

        def make_optimizer():
            if optimizer == 'SPSA':
                return SPSA(maxiter=max_iter)
            if optimizer == 'COBYLA':
                return COBYLA(maxiter=max_iter)
            raise ValueError(f"Unknown optimizer: {optimizer}")

        best_params = None
        qc = param_list = outcome = None

        for depth in (range(1, p + 1) if warm_start else (p,)):
            qc = self.create_maxcut_circuit(problem, p=depth)
            param_list = list(qc.parameters)

            def cost_function(params, _qc=qc, _pl=param_list):
                bound = _qc.assign_parameters(
                    {par: float(v) for par, v in zip(_pl, params, strict=True)},
                    inplace=False)
                counts = self._sample(bound)
                return expectation(counts)

            if best_params is None:
                seeds = [self._rng.uniform(0, 2 * np.pi, 2 * depth)
                         for _ in range(max(1, restarts))]
            else:
                half = len(best_params) // 2
                g, b = interpolate_parameters(best_params[:half],
                                              best_params[half:])
                seeds = [np.array(g + b)]

            outcome = min((make_optimizer().minimize(cost_function, s0)
                           for s0 in seeds), key=lambda r: r.fun)
            best_params = list(outcome.x)

        final_qc = qc.assign_parameters(
            {par: float(v) for par, v in zip(param_list, best_params, strict=True)},
            inplace=False)
        final_counts = self._sample(final_qc)

        best_partition, best_cut = None, float("-inf")
        for bitstring in final_counts:
            bits = self._bits_from_counts_key(bitstring, problem.n_nodes)
            value = qubo.cut_value(bits)
            if value > best_cut:
                best_partition, best_cut = bits, value

        return {
            'partition': best_partition,
            'cut_value': float(best_cut),
            'expectation_cut': float(-expectation(final_counts)),
            'optimal_params': np.array(best_params),
            'final_cost': float(outcome.fun),
            'convergence': outcome.nfev,
            'depth': p,
            'optimizer': optimizer,
            'restarts': restarts,
            'warm_start': warm_start,
            'circuit': final_qc,
            'counts': final_counts,
        }
