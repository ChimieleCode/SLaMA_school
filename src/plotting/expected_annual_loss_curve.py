"""
Plot of the expected annual loss (PAM) curve.

`plot_PAM` draws the loss ratio [-] against the annual frequency [1/year] returned by `compute_PAM`.

Changes from Michele's original implementation (commit 1a29efe):
- `save_path` is optional (`None` displays the figure, as the docstring already said).
- Docstring in Google style; f-string without placeholders removed from the title.
"""
from pathlib import Path
from typing import Any

import matplotlib.pyplot as plt


def plot_PAM(pam_dct: dict, color: Any, save_path: Path | None = None) -> None:
    """
    Plots the PAM starting from the output PAM dictionary

    Args:
        pam_dct (dict): PAM data as outputted by `compute_PAM` ('frequencies' and 'loss_ratios')
        color (Any): color of the pam curve, as defined by matplotlib
        save_path (Path, optional): path where the figure is saved; if omitted, the figure is displayed

    Returns:
        None
    """
    plt.plot(
        pam_dct['frequencies'],
        pam_dct['loss_ratios'],
        color=color
    )
    plt.title('PAM')
    plt.ylabel('CR [%]')
    plt.xlabel('MAF [-]')
    plt.xlim(left=0, right=0.1)
    plt.ylim(bottom=0, top=1.)
    plt.grid(
        True,
        linestyle='--'
    )
    if save_path is not None:
        plt.savefig(save_path)
    else:
        plt.show()

    plt.clf()
