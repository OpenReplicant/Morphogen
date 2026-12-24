import csv


def cents(s):
    return round(float(s.replace(".", "").replace(",", ".")) * 100)


def read(path):
    with open(path, newline="") as f:
        return [{"id": r["id"], "name": r["name"], "text": r["text"], "cents": cents(r["amount"])}
                for r in csv.DictReader(f, delimiter=";") if cents(r["amount"]) > 0]


def invoices(path):
    with open(path, newline="") as f:
        return [{"number": r["number"], "customer": r["customer"], "cents": cents(r["total"])} for r in csv.DictReader(f, delimiter=";")]
