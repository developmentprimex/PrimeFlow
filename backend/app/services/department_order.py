DEPARTMENT_ORDER = {code: index for index, code in enumerate(("DEV", "GD", "PCM", "GA", "FIN"))}

DEPARTMENT_ALIASES = {
    "DEVELOPMENT": "DEV", "ZHV": "DEV", "ZHVILLIM": "DEV",
    "GRAPHIC DESIGN": "GD", "GDS": "GD", "DSG": "GD", "DIZAJN": "GD",
    "PRODUCT CONTENT": "PCM", "PROJECT CONTENT": "PCM", "PROJECT CONTENT MANAGER": "PCM",
    "PRODUCT CONTENT MANAGER": "PCM", "FINANCE": "FIN",
}


def canonical_department_code(code: str | None) -> str:
    value = (code or "").strip().upper()
    return DEPARTMENT_ALIASES.get(value, value or "-")


def department_name_sort_key(name: str) -> tuple[int, str]:
    return DEPARTMENT_ORDER.get(canonical_department_code(name), len(DEPARTMENT_ORDER)), name.casefold()


def department_sort_key(department):
    code = canonical_department_code(department.code)
    name_rank, name = department_name_sort_key(department.name)
    return (
        DEPARTMENT_ORDER.get(code, name_rank),
        name,
        str(department.id),
    )
