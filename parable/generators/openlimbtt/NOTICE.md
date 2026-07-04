# Notice: contents of this directory only

This directory (`parable/generators/openlimbtt/`) contains code and data derived from
[abel-research/OpenLimbTT](https://github.com/abel-research/OpenLimbTT) (`version-2025-07`).

**This license/attribution notice applies only to the contents of this directory.**
No other part of this repository is affected by it.

## What's here

- `data/Mean-Limb.stl`, `data/Components16.npy`, `data/LR.pkl` — vendored, unmodified copies of
  OpenLimbTT's statistical shape model (mean limb shape, PCA component/mode matrix, and a linear
  regression model mapping skin-only PCA coefficients to full-model (skin+bone) coefficients).
- `model.py` — reconstruction logic adapted from OpenLimbTT's `Generate Random Synthetic Model.py`,
  fixing two bugs found in the original (an unparenthesized vertex-sum statement that silently
  dropped PCA modes 3-32 from the reconstruction, and unseeded random sampling).

## Licensing

- **Code**: OpenLimbTT's own scripts are MIT-licensed (`abel-research/OpenLimbTT`'s `CODE-LICENSE`).
- **Data**: the STL mesh, `.npy` component matrix, and `.pkl` regression model are licensed
  **CC BY-SA 4.0** (`abel-research/OpenLimbTT`'s `DATA-LICENSE`) — see `LICENSE` in this directory
  for the full text. This means any redistribution of these data files, or of data *derived* from
  them (e.g. synthetic meshes this code generates), must carry attribution and be shared under the
  same license terms.

Everything in this directory — including the adapted `model.py` — is treated as covered by
CC BY-SA 4.0 for simplicity, rather than separating the MIT-licensed code from the CC-BY-SA-licensed
data. Do not add unrelated/proprietary code to this directory.

## Attribution

OpenLimbTT statistical shape model, `version-2025-07`, by Fiona Sunderland et al.,
University of Southampton — https://github.com/abel-research/OpenLimbTT

Citation: Sunderland, F. et al. (2025). *A statistical shape model of the residuum for prosthetic
socket design.* Data-Centric Engineering. DOI: [10.1017/dce.2025.10019](https://doi.org/10.1017/dce.2025.10019)
