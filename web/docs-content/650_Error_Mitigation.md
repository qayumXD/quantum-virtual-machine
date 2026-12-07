---
title: Error mitigation
group: Concepts
order: 65
summary: Readout correction, zero-noise extrapolation, Neyman shot splits, and the help-versus-harm model Pre-Flight uses to decide whether ZNE is worth it.
---
# Error mitigation

*Error mitigation* reduces the effect of noise on *averages*, such as an energy or an expectation value ⟨H⟩, without fixing the hardware. QVM offers two techniques, plus a way to spend shots wisely and a model that says when mitigation is worth it. For a hands-on walk-through, see [Tutorial 7: Should I use ZNE?](/docs/770_Tutorial_Should_I_Use_ZNE).

## Readout error mitigation (REM)

Each qubit's readout errors form a 2×2 *confusion matrix*: how often a true 0 is recorded as 1, and the other way round. QVM inverts each qubit's matrix and applies the inverses to the measured probabilities, undoing the misreads on average. It is cheap, needs no extra circuits, and is on by default (**Readout REM** in Studio).

REM only corrects readout. Gate errors during the circuit are untouched; that is what ZNE is for.

## Zero-noise extrapolation (ZNE)

ZNE measures the same quantity at deliberately *higher* noise and extrapolates back to zero noise:

1. **Amplify noise by folding.** A gate $U$ is replaced by $U\,(U^\dagger U)^k$. In a perfect world that changes nothing, but on hardware each copy adds error, so the noise grows by a known factor $\lambda$. QVM folds one-qubit and multi-qubit gates in separate, proportional groups (*arity-stratified* folding), so a fractional $\lambda$ does not over-weight one kind of gate.
2. **Measure** at $\lambda = 1, 2, 3$.
3. **Fit and extrapolate** to $\lambda = 0$ with a straight line (**Linear**, least squares), a decaying curve (**Exponential**, the default), or a polynomial through every point (**Richardson**).

ZNE needs a noisy device and an observable, and it only works on circuits without mid-circuit measurements; folding a measurement would change the experiment. When ZNE runs, Studio shows the **Zero-Noise Extrapolation (ZNE) Fit** chart and both the mitigated and raw values.

## The catch: ZNE makes results noisier

The extrapolated value is a weighted sum of the measured ones, $E_0 = \sum_j w_j E(\lambda_j)$. For a straight-line fit through $\lambda = 1, 2, 3$ the weights are

$$w = \left(\tfrac{4}{3},\ \tfrac{1}{3},\ -\tfrac{2}{3}\right).$$

Shot noise in each $E(\lambda_j)$ is multiplied by these weights. Splitting a fixed shot budget evenly across the three points makes the final estimate's variance $3\sum_j w_j^2 = 7$ times larger than spending every shot on the unmitigated circuit. That is the price you pay for removing bias.

## Neyman shot allocation

Instead of an even split, give each point shots in proportion to $|w_j|$. This is *Neyman allocation*, and it is the split with the smallest final variance. For $\lambda = 1, 2, 3$ that means 57% of the shots at ×1, 14% at ×2 and 29% at ×3. The variance multiplier drops from 7 to $\left(\sum_j |w_j|\right)^2 = 49/9 \approx 5.44$, which saves about **22%** of the shots for the same precision. Turn it on with **Neyman Shots** in Studio.

## Help or harm? The decision model

Pre-Flight's **ZNE Help-vs-Harm** panel compares the expected total error (root-mean-square error, RMSE) of the two options at your shot budget $N$:

$$\text{RMSE}_{\text{raw}} = \sqrt{b_{\text{raw}}^2 + \frac{v}{N}}, \qquad \text{RMSE}_{\text{ZNE}} = \sqrt{b_{\text{ZNE}}^2 + \frac{M\,v}{N}}$$

- $b$ is the *bias* left over: large without ZNE, smaller with it.
- $v$ is the single-shot variance of your observable.
- $M$ is the variance multiplier above (7 with an even split, about 5.44 with Neyman).

ZNE helps once $N$ is large enough that its smaller bias outweighs its extra variance. The *break-even* shot count is

$$N^{*} = \frac{(M-1)\,v}{b_{\text{raw}}^2 - b_{\text{ZNE}}^2}.$$

Below $N^{*}$, Pre-Flight says **Skip ZNE: plain shots win**; above it, **Use ZNE** (or **Use readout correction + ZNE** when readout errors matter too). Where possible, QVM measures the biases exactly with the density-matrix engine. The small range shown next to the break-even count shows how it moves if the leftover bias is 25% larger or smaller than estimated. The **Shot budget** slider under the panel draws both RMSE curves for any shot count from 50 to 100,000, with the price of one run (see [Pre-Flight checks](/docs/040_PreFlight_Checks)).

## Rules of thumb

- Start with REM: it is nearly free.
- Use ZNE for expectation values when you can afford shots well above the break-even point.
- Mitigation corrects *averages*; it does not make individual shots right.
