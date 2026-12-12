"""PWM Test Activity.

Man hinh Settings de test nhanh 1 chan PWM (vd kiem tra LED/buzzer/motor noi
ngoai) qua slider dieu khien duty cycle, dung PWMManager (mpos/pwm_manager.py)
de tranh dung do voi LEDC channel 7 ma buzzer.c da chiem — xem docstring
trong pwm_manager.py."""

import lvgl as lv
from mpos import Activity, DisplayMetrics, PWMManager

_DEFAULT_FREQ = 1000


class PWMTestActivity(Activity):
    pin_input = None
    freq_input = None
    duty_slider = None
    duty_value_label = None
    status_label = None
    _active_pin = None

    def onCreate(self):
        screen = lv.obj()
        screen.set_style_pad_all(DisplayMetrics.pct_of_width(1), lv.PART.MAIN)
        screen.set_flex_flow(lv.FLEX_FLOW.COLUMN)
        lv.group_get_default().add_obj(screen)
        self.setContentView(screen)

    def onResume(self, screen):
        super().onResume(screen)
        screen.clean()

        title = lv.label(screen)
        title.set_text("PWM Test")
        title.set_style_text_font(lv.font_montserrat_14, lv.PART.MAIN)

        subtitle = lv.label(screen)
        subtitle.set_style_text_font(lv.font_montserrat_10, lv.PART.MAIN)
        subtitle.set_style_text_color(lv.color_hex(0x999999), lv.PART.MAIN)
        subtitle.set_long_mode(lv.label.LONG_MODE.WRAP)
        subtitle.set_width(lv.pct(95))
        subtitle.set_text(
            "Kiem tra nhanh 1 chan GPIO voi PWM (vd LED/buzzer/motor noi "
            "ngoai). Dung PWMManager de tu tranh LEDC channel ma buzzer he "
            "thong da chiem — xem Resource Monitor de biet so kenh con lai."
        )

        sep = lv.obj(screen)
        sep.set_size(lv.pct(100), 2)
        sep.set_style_bg_color(lv.color_hex(0x666666), lv.PART.MAIN)

        pin_cont = lv.obj(screen)
        pin_cont.set_width(lv.pct(100))
        pin_cont.set_height(lv.SIZE_CONTENT)
        pin_cont.set_style_border_width(0, lv.PART.MAIN)
        pin_cont.set_style_pad_all(0, lv.PART.MAIN)
        pin_cont.set_flex_flow(lv.FLEX_FLOW.ROW)
        pin_cont.set_style_flex_main_place(lv.FLEX_ALIGN.SPACE_BETWEEN, lv.PART.MAIN)
        lv.label(pin_cont).set_text("GPIO pin:")
        self.pin_input = lv.textarea(pin_cont)
        self.pin_input.set_one_line(True)
        self.pin_input.set_width(lv.pct(30))
        self.pin_input.set_text("2")
        self.pin_input.set_accepted_chars("0123456789")

        freq_cont = lv.obj(screen)
        freq_cont.set_width(lv.pct(100))
        freq_cont.set_height(lv.SIZE_CONTENT)
        freq_cont.set_style_border_width(0, lv.PART.MAIN)
        freq_cont.set_style_pad_all(0, lv.PART.MAIN)
        freq_cont.set_flex_flow(lv.FLEX_FLOW.ROW)
        freq_cont.set_style_flex_main_place(lv.FLEX_ALIGN.SPACE_BETWEEN, lv.PART.MAIN)
        lv.label(freq_cont).set_text("Freq (Hz):")
        self.freq_input = lv.textarea(freq_cont)
        self.freq_input.set_one_line(True)
        self.freq_input.set_width(lv.pct(30))
        self.freq_input.set_text(str(_DEFAULT_FREQ))
        self.freq_input.set_accepted_chars("0123456789")

        self.duty_value_label = lv.label(screen)
        self.duty_value_label.set_text("Duty: 0%")

        self.duty_slider = lv.slider(screen)
        self.duty_slider.set_width(lv.pct(90))
        self.duty_slider.set_range(0, 100)
        self.duty_slider.set_value(0, lv.ANIM.OFF)
        self.duty_slider.add_event_cb(self._on_duty_change, lv.EVENT.VALUE_CHANGED, None)

        self.status_label = lv.label(screen)
        self.status_label.set_style_text_font(lv.font_montserrat_10, lv.PART.MAIN)
        self.status_label.set_style_text_color(lv.color_hex(0x999999), lv.PART.MAIN)
        self.status_label.set_text("Not started.")

        btn_cont = lv.obj(screen)
        btn_cont.set_width(lv.pct(100))
        btn_cont.set_height(lv.SIZE_CONTENT)
        btn_cont.set_style_border_width(0, lv.PART.MAIN)
        btn_cont.set_style_pad_all(5, lv.PART.MAIN)
        btn_cont.set_flex_flow(lv.FLEX_FLOW.ROW)
        btn_cont.set_style_flex_main_place(lv.FLEX_ALIGN.SPACE_BETWEEN, lv.PART.MAIN)

        back_btn = lv.button(btn_cont)
        back_btn.set_size(lv.pct(30), lv.SIZE_CONTENT)
        back_lbl = lv.label(back_btn)
        back_lbl.set_text("Back")
        back_lbl.center()
        back_btn.add_event_cb(lambda e: self.finish(), lv.EVENT.CLICKED, None)

        stop_btn = lv.button(btn_cont)
        stop_btn.set_size(lv.pct(30), lv.SIZE_CONTENT)
        stop_lbl = lv.label(stop_btn)
        stop_lbl.set_text("Stop")
        stop_lbl.center()
        stop_btn.add_event_cb(lambda e: self._stop(), lv.EVENT.CLICKED, None)

        start_btn = lv.button(btn_cont)
        start_btn.set_size(lv.pct(30), lv.SIZE_CONTENT)
        start_lbl = lv.label(start_btn)
        start_lbl.set_text("Start")
        start_lbl.center()
        start_btn.add_event_cb(lambda e: self._start(), lv.EVENT.CLICKED, None)

    def onPause(self, screen):
        # An toan khi roi man hinh ma quen bam Stop: luon giai phong kenh
        # PWM dang dung de tranh ro ri kenh LEDC (xem PWMManager.release
        # docstring — machine.PWM khong tu deinit khi object bi GC).
        self._stop()
        super().onPause(screen)

    def _start(self):
        try:
            pin = int(self.pin_input.get_text())
            freq = int(self.freq_input.get_text()) or _DEFAULT_FREQ
        except ValueError:
            self.status_label.set_text("Invalid pin or frequency.")
            self.status_label.set_style_text_color(lv.color_hex(0xFF6666), lv.PART.MAIN)
            return

        self._stop()  # dam bao khong giu 2 kenh cung luc neu nguoi dung bam Start lai voi pin khac
        try:
            duty_pct = self.duty_slider.get_value()
            duty_u16 = int(duty_pct * 65535 / 100)
            PWMManager.acquire(pin, freq=freq, duty_u16=duty_u16, label="pwm_test")
        except RuntimeError as e:
            self.status_label.set_text("Error: %s" % e)
            self.status_label.set_style_text_color(lv.color_hex(0xFF6666), lv.PART.MAIN)
            return

        self._active_pin = pin
        self.status_label.set_text("Running on GPIO%d at %d Hz" % (pin, freq))
        self.status_label.set_style_text_color(lv.color_hex(0x66FF66), lv.PART.MAIN)

    def _stop(self):
        if self._active_pin is not None:
            PWMManager.release(self._active_pin)
            self._active_pin = None
            if self.status_label:
                self.status_label.set_text("Stopped.")
                self.status_label.set_style_text_color(lv.color_hex(0x999999), lv.PART.MAIN)

    def _on_duty_change(self, event):
        pct = self.duty_slider.get_value()
        self.duty_value_label.set_text("Duty: %d%%" % pct)
        if self._active_pin is not None:
            pwm = PWMManager.get_instance(self._active_pin)
            if pwm is not None:
                pwm.duty_u16(int(pct * 65535 / 100))
