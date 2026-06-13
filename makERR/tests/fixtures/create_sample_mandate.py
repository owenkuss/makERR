"""Script to generate tests/fixtures/sample_mandate.docx."""
import pathlib
import docx

def create_sample_mandate():
    doc = docx.Document()
    doc.add_heading("Investment Mandate", level=1)

    table = doc.add_table(rows=0, cols=2)
    table.style = "Table Grid"

    rows = [
        ("Min Market Cap", "2.0"),
        ("Max Market Cap", "50.0"),
        ("EBITDA Margin", "5%"),
        ("EV/Revenue", "5.0"),
        ("Debt EBITDA", "4.0"),
        ("Interest Coverage", "1.5"),
        ("Revenue CAGR 2Y", "0%"),
        ("History Years", "5"),
        ("Customer Concentration", "25%"),
        ("US Revenue", "60%"),
        ("NYSE NASDAQ", "yes"),
        ("Exclude REITs", "yes"),
        ("Fraud Check", "yes"),
    ]

    for key, val in rows:
        row = table.add_row()
        row.cells[0].text = key
        row.cells[1].text = val

    out = pathlib.Path(__file__).parent / "sample_mandate.docx"
    doc.save(str(out))
    print(f"Saved {out}")

if __name__ == "__main__":
    create_sample_mandate()
