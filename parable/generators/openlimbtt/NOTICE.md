# Notice: contents of this directory only

This directory (`parable/generators/openlimbtt/`) contains code and data derived from
[abel-research/OpenLimbTT](https://github.com/abel-research/OpenLimbTT) (`version-2025-07`).

**This attribution notice applies only to the contents of this directory.**
No other part of this repository is affected by it.

## What's here

- `data/Mean-Limb.stl`, `data/Components16.npy`, `data/LR.pkl` — vendored, unmodified copies of
  OpenLimbTT's statistical shape model (mean limb shape, PCA component/mode matrix, and a linear
  regression model mapping skin-only PCA coefficients to full-model (skin+bone) coefficients).
  **CC BY-SA 4.0** — see Licensing below.
- `model.py` — reconstruction logic adapted from OpenLimbTT's `Generate Random Synthetic Model.py`,
  fixing two bugs found in the original (an unparenthesized vertex-sum statement that silently
  dropped PCA modes 3-32 from the reconstruction, and unseeded random sampling).
  **BSD 2-Clause** (this repo's license), with upstream's MIT notice retained.

## Licensing

Upstream dual-licenses, and this directory follows the same split rather than collapsing it:

- **`data/` — CC BY-SA 4.0.** The STL mesh, `.npy` component matrix, and `.pkl` regression
  model are licensed **CC BY-SA 4.0** (`abel-research/OpenLimbTT`'s `DATA-LICENSE`) — see
  `LICENSE` in this directory for the full text. **This is the only part of this repository
  not under the repo's BSD 2-Clause License.**
- **`model.py` — BSD 2-Clause, with upstream's MIT notice retained.** OpenLimbTT's own
  scripts are MIT-licensed (`abel-research/OpenLimbTT`'s `CODE-LICENSE`). MIT permits
  redistribution under other terms provided the notice survives, so the adapted `model.py`
  carries the repo's BSD 2-Clause License with the upstream MIT attribution kept in its
  header. It contains none of the licensed data — it loads it from `data/` at runtime.

> **Earlier versions of this file treated the whole directory as CC BY-SA 4.0 "for
> simplicity."** That was more restrictive than upstream requires, and it is no longer the
> case. The scoping above is what applies.

### What ShareAlike actually obliges

ShareAlike attaches to **Adapted Material** — derivatives of the licensed data — not to
anything that merely sits alongside it. Including this directory inside a larger application
does not pull that application under CC BY-SA; this is materially unlike the GPL.

The obligation that does bite: **synthetic meshes generated from this shape model are
plausibly Adapted Material.** Redistributing them — as a published dataset, as a paper's
supplementary data, or to customers of a commercial product — may require attribution and
ShareAlike terms. That follows the data and its outputs regardless of whether the code using
it is public or private.

This is a description of how the licenses are written, not legal advice. Get counsel before
commercially distributing generated meshes.

### Rules for this directory

Do not add unrelated or proprietary code here. Import into it only through
`generators/openlimbtt_adapter.py`.

## Attribution

OpenLimbTT statistical shape model, `version-2025-07`, by Fiona Sunderland et al.,
University of Southampton — https://github.com/abel-research/OpenLimbTT

Citation: Sunderland, F. et al. (2025). *A statistical shape model of the residuum for prosthetic
socket design.* Data-Centric Engineering. DOI: [10.1017/dce.2025.10019](https://doi.org/10.1017/dce.2025.10019)
