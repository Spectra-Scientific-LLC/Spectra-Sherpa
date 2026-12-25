# Peak Finding and Library Comparison

Use **Peak Detection** in Analysis Starter to locate candidate bands. To
compare spectra with references, connect spectra to **Compare vs. Library**.
The library comparison uses spectral intensities across the overlap, so keep
the spectral output available alongside the peak table.

## Peak Finding

Check the axis units and sampling interval first. The detector finds local
maxima. If absorption bands point down in transmittance, convert to absorbance
before looking for absorption maxima.

| Setting | How to choose it |
| --- | --- |
| **Prominence** | Compare the rise above the surrounding baseline for blank fluctuations and the weakest band you need. Try a value between them in signal units. |
| **Minimum Height** | Use an absolute signal cutoff only when baselines agree. A raised baseline can push noise above this cutoff. |
| **Minimum Distance** | Set the minimum separation in points. Keep it small enough to retain both members of a known doublet. |
| **Expected Width** | This is a minimum width at half prominence in points. Use a narrow reference band to check that you retain real peaks while rejecting spikes. |
| **Consensus Tolerance** | Set the maximum span of grouped positions across spectra in axis units. Use repeat scans to estimate the span for one band. |

For example, on a uniform grid spaced 2 cm⁻¹ apart, two maxima 8 cm⁻¹ apart
are four points apart. A minimum distance of five would suppress one. If one
band shifts from 1000 to 1002 cm⁻¹ across replicates, a consensus tolerance
of 2 cm⁻¹ allows those positions in the same group.

Inspect **Peak Plot** against a blank and a low-level reference. In the
**Per-spectrum Peak Matrix**, a missing detected position means no peak
passed the filters. The magnitude at the group position is still measured
near the consensus guide. Treating it as a detected peak would inflate
detection frequency.

## Library Comparison

1. Connect **Sample Spectra** and **Library Spectra**. Check axis units,
   measurement mode, resolution and baseline treatment.
2. In **HQI Mode**, use whole-spectrum matching for a predominantly pure
   sample. Try band-limited matching to screen mixtures. A **Diagnostic Band
   Threshold** of 0.2 uses a cutoff of 20% of the library peak intensity.
3. Review **Library Ranking** and the **HQI Report** together. Compare the top
   candidates at bands that distinguish them. Inspect overlap coverage, point
   count and any baseline warning before interpreting a high hit quality
   index (HQI).
4. Test the review thresholds on known positives and similar non-members.
   Auto-selection flags a candidate for review. Record the library source,
   matching mode and spectral range with any tentative assignment.

If two references share a strong band and the distinguishing band falls
outside the measured range, report the ambiguity. Extending the range can
resolve it. Lowering the acceptance threshold cannot.

See [Peak and library nodes](../nodes/exploratory.md#peak-and-library-nodes)
for the full control definitions and measurement columns.
