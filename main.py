import sys
import cv2
import numpy as np
from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout,
    QStackedWidget, QMessageBox, QDesktopWidget
)
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QImage
from ui_pages.skin_type_survey_page import SkinTypeSurveyPage

# UI
from ui_pages.home_page import HomePage
from ui_pages.capture_page import ProductCapturePage, FaceCapturePage
from ui_pages.result_pages import FaceResultPage, ProductRecommendPage
from ui_pages.loading_page import LoadingPage

# Webcam
from webcam_thread.webcam import WebcamThread

# Workers
from analysis_worker import AnalysisWorker
from product_analysis_worker import ProductAnalysisWorker

# DB
from db_manager.database import DatabaseManager


class BeautyFinderApp(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("AI 뷰티 파인더")
        self.setGeometry(100, 100, 800, 600)
        self.setFixedSize(self.width(), self.height())
        self.center()

        # 상태 변수
        self.webcam_last_frame = None
        self.webcam_thread = None
        self.db_manager = DatabaseManager()
        self.user_tone = None
        self.user_color = None
        self.user_skin_type = None

        # 레이아웃
        self.central_widget = QWidget()
        self.setCentralWidget(self.central_widget)
        self.main_layout = QVBoxLayout(self.central_widget)

        self.stacked_widget = QStackedWidget()
        self.main_layout.addWidget(self.stacked_widget)

        # 페이지 생성
        self.create_pages()
        self.apply_styles()
        self.stacked_widget.setCurrentWidget(self.pages['home'])

    # ---------------- 페이지 생성 ----------------
    def create_pages(self):
        self.pages = {}
        self.pages['home'] = HomePage(self)
        self.pages['product_capture'] = ProductCapturePage(self)
        self.pages['face_capture'] = FaceCapturePage(self)
        self.pages['face_result'] = FaceResultPage(self)
        self.pages['product_recommend'] = ProductRecommendPage(self)
        self.pages['loading'] = LoadingPage(self)
        self.pages['skin_survey'] = SkinTypeSurveyPage(self)

        for key in self.pages:
            self.stacked_widget.addWidget(self.pages[key])

        # 버튼 연결
        self.pages['home'].product_btn.clicked.connect(self.show_product_capture)
        self.pages['home'].face_btn.clicked.connect(self.show_face_capture)
        self.pages['product_capture'].home_btn.clicked.connect(self.go_home)
        self.pages['face_capture'].home_btn.clicked.connect(self.go_home)
        self.pages['face_result'].go_home_btn.clicked.connect(self.go_home)
        self.pages['product_recommend'].go_home_btn.clicked.connect(self.go_home)
        self.pages['product_capture'].capture_btn.clicked.connect(self.start_product_analysis)
        self.pages['face_capture'].capture_btn.clicked.connect(self.start_face_analysis)
        self.pages['skin_survey'].submitted.connect(self.on_skin_survey_submitted)

    # ---------------- 제품 분석 ----------------
    def start_product_analysis(self):
        if self.webcam_last_frame is None or getattr(self.webcam_last_frame, 'size', 0) == 0:
            QMessageBox.warning(self, "안내", "웹캠 프레임을 아직 받지 못했어요.")
            return

        self.stop_webcam()
        self.pages['loading'].set_message("제품을 인식하고 있어요...", "잠시만 기다려 주세요")
        self.stacked_widget.setCurrentWidget(self.pages['loading'])
        QApplication.processEvents()

        self.product_analysis_thread = ProductAnalysisWorker(self.webcam_last_frame, self.db_manager)
        self.product_analysis_thread.finished_ok.connect(self.on_product_analysis_done)
        self.product_analysis_thread.finished_err.connect(self.on_product_analysis_error)
        self.product_analysis_thread.start()

    def on_product_analysis_done(self, payload):
        try:
            # ✅ OCR 디버그 요약 (선택)
            raws = payload.get('ocr_raw', [])
            lines = []
            for v in raws:
                vname = v.get('variant', 'ocr')
                for line in v.get('lines', [])[:5]:
                    lines.append(f"[{vname}] {line['text']} (conf={line['conf']:.2f})")
            if lines:
                from PyQt5.QtWidgets import QMessageBox
                QMessageBox.information(self, "OCR 디버그", "\n".join(lines[:15]))
        except Exception:
            pass

        # ✅ 제품 추천 페이지 업데이트
        self.pages['product_recommend'].update_recommendations(payload)
        self.stacked_widget.setCurrentWidget(self.pages['product_recommend'])


        # 추천 페이지로
        self.pages['product_recommend'].update_recommendations(payload)
        self.stacked_widget.setCurrentWidget(self.pages['product_recommend'])


    def on_product_analysis_error(self, msg):
        QMessageBox.critical(self, "OCR 분석 오류", msg)
        self.go_home()

    # ---------------- 얼굴 분석 ----------------
    def start_face_analysis(self):
        if self.webcam_last_frame is None or getattr(self.webcam_last_frame, 'size', 0) == 0:
            QMessageBox.warning(self, "안내", "웹캠 프레임을 아직 받지 못했어요.")
            return

        self.stop_webcam()
        self.pages['loading'].set_message("피부톤을 분석하고 있어요...", "잠시만 기다려 주세요")
        self.stacked_widget.setCurrentWidget(self.pages['loading'])
        QApplication.processEvents()

        self.analysis_thread = AnalysisWorker(self.webcam_last_frame)
        self.analysis_thread.finished_ok.connect(self.on_analysis_done)
        self.analysis_thread.finished_err.connect(self.on_analysis_error)
        self.analysis_thread.start()

    def on_analysis_done(self, user_tone_num, user_color, brightness):
        """얼굴 분석 성공 → 설문 페이지로 이동"""
        try:
            self.user_tone = user_tone_num     # 예: '21', '23' 등
            self.user_color = user_color       # 예: '봄웜', '여름쿨' 등 (분석 모듈 반환값)

            QMessageBox.information(
                self, "피부 분석 결과",
                f"피부톤: {user_tone_num}호\n퍼스널 컬러: {user_color}\n피부 밝기: {brightness:.2f}\n\n이제 간단한 5문항으로 피부타입을 판별합니다."
            )
            # 설문으로 이동
            self.pages['skin_survey'].set_initial_info(self.user_color, self.user_tone)
            self.stacked_widget.setCurrentWidget(self.pages['skin_survey'])

        except Exception as e:
            QMessageBox.critical(self, "분석 오류", f"추천 준비 중 오류: {e}")
            self.go_home()
            
    def on_skin_survey_submitted(self, skin_type: str, scores: dict):
        """설문 완료 → 타입별 추천 생성 → 결과 페이지 표시"""
        try:
            self.user_skin_type = skin_type   # '지성' / '건성' / '민감성'
            sections = self.db_manager.recommend_by_types(
                personal_color=self.user_color,
                skin_type=self.user_skin_type,
                number=self.user_tone,        # '21', '23' 등
                k_per_section=6
            )

            title = "AI 분석 결과"
            subtitle = f"퍼스널컬러: {self.user_color} · 호수: {self.user_tone}호 · 피부타입: {self.user_skin_type}"
            self.pages['face_result'].set_sections(title, subtitle, sections)
            self.stacked_widget.setCurrentWidget(self.pages['face_result'])

        except Exception as e:
            QMessageBox.critical(self, "추천 오류", f"추천 생성 중 오류: {e}")
            self.go_home()

    def on_analysis_error(self, msg):
        QMessageBox.critical(self, "분석 오류", msg)
        self.go_home()

    # ---------------- UI 스타일 ----------------
    def apply_styles(self):
        self.setStyleSheet("""
            QWidget { background-color: #fdf6f9; }
            QPushButton#main_menu_btn {
                background-color: #ff87ab;
                color: white;
                font-size: 2.5em;
                font-weight: bold;
                padding: 40px 60px;
                border: 1px solid #ff87ab;
                border-radius: 20px;
            }
            QPushButton#main_menu_btn:hover { background-color: #e67a9a; }
            QPushButton#capture_btn {
                background-color: #87e3ff;
                color: white;
                font-size: 2em;
                font-weight: bold;
                padding: 30px;
                border-radius: 50px;
            }
            QPushButton#capture_btn:hover { background-color: #7ac8e6; }
            QPushButton#home_btn {
                background-color: #ccc;
                color: white;
                font-size: 2em;
                font-weight: bold;
                padding: 30px;
                border-radius: 50px;
            }
            QPushButton#home_btn:hover { background-color: #bbb; }
        """)

    # ---------------- 네비게이션 ----------------
    def go_home(self):
        self.stop_webcam()
        self.stacked_widget.setCurrentWidget(self.pages['home'])

    def show_product_capture(self):
        self.start_webcam_and_connect(self.pages['product_capture'])
        self.stacked_widget.setCurrentWidget(self.pages['product_capture'])

    def show_face_capture(self):
        self.start_webcam_and_connect(self.pages['face_capture'])
        self.stacked_widget.setCurrentWidget(self.pages['face_capture'])

    # ---------------- 웹캠 ----------------
    def start_webcam_and_connect(self, page_widget):
        if self.webcam_thread and self.webcam_thread.isRunning():
            self.webcam_thread.stop()
            self.webcam_thread.wait()

        self.webcam_thread = WebcamThread()
        try:
            self.webcam_thread.change_pixmap_signal.connect(page_widget.update_frame)
        except Exception:
            pass

        def _stash_last(qimg: QImage):
            w = qimg.width()
            h = qimg.height()
            ptr = qimg.bits()
            ptr.setsize(h * qimg.bytesPerLine())
            arr = np.frombuffer(ptr, np.uint8).reshape((h, qimg.bytesPerLine() // 3, 3))[:, :w, :]
            self.webcam_last_frame = cv2.cvtColor(arr, cv2.COLOR_RGB2BGR)

        try:
            self.webcam_thread.change_pixmap_signal.connect(_stash_last)
        except Exception:
            pass

        self.webcam_thread.start()

    def stop_webcam(self):
        if self.webcam_thread and self.webcam_thread.isRunning():
            self.webcam_thread.stop()
            self.webcam_thread.wait()

    # ---------------- 윈도우 ----------------
    def closeEvent(self, event):
        self.stop_webcam()
        event.accept()

    def center(self):
        qr = self.frameGeometry()
        cp = QDesktopWidget().availableGeometry().center()
        qr.moveCenter(cp)
        self.move(qr.topLeft())


if __name__ == "__main__":
    app = QApplication(sys.argv)
    main_app = BeautyFinderApp()
    main_app.show()
    sys.exit(app.exec_())
