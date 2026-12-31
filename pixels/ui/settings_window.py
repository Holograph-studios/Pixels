"""Tabbed Settings window: Identity & Wake Word, Voice, AI Models, Permissions, Startup."""

from __future__ import annotations

from typing import Dict, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from pixels.ai.providers import AIProviderClient, list_gemini_models, list_ollama_models
from pixels.automation.permissions import ACTION_PERMISSION_KEY, HARD_CONFIRM_ACTIONS
from pixels.core.config import (
    ConfigManager,
    get_windows_startup_enabled,
    set_windows_startup_enabled,
    suggest_wake_word,
)
from pixels.core.constants import EDGE_TTS_VOICES, ICONS_DIR
from pixels.core.events import EventBus
from pixels.core.secrets_store import SecretsStore
from pixels.voice.audio_capture import list_input_devices, test_microphone_level
from pixels.voice.stt_engine import check_stt_backends


class SettingsWindow(QDialog):
    """Unified settings editor persisting immediately to config.json & Windows Credential Vault."""

    test_voice_requested = Signal(str)

    def __init__(
        self,
        config: ConfigManager,
        secrets: SecretsStore,
        ai_client: AIProviderClient,
        bus: EventBus,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.config = config
        self.secrets = secrets
        self.ai_client = ai_client
        self.bus = bus
        self._original_name = str(config.get("identity", "name", "Pixels"))
        self._perm_combos: Dict[str, QComboBox] = {}

        icon_path = ICONS_DIR / "pixels_icon.ico"
        if icon_path.exists():
            self.setWindowIcon(QIcon(str(icon_path)))

        self.setWindowTitle("Pixels — Settings")
        self.resize(720, 620)
        self._build_ui()
        self._load_values()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(12)

        tabs = QTabWidget()
        tabs.addTab(self._build_identity_tab(), "Identity")
        tabs.addTab(self._build_voice_tab(), "Voice & Audio")
        tabs.addTab(self._build_ai_tab(), "AI Model")
        tabs.addTab(self._build_permissions_tab(), "Permissions")
        tabs.addTab(self._build_general_tab(), "Companion & Startup")
        layout.addWidget(tabs, 1)

        btn_row = QHBoxLayout()
        reset_btn = QPushButton("Reset Defaults")
        reset_btn.setObjectName("danger")
        reset_btn.clicked.connect(self._on_reset)
        btn_row.addWidget(reset_btn)
        btn_row.addStretch()

        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        save_btn = QPushButton("Save Settings")
        save_btn.setObjectName("primary")
        save_btn.clicked.connect(self._on_save)

        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(save_btn)
        layout.addLayout(btn_row)

    # ------------------------------------------------------------------
    # Tab 1: Identity & Wake Word
    # ------------------------------------------------------------------
    def _build_identity_tab(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(14, 14, 14, 14)

        grp = QGroupBox("Assistant Identity")
        form = QFormLayout(grp)
        form.setSpacing(10)

        self._name_edit = QLineEdit()
        self._name_edit.editingFinished.connect(self._on_name_edited)
        form.addRow("Assistant Name:", self._name_edit)

        self._wake_edit = QLineEdit()
        wake_row = QHBoxLayout()
        wake_row.addWidget(self._wake_edit, 1)
        auto_wake_btn = QPushButton("Match Name")
        auto_wake_btn.setToolTip('Set wake word to "Hey <Name>"')
        auto_wake_btn.clicked.connect(lambda: self._wake_edit.setText(suggest_wake_word(self._name_edit.text())))
        wake_row.addWidget(auto_wake_btn)
        form.addRow("Wake Word:", wake_row)

        self._user_name_edit = QLineEdit()
        self._user_name_edit.setPlaceholderText("e.g., Aqua (optional)")
        form.addRow("Your Name:", self._user_name_edit)

        self._lang_combo = QComboBox()
        for code, label in (
            ("en", "English"),
            ("es", "Spanish"),
            ("fr", "French"),
            ("de", "German"),
            ("ja", "Japanese"),
            ("hi", "Hindi"),
        ):
            self._lang_combo.addItem(f"{label} ({code})", code)
        form.addRow("Language:", self._lang_combo)

        self._accent_combo = QComboBox()
        for acc in ("en-US", "en-GB", "en-AU", "en-IE", "en-IN", "es-ES", "fr-FR", "de-DE", "ja-JP"):
            self._accent_combo.addItem(acc, acc)
        form.addRow("Accent / Locale:", self._accent_combo)

        self._personality_edit = QPlainTextEdit()
        self._personality_edit.setMaximumHeight(110)
        form.addRow("Personality:", self._personality_edit)

        lay.addWidget(grp)
        hint = QLabel("Tip: Changing the assistant name (e.g., Nova, Orion, Pixie) automatically offers to update the wake word.")
        hint.setWordWrap(True)
        hint.setObjectName("muted")
        lay.addWidget(hint)
        lay.addStretch()
        return page

    def _on_name_edited(self) -> None:
        new_name = self._name_edit.text().strip()
        if not new_name or new_name == self._original_name:
            return
        suggested = suggest_wake_word(new_name)
        current_wake = self._wake_edit.text().strip()
        if current_wake.lower() == suggest_wake_word(self._original_name).lower():
            ans = QMessageBox.question(
                self,
                "Update Wake Word?",
                f'You renamed your assistant to "{new_name}".\n\nUpdate wake word automatically to "{suggested}"?',
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if ans == QMessageBox.StandardButton.Yes:
                self._wake_edit.setText(suggested)
        self._original_name = new_name

    # ------------------------------------------------------------------
    # Tab 2: Voice & Audio
    # ------------------------------------------------------------------
    def _build_voice_tab(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(14, 14, 14, 14)

        grp_in = QGroupBox("Microphone & Recognition")
        form_in = QFormLayout(grp_in)
        self._voice_enabled = QCheckBox("Enable voice features")
        self._wake_enabled = QCheckBox("Enable continuous wake-word listening")
        self._mic_muted = QCheckBox("Mute microphone")
        form_in.addRow("", self._voice_enabled)
        form_in.addRow("", self._wake_enabled)
        form_in.addRow("", self._mic_muted)

        self._mic_combo = QComboBox()
        self._mic_combo.addItem("Auto (Best Real Mic — skips virtual)", None)
        for dev in list_input_devices():
            tag = " [virtual]" if dev.get("is_virtual") else ""
            self._mic_combo.addItem(f"{dev['name']}{tag} (#{dev['index']})", dev["index"])
        mic_row = QHBoxLayout()
        mic_row.addWidget(self._mic_combo, 1)
        test_mic_btn = QPushButton("Test Mic")
        test_mic_btn.setToolTip("Record 1.5s and check microphone signal level")
        test_mic_btn.clicked.connect(self._on_test_mic)
        mic_row.addWidget(test_mic_btn)
        form_in.addRow("Input Device:", mic_row)

        backends = check_stt_backends()
        self._stt_combo = QComboBox()
        self._stt_combo.addItem("Auto (best available)", "auto")
        self._stt_combo.addItem(
            f"Faster-Whisper ({'installed' if backends['faster_whisper'] else 'not installed'})",
            "faster_whisper",
        )
        self._stt_combo.addItem(
            f"SpeechRecognition ({'installed' if backends['speech_recognition'] else 'not installed'})",
            "speech_recognition",
        )
        form_in.addRow("STT Engine:", self._stt_combo)

        self._whisper_model_combo = QComboBox()
        self._whisper_model_combo.addItems(["tiny", "base", "small", "medium"])
        form_in.addRow("Whisper Model:", self._whisper_model_combo)

        self._wake_sens_spin = QDoubleSpinBox()
        self._wake_sens_spin.setRange(0.50, 0.95)
        self._wake_sens_spin.setSingleStep(0.02)
        self._wake_sens_spin.setToolTip("Lower = easier to trigger (e.g. 0.68–0.72). Higher = stricter exact match (0.95 misses slight mishearings).")
        form_in.addRow("Wake Match Strictness:", self._wake_sens_spin)

        self._silence_spin = QDoubleSpinBox()
        self._silence_spin.setRange(0.005, 0.10)
        self._silence_spin.setDecimals(3)
        self._silence_spin.setSingleStep(0.005)
        form_in.addRow("Silence Threshold:", self._silence_spin)
        lay.addWidget(grp_in)

        grp_out = QGroupBox("Text-to-Speech")
        form_out = QFormLayout(grp_out)
        self._tts_engine_combo = QComboBox()
        self._tts_engine_combo.addItem("Edge TTS (Natural Neural — online)", "edge_tts")
        self._tts_engine_combo.addItem("Native OS TTS (SAPI5 / macOS say / espeak-ng)", "sapi")
        self._tts_engine_combo.addItem("pyttsx3 (Offline optional)", "pyttsx3")
        self._tts_engine_combo.addItem("Off (text only)", "off")
        form_out.addRow("TTS Engine:", self._tts_engine_combo)

        self._tts_voice_combo = QComboBox()
        self._tts_voice_combo.setEditable(True)
        for v in EDGE_TTS_VOICES:
            self._tts_voice_combo.addItem(v["label"], v["id"])
        form_out.addRow("Voice:", self._tts_voice_combo)

        self._tts_rate_spin = QDoubleSpinBox()
        self._tts_rate_spin.setRange(0.6, 1.8)
        self._tts_rate_spin.setSingleStep(0.05)
        form_out.addRow("Speech Rate:", self._tts_rate_spin)

        self._tts_vol_spin = QDoubleSpinBox()
        self._tts_vol_spin.setRange(0.1, 1.0)
        self._tts_vol_spin.setSingleStep(0.05)
        form_out.addRow("Speech Volume:", self._tts_vol_spin)

        test_btn = QPushButton("🔊 Test Voice")
        test_btn.clicked.connect(self._on_test_voice)
        form_out.addRow("", test_btn)
        lay.addWidget(grp_out)
        lay.addStretch()
        return page

    # ------------------------------------------------------------------
    # Tab 3: AI Model & Secure Keys
    # ------------------------------------------------------------------
    def _build_ai_tab(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(14, 14, 14, 14)

        grp = QGroupBox("Provider Configuration")
        form = QFormLayout(grp)
        self._provider_combo = QComboBox()
        self._provider_combo.addItem("Ollama (Local — Recommended, Free & Private)", "ollama")
        self._provider_combo.addItem("OpenAI-Compatible Cloud API (OpenAI / Groq / OpenRouter)", "openai_compatible")
        self._provider_combo.addItem("Google Gemini API", "gemini")
        form.addRow("AI Provider:", self._provider_combo)

        self._ollama_url_edit = QLineEdit()
        form.addRow("Ollama URL:", self._ollama_url_edit)

        ollama_row = QHBoxLayout()
        self._ollama_model_combo = QComboBox()
        self._ollama_model_combo.setEditable(True)
        ollama_row.addWidget(self._ollama_model_combo, 1)
        refresh_ollama_btn = QPushButton("Refresh Models")
        refresh_ollama_btn.clicked.connect(self._refresh_ollama_models)
        ollama_row.addWidget(refresh_ollama_btn)
        form.addRow("Ollama Model:", ollama_row)

        self._openai_base_edit = QLineEdit()
        form.addRow("OpenAI Base URL:", self._openai_base_edit)
        self._openai_model_edit = QLineEdit()
        form.addRow("OpenAI Model:", self._openai_model_edit)
        self._openai_key_edit = QLineEdit()
        self._openai_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self._openai_key_edit.setPlaceholderText("Leave blank to keep existing key")
        form.addRow("OpenAI API Key:", self._openai_key_edit)
        self._openai_key_status = QLabel("")
        self._openai_key_status.setObjectName("muted")
        form.addRow("", self._openai_key_status)

        gemini_row = QHBoxLayout()
        self._gemini_model_combo = QComboBox()
        self._gemini_model_combo.setEditable(True)
        self._gemini_model_combo.addItems([
            "gemini-3.5-flash-lite",
            "gemini-flash-lite-latest",
            "gemini-3.1-flash-lite",
            "gemini-3.5-flash",
            "gemini-flash-latest",
        ])
        gemini_row.addWidget(self._gemini_model_combo, 1)
        refresh_gemini_btn = QPushButton("Refresh Models")
        refresh_gemini_btn.clicked.connect(self._refresh_gemini_models)
        gemini_row.addWidget(refresh_gemini_btn)
        form.addRow("Gemini Model:", gemini_row)
        self._gemini_key_edit = QLineEdit()
        self._gemini_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self._gemini_key_edit.setPlaceholderText("Leave blank to keep existing key")
        form.addRow("Gemini API Key:", self._gemini_key_edit)
        self._gemini_key_status = QLabel("")
        self._gemini_key_status.setObjectName("muted")
        form.addRow("", self._gemini_key_status)

        self._temp_spin = QDoubleSpinBox()
        self._temp_spin.setRange(0.0, 1.5)
        self._temp_spin.setSingleStep(0.1)
        form.addRow("Temperature:", self._temp_spin)

        test_ai_btn = QPushButton("🔌 Test AI Connection")
        test_ai_btn.clicked.connect(self._on_test_ai)
        form.addRow("", test_ai_btn)

        lay.addWidget(grp)
        vault_note = QLabel(f"🔒 Secret storage backend: {self.secrets.backend_name} — API keys are never written to config.json.")
        vault_note.setObjectName("muted")
        vault_note.setWordWrap(True)
        lay.addWidget(vault_note)
        lay.addStretch()
        return page

    # ------------------------------------------------------------------
    # Tab 4: Automation Permissions
    # ------------------------------------------------------------------
    def _build_permissions_tab(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(14, 14, 14, 14)

        note = QLabel(
            "Control what Pixels is allowed to do on your computer. "
            "Destructive actions (delete files, close apps, lock PC) can never be set to auto-allow."
        )
        note.setWordWrap(True)
        note.setObjectName("muted")
        lay.addWidget(note)

        self._recycle_chk = QCheckBox("Delete files safely to Windows Recycle Bin")
        lay.addWidget(self._recycle_chk)

        grp = QGroupBox("Action Allowlist Policies")
        form = QFormLayout(grp)
        seen_keys = []
        for action_name, key in ACTION_PERMISSION_KEY.items():
            if key in seen_keys:
                continue
            seen_keys.append(key)
            combo = QComboBox()
            is_hard = any(
                ACTION_PERMISSION_KEY.get(ha) == key for ha in HARD_CONFIRM_ACTIONS
            )
            if not is_hard:
                combo.addItem("Allow automatically (Safe)", "safe")
            combo.addItem("Ask every time (Confirm)", "confirm")
            combo.addItem("Blocked (Deny)", "deny")
            self._perm_combos[key] = combo
            form.addRow(key.replace("_", " ").title() + ":", combo)
        lay.addWidget(grp)
        lay.addStretch()
        scroll.setWidget(inner)
        return scroll

    # ------------------------------------------------------------------
    # Tab 5: Companion & Startup
    # ------------------------------------------------------------------
    def _build_general_tab(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(14, 14, 14, 14)

        grp_comp = QGroupBox("Companion Behavior")
        fc = QFormLayout(grp_comp)
        self._always_on_top_chk = QCheckBox("Keep companion always on top")
        self._roaming_chk = QCheckBox("Allow idle walking along desktop")
        self._bubbles_chk = QCheckBox("Show speech bubbles")
        fc.addRow("", self._always_on_top_chk)
        fc.addRow("", self._roaming_chk)
        fc.addRow("", self._bubbles_chk)

        self._size_spin = QSpinBox()
        self._size_spin.setRange(64, 256)
        self._size_spin.setSingleStep(16)
        fc.addRow("Character Size (px):", self._size_spin)

        self._speed_spin = QDoubleSpinBox()
        self._speed_spin.setRange(0.25, 3.0)
        self._speed_spin.setSingleStep(0.1)
        fc.addRow("Animation Speed:", self._speed_spin)

        self._opacity_spin = QDoubleSpinBox()
        self._opacity_spin.setRange(0.35, 1.0)
        self._opacity_spin.setSingleStep(0.05)
        fc.addRow("Window Opacity:", self._opacity_spin)

        self._sleep_spin = QSpinBox()
        self._sleep_spin.setRange(0, 1800)
        self._sleep_spin.setSuffix(" s (0 = never)")
        fc.addRow("Sleep Timeout:", self._sleep_spin)
        lay.addWidget(grp_comp)

        grp_st = QGroupBox("Startup & System Tray")
        fs = QFormLayout(grp_st)
        self._startup_chk = QCheckBox("Launch Pixels automatically at login (Windows / macOS / Linux)")
        self._min_tray_chk = QCheckBox("Minimize chat window to system tray on close")
        self._welcome_chk = QCheckBox("Show welcome bubble on launch")
        fs.addRow("", self._startup_chk)
        fs.addRow("", self._min_tray_chk)
        fs.addRow("", self._welcome_chk)
        lay.addWidget(grp_st)
        lay.addStretch()
        return page

    # ------------------------------------------------------------------
    # Load / Save / Helpers
    # ------------------------------------------------------------------
    def _load_values(self) -> None:
        ident = self.config.section("identity")
        self._name_edit.setText(str(ident.get("name", "Pixels")))
        self._original_name = self._name_edit.text()
        self._wake_edit.setText(str(ident.get("wake_word", "Hey Pixels")))
        self._user_name_edit.setText(str(ident.get("user_name", "")))
        self._personality_edit.setPlainText(str(ident.get("personality", "")))
        idx = self._lang_combo.findData(str(ident.get("language", "en")))
        if idx >= 0:
            self._lang_combo.setCurrentIndex(idx)
        idx = self._accent_combo.findData(str(ident.get("accent", "en-US")))
        if idx >= 0:
            self._accent_combo.setCurrentIndex(idx)

        voice = self.config.section("voice")
        self._voice_enabled.setChecked(bool(voice.get("enabled", True)))
        self._wake_enabled.setChecked(bool(voice.get("wake_word_enabled", True)))
        self._mic_muted.setChecked(bool(voice.get("mic_muted", False)))
        idx = self._mic_combo.findData(voice.get("input_device", None))
        if idx >= 0:
            self._mic_combo.setCurrentIndex(idx)
        idx = self._stt_combo.findData(str(voice.get("stt_engine", "auto")))
        if idx >= 0:
            self._stt_combo.setCurrentIndex(idx)
        self._whisper_model_combo.setCurrentText(str(voice.get("whisper_model", "base")))
        self._wake_sens_spin.setValue(float(voice.get("wake_sensitivity", 0.72)))
        self._silence_spin.setValue(float(voice.get("silence_threshold", 0.008)))
        idx = self._tts_engine_combo.findData(str(voice.get("tts_engine", "edge_tts")))
        if idx >= 0:
            self._tts_engine_combo.setCurrentIndex(idx)
        v_id = str(voice.get("tts_voice", "en-US-AriaNeural"))
        idx = self._tts_voice_combo.findData(v_id)
        if idx >= 0:
            self._tts_voice_combo.setCurrentIndex(idx)
        else:
            self._tts_voice_combo.setCurrentText(v_id)
        self._tts_rate_spin.setValue(float(voice.get("tts_rate", 1.0)))
        self._tts_vol_spin.setValue(float(voice.get("tts_volume", 0.9)))

        ai = self.config.section("ai")
        idx = self._provider_combo.findData(str(ai.get("provider", "ollama")))
        if idx >= 0:
            self._provider_combo.setCurrentIndex(idx)
        self._ollama_url_edit.setText(str(ai.get("ollama_url", "http://127.0.0.1:11434")))
        self._ollama_model_combo.setCurrentText(str(ai.get("ollama_model", "llama3.2")))
        self._openai_base_edit.setText(str(ai.get("openai_base_url", "https://api.openai.com/v1")))
        self._openai_model_edit.setText(str(ai.get("openai_model", "gpt-4o-mini")))
        self._gemini_model_combo.setCurrentText(str(ai.get("gemini_model", "gemini-3.5-flash-lite")))
        self._temp_spin.setValue(float(ai.get("temperature", 0.6)))
        self._openai_key_status.setText(f"Stored key: {self.secrets.mask_status('openai_api_key')}")
        self._gemini_key_status.setText(f"Stored key: {self.secrets.mask_status('gemini_api_key')}")

        perms = self.config.section("permissions")
        self._recycle_chk.setChecked(bool(perms.get("send_to_recycle_bin", True)))
        for key, combo in self._perm_combos.items():
            val = str(perms.get(key, "confirm"))
            idx = combo.findData(val)
            if idx >= 0:
                combo.setCurrentIndex(idx)

        comp = self.config.section("companion")
        self._always_on_top_chk.setChecked(bool(comp.get("always_on_top", True)))
        self._roaming_chk.setChecked(bool(comp.get("roaming_enabled", True)))
        self._bubbles_chk.setChecked(bool(comp.get("show_speech_bubbles", True)))
        self._size_spin.setValue(int(comp.get("character_size", 128)))
        self._speed_spin.setValue(float(comp.get("animation_speed", 1.0)))
        self._opacity_spin.setValue(float(comp.get("opacity", 1.0)))
        self._sleep_spin.setValue(int(comp.get("sleep_timeout_seconds", 180)))

        st = self.config.section("startup")
        self._startup_chk.setChecked(get_windows_startup_enabled() or bool(st.get("launch_at_startup", False)))
        self._min_tray_chk.setChecked(bool(st.get("minimize_to_tray", True)))
        self._welcome_chk.setChecked(bool(st.get("show_welcome_bubble", True)))

    def _apply_without_closing(self) -> None:
        voice_data = self._tts_voice_combo.currentData() or self._tts_voice_combo.currentText().strip()
        self.config.update_section("identity", {
            "name": self._name_edit.text().strip() or "Pixels",
            "wake_word": self._wake_edit.text().strip() or suggest_wake_word(self._name_edit.text()),
            "user_name": self._user_name_edit.text().strip(),
            "personality": self._personality_edit.toPlainText().strip(),
            "language": self._lang_combo.currentData() or "en",
            "accent": self._accent_combo.currentData() or "en-US",
        }, autosave=False)
        self.config.update_section("voice", {
            "enabled": self._voice_enabled.isChecked(),
            "wake_word_enabled": self._wake_enabled.isChecked(),
            "mic_muted": self._mic_muted.isChecked(),
            "input_device": self._mic_combo.currentData(),
            "stt_engine": self._stt_combo.currentData() or "auto",
            "whisper_model": self._whisper_model_combo.currentText().strip() or "base",
            "wake_sensitivity": float(self._wake_sens_spin.value()),
            "silence_threshold": float(self._silence_spin.value()),
            "tts_engine": self._tts_engine_combo.currentData() or "edge_tts",
            "tts_voice": str(voice_data or "en-US-AriaNeural"),
            "tts_rate": float(self._tts_rate_spin.value()),
            "tts_volume": float(self._tts_vol_spin.value()),
        }, autosave=False)
        self.config.update_section("ai", {
            "provider": self._provider_combo.currentData() or "ollama",
            "ollama_url": self._ollama_url_edit.text().strip() or "http://127.0.0.1:11434",
            "ollama_model": self._ollama_model_combo.currentText().strip() or "llama3.2",
            "openai_base_url": self._openai_base_edit.text().strip() or "https://api.openai.com/v1",
            "openai_model": self._openai_model_edit.text().strip() or "gpt-4o-mini",
            "gemini_model": self._gemini_model_combo.currentText().strip() or "gemini-3.5-flash-lite",
            "temperature": float(self._temp_spin.value()),
        }, autosave=False)

        if self._openai_key_edit.text().strip():
            self.secrets.set_secret("openai_api_key", self._openai_key_edit.text().strip())
            self._openai_key_edit.clear()
        if self._gemini_key_edit.text().strip():
            self.secrets.set_secret("gemini_api_key", self._gemini_key_edit.text().strip())
            self._gemini_key_edit.clear()

        perm_updates = {"send_to_recycle_bin": self._recycle_chk.isChecked()}
        for key, combo in self._perm_combos.items():
            perm_updates[key] = str(combo.currentData() or "confirm")
        self.config.update_section("permissions", perm_updates, autosave=False)

        self.config.update_section("companion", {
            "always_on_top": self._always_on_top_chk.isChecked(),
            "roaming_enabled": self._roaming_chk.isChecked(),
            "show_speech_bubbles": self._bubbles_chk.isChecked(),
            "character_size": int(self._size_spin.value()),
            "animation_speed": float(self._speed_spin.value()),
            "opacity": float(self._opacity_spin.value()),
            "sleep_timeout_seconds": int(self._sleep_spin.value()),
        }, autosave=False)

        launch_startup = self._startup_chk.isChecked()
        set_windows_startup_enabled(launch_startup)
        self.config.update_section("startup", {
            "launch_at_startup": launch_startup,
            "minimize_to_tray": self._min_tray_chk.isChecked(),
            "show_welcome_bubble": self._welcome_chk.isChecked(),
        }, autosave=True)
        self.bus.config_updated.emit("all")

    def _on_save(self) -> None:
        self._apply_without_closing()
        self.accept()

    def _on_test_mic(self) -> None:
        dev = self._mic_combo.currentData()
        res = test_microphone_level(duration_s=1.5, device=dev if isinstance(dev, int) else None)
        if not res.get("ok"):
            QMessageBox.warning(self, "Microphone Test Failed", f"{res.get('device_name')}: {res.get('error')}")
            return
        rms = float(res["rms"])
        peak = float(res["peak"])
        dev_name = str(res["device_name"])
        virt_note = "\n\n⚠ This appears to be a virtual microphone and may output silence." if res.get("is_virtual") else ""
        suggested = max(0.003, min(0.05, round(peak * 0.4, 3))) if peak > 0.005 else 0.005
        QMessageBox.information(
            self,
            "Microphone Test Result",
            f"Device: {dev_name}\nSample Rate: {res['sample_rate']} Hz\n"
            f"RMS Level: {rms:.5f}\nPeak Level: {peak:.5f}\n"
            f"Current Threshold: {self._silence_spin.value():.3f}\n"
            f"Suggested Threshold: {suggested:.3f}{virt_note}",
        )

    def _on_test_voice(self) -> None:
        self._apply_without_closing()
        name = self._name_edit.text().strip() or "Pixels"
        self.test_voice_requested.emit(f"Hi! I'm {name}, your desktop companion by Holograph Studios.")

    def _refresh_ollama_models(self) -> None:
        url = self._ollama_url_edit.text().strip() or "http://127.0.0.1:11434"
        ok, models, err = list_ollama_models(url)
        if not ok:
            QMessageBox.warning(self, "Ollama Not Reachable", err)
            return
        if not models:
            QMessageBox.information(self, "Ollama Connected", "Connected, but no models are downloaded yet.\nRun: ollama pull llama3.2")
            return
        cur = self._ollama_model_combo.currentText()
        self._ollama_model_combo.clear()
        self._ollama_model_combo.addItems(models)
        if cur in models:
            self._ollama_model_combo.setCurrentText(cur)

    def _refresh_gemini_models(self) -> None:
        key = self._gemini_key_edit.text().strip() or self.secrets.get_secret("gemini_api_key")
        ok, models, err = list_gemini_models(key)
        if not ok:
            QMessageBox.warning(self, "Gemini Error", err)
            return
        if not models:
            QMessageBox.information(self, "Gemini Connected", "No generateContent Gemini models returned.")
            return
        cur = self._gemini_model_combo.currentText()
        self._gemini_model_combo.clear()
        self._gemini_model_combo.addItems(models)
        if cur in models:
            self._gemini_model_combo.setCurrentText(cur)

    def _on_test_ai(self) -> None:
        self._apply_without_closing()
        self._openai_key_status.setText(f"Stored key: {self.secrets.mask_status('openai_api_key')}")
        self._gemini_key_status.setText(f"Stored key: {self.secrets.mask_status('gemini_api_key')}")
        ok, msg = self.ai_client.test_connection()
        if ok:
            QMessageBox.information(self, "Connection Successful", msg)
        else:
            QMessageBox.warning(self, "Connection Failed", msg)

    def _on_reset(self) -> None:
        ans = QMessageBox.question(
            self,
            "Reset Settings",
            "Reset all settings to defaults? (API keys in Windows Credential Vault are kept.)",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if ans == QMessageBox.StandardButton.Yes:
            self.config.reset_defaults()
            self._load_values()
            self.bus.config_updated.emit("all")
