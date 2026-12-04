# Contributing to SatDesign Studio

We welcome pull requests from aerospace systems engineers, thermal/structural analysts, WebGL developers, and AI4S researchers!

## Core Engineering Principles

1. **Zero Python Third-Party Dependencies**: Keep `satdesign/` runnable on pure Python 3.10+ stdlib so any engineer can launch it offline in 10 seconds.
2. **Primary Handbook Grounding**: Every physics change must cite a handbook equation or standard (e.g., SMAD, Gilmore, ECSS-E-HB-31-01, Vallado, ITU-R P.618) — no arbitrary magic tuning constants.
3. **Honest Phase 0/A Scope**: Disclose uncertainty bounds clearly; never overclaim conceptual solvers as flight-qualification substitutes for Nastran, Thermal Desktop, or Geant4.

## Local Development Loop

```bash
# 1. Start local studio server
python3 -m satdesign.server --host 127.0.0.1 --port 8785

# 2. Run all 17 unit tests (offline, ~6s)
SATDESIGN_DISABLE_LLM=1 python3 -m unittest discover -s tests -v

# 3. Validate frontend & DSH plugin syntax
npm run check
```

## High-Impact Areas for PRs

- **COTS Component Catalog (`data/cots_catalog.json`)**: Verified commercial 3U/6U/12U CubeSat & 50–300 kg microsat datasheets with real public STL meshes.
- **Thermal / Structural Solvers (`satdesign/solvers/`)**: View-factor radiation improvements, CalculiX `.inp` 3D shell export refinements, and heat-pipe/radiator trade models.
- **Benchmarking**: Validate PRs against [`AstroUpLab/satdesign-bench`](https://github.com/AstroUpLab/satdesign-bench) before opening a pull request.
