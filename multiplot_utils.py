import numpy as np
import scipy.linalg as linalg


def find_lines(ax, label):
    lines = ax.get_lines()
    for line in lines:
        if line.get_label() == label:
            return line
    return None


def solve_transformation(p1, p2, p3, p1T, p2T, p3T):
    P = np.hstack([p1, p2, p3])
    PT = np.hstack([p1T, p2T, p3T])
    trans_mat = np.matmul(PT, linalg.inv(P))
    return trans_mat


class Coordinate:
    def __init__(self, x, y):
        if isinstance(x, (int, float)) and isinstance(y, (int, float)):
            self.x = x
            self.y = y
        elif isinstance(x, str) and isinstance(y, str):
            self.x = float(x)
            self.y = float(y)
        else:
            self.x = 0
            self.y = 0

    def __str__(self):
        return "("+str(self.x)+", "+str(self.y)+")"

    def get_point_homog_vector(self):
        return np.array([[self.x], [self.y], [1]])


class ImageAxis:
    def __init__(self, label, logscale=False):
        self.label = label
        self.logscale = logscale
        self.p1_mpl = Coordinate(0, 0)
        self.p2_mpl = Coordinate(0, 0)
        self.p1_img = Coordinate(0, 0)
        self.p2_img = Coordinate(0, 0)


class MultiPlotPoint:
    def __init__(self, flow, y_bottom, y_top, mpl_bottom, mpl_top):
        self.flow = flow
        self.y_bottom = y_bottom
        self.y_top = y_top
        self.mpl_bottom = mpl_bottom
        self.mpl_top = mpl_top

    def __str__(self):
        return f"({self.flow}, {self.y_bottom}, {self.y_top})"


class MultiPlotDataset:
    def __init__(self, label, points=None):
        self.label = label
        self.points = points or []

    def __len__(self):
        return len(self.points)

    def __str__(self):
        return "\n".join(str(point) for point in self.points)

    def append_point(self, point):
        self.points.append(point)

    def undo_last_point(self):
        if self.points:
            self.points = self.points[:-1]

    def sort_by_flow(self):
        self.points = sorted(self.points, key=lambda point: point.flow)

    def plot_markers(self, ax, canvas, bottom_size=8, top_size=8):
        bottom_label = self.label + "_bottom_markers"
        top_label = self.label + "_top_markers"
        bottom_x = [point.mpl_bottom.x for point in self.points]
        bottom_y = [point.mpl_bottom.y for point in self.points]
        top_x = [point.mpl_top.x for point in self.points]
        top_y = [point.mpl_top.y for point in self.points]

        bottom_line = find_lines(ax, bottom_label)
        if bottom_line is None:
            bottom_line = ax.plot(bottom_x, bottom_y, linestyle="", marker="o", color="green",
                                  markersize=bottom_size, label=bottom_label)[0]
        else:
            bottom_line.set_data(bottom_x, bottom_y)

        top_line = find_lines(ax, top_label)
        if top_line is None:
            top_line = ax.plot(top_x, top_y, linestyle="", marker="o", color="red",
                               markersize=top_size, label=top_label)[0]
        else:
            top_line.set_data(top_x, top_y)

        canvas.draw()


class MultiPlotAxes:
    AXIS_SEQUENCE = [
        "xaxis1", "xaxis2",
        "ybottom1", "ybottom2",
        "ytop1", "ytop2",
    ]

    AXIS_COLORS = {
        "xaxis1": "blue",
        "xaxis2": "blue",
        "ybottom1": "blue",
        "ybottom2": "blue",
        "ytop1": "orange",
        "ytop2": "orange",
    }

    def __init__(self, label):
        self.label = label
        self.xaxis = ImageAxis("xaxis")
        self.ybottom = ImageAxis("ybottom")
        self.ytop = ImageAxis("ytop")
        self.active_point = "xaxis1"

        self.xaxis.p1_mpl = Coordinate(0, 0)
        self.xaxis.p2_mpl = Coordinate(1, 0)
        self.ybottom.p1_mpl = Coordinate(0, 0)
        self.ybottom.p2_mpl = Coordinate(0, 1)
        self.ytop.p1_mpl = Coordinate(0, 0)
        self.ytop.p2_mpl = Coordinate(0, 1)

    def get_active_axis(self):
        if self.active_point.startswith("xaxis"):
            return self.xaxis
        if self.active_point.startswith("ybottom"):
            return self.ybottom
        return self.ytop

    def get_active_mpl_point_name(self):
        if self.active_point.endswith("1"):
            return "p1_mpl"
        return "p2_mpl"

    def get_active_img_point_name(self):
        if self.active_point.endswith("1"):
            return "p1_img"
        return "p2_img"

    def set_active_mpl_point(self, coordinate):
        axis = self.get_active_axis()
        setattr(axis, self.get_active_mpl_point_name(), coordinate)

    def set_active_img_value(self, value):
        axis = self.get_active_axis()
        point_name = self.get_active_img_point_name()
        current = getattr(axis, point_name)
        if self.active_point.startswith("xaxis"):
            setattr(axis, point_name, Coordinate(value, current.y))
        else:
            setattr(axis, point_name, Coordinate(current.x, value))

    def advance_active_point(self):
        index = self.AXIS_SEQUENCE.index(self.active_point)
        if index + 1 < len(self.AXIS_SEQUENCE):
            self.active_point = self.AXIS_SEQUENCE[index + 1]
            return False
        self.active_point = "xaxis1"
        return True

    def retreat_active_point(self):
        index = self.AXIS_SEQUENCE.index(self.active_point)
        if index == 0:
            return
        self.active_point = self.AXIS_SEQUENCE[index - 1]
        axis = self.get_active_axis()
        setattr(axis, self.get_active_mpl_point_name(), Coordinate(0, 0))

    def is_calibration_complete(self):
        return all([
            self.xaxis.p1_img.x != 0 or self.xaxis.p1_img.y != 0 or self.xaxis.p1_mpl.x != 0,
            self.xaxis.p2_img.x != 0 or self.xaxis.p2_img.y != 0 or self.xaxis.p2_mpl.x != 1,
            self.ybottom.p1_img.y != 0 or self.ybottom.p1_mpl.y != 0,
            self.ybottom.p2_img.y != 0 or self.ybottom.p2_mpl.y != 1,
            self.ytop.p1_img.y != 0 or self.ytop.p1_mpl.y != 0,
            self.ytop.p2_img.y != 0 or self.ytop.p2_mpl.y != 1,
        ])

    def _linear_map(self, mpl_value, mpl_start, mpl_end, value_start, value_end, logscale=False):
        if mpl_end == mpl_start:
            return value_start
        ratio = (mpl_value - mpl_start) / (mpl_end - mpl_start)
        if logscale:
            log_start = np.log10(value_start)
            log_end = np.log10(value_end)
            return float(np.power(10, log_start + ratio * (log_end - log_start)))
        return float(value_start + ratio * (value_end - value_start))

    def mpl_x_to_flow(self, mpl_x):
        return self._linear_map(
            mpl_x,
            self.xaxis.p1_mpl.x,
            self.xaxis.p2_mpl.x,
            self.xaxis.p1_img.x,
            self.xaxis.p2_img.x,
            self.xaxis.logscale,
        )

    def mpl_y_to_bottom(self, mpl_y):
        return self._linear_map(
            mpl_y,
            self.ybottom.p1_mpl.y,
            self.ybottom.p2_mpl.y,
            self.ybottom.p1_img.y,
            self.ybottom.p2_img.y,
            self.ybottom.logscale,
        )

    def mpl_y_to_top(self, mpl_y):
        return self._linear_map(
            mpl_y,
            self.ytop.p1_mpl.y,
            self.ytop.p2_mpl.y,
            self.ytop.p1_img.y,
            self.ytop.p2_img.y,
            self.ytop.logscale,
        )

    def get_anchor_points(self):
        return [
            ("xaxis1", self.xaxis.p1_mpl),
            ("xaxis2", self.xaxis.p2_mpl),
            ("ybottom1", self.ybottom.p1_mpl),
            ("ybottom2", self.ybottom.p2_mpl),
            ("ytop1", self.ytop.p1_mpl),
            ("ytop2", self.ytop.p2_mpl),
        ]

    def plot_axes(self, ax, canvas, markersize=None):
        marker_size = markersize or 8
        for point_name, coordinate in self.get_anchor_points():
            color = self.AXIS_COLORS[point_name]
            label = f"{self.label}_{point_name}"
            line = find_lines(ax, label)
            if line is None:
                line = ax.plot([coordinate.x], [coordinate.y], linestyle="", marker=".",
                               color=color, markersize=marker_size, label=label)[0]
            else:
                line.set_data([coordinate.x], [coordinate.y])
                line.set_color(color)
                line.set_markersize(marker_size)
        canvas.draw()
