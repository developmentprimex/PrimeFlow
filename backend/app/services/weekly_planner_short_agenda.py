"""The numbered agenda shared by Weekly Planner Short and its recorder."""

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.config import settings

RESULT_KEY = 'weekly_planner_short'
PLANNING_LEAD = timedelta(weeks=1)


def recording_window_for_plan_week(week_start: date) -> tuple[datetime, datetime]:
    tz = ZoneInfo(settings.APP_TIMEZONE)
    return (
        datetime.combine(week_start - PLANNING_LEAD, time.min, tz),
        datetime.combine(week_start, time.min, tz),
    )


def planner_url(moment: datetime) -> str:
    day = moment.astimezone(ZoneInfo(settings.APP_TIMEZONE)).date()
    monday = day - timedelta(days=day.weekday()) + PLANNING_LEAD
    return f'{settings.FRONTEND_URL.rstrip("/")}/weekly-planner-short?week={monday.isoformat()}'

QUESTIONS = (
    "KA/GA: FESTA/PV PER DY JAVET E ARDHSHME?",
    "KA/GA: DISKUTOHEN PROJEKTET DHE TAKIMET KRYESORE PËR JAVËN AKTUALE DHE JAVËN E ARDHSHME (PX JAV)",
    "A KA DICKA ME KA, QE DUHET GJITHSESI ME U RIORGANIZU PER ME MBERRI DEADLINE? (DEADLINES NUK SHTYHEN POR RIORGANIZOHEN)",
    "KA/GA: KONTROLLOHET NËSE KA PROJEKTE TË REJA QË DUHET TË FUTEN NË PLAN",
    "KA/GA: A KA EVENTE QE MARRIM PJESE QE PRITEN GJATE JAVES?",
    "KA/GA: CAKTOHEN DHE KONTROLLOHEN TAKIMET E JAVES SE ARDHSHME NE TEAMS",
    "A KA TAKIME JAVORE QE BEHEN CANCEL J.T?",
    "KA/GA: KONTROLLO SHENIMET TEK PX JAV NE PRIMEFLOW",
    "A PRESIM DICKA NGA KLIENTI PER PLNF J.T? DERGO EMAIL NESE KA NEVOJE?",
    "GA/KA: KONTROLLO GRUPIN INT GA/KA A KA DICKA PER J.T?",
    "CILAT DETYRA JANE ME HAPA QE DUHET TE PLANIFIKOHEN PER JAVEN TJETER, SQARO NGA 08:00",
    "PRJK QE KANE QENE KETE JAVE DHE NUK JANE VAZHDUAR, CILAT JANE HAPAT TJERE PER JT",
    "A JEMI TE ANGAZHUM ME KREJT PROJEKTET, NESE JO PROPOZO (KONTROLLA NE PORTALE)?",
    "KA: A KA NDONJE IDE PER STAFIN QE ESHTE NENGARKESE?",
    "KA/GA: DISKUTONI SOCIAL MEDIA/WEBI DHE PLANET NEXT WEEK?",
    "A KA DET QE DUHET TAK INT",
    "GA: PIKAT TE GR. RLZ JAV.",
    "DISKUTO ME KA/GT DETYRAT PERSONALISHT",
)
