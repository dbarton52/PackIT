"""PackIT entry point."""

import os
import sys
import traceback


def _log_dir():
    base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), ".local", "share")
    d = os.path.join(base, "PackIT")
    os.makedirs(d, exist_ok=True)
    return d


def main():
    # A windowed .exe has no console: give print() somewhere harmless to go.
    if sys.stdout is None or sys.stderr is None:
        log = open(os.path.join(_log_dir(), "packit.log"), "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stdout or log
        sys.stderr = sys.stderr or log
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

    from PySide6.QtCore import QCoreApplication, QSettings, Qt
    from PySide6.QtWidgets import QApplication, QMessageBox

    from packit import APP_NAME, __version__
    from packit.ui import theme

    QCoreApplication.setOrganizationName(APP_NAME)
    QCoreApplication.setApplicationName(APP_NAME)
    QCoreApplication.setApplicationVersion(__version__)
    if QSettings(APP_NAME, APP_NAME).value("app/softwareGL", "false") == "true":
        QCoreApplication.setAttribute(Qt.AA_UseSoftwareOpenGL)
    QCoreApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setPalette(theme.palette())
    app.setFont(theme.app_font())
    app.setStyleSheet(theme.style_sheet())
    app.setWindowIcon(theme.app_icon())

    def hook(t, v, tb):
        text = "".join(traceback.format_exception(t, v, tb))
        try:
            with open(os.path.join(_log_dir(), "packit.log"), "a", encoding="utf-8") as fh:
                fh.write(text + "\n")
        except Exception:
            pass
        sys.__stderr__ and sys.__stderr__.write(text)
        if "--selftest" not in sys.argv:
            QMessageBox.critical(None, APP_NAME, "Something went wrong, but your layout is still open.\n\n%s\n\n"
                                 "Details were saved to %s" % (v, os.path.join(_log_dir(), "packit.log")))
    sys.excepthook = hook

    from packit.ui.main_window import MainWindow
    selftest = "--selftest" in sys.argv
    if selftest:
        # start from the sample, whatever this computer opened last
        s = QSettings(APP_NAME, APP_NAME)
        s.setValue("app/started", "false")
        s.setValue("file/last", "")
    path = next((a for a in sys.argv[1:] if not a.startswith("-") and os.path.isfile(a)), None)
    w = MainWindow(path)
    if selftest:
        w.resize(1480, 920)
    w.show()
    if selftest:
        _selftest(app, w, sys.argv[sys.argv.index("--selftest") + 1])
    return app.exec()


def _selftest(app, w, out_dir):
    """Used by the build to check a packaged copy: screenshots, a traced tool, the 3D preview, export."""
    from PySide6.QtCore import QPointF, Qt, QTimer
    from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath

    log = []
    os.makedirs(out_dir, exist_ok=True)

    def finish():
        with open(os.path.join(out_dir, "selftest.txt"), "w", encoding="utf-8") as fh:
            fh.write("\n".join(log))
        w.dirty = False
        app.quit()

    def step(fn, delay=400):
        def run():
            try:
                nxt = fn()
            except Exception:
                log.append(traceback.format_exc())
                return finish()
            if nxt:
                QTimer.singleShot(delay, step(nxt, delay))
        return run

    def s1():
        w.grab().save(os.path.join(out_dir, "plan.png"))
        log.append("holders %d" % len(w.doc.all_holders()))
        # trace a tool from a drawn "photo": a dark spanner on white paper
        img = QImage(900, 420, QImage.Format_RGB888)
        img.fill(QColor("#f4f2ee"))
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath()
        path.setFillRule(Qt.WindingFill)
        path.addRoundedRect(150, 175, 560, 60, 30, 30)
        path.addEllipse(QPointF(150, 205), 85, 85)
        path.addEllipse(QPointF(730, 205), 70, 70)
        p.fillPath(path.simplified(), QColor("#25292c"))
        p.setBrush(QColor("#f4f2ee"))
        p.setPen(QColor("#f4f2ee"))
        p.drawRect(90, 185, 75, 40)
        p.end()
        photo = os.path.join(out_dir, "spanner.png")
        img.save(photo)
        from packit.ui.trace_dialog import TraceDialog
        dlg = TraceDialog(w, w.doc)
        dlg.resize(980, 640)
        dlg.show()
        dlg.load_path(photo)
        dlg.length.e.setText("230")
        dlg.length._done()
        app.processEvents()
        dlg.grab().save(os.path.join(out_dir, "trace.png"))
        if not dlg.entry:
            raise RuntimeError("tracing found no outline")
        e = dlg.entry
        log.append("trace %d points, holder %.0f x %.0f" % (len(e["p"]["pts"]), e["p"]["ow"], e["p"]["od"]))
        dlg.accept()
        w._custom_added(e)
        w.auto_place(e)
        app.processEvents()
        log.append("placed traced %s" % (w.sel is not None))
        w.set_foot(True)
        app.processEvents()
        w.grab().save(os.path.join(out_dir, "footprint.png"))
        w.set_foot(False)
        w.command("3d")
        return s2

    waited = [0]

    def s2():
        from packit.ui import view3d
        v = w.view3d
        if not view3d.HAVE_GL or v.view is None:
            raise RuntimeError("3D preview libraries failed to load: " + view3d.GL_ERROR)
        if v.pending and waited[0] < 120:
            waited[0] += 1
            return s2
        w.grab().save(os.path.join(out_dir, "3d.png"))
        log.append("3d parts %d pending %d" % (len(v.parts), len(v.pending)))
        w.command("plan")
        from packit import exporter
        files, warns = exporter.export(w.doc, w.cache, "unique", ["stl", "3mf"], os.path.join(out_dir, "export"))
        log.append("files %d warnings %d" % (len(files), len(warns)))
        log.extend(warns)
        if warns:
            raise RuntimeError("export warnings")
        return s3

    def s3():
        # Gridfinity: switch the plate over, add stock bins and a sized-to-fit bin on a partial cell
        from packit import model as M
        doc = w.doc

        def go():
            doc.plate["mount"] = "gridfinity"
            doc.plate["clips"] = False
            doc.resnap()
            del doc.holders()[:]            # a fresh layout: tool holders and stock bins side by side
            for k in ("drivers", "pliers", "cup", "gf32", "gf21", "gf11", "gf11"):
                h = M.new_holder(doc.next_id(), k, lib_entry=M.LIB[k])
                spot = doc.first_free(h)
                if spot:
                    h["x"], h["y"] = spot
                    doc.holders().append(h)
            part = [c for c in doc.gf_cells() if not c["full"]]
            for c in part:
                fr = doc.free_rect_at(c["x"] + c["w"] / 2, c["y"] + c["d"] / 2)
                if fr:
                    h = M.new_holder(doc.next_id(), "gffit", lib_entry=M.LIB["gffit"])
                    h["p"].update(w=round(fr[2], 2), d=round(fr[3], 2), fit=True)
                    h["x"], h["y"] = fr[0], fr[1]
                    doc.holders().append(h)
                    break
        w.mutate(go)
        app.processEvents()
        full, part = doc.gf_counts()
        log.append("gridfinity cells %d partial %d holders %d" % (full, part, len(doc.holders())))
        w.grab().save(os.path.join(out_dir, "gf_plan.png"))
        waited[0] = 0
        w.command("3d")
        w.view3d.explode.setChecked(True)
        return s4

    def s4():
        v = w.view3d
        if v.pending and waited[0] < 120:
            waited[0] += 1
            return s4
        w.grab().save(os.path.join(out_dir, "gf_3d.png"))
        w.command("plan")
        from packit import exporter
        files, warns = exporter.export(w.doc, w.cache, "unique", ["stl"], os.path.join(out_dir, "gf_export"))
        log.append("gridfinity files %d warnings %d" % (len(files), len(warns)))
        log.extend(warns)
        if warns:
            raise RuntimeError("export warnings")
        return s5

    def s5():
        # a drawer of bins in the same project: the bin editor, a tool tray, and the photo method's OpenCV parts
        from packit.bins import exporter as BX, model as BM
        from packit.ui import dialogs as D
        ask = D.NewContainerDialog.ask
        D.NewContainerDialog.ask = classmethod(lambda cls, *a, **k: ("Bench drawer", "bins"))
        try:
            w.command("addbox")
        finally:
            D.NewContainerDialog.ask = ask
        bw = w.boxes[w.cur]["win"]
        bw.mutate(lambda: bw.doc.d.update(BM.sample_doc().snapshot()))
        bw.refresh(panels_now=True)
        app.processEvents()
        w.grab().save(os.path.join(out_dir, "bins.png"))
        files, warns = BX.export(BM.sample_doc(), bw.cache, "unique", ["stl", "3mf"], {},
                                 os.path.join(out_dir, "bins_export"))
        log.append("bins files %d warnings %d" % (len(files), len(warns)))
        log.extend(warns)
        from packit.bins import subdiv
        from packit.bins.ui.bin_editor import BinEditor
        doc = BM.sample_doc()
        ed = BinEditor(bw, doc, doc.level(0)["bins"][0])
        ed.resize(1180, 760)
        ed.show()
        app.processEvents()
        ed.st.snapshot()
        ed.st.items()[0]["pos"] += 12
        ed._changed()
        app.processEvents()
        ed.grab().save(os.path.join(out_dir, "editor.png"))
        ed._apply()
        nb = ed.result_bin
        log.append("editor walls %d compartments %d" % (len(nb["walls"]), len(subdiv.regions(doc, nb))))
        from packit.bins import geometry, photo, toolshape, tooltray
        doc = BM.Doc()
        tb = BM.new_bin(1, 0.5, 0.5, 5 * BM.GF - BM.GFGAP, 3 * BM.GF - BM.GFGAP, kind="gf", handle="none")
        doc.level(0)["bins"].append(tb)
        for k in ("screwdriver", "wrench", "socket"):
            tooltray.add_tool(doc, tb, toolshape.shape_from_template(k, {}))
        ok, _ = tooltray.arrange(doc, tb)
        solid, _ = geometry.tool_tray_solid(doc, tb)
        log.append("tray arranged %s volume %.0f" % (ok, solid.volume()))
        from packit.bins.ui.tray_editor import TrayEditor
        te = TrayEditor(bw, doc, tb)
        te.resize(1240, 780)
        te.show()
        app.processEvents()
        te.grab().save(os.path.join(out_dir, "tray_editor.png"))
        te.close()
        import cv2
        img = cv2.cvtColor(photo.sheet_image("letter", 0, 6), cv2.COLOR_GRAY2BGR)
        fit = photo.detect_sheet(img, "letter")
        log.append("photo markers %d error %.3f mm" % (fit["markers"], fit["err_mm"]))
        # shaped tool pockets in the tool box insert
        from packit import exporter, model as M, shaped, solids
        w.switch_container(0)
        doc = w.doc
        e = shaped.lib_entry(toolshape.shape_from_template("screwdriver", {}))
        h = M.new_holder(doc.next_id(), e["key"], lib_entry=e)
        del doc.holders()[:]
        h["x"], h["y"] = doc.first_free(h) or (0, 0)
        doc.holders().append(h)
        sol = solids.holder_solid(doc, h)
        files, warns = exporter.export(doc, w.cache, "unique", ["stl"], os.path.join(out_dir, "shaped_export"))
        log.append("shaped holder volume %.0f files %d warnings %d" % (sol.volume(), len(files), len(warns)))
        log.append("OK")
        finish()

    QTimer.singleShot(1500, step(s1))


if __name__ == "__main__":
    sys.exit(main())
