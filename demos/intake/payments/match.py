import csv
import difflib
import json
import sys

import bank

CONF = json.load(open("settings.json"))


def clean(name):
    name = name.lower()
    for w in CONF["drop"]:
        name = name.replace(w, "")
    return name.strip()


def by_number(line, invoices):
    for inv in invoices:
        if inv["number"] in line["text"]:
            return inv


def by_name(line, invoices):
    best, score = None, 0
    for inv in invoices:
        if inv["cents"] != line["cents"]:
            continue
        r = difflib.SequenceMatcher(None, clean(line["name"]), clean(inv["customer"])).ratio()
        if r > score:
            best, score = inv, r
    if score >= CONF["name_ratio"]:
        return best


def main(folder):
    lines = bank.read(f"{folder}/bank.csv")
    invoices = bank.invoices(f"{folder}/invoices.csv")
    out = csv.writer(sys.stdout, lineterminator="\n")
    out.writerow(["line", "invoice", "how"])
    for line in lines:
        inv, how = by_number(line, invoices), "number"
        if not inv:
            inv, how = by_name(line, invoices), "name"
        if inv:
            invoices.remove(inv)
            out.writerow([line["id"], inv["number"], how])
        else:
            out.writerow([line["id"], "", "by hand"])


if __name__ == "__main__":
    main(sys.argv[1])
