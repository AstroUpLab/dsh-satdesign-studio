#!/usr/bin/env python3
"""Standalone AI4S Transient Thermal GNN / MPNN Training Script.

Runs immediately on pure Python (trains & saves Native MPNN Physics Surrogate + JSONL Graph Dataset).
When PyTorch (`torch`) is installed, also trains a real Message-Passing Graph Neural Network (ThermalGNN)
and saves `thermal_gnn.pt` ready for GPU/NVIDIA PhysicsNeMo scale-up.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from satdesign.ai4s_trainer import run_ai4s_surrogate_training
from satdesign.pipeline import run_design_pipeline


def _train_optional_pytorch_gnn(dataset_jsonl: Path, out_pt: Path, epochs: int = 120) -> None:
    """Train a 2-layer PyTorch Message-Passing ThermalGNN if `torch` is available."""
    try:
        import torch
        import torch.nn as nn
    except ImportError:
        print("[Info] PyTorch not installed; native MPNN surrogate checkpoint was trained & saved.")
        print("       Install `pip install -e '.[ai4s]'` to also export PyTorch ThermalGNN (`thermal_gnn.pt`).")
        return

    graphs = [json.loads(line) for line in dataset_jsonl.read_text(encoding="utf-8").splitlines() if line.strip()]
    in_dim = len(graphs[0]["nodes"][0]["features"])

    class ThermalMessagePassingGNN(nn.Module):
        def __init__(self, node_dim: int, hidden: int = 48) -> None:
            super().__init__()
            self.enc = nn.Sequential(nn.Linear(node_dim, hidden), nn.SiLU(), nn.Linear(hidden, hidden))
            self.msg1 = nn.Sequential(nn.Linear(hidden * 2 + 2, hidden), nn.SiLU(), nn.Linear(hidden, hidden))
            self.upd1 = nn.Sequential(nn.Linear(hidden * 2, hidden), nn.SiLU())
            self.head = nn.Linear(hidden, 2)  # [T_peak_c, T_min_c]

        def forward(self, x: torch.Tensor, edges: list[dict]) -> torch.Tensor:
            h = self.enc(x)
            agg = torch.zeros_like(h)
            for e in edges:
                u, v = e["src"], e["dst"]
                ef = torch.tensor([e["dist_m"], e["g_est"]], dtype=x.dtype, device=x.device)
                m_uv = self.msg1(torch.cat([h[u], h[v], ef]))
                m_vu = self.msg1(torch.cat([h[v], h[u], ef]))
                agg[u] = agg[u] + m_vu
                agg[v] = agg[v] + m_uv
            h = h + self.upd1(torch.cat([h, agg], dim=-1))
            return self.head(h)

    model = ThermalMessagePassingGNN(in_dim)
    opt = torch.optim.Adam(model.parameters(), lr=3e-3, weight_decay=1e-4)
    loss_fn = nn.MSELoss()

    split = max(1, int(len(graphs) * 0.8))
    train_g, val_g = graphs[:split], graphs[split:]

    for ep in range(1, epochs + 1):
        model.train()
        total_loss = 0.0
        for g in train_g:
            x = torch.tensor([n["features"] for n in g["nodes"]], dtype=torch.float32)
            y = torch.tensor([[n["target_t_peak_c"], n["target_t_min_c"]] for n in g["nodes"]], dtype=torch.float32)
            opt.zero_grad()
            loss = loss_fn(model(x, g["edges"]), y)
            loss.backward()
            opt.step()
            total_loss += float(loss.item())
        if ep % 30 == 0 or ep == epochs:
            model.eval()
            with torch.no_grad():
                val_errs = []
                for g in val_g:
                    x = torch.tensor([n["features"] for n in g["nodes"]], dtype=torch.float32)
                    y = torch.tensor([[n["target_t_peak_c"], n["target_t_min_c"]] for n in g["nodes"]], dtype=torch.float32)
                    val_errs.append(float((model(x, g["edges"]) - y).abs().mean().item()))
            print(f"[PyTorch ThermalGNN] epoch={ep:3d} train_mse={total_loss/len(train_g):.3f} val_mae={sum(val_errs)/max(1,len(val_errs)):.2f} C")

    torch.save({"state_dict": model.state_dict(), "in_dim": in_dim}, out_pt)
    print(f"[PyTorch ThermalGNN] Saved checkpoint to {out_pt}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Train AI4S Transient Thermal Surrogate (MPNN / PyTorch GNN)")
    parser.add_argument("--samples", type=int, default=40, help="Number of randomized 3D layouts to simulate")
    parser.add_argument("--out-dir", type=str, default="outputs/ai4s_models", help="Output directory")
    parser.add_argument("--epochs", type=int, default=120, help="PyTorch GNN epochs (when torch is installed)")
    args = parser.parse_args()

    design = run_design_pipeline()
    out_dir = Path(args.out_dir)
    report = run_ai4s_surrogate_training(design, num_samples=args.samples, out_dir=out_dir)

    print("=" * 72)
    print("AI4S Transient Thermal Surrogate Training Summary")
    print("=" * 72)
    print(f"Backend       : {report['backend']}")
    print(f"Samples       : {report['num_samples']} layouts ({report['train_graphs']} train / {report['val_graphs']} val)")
    print(f"Data Gen Time : {report['dataset_gen_ms']} ms ({report['avg_transient_ode_ms']} ms/layout)")
    print(f"Val T_peak    : MAE={report['val_peak_mae_c']} C | RMSE={report['val_peak_rmse_c']} C | R2={report['val_peak_r2']}")
    print(f"Val T_min     : MAE={report['val_min_mae_c']} C | RMSE={report['val_min_rmse_c']} C | R2={report['val_min_r2']}")
    for k, v in report["saved_files"].items():
        print(f"Saved {k:15s}: {v}")

    if "dataset_jsonl" in report["saved_files"]:
        _train_optional_pytorch_gnn(Path(report["saved_files"]["dataset_jsonl"]), out_dir / "thermal_gnn.pt", epochs=args.epochs)


if __name__ == "__main__":
    main()
