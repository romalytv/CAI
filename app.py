import os
import json
from flask import Flask, render_template, request, redirect, url_for, flash

app = Flask(__name__, template_folder='tamplates')
app.secret_key = "some-secret-key" 

DB_FILE = "database.json"
BARCODES_DIR = os.path.join("static", "barcodes")
os.makedirs(BARCODES_DIR, exist_ok=True)

L_CODES = {
    '0': '0001101', '1': '0011001', '2': '0010011', '3': '0111101', '4': '0100011',
    '5': '0110001', '6': '0101111', '7': '0111011', '8': '0110111', '9': '0001011'
}
R_CODES = {
    '0': '1110010', '1': '1100110', '2': '1101100', '3': '1000010', '4': '1011100',
    '5': '1001110', '6': '1010000', '7': '1000100', '8': '1001000', '9': '1110100'
}


def upc_a_checksum(code: str) -> int:
    digits = [int(d) for d in code]
    odd_sum = sum(digits[::2])
    even_sum = sum(digits[1::2])
    check = (10 - ((odd_sum * 3 + even_sum) % 10)) % 10
    return check


def upc_a_encode(code: str):
    """
    Приймає 11 або 12 цифр.
    Якщо 11 — добудовує контрольну.
    Повертає (бітовий_шаблон, повний_12-значний_код).
    """
    code = code.strip()
    if len(code) == 11:
        code += str(upc_a_checksum(code))

    if len(code) != 12 or not code.isdigit():
        raise ValueError("Код має містити 11 або 12 цифр та складатися лише з цифр.")

    left, right = code[:6], code[6:]
    pattern = "101"
    pattern += ''.join(L_CODES[d] for d in left)
    pattern += "01010"
    pattern += ''.join(R_CODES[d] for d in right)
    pattern += "101"
    return pattern, code


def render_svg(pattern: str, filename: str, module_px=2, height_px=80, quiet_modules=9):
    """
    Генерація простого SVG-штрихкоду.
    """
    width = (len(pattern) + 2 * quiet_modules) * module_px
    x = quiet_modules * module_px
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height_px}">',
        '<rect width="100%" height="100%" fill="white"/>'
    ]
    for bit in pattern:
        if bit == '1':
            parts.append(
                f'<rect x="{x}" y="0" width="{module_px}" height="{height_px}" fill="black"/>'
            )
        x += module_px
    parts.append('</svg>')

    with open(filename, "w", encoding="utf-8") as f:
        f.write("\n".join(parts))


def load_db():
    if not os.path.exists(DB_FILE):
        return []
    try:
        with open(DB_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, list):
                return data
    except json.JSONDecodeError:
        pass
    return []


def save_db(data):
    with open(DB_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=4)


@app.route("/", methods=["GET", "POST"])
def index():
    db = load_db()
    selected_item = None

    if request.method == "POST":
        form_type = request.form.get("form_type")
        if form_type == "add":
            name = request.form.get("name", "").strip()
            category = request.form.get("category", "").strip()
            unit = request.form.get("unit", "").strip()
            price_raw = request.form.get("price", "").strip()
            code_raw = request.form.get("code", "").strip()

            if not name or not code_raw:
                flash("Назва і код — обов'язкові поля.", "error")
                return redirect(url_for("index"))

            price = None
            if price_raw:
                try:
                    price = float(price_raw.replace(",", "."))
                except ValueError:
                    price = price_raw 

            try:
                pattern, full_code = upc_a_encode(code_raw)
            except ValueError as e:
                flash(str(e), "error")
                return redirect(url_for("index"))

            svg_filename = f"upc_{full_code}.svg"
            svg_path = os.path.join(BARCODES_DIR, svg_filename)
            render_svg(pattern, svg_path)

            item = {
                "name": name,
                "category": category,
                "unit": unit,
                "price": price,
                "code": full_code,
                "barcode_file": svg_filename
            }
            db.append(item)
            save_db(db)
            flash(f"Товар '{name}' з кодом {full_code} додано до бази.", "success")
            return redirect(url_for("index", highlight_code=full_code))

    # --- Фільтри і пошук (GET) ---

    search_code = request.args.get("search_code", "").strip()
    search_name = request.args.get("search_name", "").strip()
    filter_category = request.args.get("filter_category", "").strip()
    min_price = request.args.get("min_price", "").strip()
    max_price = request.args.get("max_price", "").strip()

    filtered = []
    for item in db:
        ok = True

        if search_code:
            ok = ok and item.get("code") == search_code

        if search_name:
            ok = ok and search_name.lower() in item.get("name", "").lower()

        if filter_category:
            ok = ok and filter_category.lower() in item.get("category", "").lower()

        price = item.get("price")
        price_val = None
        if isinstance(price, (int, float)):
            price_val = float(price)
        else:
            try:
                price_val = float(str(price).replace(",", "."))
            except Exception:
                price_val = None

        if min_price and price_val is not None:
            try:
                if price_val < float(min_price.replace(",", ".")):
                    ok = False
            except ValueError:
                pass

        if max_price and price_val is not None:
            try:
                if price_val > float(max_price.replace(",", ".")):
                    ok = False
            except ValueError:
                pass

        if ok:
            filtered.append(item)

    highlight_code = request.args.get("highlight_code") or search_code
    if highlight_code:
        for it in filtered:
            if it.get("code") == highlight_code:
                selected_item = it
                break
        if search_code and not selected_item:
            flash(f"Товар з кодом {search_code} не знайдено у базі.", "error")

    categories = sorted({(item.get("category") or "").strip()
                         for item in db if item.get("category")})
    return render_template(
        "index.html",
        items=filtered,
        categories=categories,
        selected_item=selected_item,
        search_code=search_code,
        search_name=search_name,
        filter_category=filter_category,
        min_price=min_price,
        max_price=max_price,
        highlight_code=highlight_code
    )


if __name__ == "__main__":
    app.run(debug=True)
