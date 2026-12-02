import re


def without_task_continuation_column(body: str) -> str:
    """Hide the retired per-task response in saved ASCII report tables."""
    result = []
    column = None
    width = 0
    def strip_border(line: str) -> str:
        raw = line.rstrip("\r\n")
        if column is None or not re.fullmatch(r"\+(?:-+\+)+", raw.strip()):
            return line
        cells = raw.strip()[1:-1].split("+")
        if len(cells) != width:
            return line
        del cells[column]
        return "+" + "+".join(cells) + "+" + line[len(raw):]

    for line in body.splitlines(keepends=True):
        raw = line.rstrip("\r\n")
        prefix = raw.lstrip()
        if re.fullmatch(r"\+(?:-+\+)+", prefix):
            result.append(strip_border(line))
            continue
        if not prefix.startswith("|") or not prefix.endswith("|"):
            column = None
            result.append(line)
            continue
        cells = prefix[1:-1].split("|")
        headers = [cell.strip().upper() for cell in cells]
        if headers[0] == "NR":
            column = headers.index("VAZHDON?") if "VAZHDON?" in headers else None
            width = len(cells)
            if column is not None and result:
                result[-1] = strip_border(result[-1])
        if column is not None and len(cells) == width:
            del cells[column]
            indent = raw[:len(raw) - len(prefix)]
            result.append(indent + "|" + "|".join(cells) + "|" + line[len(raw):])
        else:
            result.append(line)
    return "".join(result)
