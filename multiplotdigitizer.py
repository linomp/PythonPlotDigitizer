from PyQt5 import QtCore
from PyQt5 import QtWidgets
from PyQt5 import uic
import sys
import os
import csv
import numpy as np
import matplotlib as mpl
import matplotlib.image as mpimg
import fitz
from scipy.ndimage import rotate as ndimage_rotate

mpl.use('Qt5Agg')
from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg

import multiplot_utils as utils
from multiplot_utils import Coordinate, MultiPlotAxes, MultiPlotDataset, MultiPlotPoint


AXIS_VALUE_PROMPTS = {
    "xaxis1": "Enter flow value at x-axis start:",
    "xaxis2": "Enter flow value at x-axis end:",
    "ybottom1": "Enter bottom-plot y value at axis start:",
    "ybottom2": "Enter bottom-plot y value at axis end:",
    "ytop1": "Enter top-plot y value at axis start:",
    "ytop2": "Enter top-plot y value at axis end:",
}

AXIS_STEP_MESSAGES = {
    "xaxis1": "Step 1/6: Click the start of the shared x-axis (flow), then enter its flow value.",
    "xaxis2": "Step 2/6: Click the end of the shared x-axis (flow), then enter its flow value.",
    "ybottom1": "Step 3/6: Click the start of the bottom plot y-axis, then enter its value.",
    "ybottom2": "Step 4/6: Click the end of the bottom plot y-axis, then enter its value.",
    "ytop1": "Step 5/6: Click the start of the top plot y-axis, then enter its value.",
    "ytop2": "Step 6/6: Click the end of the top plot y-axis, then enter its value.",
}

LOAD_IMAGE_MESSAGE = "Step 1: Load a chart using Browse Image."
PLOT_PLACEHOLDER_MESSAGE = "Load a chart to begin\n\nUse Browse Image on the left"

PDF_RENDER_DPI = 150

EXPORT_HEADER = ["flow_m^3/h", "head_m", "electrical_power_kW", "power_kW", "speed_RPM"]
LS_TO_M3H = 3.6


def round_one_decimal(value):
    return round(float(value), 1)


def format_one_decimal(value):
    return f"{round_one_decimal(value):.1f}"


class _CentralResizeFilter(QtCore.QObject):
    def __init__(self, callback):
        super().__init__()
        self.callback = callback

    def eventFilter(self, obj, event):
        if event.type() == QtCore.QEvent.Resize:
            self.callback()
        return False


class MplCanvas(FigureCanvasQTAgg):
    def __init__(self, parent=None, width=5, height=4, dpi=100):
        from matplotlib.figure import Figure
        self.fig = Figure(figsize=(width, height), dpi=dpi)
        self.fig.set_frameon(False)

        self.ax_main = self.fig.add_axes([0.01, 0.01, 0.98, 0.98])
        self.ax_main.set_frame_on(True)
        self.ax_main.set_xticks([])
        self.ax_main.set_yticks([])

        self.inset_size = 0.3
        self.ax_inset = self.fig.add_axes([0.65, 0.65, self.inset_size, self.inset_size])
        self.ax_inset.axis('off')
        self.ax_inset.set_xlim([0, 60])
        self.ax_inset.set_ylim([60, 0])

        super(MplCanvas, self).__init__(self.fig)


class ImageFile:
    def __init__(self, fname=None, page=1, dpi=PDF_RENDER_DPI):
        self.fname = None
        self.imgdata = None
        self.raw_imgdata = None
        self.rotation_degrees = 0.0
        self.page = 1
        self.page_count = None
        self.is_pdf = False
        self.dpi = dpi
        if fname:
            self.load(fname, page=page, dpi=dpi)

    def load(self, fname, page=1, dpi=PDF_RENDER_DPI):
        self.fname = fname
        self.page = page
        self.dpi = dpi
        self.rotation_degrees = 0.0
        if fname.lower().endswith(".pdf"):
            self.is_pdf = True
            loaded_image, self.page_count = self._load_pdf_page(fname, page, dpi)
        else:
            self.is_pdf = False
            self.page_count = None
            loaded_image = mpimg.imread(fname)
        self.raw_imgdata = loaded_image.astype(np.float32)
        self.imgdata = self.raw_imgdata.copy()

    def set_rotation(self, degrees):
        self.rotation_degrees = degrees
        if self.raw_imgdata is None:
            return
        if degrees == 0:
            self.imgdata = self.raw_imgdata.copy()
            return
        self.imgdata = ndimage_rotate(
            self.raw_imgdata,
            -degrees,
            reshape=True,
            order=1,
            mode="constant",
            cval=1.0,
        ).astype(np.float32)

    @staticmethod
    def get_pdf_page_count(fname):
        with fitz.open(fname) as doc:
            return len(doc)

    @staticmethod
    def _load_pdf_page(fname, page, dpi):
        with fitz.open(fname) as doc:
            page_count = len(doc)
            if page < 1 or page > page_count:
                raise ValueError(f"Page {page} is out of range (1-{page_count})")
            pdf_page = doc[page - 1]
            scale = dpi / 72.0
            pixmap = pdf_page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
            image = np.frombuffer(pixmap.samples, dtype=np.uint8).reshape(
                pixmap.height, pixmap.width, pixmap.n
            )
            if pixmap.n == 4:
                image = image[:, :, :3]
            return image.astype(np.float32) / 255.0, page_count

    def plot_image(self, ax):
        if self.imgdata is not None:
            height, width = self.imgdata.shape[:2]
            ax.imshow(self.imgdata, extent=[0, width, height, 0])


class ApplicationState:
    def __init__(self):
        self.mode = "select_axes"
        self.workingdir = os.getcwd()
        self.hide_browse_warning = False
        self.axes_ready = False


class MainApplication:
    def __init__(self):
        self.app = QtWidgets.QApplication(sys.argv)
        self.win = uic.loadUi("multiplotmainwindow.ui")

        QExpanding = QtWidgets.QSizePolicy.Policy.Expanding
        QPreferred = QtWidgets.QSizePolicy.Policy.Preferred
        expand_policy = QtWidgets.QSizePolicy(QExpanding, QExpanding)
        preferred_policy = QtWidgets.QSizePolicy(QPreferred, QExpanding)

        self.win.horizontalLayout.setContentsMargins(4, 4, 4, 4)
        self.win.horizontalLayout.setSpacing(8)
        self.win.horizontalLayout.setStretch(0, 0)
        self.win.horizontalLayout.setStretch(1, 1)
        self.win.control_panel.setSizePolicy(preferred_policy)
        self._resize_filter = _CentralResizeFilter(self._update_control_panel_max_width)
        self.win.centralwidget.installEventFilter(self._resize_filter)
        self._update_control_panel_max_width()

        self.plotwdg = MplCanvas()
        self.win.plotspace.addWidget(self.plotwdg)
        self.plotwdg.setSizePolicy(expand_policy)
        self.plotwdg.setFocusPolicy(QtCore.Qt.ClickFocus)
        self.plotwdg.setFocus()

        self.image_data = ImageFile()
        self.state = ApplicationState()
        self.dataset = MultiPlotDataset("default")
        self.imgaxes = MultiPlotAxes("axes1")

        self.pending_bottom_mpl = None
        self.locked_mpl_x = None
        self.vertical_guide = None
        self.preview_marker = None
        self.pending_bottom_marker = None

        self.show_plot_placeholder()

        self.label_tb = QtWidgets.QLabel("Axis value", self.win)
        self.label_tb.setSizePolicy(preferred_policy)
        self.label_tb.setFixedSize(QtCore.QSize(260, 30))
        self.label_tb.move(500, 470)
        self.label_tb.setStyleSheet('background-color: rgb(255, 255, 255); font: 11pt "DejaVu Sans";')
        self.label_tb.setVisible(False)

        self.textbox = QtWidgets.QLineEdit(self.win)
        self.textbox.setSizePolicy(preferred_policy)
        self.textbox.setFixedSize(QtCore.QSize(260, 30))
        self.textbox.move(500, 500)
        self.textbox.setVisible(False)

        self.plotwdg.fig.canvas.mpl_connect('motion_notify_event', self.motion_cb)
        self.plotwdg.fig.canvas.mpl_connect('button_press_event', self.click_cb)
        self.plotwdg.fig.canvas.mpl_connect('key_press_event', self.keypress_cb)
        self.textbox.returnPressed.connect(self.textbox_finished_cb)
        self.win.exportdatabutton.pressed.connect(self.export_data_cb)
        self.win.copyclipboardbutton.pressed.connect(self.copy_to_clipboard_cb)
        self.win.recalibrate_axes_button.pressed.connect(self.recalibrate_axes_cb)
        self.win.cleardatapoints_button.pressed.connect(self.clear_datapoints_cb)
        self.win.logxcheck.stateChanged.connect(self.logx_change_cb)
        self.win.logycheck.stateChanged.connect(self.logy_bottom_change_cb)
        self.win.logytopcheck.stateChanged.connect(self.logy_top_change_cb)
        self.win.browse_button.pressed.connect(self.browse_image_cb)
        self.win.rotation_apply_button.pressed.connect(self.apply_rotation_cb)
        self.win.rotation_degrees_input.returnPressed.connect(self.apply_rotation_cb)
        self.win.loadcsv_button.setVisible(False)

        self.set_rotation_controls_enabled(False)

        self.win.flow_units_combo.setCurrentIndex(0)
        self.win.custom_flow_widget.setVisible(False)
        self.win.plot_layout_combo.setCurrentIndex(0)

        self.win.flow_units_combo.currentTextChanged.connect(self.flow_units_changed_cb)
        self.win.custom_flow_factor_input.textChanged.connect(self.update_custom_flow_example)

        self.hide_magnifier()
        self.update_filename_display()
        self.set_status_message(LOAD_IMAGE_MESSAGE)

    def show(self):
        self._update_control_panel_max_width()
        self.win.show()

    def _update_control_panel_max_width(self):
        width = self.win.centralwidget.width()
        if width <= 0:
            width = self.win.width()
        self.win.control_panel.setMaximumWidth(int(width * 0.30))

    def has_image_loaded(self):
        return self.image_data.imgdata is not None

    def set_rotation_controls_enabled(self, enabled):
        self.win.rotation_degrees_input.setEnabled(enabled)
        self.win.rotation_apply_button.setEnabled(enabled)

    def reset_digitization_state(self):
        self.state.mode = "select_axes"
        self.state.axes_ready = False
        self.dataset = MultiPlotDataset("default")
        self.imgaxes = MultiPlotAxes("axes1")
        self.pending_bottom_mpl = None
        self.locked_mpl_x = None
        self.clear_vertical_guide()
        self.clear_preview_marker()
        self.clear_pending_bottom_marker()
        self.vertical_guide = None
        self.preview_marker = None
        self.pending_bottom_marker = None

    def confirm_rotation(self):
        reply = QtWidgets.QMessageBox.question(
            self.win,
            "Rotate chart",
            "Rotating the chart will erase all datapoints and reset axis calibration.\n\n"
            "This cannot be undone.\n\nContinue?",
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
            QtWidgets.QMessageBox.No,
        )
        return reply == QtWidgets.QMessageBox.Yes

    def apply_rotation_cb(self):
        if not self.has_image_loaded():
            self.set_status_message(LOAD_IMAGE_MESSAGE)
            return
        text = self.win.rotation_degrees_input.text().strip()
        if text == "":
            QtWidgets.QMessageBox.warning(
                self.win,
                "Invalid rotation",
                "Enter a number of degrees.",
            )
            return
        try:
            degrees = float(text)
        except ValueError:
            QtWidgets.QMessageBox.warning(
                self.win,
                "Invalid rotation",
                "Enter a number of degrees.",
            )
            return
        if degrees == self.image_data.rotation_degrees:
            return
        if not self.confirm_rotation():
            self.win.rotation_degrees_input.setText(
                format_one_decimal(self.image_data.rotation_degrees)
            )
            return
        self.image_data.set_rotation(degrees)
        self.win.rotation_degrees_input.setText(format_one_decimal(degrees))
        self.reset_digitization_state()
        self.refresh_plot_display()
        self.set_status_message(AXIS_STEP_MESSAGES["xaxis1"])

    def show_plot_placeholder(self):
        ax_main = self.plotwdg.ax_main
        ax_main.clear()
        ax_main.set_facecolor("#f0f0f0")
        ax_main.set_xticks([])
        ax_main.set_yticks([])
        ax_main.set_xlim(0, 1)
        ax_main.set_ylim(0, 1)
        ax_main.text(
            0.5,
            0.5,
            PLOT_PLACEHOLDER_MESSAGE,
            ha="center",
            va="center",
            fontsize=14,
            color="#666666",
            transform=ax_main.transAxes,
        )

        self.plotwdg.ax_inset.clear()
        self.plotwdg.ax_inset.axis("off")
        self.hide_magnifier()
        self.plotwdg.fig.canvas.draw_idle()

    def prompt_pdf_page(self, filepath):
        page_count = ImageFile.get_pdf_page_count(filepath)
        page, accepted = QtWidgets.QInputDialog.getInt(
            self.win,
            "Select PDF page",
            f"This PDF has {page_count} page(s). Enter the page to digitize (1-{page_count}):",
            value=1,
            min=1,
            max=page_count,
        )
        if accepted:
            return page
        return None

    def refresh_plot_display(self):
        if not self.has_image_loaded():
            self.show_plot_placeholder()
            return

        self.plotwdg.ax_main.clear()
        self.plotwdg.ax_inset.clear()
        self.plotwdg.ax_main.set_facecolor("white")
        self.image_data.plot_image(self.plotwdg.ax_main)
        self.image_data.plot_image(self.plotwdg.ax_inset)
        self.plotwdg.ax_main.set_xticks([])
        self.plotwdg.ax_main.set_yticks([])
        self.plotwdg.ax_inset.axis("off")
        self.imgaxes.plot_axes(self.plotwdg.ax_main, self.plotwdg.fig.canvas)
        self.imgaxes.plot_axes(self.plotwdg.ax_inset, self.plotwdg.fig.canvas, markersize=16)
        self.replot_active_dataset()
        self.plotwdg.fig.canvas.draw_idle()

    def set_status_message(self, message):
        self.win.statuslabel.setText(message)

    def update_filename_display(self):
        if self.image_data.fname:
            name = os.path.basename(self.image_data.fname)
            if self.image_data.is_pdf:
                name = f"{name} (page {self.image_data.page})"
            self.win.filenamelabel.setText(name)
        else:
            self.win.filenamelabel.setText("No chart loaded")

    def power_on_top(self):
        return self.win.plot_layout_combo.currentIndex() == 0

    def bottom_plot_quantity(self):
        return "head" if self.power_on_top() else "power"

    def flow_units_changed_cb(self, unit):
        self.win.custom_flow_widget.setVisible(unit == "custom")
        self.update_custom_flow_example()

    def update_custom_flow_example(self):
        try:
            factor = float(self.win.custom_flow_factor_input.text())
            self.win.flow_conversion_example.setText(
                f"1 custom unit = {format_one_decimal(factor)} m^3/h"
            )
        except ValueError:
            self.win.flow_conversion_example.setText("1 custom unit = ? m^3/h")

    def get_flow_conversion_factor(self):
        unit = self.win.flow_units_combo.currentText()
        if unit == "l/s":
            return LS_TO_M3H
        if unit == "custom":
            try:
                return float(self.win.custom_flow_factor_input.text())
            except ValueError:
                return 1.0
        return 1.0

    def get_speed_rpm(self):
        text = self.win.speed_rpm_input.text().strip()
        if text == "":
            return ""
        try:
            return format_one_decimal(float(text))
        except ValueError:
            return ""

    def split_head_and_power(self, y_bottom, y_top):
        if self.bottom_plot_quantity() == "head":
            return round_one_decimal(y_bottom), round_one_decimal(y_top)
        return round_one_decimal(y_top), round_one_decimal(y_bottom)

    def get_active_dataset(self):
        return self.dataset

    def replot_active_dataset(self, bottom_size=8, top_size=8):
        self.dataset.plot_markers(self.plotwdg.ax_main, self.plotwdg.fig.canvas,
                                  bottom_size=bottom_size, top_size=top_size)
        self.dataset.plot_markers(self.plotwdg.ax_inset, self.plotwdg.fig.canvas,
                                  bottom_size=16, top_size=16)

    def parse_axis_value(self, text):
        parts = [part.strip() for part in text.split(',') if part.strip()]
        if not parts:
            raise ValueError("empty value")
        if self.imgaxes.active_point.startswith("xaxis"):
            return float(parts[0])
        if len(parts) == 1:
            return float(parts[0])
        return float(parts[1])

    def click_cb(self, event):
        if not self.has_image_loaded():
            return
        if event.xdata is None or event.ydata is None:
            return
        if self.state.mode == "select_axes":
            self.select_axes(event)
        elif self.state.mode == "select_datapoint_bottom":
            self.select_datapoint_bottom(event)
        elif self.state.mode == "select_datapoint_top":
            self.select_datapoint_top(event)

    def select_axes(self, event):
        if self.textbox.isVisible():
            return
        if event.button == 1:
            self.imgaxes.set_active_mpl_point(Coordinate(event.xdata, event.ydata))
            self.get_text_popup(event)
            self.imgaxes.plot_axes(self.plotwdg.ax_main, self.plotwdg.fig.canvas)
            self.imgaxes.plot_axes(self.plotwdg.ax_inset, self.plotwdg.fig.canvas, markersize=16)
        elif event.button == 3:
            self.imgaxes.retreat_active_point()
            self.set_status_message(AXIS_STEP_MESSAGES[self.imgaxes.active_point])
            self.imgaxes.plot_axes(self.plotwdg.ax_main, self.plotwdg.fig.canvas)
            self.imgaxes.plot_axes(self.plotwdg.ax_inset, self.plotwdg.fig.canvas, markersize=16)

    def get_text_popup(self, event):
        fig = self.plotwdg.fig
        figwidth = fig.get_figwidth() * fig.get_dpi()
        figheight = fig.get_figheight() * fig.get_dpi()
        figx = self.plotwdg.pos().x()
        figy = self.plotwdg.pos().y()
        popup_x = int(figx + event.x)
        popup_y = int(figy + figheight - event.y)

        prompt = AXIS_VALUE_PROMPTS[self.imgaxes.active_point]
        self.label_tb.setText(prompt)
        self.textbox.move(popup_x, popup_y)
        self.label_tb.move(popup_x, popup_y - 30)
        self.textbox.setVisible(True)
        self.label_tb.setVisible(True)

    def textbox_finished_cb(self):
        if self.textbox.text() == "":
            return
        try:
            axis_value = self.parse_axis_value(self.textbox.text())
        except ValueError:
            self.set_status_message("Could not parse that value. Enter a number or x,y.")
            return

        self.imgaxes.set_active_img_value(axis_value)
        finished = self.imgaxes.advance_active_point()
        self.textbox.setVisible(False)
        self.label_tb.setVisible(False)
        self.textbox.setText("")
        self.plotwdg.setFocus()

        if finished:
            self.state.axes_ready = True
            self.state.mode = "select_datapoint_bottom"
            self.set_status_message(
                "Axes calibrated. Click a point on a curve in the bottom plot."
            )
        else:
            self.set_status_message(AXIS_STEP_MESSAGES[self.imgaxes.active_point])

    def select_datapoint_bottom(self, event):
        if event.button == 1:
            self.pending_bottom_mpl = Coordinate(event.xdata, event.ydata)
            self.locked_mpl_x = event.xdata
            self.state.mode = "select_datapoint_top"
            self.draw_vertical_guide()
            self.draw_pending_bottom_marker()
            self.set_status_message(
                "Now click the matching point on the top plot along the dashed vertical line."
            )
        elif event.button == 3:
            active_dataset = self.get_active_dataset()
            if active_dataset.points:
                active_dataset.undo_last_point()
                self.replot_active_dataset()
            else:
                self.state.mode = "select_axes"
                self.state.axes_ready = False
                self.imgaxes.active_point = "xaxis1"
                self.set_status_message(AXIS_STEP_MESSAGES["xaxis1"])

    def select_datapoint_top(self, event):
        if event.button == 1:
            mpl_top = Coordinate(self.locked_mpl_x, event.ydata)
            flow = round_one_decimal(self.imgaxes.mpl_x_to_flow(self.locked_mpl_x))
            y_bottom = round_one_decimal(self.imgaxes.mpl_y_to_bottom(self.pending_bottom_mpl.y))
            y_top = round_one_decimal(self.imgaxes.mpl_y_to_top(event.ydata))
            point = MultiPlotPoint(
                flow,
                y_bottom,
                y_top,
                self.pending_bottom_mpl,
                mpl_top,
            )
            self.get_active_dataset().append_point(point)
            self.clear_vertical_guide()
            self.clear_preview_marker()
            self.clear_pending_bottom_marker()
            self.pending_bottom_mpl = None
            self.locked_mpl_x = None
            self.state.mode = "select_datapoint_bottom"
            self.replot_active_dataset()
            self.set_status_message(
                "Datapoint added. Click another point on a curve in the bottom plot."
            )
        elif event.button == 3:
            self.pending_bottom_mpl = None
            self.locked_mpl_x = None
            self.clear_vertical_guide()
            self.clear_preview_marker()
            self.clear_pending_bottom_marker()
            self.state.mode = "select_datapoint_bottom"
            self.set_status_message(
                "Cancelled top-plot selection. Click a point on a curve in the bottom plot."
            )

    def draw_vertical_guide(self):
        self.clear_vertical_guide()
        self.vertical_guide = self.plotwdg.ax_main.axvline(
            self.locked_mpl_x,
            linestyle='--',
            color='purple',
            linewidth=3.0,
            alpha=0.8,
        )
        self.plotwdg.fig.canvas.draw_idle()

    def draw_pending_bottom_marker(self):
        self.clear_pending_bottom_marker()
        if self.pending_bottom_mpl is None:
            return
        self.pending_bottom_marker = self.plotwdg.ax_main.plot(
            [self.pending_bottom_mpl.x],
            [self.pending_bottom_mpl.y],
            linestyle="",
            marker="o",
            color="green",
            alpha=0.9,
            markersize=8,
        )[0]
        self.plotwdg.fig.canvas.draw_idle()

    def clear_vertical_guide(self):
        if self.vertical_guide is not None:
            self.vertical_guide.remove()
            self.vertical_guide = None

    def clear_preview_marker(self):
        if self.preview_marker is not None:
            self.preview_marker.remove()
            self.preview_marker = None

    def clear_pending_bottom_marker(self):
        if self.pending_bottom_marker is not None:
            self.pending_bottom_marker.remove()
            self.pending_bottom_marker = None

    def is_ctrl_held(self):
        modifiers = QtWidgets.QApplication.keyboardModifiers()
        return bool(modifiers & QtCore.Qt.ControlModifier)

    def hide_magnifier(self):
        self.plotwdg.ax_inset.set_visible(False)

    def show_magnifier_at(self, event):
        fig = self.plotwdg.fig
        canvas = fig.canvas
        inset_size = self.plotwdg.inset_size
        xmax = fig.get_figwidth() * fig.get_dpi()
        ymax = fig.get_figheight() * fig.get_dpi()
        x_pct = event.x / xmax
        y_pct = event.y / ymax

        self.plotwdg.ax_inset.set_visible(True)
        self.plotwdg.ax_inset.set_position(
            [x_pct - inset_size / 2, y_pct - inset_size / 2, inset_size, inset_size]
        )
        self.update_inset(event.x, event.y)
        canvas.draw_idle()

    def update_inset(self, x, y):
        fig = self.plotwdg.fig
        ax_main = self.plotwdg.ax_main
        inset_size = self.plotwdg.inset_size

        if x is not None and y is not None:
            xmax = fig.get_figwidth() * fig.get_dpi()
            ymax = fig.get_figheight() * fig.get_dpi()
            fig_to_disp = fig.transFigure
            disp_to_data = ax_main.transData.inverted()
            x, y = disp_to_data.transform(fig_to_disp.transform([x / xmax, y / ymax]))
            box_size = 60
            self.plotwdg.ax_inset.set_xlim([x - box_size, x + box_size])
            self.plotwdg.ax_inset.set_ylim([y + box_size, y - box_size])

    def motion_cb(self, event):
        fig = self.plotwdg.fig
        canvas = fig.canvas

        if not self.has_image_loaded():
            self.hide_magnifier()
            return

        if self.is_ctrl_held():
            self.show_magnifier_at(event)
        else:
            self.hide_magnifier()

        if self.state.mode == "select_datapoint_top" and event.ydata is not None:
            if self.preview_marker is None:
                self.preview_marker = self.plotwdg.ax_main.plot(
                    [self.locked_mpl_x],
                    [event.ydata],
                    linestyle="",
                    marker="o",
                    color="red",
                    alpha=0.45,
                    markersize=8,
                )[0]
            else:
                self.preview_marker.set_data([self.locked_mpl_x], [event.ydata])

        canvas.draw_idle()

    def keypress_cb(self, event):
        if event.key not in ('left', 'right', 'up', 'down'):
            return
        if self.state.mode == "select_datapoint_top" and self.preview_marker is not None:
            xdata, ydata = self.preview_marker.get_data()
            current_y = ydata[0]
            if event.key == "up":
                current_y -= 1
            elif event.key == "down":
                current_y += 1
            self.preview_marker.set_data([self.locked_mpl_x], [current_y])
            self.plotwdg.fig.canvas.draw_idle()

    def build_export_row(self, point):
        flow_m3h = round_one_decimal(point.flow * self.get_flow_conversion_factor())
        head_m, power_kw = self.split_head_and_power(point.y_bottom, point.y_top)
        speed_rpm = self.get_speed_rpm()
        electrical_power = ""
        mechanical_power = ""
        if self.win.power_electrical_p1.isChecked():
            electrical_power = format_one_decimal(power_kw)
        else:
            mechanical_power = format_one_decimal(power_kw)
        return [
            format_one_decimal(flow_m3h),
            format_one_decimal(head_m),
            electrical_power,
            mechanical_power,
            speed_rpm,
        ]

    def get_export_rows(self):
        active_dataset = self.get_active_dataset()
        active_dataset.sort_by_flow()
        return [self.build_export_row(point) for point in active_dataset.points]

    def format_rows_for_spreadsheet(self, rows):
        lines = ["\t".join(EXPORT_HEADER)]
        lines.extend("\t".join(str(value) for value in row) for row in rows)
        return "\n".join(lines)

    def confirm_export_without_speed(self):
        if self.get_speed_rpm() != "":
            return True
        reply = QtWidgets.QMessageBox.question(
            self.win,
            "Speed (RPM) not set",
            "Speed (RPM) is empty. Continue anyway?",
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
            QtWidgets.QMessageBox.No,
        )
        return reply == QtWidgets.QMessageBox.Yes

    def export_data_cb(self):
        if not self.confirm_export_without_speed():
            return
        outfile = QtWidgets.QFileDialog.getSaveFileName(
            self.win,
            'Save file',
            self.state.workingdir + "/" + 'multiplot_digitized_data.csv',
            'Comma separated variable file (*.csv)',
        )
        if outfile[0] == '':
            return
        self.state.workingdir = os.path.dirname(outfile[0])
        rows = self.get_export_rows()
        with open(outfile[0], 'w', newline='') as file_handle:
            writer = csv.writer(file_handle, delimiter=',')
            writer.writerow(EXPORT_HEADER)
            writer.writerows(rows)
        self.set_status_message(f"Exported {len(rows)} datapoints to CSV.")

    def copy_to_clipboard_cb(self):
        if not self.confirm_export_without_speed():
            return
        rows = self.get_export_rows()
        QtWidgets.QApplication.clipboard().setText(
            self.format_rows_for_spreadsheet(rows)
        )
        self.set_status_message(f"Copied {len(rows)} datapoints to clipboard.")

    def recalibrate_axes_cb(self):
        if not self.has_image_loaded():
            self.set_status_message(LOAD_IMAGE_MESSAGE)
            return
        self.state.mode = "select_axes"
        self.state.axes_ready = False
        self.imgaxes.active_point = "xaxis1"
        self.pending_bottom_mpl = None
        self.locked_mpl_x = None
        self.clear_vertical_guide()
        self.clear_preview_marker()
        self.clear_pending_bottom_marker()
        self.set_status_message(AXIS_STEP_MESSAGES["xaxis1"])

    def logx_change_cb(self, state):
        self.imgaxes.xaxis.logscale = state == 2

    def logy_bottom_change_cb(self, state):
        self.imgaxes.ybottom.logscale = state == 2

    def logy_top_change_cb(self, state):
        self.imgaxes.ytop.logscale = state == 2

    def browse_image_cb(self):
        if self.has_image_loaded() and not self.state.hide_browse_warning:
            dlg = QtWidgets.QDialog(self.win)
            dlg.btnbox = QtWidgets.QDialogButtonBox(
                QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel
            )
            dlg.btnbox.accepted.connect(dlg.accept)
            dlg.btnbox.rejected.connect(dlg.reject)
            dlg.layout = QtWidgets.QVBoxLayout()
            dlg.layout.addWidget(QtWidgets.QLabel(
                "Warning: Selecting a new image will erase all datapoints.\n\n"
                "This cannot be undone.\n\nContinue?"
            ))
            dlg.layout.addWidget(dlg.btnbox)
            dlg.setLayout(dlg.layout)
            if not dlg.exec_():
                return

        fname_list = QtWidgets.QFileDialog.getOpenFileName(
            self.win,
            'Open Image or PDF',
            self.state.workingdir + "/",
            'Images and PDF (*.png *.jpg *.jpeg *.bmp *.pdf);;PDF files (*.pdf);;Image files (*.png *.jpg *.jpeg *.bmp)',
        )
        fname = fname_list[0]
        if fname == '':
            return

        page = 1
        if fname.lower().endswith(".pdf"):
            selected_page = self.prompt_pdf_page(fname)
            if selected_page is None:
                return
            page = selected_page

        try:
            self.image_data = ImageFile(fname, page=page)
        except ValueError as exc:
            QtWidgets.QMessageBox.warning(self.win, "Could not open PDF", str(exc))
            return
        except Exception as exc:
            QtWidgets.QMessageBox.warning(
                self.win,
                "Could not open file",
                f"Failed to load the selected file:\n{exc}",
            )
            return

        self.update_filename_display()
        self.win.rotation_degrees_input.setText("0")
        self.set_rotation_controls_enabled(True)
        self.reset_digitization_state()
        self.refresh_plot_display()
        self.set_status_message(AXIS_STEP_MESSAGES["xaxis1"])

    def clear_datapoints_cb(self):
        self.dataset.points = []
        self.pending_bottom_mpl = None
        self.locked_mpl_x = None
        self.clear_vertical_guide()
        self.clear_preview_marker()
        self.clear_pending_bottom_marker()
        self.state.mode = "select_datapoint_bottom" if self.state.axes_ready else "select_axes"
        self.replot_active_dataset()
        if not self.has_image_loaded():
            self.set_status_message(LOAD_IMAGE_MESSAGE)
        elif self.state.axes_ready:
            self.set_status_message("Cleared datapoints. Click a point on a curve in the bottom plot.")
        else:
            self.set_status_message(AXIS_STEP_MESSAGES[self.imgaxes.active_point])


if __name__ == "__main__":
    mainapp = MainApplication()
    mainapp.show()
    sys.exit(mainapp.app.exec_())
