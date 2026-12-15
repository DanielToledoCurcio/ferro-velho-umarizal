"""Sistema simples de controle do Ferro-Velho Umarizal (Flask + SQLite).

Quatro pilares: entradas de dinheiro, saídas de dinheiro,
compras de material e devedores.
"""
import os
import re
import sqlite3
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from flask import Flask, flash, g, redirect, render_template, request, url_for

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("FERRO_DB", os.path.join(BASE_DIR, "ferro_velho.db"))

CATEGORIAS_SAIDA = ["Transporte", "Equipamentos", "Alimentação", "Manutenção", "Outros"]
MATERIAIS = ["Ferro", "Cobre", "Alumínio", "Latão", "Inox", "Bateria", "Papelão", "Plástico"]

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-ferro-velho")


# ---------------------------------------------------------------- banco de dados
def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(_exc):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    with open(os.path.join(BASE_DIR, "schema.sql"), encoding="utf-8") as f:
        script = f.read()
    conn = sqlite3.connect(DB_PATH)
    conn.executescript(script)
    conn.close()


# ---------------------------------------------------------------- utilitários
def parse_decimal(text):
    """Aceita '1.234,56', '1234,56', '1234.56' e '1.500' (= 1500)."""
    t = (text or "").replace("R$", "").replace(" ", "").strip()
    if not t:
        raise ValueError("Preencha todos os campos obrigatórios.")
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(\.\d{3})+", t):
        t = t.replace(".", "")
    try:
        v = Decimal(t)
    except InvalidOperation:
        raise ValueError("Número inválido. Exemplo: 150,50")
    if v < 0:
        raise ValueError("Os valores não podem ser negativos.")
    return v


def parse_money(text):
    v = parse_decimal(text)
    return int((v * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def reais(cents):
    """Centavos -> texto para preencher campo: 15050 -> '150,50'."""
    return f"{cents / 100:.2f}".replace(".", ",")


def parse_date(text):
    try:
        return date.fromisoformat((text or "").strip()).isoformat()
    except ValueError:
        raise ValueError("Data inválida.")


def only_digits(s):
    return re.sub(r"\D", "", s or "")


def cpf_valid(cpf):
    if len(cpf) != 11 or cpf == cpf[0] * 11:
        return False
    for n in (9, 10):
        soma = sum(int(cpf[i]) * (n + 1 - i) for i in range(n))
        if (soma * 10) % 11 % 10 != int(cpf[n]):
            return False
    return True


@app.template_filter("brl")
def brl(cents):
    s = f"{abs(cents) / 100:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{'-' if cents < 0 else ''}R$ {s}"


@app.template_filter("data_br")
def data_br(iso):
    return date.fromisoformat(iso).strftime("%d/%m/%Y") if iso else ""


@app.template_filter("cpf_mask")
def cpf_mask(cpf):
    # LGPD: exibe só parte do CPF na tela
    return f"***.{cpf[3:6]}.{cpf[6:9]}-**" if cpf and len(cpf) == 11 else "—"


@app.template_filter("kg")
def kg(gramas):
    s = f"{gramas / 1000:.3f}".replace(".", ",")
    return s.rstrip("0").rstrip(",") + " kg"


def filtros():
    return (request.args.get("de", ""), request.args.get("ate", ""),
            request.args.get("q", "").strip())


def where_data(coluna, de, ate):
    cond, params = [], []
    if de:
        cond.append(f"{coluna} >= ?")
        params.append(de)
    if ate:
        cond.append(f"{coluna} <= ?")
        params.append(ate)
    return cond, params


def achar_ou_criar_pessoa(db, nome, cpf):
    if not nome:
        return None
    row = None
    if cpf:
        row = db.execute("SELECT id FROM pessoa WHERE cpf = ?", (cpf,)).fetchone()
    if row is None:
        row = db.execute(
            "SELECT id, cpf FROM pessoa WHERE lower(nome) = lower(?)", (nome,)
        ).fetchone()
        if row is not None and cpf and not row["cpf"]:
            db.execute("UPDATE pessoa SET cpf = ? WHERE id = ?", (cpf, row["id"]))
    if row is not None:
        return row["id"]
    cur = db.execute("INSERT INTO pessoa (nome, cpf) VALUES (?, ?)", (nome, cpf or None))
    return cur.lastrowid


def pago_sql():
    return "COALESCE((SELECT SUM(valor) FROM pagamento WHERE entrada_id = e.id), 0)"


def lista_devedores(db):
    rows = db.execute(f"""
        SELECT * FROM (
            SELECT e.id, e.data, e.descricao, e.valor_total, p.nome, p.cpf, p.telefone,
                   {pago_sql()} AS pago,
                   e.valor_total - {pago_sql()} AS saldo
            FROM entrada e JOIN pessoa p ON p.id = e.pessoa_id
        ) WHERE saldo > 0 ORDER BY data ASC, id ASC
    """).fetchall()
    hoje = date.today()
    return [dict(r, dias=(hoje - date.fromisoformat(r["data"])).days) for r in rows]


def fim_do_mes(d):
    prox = (d.replace(day=28) + timedelta(days=4)).replace(day=1)
    return prox - timedelta(days=1)


def grafico_mes(db, hoje):
    """Linhas acumuladas do mês: entradas (verde) x saídas + compras (vermelho)."""
    inicio, fim = hoje.replace(day=1), fim_do_mes(hoje)
    faixa = (inicio.isoformat(), fim.isoformat())

    def por_dia(sql):
        return {date.fromisoformat(d).day: v for d, v in db.execute(sql, faixa)}

    ent = por_dia("SELECT data, SUM(valor) FROM pagamento "
                  "WHERE data BETWEEN ? AND ? GROUP BY data")
    sai = por_dia("SELECT data, SUM(valor) FROM ("
                  " SELECT data, valor FROM saida WHERE data BETWEEN ?1 AND ?2"
                  " UNION ALL SELECT data, valor_total FROM compra_material"
                  " WHERE data BETWEEN ?1 AND ?2) GROUP BY data")
    # desenha até hoje (ou até o último lançamento, se houver data futura no mês)
    ultimo = max([hoje.day, *ent, *sai])
    n = fim.day

    acum_e, acum_s, e, s = [], [], 0, 0
    for dia in range(1, ultimo + 1):
        e += ent.get(dia, 0)
        s += sai.get(dia, 0)
        acum_e.append(e)
        acum_s.append(s)

    # escala "redonda" para o eixo dos valores
    maior = max(acum_e[-1], acum_s[-1], 100)
    mag = 10 ** (len(str(int(maior))) - 1)
    topo = next(f * mag for f in (1, 2, 2.5, 5, 10) if f * mag >= maior)

    L, T, W, H = 90, 15, 590, 220   # margens e tamanho da área do gráfico
    def x(dia): return round(L + (dia - 1) * W / (n - 1), 1)
    def y(v): return round(T + H - v * H / topo, 1)

    def pontos(serie):
        return " ".join(f"{x(i + 1)},{y(v)}" for i, v in enumerate(serie))

    passo = W / (n - 1)   # largura da faixa de cada dia (área para o mouse)
    dias = []
    for dia in range(1, ultimo + 1):
        e_dia, s_dia = ent.get(dia, 0), sai.get(dia, 0)
        dias.append(dict(
            dia=dia, x=x(dia), faixa_x=round(x(dia) - passo / 2, 1), faixa_w=round(passo, 1),
            y_e=y(acum_e[dia - 1]), y_s=y(acum_s[dia - 1]),
            data=hoje.replace(day=dia).strftime("%d/%m"),
            entradas=e_dia, saidas=s_dia, resultado=e_dia - s_dia))

    return dict(
        dias=dias, largura=L + W + 20, altura=T + H + 35, L=L, T=T, W=W, H=H,
        linhas_y=[(y(topo * k / 4), brl(int(topo * k / 4)).replace(",00", ""))
                  for k in range(5)],
        marcas_x=[(x(d), d) for d in sorted({1, 5, 10, 15, 20, 25, n})],
        entradas=pontos(acum_e), saidas=pontos(acum_s),
        fim_e=(x(ultimo), y(acum_e[-1])), fim_s=(x(ultimo), y(acum_s[-1])),
        total_e=acum_e[-1], total_s=acum_s[-1])


def erro(msg, template, **ctx):
    flash(msg, "erro")
    return render_template(template, **ctx), 400


# ---------------------------------------------------------------- páginas
@app.route("/")
def index():
    db = get_db()
    hoje = date.today()
    mes = (hoje.replace(day=1).isoformat(), fim_do_mes(hoje).isoformat())
    recebido = db.execute(
        "SELECT COALESCE(SUM(valor),0) FROM pagamento WHERE data BETWEEN ? AND ?",
        mes).fetchone()[0]
    gastos = db.execute(
        "SELECT COALESCE(SUM(valor),0) FROM saida WHERE data BETWEEN ? AND ?",
        mes).fetchone()[0]
    compras = db.execute(
        "SELECT COALESCE(SUM(valor_total),0) FROM compra_material WHERE data BETWEEN ? AND ?",
        mes).fetchone()[0]
    devedores = lista_devedores(db)
    return render_template(
        "index.html", recebido=recebido, gastos=gastos, compras=compras,
        saldo=recebido - gastos - compras, grafico=grafico_mes(db, hoje),
        a_receber=sum(d["saldo"] for d in devedores), n_devedores=len(devedores))


# ---- Pilar 1: entradas
@app.route("/entradas")
def entradas():
    db = get_db()
    de, ate, q = filtros()
    cond, params = where_data("e.data", de, ate)
    if q:
        cond.append("(p.nome LIKE ? OR e.descricao LIKE ?)")
        params += [f"%{q}%", f"%{q}%"]
    where = ("WHERE " + " AND ".join(cond)) if cond else ""
    rows = db.execute(f"""
        SELECT e.id, e.data, e.descricao, e.valor_total, p.nome, p.cpf,
               {pago_sql()} AS pago
        FROM entrada e LEFT JOIN pessoa p ON p.id = e.pessoa_id
        {where} ORDER BY e.data DESC, e.id DESC
    """, params).fetchall()
    return render_template("entradas.html", rows=rows, de=de, ate=ate, q=q,
                           total=sum(r["valor_total"] for r in rows))


def ler_entrada(f, editando):
    """Valida o formulário de entrada. Devolve (data, total, nome, cpf, pago)."""
    data = parse_date(f.get("data"))
    total = parse_money(f.get("valor_total"))
    if total <= 0:
        raise ValueError("O valor total deve ser maior que zero.")
    nome = f.get("nome", "").strip()
    cpf = only_digits(f.get("cpf"))
    if cpf and not nome:
        raise ValueError("Informe o nome junto com o CPF.")
    if cpf and len(cpf) != 11:
        raise ValueError("O CPF deve ter exatamente 11 números.")
    if cpf and not cpf_valid(cpf):
        raise ValueError("CPF inválido. Confira os 11 números.")
    if editando:
        pago = parse_money(f["valor_pago"]) if f.get("valor_pago", "").strip() else 0
        if pago > total:
            raise ValueError("O valor já pago não pode ser maior que o total.")
        if pago < total and not nome:
            raise ValueError("Para venda fiada, informe o nome do cliente.")
    elif f.get("pagamento") == "fiado":
        if not nome:
            raise ValueError("Para venda fiada, informe o nome do cliente.")
        pago = parse_money(f["valor_pago"]) if f.get("valor_pago", "").strip() else 0
        if pago >= total:
            raise ValueError("O valor pago precisa ser menor que o total. "
                             "Se pagou tudo, marque 'Pagou tudo'.")
    else:
        pago = total
    return data, total, nome, cpf, pago


@app.route("/entradas/nova", methods=["GET", "POST"])
def nova_entrada():
    ctx = dict(form=request.form, hoje=date.today().isoformat(), editando=False)
    if request.method == "GET":
        return render_template("entrada_form.html", **ctx)
    try:
        data, total, nome, cpf, pago = ler_entrada(request.form, False)
    except ValueError as e:
        return erro(str(e), "entrada_form.html", **ctx)
    db = get_db()
    pessoa_id = achar_ou_criar_pessoa(db, nome, cpf)
    cur = db.execute(
        "INSERT INTO entrada (data, pessoa_id, descricao, valor_total) VALUES (?,?,?,?)",
        (data, pessoa_id, request.form.get("descricao", "").strip(), total))
    if pago > 0:
        db.execute("INSERT INTO pagamento (entrada_id, data, valor) VALUES (?,?,?)",
                   (cur.lastrowid, data, pago))
    db.commit()
    flash("Entrada registrada.", "ok")
    return redirect(url_for("entradas"))


@app.route("/entradas/<int:id>/editar", methods=["GET", "POST"])
def editar_entrada(id):
    db = get_db()
    atual = db.execute(f"""
        SELECT e.*, p.nome, p.cpf, {pago_sql()} AS pago
        FROM entrada e LEFT JOIN pessoa p ON p.id = e.pessoa_id WHERE e.id = ?""",
        (id,)).fetchone()
    if atual is None:
        flash("Essa entrada não existe mais.", "erro")
        return redirect(url_for("entradas"))
    ctx = dict(hoje=date.today().isoformat(), editando=True, id=id)
    if request.method == "GET":
        form = dict(data=atual["data"], descricao=atual["descricao"] or "",
                    nome=atual["nome"] or "", cpf=atual["cpf"] or "",
                    valor_total=reais(atual["valor_total"]), valor_pago=reais(atual["pago"]))
        return render_template("entrada_form.html", form=form, **ctx)
    try:
        data, total, nome, cpf, pago = ler_entrada(request.form, True)
    except ValueError as e:
        return erro(str(e), "entrada_form.html", form=request.form, **ctx)
    pessoa_id = achar_ou_criar_pessoa(db, nome, cpf)
    db.execute("UPDATE entrada SET data=?, pessoa_id=?, descricao=?, valor_total=? WHERE id=?",
               (data, pessoa_id, request.form.get("descricao", "").strip(), total, id))
    if pago != atual["pago"]:   # só mexe nos pagamentos se o valor pago mudou
        db.execute("DELETE FROM pagamento WHERE entrada_id = ?", (id,))
        if pago > 0:
            db.execute("INSERT INTO pagamento (entrada_id, data, valor) VALUES (?,?,?)",
                       (id, data, pago))
    db.commit()
    flash("Entrada alterada.", "ok")
    return redirect(url_for("entradas"))


@app.route("/entradas/<int:id>/excluir", methods=["POST"])
def excluir_entrada(id):
    db = get_db()
    db.execute("DELETE FROM pagamento WHERE entrada_id = ?", (id,))
    db.execute("DELETE FROM entrada WHERE id = ?", (id,))
    db.commit()
    flash("Entrada excluída.", "ok")
    return redirect(url_for("entradas"))


# ---- Pilar 2: saídas
@app.route("/saidas")
def saidas():
    db = get_db()
    de, ate, q = filtros()
    cond, params = where_data("data", de, ate)
    if q:
        cond.append("(categoria LIKE ? OR descricao LIKE ?)")
        params += [f"%{q}%", f"%{q}%"]
    where = ("WHERE " + " AND ".join(cond)) if cond else ""
    rows = db.execute(f"SELECT * FROM saida {where} ORDER BY data DESC, id DESC",
                      params).fetchall()
    return render_template("saidas.html", rows=rows, de=de, ate=ate, q=q,
                           total=sum(r["valor"] for r in rows))


def ler_saida(f):
    data = parse_date(f.get("data"))
    valor = parse_money(f.get("valor"))
    if valor <= 0:
        raise ValueError("O valor deve ser maior que zero.")
    categoria = f.get("categoria", "")
    if categoria not in CATEGORIAS_SAIDA:
        raise ValueError("Escolha uma categoria.")
    return data, categoria, f.get("descricao", "").strip(), valor


@app.route("/saidas/nova", methods=["GET", "POST"])
def nova_saida():
    ctx = dict(form=request.form, hoje=date.today().isoformat(),
               categorias=CATEGORIAS_SAIDA, editando=False)
    if request.method == "GET":
        return render_template("saida_form.html", **ctx)
    try:
        dados = ler_saida(request.form)
    except ValueError as e:
        return erro(str(e), "saida_form.html", **ctx)
    db = get_db()
    db.execute("INSERT INTO saida (data, categoria, descricao, valor) VALUES (?,?,?,?)", dados)
    db.commit()
    flash("Saída registrada.", "ok")
    return redirect(url_for("saidas"))


@app.route("/saidas/<int:id>/editar", methods=["GET", "POST"])
def editar_saida(id):
    db = get_db()
    atual = db.execute("SELECT * FROM saida WHERE id = ?", (id,)).fetchone()
    if atual is None:
        flash("Essa saída não existe mais.", "erro")
        return redirect(url_for("saidas"))
    ctx = dict(hoje=date.today().isoformat(), categorias=CATEGORIAS_SAIDA,
               editando=True, id=id)
    if request.method == "GET":
        form = dict(data=atual["data"], categoria=atual["categoria"],
                    descricao=atual["descricao"] or "", valor=reais(atual["valor"]))
        return render_template("saida_form.html", form=form, **ctx)
    try:
        dados = ler_saida(request.form)
    except ValueError as e:
        return erro(str(e), "saida_form.html", form=request.form, **ctx)
    db.execute("UPDATE saida SET data=?, categoria=?, descricao=?, valor=? WHERE id=?",
               (*dados, id))
    db.commit()
    flash("Saída alterada.", "ok")
    return redirect(url_for("saidas"))


@app.route("/saidas/<int:id>/excluir", methods=["POST"])
def excluir_saida(id):
    db = get_db()
    db.execute("DELETE FROM saida WHERE id = ?", (id,))
    db.commit()
    flash("Saída excluída.", "ok")
    return redirect(url_for("saidas"))


# ---- Pilar 3: compras de material
@app.route("/compras")
def compras():
    db = get_db()
    de, ate, q = filtros()
    cond, params = where_data("data", de, ate)
    if q:
        cond.append("(material LIKE ? OR fornecedor LIKE ?)")
        params += [f"%{q}%", f"%{q}%"]
    where = ("WHERE " + " AND ".join(cond)) if cond else ""
    rows = db.execute(f"SELECT * FROM compra_material {where} ORDER BY data DESC, id DESC",
                      params).fetchall()
    return render_template("compras.html", rows=rows, de=de, ate=ate, q=q,
                           total=sum(r["valor_total"] for r in rows))


def ler_compra(f):
    data = parse_date(f.get("data"))
    material = f.get("material", "").strip()
    if not material:
        raise ValueError("Informe o material.")
    peso = parse_decimal(f.get("peso"))
    peso_g = int((peso * 1000).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    if peso_g <= 0:
        raise ValueError("O peso deve ser maior que zero.")
    preco_kg = parse_money(f.get("preco_kg"))
    total = int((Decimal(peso_g) * preco_kg / 1000).quantize(
        Decimal("1"), rounding=ROUND_HALF_UP))
    return data, material, peso_g, preco_kg, total, f.get("fornecedor", "").strip()


@app.route("/compras/nova", methods=["GET", "POST"])
def nova_compra():
    ctx = dict(form=request.form, hoje=date.today().isoformat(), materiais=MATERIAIS,
               editando=False)
    if request.method == "GET":
        return render_template("compra_form.html", **ctx)
    try:
        dados = ler_compra(request.form)
    except ValueError as e:
        return erro(str(e), "compra_form.html", **ctx)
    db = get_db()
    db.execute(
        "INSERT INTO compra_material (data, material, peso_g, preco_kg, valor_total, fornecedor)"
        " VALUES (?,?,?,?,?,?)", dados)
    db.commit()
    flash(f"Compra registrada: {brl(dados[4])}.", "ok")
    return redirect(url_for("compras"))


@app.route("/compras/<int:id>/editar", methods=["GET", "POST"])
def editar_compra(id):
    db = get_db()
    atual = db.execute("SELECT * FROM compra_material WHERE id = ?", (id,)).fetchone()
    if atual is None:
        flash("Essa compra não existe mais.", "erro")
        return redirect(url_for("compras"))
    ctx = dict(hoje=date.today().isoformat(), materiais=MATERIAIS, editando=True, id=id)
    if request.method == "GET":
        form = dict(data=atual["data"], material=atual["material"],
                    peso=f"{atual['peso_g'] / 1000:.3f}".rstrip("0").rstrip(".").replace(".", ","),
                    preco_kg=reais(atual["preco_kg"]), fornecedor=atual["fornecedor"] or "")
        return render_template("compra_form.html", form=form, **ctx)
    try:
        dados = ler_compra(request.form)
    except ValueError as e:
        return erro(str(e), "compra_form.html", form=request.form, **ctx)
    db.execute("UPDATE compra_material SET data=?, material=?, peso_g=?, preco_kg=?,"
               " valor_total=?, fornecedor=? WHERE id=?", (*dados, id))
    db.commit()
    flash(f"Compra alterada: {brl(dados[4])}.", "ok")
    return redirect(url_for("compras"))


@app.route("/compras/<int:id>/excluir", methods=["POST"])
def excluir_compra(id):
    db = get_db()
    db.execute("DELETE FROM compra_material WHERE id = ?", (id,))
    db.commit()
    flash("Compra excluída.", "ok")
    return redirect(url_for("compras"))


# ---- Pilar 4: devedores
@app.route("/devedores")
def devedores():
    rows = lista_devedores(get_db())
    return render_template("devedores.html", rows=rows,
                           total=sum(r["saldo"] for r in rows), hoje=date.today().isoformat())


@app.route("/devedores/<int:entrada_id>/pagar", methods=["POST"])
def pagar(entrada_id):
    db = get_db()
    alvo = next((d for d in lista_devedores(db) if d["id"] == entrada_id), None)
    if alvo is None:
        flash("Essa dívida não existe ou já foi quitada.", "erro")
        return redirect(url_for("devedores"))
    try:
        valor = parse_money(request.form.get("valor"))
        if valor <= 0:
            raise ValueError("O valor deve ser maior que zero.")
        if valor > alvo["saldo"]:
            raise ValueError(f"O valor é maior que a dívida ({brl(alvo['saldo'])}).")
    except ValueError as e:
        flash(str(e), "erro")
        return redirect(url_for("devedores"))
    db.execute("INSERT INTO pagamento (entrada_id, data, valor) VALUES (?,?,?)",
               (entrada_id, date.today().isoformat(), valor))
    db.commit()
    flash("Pagamento registrado.", "ok")
    return redirect(url_for("devedores"))


init_db()

if __name__ == "__main__":
    # Para usar também pelo celular na mesma rede: FERRO_HOST=0.0.0.0
    app.run(host=os.environ.get("FERRO_HOST", "127.0.0.1"), port=5000, debug=False)
