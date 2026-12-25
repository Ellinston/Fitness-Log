from datetime import timedelta

from modules.weight import trend_data


def draw_weight(records, output):
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.dates import AutoDateLocator, ConciseDateFormatter
    from matplotlib.figure import Figure

    weights, rolling, bmi = trend_data(records)
    figure = Figure(figsize=(9, 6), layout="constrained")
    FigureCanvasAgg(figure)
    axes = figure.subplots(2, 1, sharex=True)
    figure.suptitle("FitnessLab | Weight and BMI")
    if weights:
        axes[0].scatter(list(weights), list(weights.values()), color="#176d64", label="Daily weight", zorder=3)
    if rolling:
        axes[0].plot(list(rolling), list(rolling.values()), marker=".", color="#c45b25",
                     label="7-day mean (3+ recorded days)")
    if not weights:
        axes[0].text(0.5, 0.5, "No recorded weight", transform=axes[0].transAxes, ha="center")
    axes[0].set_ylabel("Weight (kg)")

    markers = {
        "reported": ("Reported", "o"), "calculated": ("Calculated", "s"),
        "software_reference": ("Software reference", "D"), "measured": ("Measured", "v"),
    }
    for origin, (label, marker) in markers.items():
        points = [(day, value) for day, value, kind in bmi if origin == kind]
        if points:
            xs, ys = zip(*points)
            axes[1].scatter(xs, ys, marker=marker, label=label, zorder=3)
    if not bmi:
        axes[1].text(0.5, 0.5, "No recorded BMI", transform=axes[1].transAxes, ha="center")
    axes[1].set_ylabel("BMI")
    dates = [*weights, *(day for day, _, _ in bmi)]
    if dates and min(dates) == max(dates):
        axes[1].set_xlim(dates[0] - timedelta(days=2), dates[0] + timedelta(days=2))
    locator = AutoDateLocator(minticks=3, maxticks=9)
    axes[1].xaxis.set_major_locator(locator)
    if dates:
        axes[1].xaxis.set_major_formatter(ConciseDateFormatter(locator))
    else:
        axes[1].set_xticks([])
    for ax in axes:
        ax.grid(axis="y", color="#dbe5e2")
        ax.spines[["top", "right"]].set_visible(False)
        if ax.get_legend_handles_labels()[0]:
            ax.legend(loc="best")
    figure.savefig(output, format="png", dpi=150)
