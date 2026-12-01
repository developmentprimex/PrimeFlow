from app.services.task_title_rules import normalize_email_task_title, title_has_eight_am_indicator


def test_em_task_gets_one_0800_prefix() -> None:
    assert normalize_email_task_title("EF: EM TEST") == "08:00 EF: EM TEST"
    assert normalize_email_task_title("08:00 EF: EM TEST") == "08:00 EF: EM TEST"
    assert normalize_email_task_title("SYS: EM TEST", is_system_task=True) == "SYS: EM TEST"


def test_em_and_literal_time_are_both_0800_indicators() -> None:
    assert title_has_eight_am_indicator("EF: EM TEST")
    assert title_has_eight_am_indicator("EF: 08:00 TEST")
    assert not title_has_eight_am_indicator("EF: EMAIL TEST")
    assert not title_has_eight_am_indicator("SYS: EM TEST", is_system_task=True)
    assert title_has_eight_am_indicator("SYS: 08:00 TEST", is_system_task=True)


def test_only_the_first_nonblank_line_classifies_the_task() -> None:
    for body in ("08:00", "EM: User access", "em: User access"):
        title = f"RA/EH: PIM meeting\r\n\r\n{body}"
        assert not title_has_eight_am_indicator(title)
        assert normalize_email_task_title(title) == title

    for marker in ("em", "EM", "Em"):
        title = f"RA/EH: {marker} CHECK\nStart at 08:00"
        assert title_has_eight_am_indicator(title)
        assert normalize_email_task_title(title) == f"08:00 {title}"

    assert title_has_eight_am_indicator("\n  RA/EH: 08:00 CHECK\nDetails")
