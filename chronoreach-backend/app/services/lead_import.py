"""Read leads from CSV and Excel files."""
import csv
import io
import re
import zipfile
from collections.abc import Iterator

from openpyxl import load_workbook
from pydantic import EmailStr, TypeAdapter, ValidationError

MAX_BYTES = 5 * 1024 * 1024
MAX_UNZIPPED = 60 * 1024 * 1024
MAX_ROWS = 10_000
FIELDS = {"email": 320, "first_name": 120, "last_name": 120, "full_name": 240, "company": 200, "title": 200,
          "phone": 32, "notes": 5000}
_ALIASES = {
    "email": {"email", "emailaddress", "emailid", "mail", "workemail", "businessemail"},
    "first_name": {"firstname", "first", "givenname", "forename"},
    "last_name": {"lastname", "last", "surname", "familyname"},
    "full_name": {"name", "fullname", "contact", "contactname", "lead", "leadname"},
    "company": {"company", "companyname", "org", "organization", "organisation", "account", "employer", "business"},
    "title": {"title", "jobtitle", "designation", "role", "position"},
    "phone": {"phone", "phonenumber", "mobile", "mobilenumber", "cell", "telephone", "tel", "contactnumber"},
    "notes": {"notes", "note", "insight", "comments", "description"},
}
_email = TypeAdapter(EmailStr)


class ImportProblem(ValueError):
    pass


def clean_email(value: str) -> str | None:
    try:
        return str(_email.validate_python(value.strip().removeprefix("mailto:"))).lower()
    except ValidationError:
        return None


def clean_phone(value: str) -> str:
    """Digits with a leading +, or empty if this is not a full international number."""
    digits = re.sub(r"[^\d+]", "", value)
    if digits.startswith("00"):
        digits = "+" + digits[2:]
    return digits if re.fullmatch(r"\+[1-9]\d{7,14}", digits) else ""


def read_table(filename: str, data: bytes) -> tuple[list[str], list[list[str]]]:
    if len(data) > MAX_BYTES:
        raise ImportProblem("The file is larger than 5 MB. Split it into smaller files.")
    name = filename.lower()
    if name.endswith(".xlsx"):
        rows = _xlsx(data)
    elif name.endswith((".csv", ".tsv", ".txt")):
        rows = _csv(data)
    elif name.endswith(".xls"):
        raise ImportProblem("Old .xls files are not supported. Save the sheet as .xlsx or .csv and try again.")
    else:
        raise ImportProblem("Use a .csv or .xlsx file.")
    table = []
    for row in rows:
        if any(row):
            table.append(row)
        if len(table) > MAX_ROWS + 1:
            raise ImportProblem(f"The file has more than {MAX_ROWS:,} rows. Split it into smaller files.")
    if len(table) < 2:
        raise ImportProblem("The file needs a header row and at least one lead.")
    header = [h or f"Column {i + 1}" for i, h in enumerate(table[0])]
    return header, [r[:len(header)] + [""] * (len(header) - len(r)) for r in table[1:]]


def _csv(data: bytes) -> Iterator[list[str]]:
    for encoding in ("utf-8-sig", "utf-16") if data[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig", "cp1252"):
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ImportProblem("The file's text could not be read. Save it as a UTF-8 CSV.")
    try:
        dialect = csv.Sniffer().sniff(text[:4096].split("\n")[0], delimiters=",;\t|")
        delimiter = dialect.delimiter
    except csv.Error:
        delimiter = ","
    try:
        for row in csv.reader(io.StringIO(text, newline=""), delimiter=delimiter):
            yield [c.strip() for c in row]
    except csv.Error as exc:
        raise ImportProblem("The CSV file is damaged and could not be read.") from exc


def _xlsx(data: bytes) -> Iterator[list[str]]:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if sum(i.file_size for i in archive.infolist()) > MAX_UNZIPPED:
                raise ImportProblem("The spreadsheet is too large when opened.")
        sheet = load_workbook(io.BytesIO(data), read_only=True, data_only=True).worksheets[0]
        for row in sheet.iter_rows(values_only=True, max_col=60):
            yield ["" if c is None else str(int(c)) if isinstance(c, float) and c.is_integer() else str(c).strip()
                   for c in row]
    except ImportProblem:
        raise
    except Exception as exc:
        raise ImportProblem("The spreadsheet could not be opened. Is it a valid .xlsx file?") from exc


def guess_mapping(header: list[str], rows: list[list[str]]) -> dict[str, int]:
    keys = [re.sub(r"[^a-z]", "", h.lower()) for h in header]
    mapping: dict[str, int] = {}
    for field, names in _ALIASES.items():
        for i, key in enumerate(keys):
            if key in names and i not in mapping.values():
                mapping[field] = i
                break
    if "email" not in mapping:  # no obvious heading: find the column full of addresses
        for i in range(len(header)):
            if i not in mapping.values() and sum("@" in r[i] for r in rows[:20]) > min(len(rows), 20) / 2:
                mapping["email"] = i
                break
    if "first_name" in mapping:
        mapping.pop("full_name", None)
    return mapping


def to_leads(header: list[str], rows: list[list[str]],
             mapping: dict[str, int]) -> tuple[dict[str, dict[str, str]], int]:
    """({email: fields}, how many rows had no valid email). Later duplicates of an address are ignored.

    Columns that are not a known field are kept in the notes, so the agent can still use them.
    """
    extra = [i for i in range(len(header)) if i not in mapping.values()]
    leads: dict[str, dict[str, str]] = {}
    invalid = 0
    for row in rows:
        values = {f: row[i][:FIELDS[f]] for f, i in mapping.items()}
        email = clean_email(values.pop("email", ""))
        if not email:
            invalid += 1
            continue
        if full := values.pop("full_name", ""):
            first, _, last = full.partition(" ")
            values.setdefault("first_name", first[:120])
            values.setdefault("last_name", last.strip()[:120])
        more = [f"{header[i]}: {row[i][:500]}" for i in extra if row[i]]
        values["notes"] = "\n".join(filter(None, [values.get("notes", ""), *more]))[:5000]
        for key in ("first_name", "last_name"):  # "PRIYA" and "priya" read badly in a greeting
            name = values.get(key, "")
            if name.isupper() or name.islower():
                values[key] = name.title()
        if "phone" in values:
            values["phone"] = clean_phone(values["phone"])
        leads.setdefault(email, values)
    return leads, invalid
